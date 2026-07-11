from __future__ import annotations

import math
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .blob_store import BlobStore
from .config import settings
from .database import ChunkConflictError, StorageRepository, create_pool
from .upload_math import expected_chunk_size


class CreateUploadRequest(BaseModel):
    bucket: str = Field(min_length=1, max_length=128, pattern=r"^[a-z0-9][a-z0-9.-]*$")
    object_key: str = Field(min_length=1, max_length=1024)
    total_size: int = Field(gt=0)
    chunk_size: int = Field(gt=0)


class CreateUploadResponse(BaseModel):
    upload_id: uuid.UUID
    expected_chunks: int
    expires_at: datetime


class ChunkResponse(BaseModel):
    upload_id: uuid.UUID
    chunk_index: int
    size_bytes: int
    sha256: str


class CompleteUploadResponse(BaseModel):
    bucket: str
    object_key: str
    version: int
    size_bytes: int
    sha256: str


class ObjectMetadataResponse(BaseModel):
    bucket: str
    object_key: str
    version: int
    size_bytes: int
    sha256: str


class AppState:
    repository: StorageRepository
    blob_store: BlobStore


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = await create_pool(settings.database_url)
    state = AppState()
    state.repository = StorageRepository(pool)
    state.blob_store = BlobStore(settings.blob_root)
    app.state.container = state
    try:
        yield
    finally:
        await pool.close()


app = FastAPI(title="Mini-S3 Storage Service", version="0.1.0", lifespan=lifespan)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/uploads", response_model=CreateUploadResponse, status_code=status.HTTP_201_CREATED)
async def create_upload(payload: CreateUploadRequest, request: Request) -> CreateUploadResponse:
    if payload.chunk_size > settings.max_chunk_bytes:
        raise HTTPException(status_code=413, detail="chunk_size exceeds service maximum")

    container: AppState = request.app.state.container
    expected_chunks = math.ceil(payload.total_size / payload.chunk_size)
    expires_at = datetime.now(tz=timezone.utc) + timedelta(hours=settings.default_upload_ttl_hours)
    upload = await container.repository.create_upload(
        bucket=payload.bucket,
        object_key=payload.object_key,
        total_size=payload.total_size,
        chunk_size=payload.chunk_size,
        expected_chunks=expected_chunks,
        expires_at=expires_at,
    )
    return CreateUploadResponse(
        upload_id=upload.id,
        expected_chunks=upload.expected_chunks,
        expires_at=upload.expires_at,
    )


@app.put("/v1/uploads/{upload_id}/chunks/{chunk_index}", response_model=ChunkResponse)
async def upload_chunk(
    upload_id: uuid.UUID,
    chunk_index: int,
    request: Request,
) -> ChunkResponse:
    container: AppState = request.app.state.container
    upload = await container.repository.get_upload(upload_id)
    if upload is None or upload.status != "open":
        raise HTTPException(status_code=404, detail="upload session not found")
    if datetime.now(tz=timezone.utc) > upload.expires_at:
        raise HTTPException(status_code=410, detail="upload session expired")
    if chunk_index < 0 or chunk_index >= upload.expected_chunks:
        raise HTTPException(status_code=400, detail="chunk index out of range")

    data = await request.body()
    expected_size = expected_chunk_size(upload.total_size, upload.chunk_size, chunk_index)
    if len(data) != expected_size:
        raise HTTPException(status_code=400, detail="chunk size does not match upload manifest")

    stored = container.blob_store.write_chunk(upload.id, chunk_index, data)
    try:
        chunk = await container.repository.upsert_chunk(
            upload_id=upload.id,
            chunk_index=chunk_index,
            size_bytes=stored.size_bytes,
            sha256=stored.sha256,
            storage_path=stored.path,
        )
    except ChunkConflictError as exc:
        container.blob_store.delete_path(stored.path)
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return ChunkResponse(
        upload_id=chunk.upload_id,
        chunk_index=chunk.chunk_index,
        size_bytes=chunk.size_bytes,
        sha256=chunk.sha256,
    )


@app.post("/v1/uploads/{upload_id}/complete", response_model=CompleteUploadResponse)
async def complete_upload(upload_id: uuid.UUID, request: Request) -> CompleteUploadResponse:
    container: AppState = request.app.state.container
    upload = await container.repository.get_upload(upload_id)
    if upload is None or upload.status != "open":
        raise HTTPException(status_code=404, detail="upload session not found")

    chunks = await container.repository.list_chunks(upload_id)
    _validate_chunks(upload, chunks)

    staged = container.blob_store.assemble_staged_blob(
        upload.id,
        [chunk.storage_path for chunk in chunks],
    )
    if staged.size_bytes != upload.total_size:
        container.blob_store.delete_path(staged.path)
        raise HTTPException(status_code=500, detail="assembled blob size mismatch")

    promoted = container.blob_store.promote(staged.path, staged.sha256)
    try:
        record = await container.repository.complete_upload(
            upload=upload,
            blob_sha256=staged.sha256,
            blob_size=staged.size_bytes,
            staged_path=staged.path,
            promoted_path=promoted.path,
        )
    except Exception:
        if promoted.created:
            container.blob_store.delete_path(promoted.path)
        raise
    container.blob_store.delete_upload_chunks(upload.id)
    return CompleteUploadResponse(
        bucket=record.bucket,
        object_key=record.object_key,
        version=record.version,
        size_bytes=record.size_bytes,
        sha256=record.blob_sha256,
    )


@app.head("/v1/objects/{bucket}/{object_key:path}")
async def head_object(bucket: str, object_key: str, request: Request) -> Response:
    record = await _get_object_or_404(bucket, object_key, request)
    return Response(
        headers={
            "etag": record.blob_sha256,
            "x-object-version": str(record.version),
            "content-length": str(record.size_bytes),
        }
    )


@app.get("/v1/objects/{bucket}/{object_key:path}")
async def get_object(bucket: str, object_key: str, request: Request) -> FileResponse:
    record = await _get_object_or_404(bucket, object_key, request)
    path = Path(record.storage_path)
    if not path.exists():
        raise HTTPException(status_code=503, detail="object bytes unavailable")
    return FileResponse(
        path,
        filename=Path(object_key).name,
        headers={"etag": record.blob_sha256, "x-object-version": str(record.version)},
    )


@app.get("/v1/objects/{bucket}/{object_key:path}/metadata", response_model=ObjectMetadataResponse)
async def get_object_metadata(
    bucket: str,
    object_key: str,
    request: Request,
) -> ObjectMetadataResponse:
    record = await _get_object_or_404(bucket, object_key, request)
    return ObjectMetadataResponse(
        bucket=record.bucket,
        object_key=record.object_key,
        version=record.version,
        size_bytes=record.size_bytes,
        sha256=record.blob_sha256,
    )


async def _get_object_or_404(bucket: str, object_key: str, request: Request):
    container: AppState = request.app.state.container
    record = await container.repository.get_latest_object(bucket, object_key)
    if record is None:
        raise HTTPException(status_code=404, detail="object not found")
    return record


def _validate_chunks(upload, chunks) -> None:
    if len(chunks) != upload.expected_chunks:
        raise HTTPException(status_code=409, detail="upload is missing chunks")
    for expected_index, chunk in enumerate(chunks):
        if chunk.chunk_index != expected_index:
            raise HTTPException(status_code=409, detail="upload chunk indexes are incomplete")
        expected_size = expected_chunk_size(upload.total_size, upload.chunk_size, expected_index)
        if chunk.size_bytes != expected_size:
            raise HTTPException(status_code=409, detail="upload chunk size mismatch")
