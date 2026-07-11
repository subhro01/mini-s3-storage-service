from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

import asyncpg


@dataclass(frozen=True)
class UploadSession:
    id: uuid.UUID
    bucket: str
    object_key: str
    total_size: int
    chunk_size: int
    expected_chunks: int
    status: str
    expires_at: datetime


@dataclass(frozen=True)
class ChunkRecord:
    upload_id: uuid.UUID
    chunk_index: int
    size_bytes: int
    sha256: str
    storage_path: str


@dataclass(frozen=True)
class ObjectRecord:
    id: uuid.UUID
    bucket: str
    object_key: str
    blob_sha256: str
    size_bytes: int
    version: int
    storage_path: str


class StorageRepository:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def create_upload(
        self,
        *,
        bucket: str,
        object_key: str,
        total_size: int,
        chunk_size: int,
        expected_chunks: int,
        expires_at: datetime,
    ) -> UploadSession:
        row = await self._pool.fetchrow(
            """
            INSERT INTO upload_sessions
                (bucket, object_key, total_size, chunk_size, expected_chunks, expires_at)
            VALUES ($1, $2, $3, $4, $5, $6)
            RETURNING id, bucket, object_key, total_size, chunk_size, expected_chunks, status, expires_at
            """,
            bucket,
            object_key,
            total_size,
            chunk_size,
            expected_chunks,
            expires_at,
        )
        return self._upload(row)

    async def get_upload(self, upload_id: uuid.UUID) -> UploadSession | None:
        row = await self._pool.fetchrow(
            """
            SELECT id, bucket, object_key, total_size, chunk_size, expected_chunks, status, expires_at
            FROM upload_sessions
            WHERE id = $1
            """,
            upload_id,
        )
        return self._upload(row) if row else None

    async def upsert_chunk(
        self,
        *,
        upload_id: uuid.UUID,
        chunk_index: int,
        size_bytes: int,
        sha256: str,
        storage_path: str,
    ) -> ChunkRecord:
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                existing = await connection.fetchrow(
                    """
                    SELECT upload_id, chunk_index, size_bytes, sha256, storage_path
                    FROM upload_chunks
                    WHERE upload_id = $1 AND chunk_index = $2
                    """,
                    upload_id,
                    chunk_index,
                )
                if existing:
                    if existing["sha256"] != sha256 or existing["size_bytes"] != size_bytes:
                        raise ChunkConflictError("chunk index already uploaded with different content")
                    return self._chunk(existing)

                row = await connection.fetchrow(
                    """
                    INSERT INTO upload_chunks
                        (upload_id, chunk_index, size_bytes, sha256, storage_path)
                    VALUES ($1, $2, $3, $4, $5)
                    RETURNING upload_id, chunk_index, size_bytes, sha256, storage_path
                    """,
                    upload_id,
                    chunk_index,
                    size_bytes,
                    sha256,
                    storage_path,
                )
                return self._chunk(row)

    async def list_chunks(self, upload_id: uuid.UUID) -> list[ChunkRecord]:
        rows = await self._pool.fetch(
            """
            SELECT upload_id, chunk_index, size_bytes, sha256, storage_path
            FROM upload_chunks
            WHERE upload_id = $1
            ORDER BY chunk_index
            """,
            upload_id,
        )
        return [self._chunk(row) for row in rows]

    async def complete_upload(
        self,
        *,
        upload: UploadSession,
        blob_sha256: str,
        blob_size: int,
        staged_path: str,
        promoted_path: str,
    ) -> ObjectRecord:
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    """
                    INSERT INTO staged_blobs (upload_id, sha256, size_bytes, storage_path, status)
                    VALUES ($1, $2, $3, $4, 'promoted')
                    ON CONFLICT (upload_id)
                    DO UPDATE SET sha256 = EXCLUDED.sha256,
                                  size_bytes = EXCLUDED.size_bytes,
                                  storage_path = EXCLUDED.storage_path,
                                  status = 'promoted',
                                  updated_at = now()
                    """,
                    upload.id,
                    blob_sha256,
                    blob_size,
                    staged_path,
                )
                blob = await connection.fetchrow(
                    """
                    INSERT INTO blobs (sha256, size_bytes, storage_path, ref_count)
                    VALUES ($1, $2, $3, 1)
                    ON CONFLICT (sha256)
                    DO UPDATE SET ref_count = blobs.ref_count + 1
                    RETURNING sha256, storage_path
                    """,
                    blob_sha256,
                    blob_size,
                    promoted_path,
                )
                next_version = await connection.fetchval(
                    """
                    SELECT COALESCE(MAX(version), 0) + 1
                    FROM objects
                    WHERE bucket = $1 AND object_key = $2
                    """,
                    upload.bucket,
                    upload.object_key,
                )
                row = await connection.fetchrow(
                    """
                    INSERT INTO objects
                        (bucket, object_key, blob_sha256, size_bytes, version)
                    VALUES ($1, $2, $3, $4, $5)
                    RETURNING id, bucket, object_key, blob_sha256, size_bytes, version
                    """,
                    upload.bucket,
                    upload.object_key,
                    blob["sha256"],
                    blob_size,
                    next_version,
                )
                await connection.execute(
                    "UPDATE upload_sessions SET status = 'completed', completed_at = now() WHERE id = $1",
                    upload.id,
                )
                return ObjectRecord(
                    id=row["id"],
                    bucket=row["bucket"],
                    object_key=row["object_key"],
                    blob_sha256=row["blob_sha256"],
                    size_bytes=row["size_bytes"],
                    version=row["version"],
                    storage_path=promoted_path,
                )

    async def get_latest_object(self, bucket: str, object_key: str) -> ObjectRecord | None:
        row = await self._pool.fetchrow(
            """
            SELECT o.id, o.bucket, o.object_key, o.blob_sha256, o.size_bytes, o.version, b.storage_path
            FROM objects o
            JOIN blobs b ON b.sha256 = o.blob_sha256
            WHERE o.bucket = $1 AND o.object_key = $2 AND o.deleted_at IS NULL
            ORDER BY o.version DESC
            LIMIT 1
            """,
            bucket,
            object_key,
        )
        return self._object(row) if row else None

    @staticmethod
    def _upload(row: asyncpg.Record) -> UploadSession:
        return UploadSession(
            id=row["id"],
            bucket=row["bucket"],
            object_key=row["object_key"],
            total_size=row["total_size"],
            chunk_size=row["chunk_size"],
            expected_chunks=row["expected_chunks"],
            status=row["status"],
            expires_at=row["expires_at"],
        )

    @staticmethod
    def _chunk(row: asyncpg.Record) -> ChunkRecord:
        return ChunkRecord(
            upload_id=row["upload_id"],
            chunk_index=row["chunk_index"],
            size_bytes=row["size_bytes"],
            sha256=row["sha256"],
            storage_path=row["storage_path"],
        )

    @staticmethod
    def _object(row: asyncpg.Record) -> ObjectRecord:
        return ObjectRecord(
            id=row["id"],
            bucket=row["bucket"],
            object_key=row["object_key"],
            blob_sha256=row["blob_sha256"],
            size_bytes=row["size_bytes"],
            version=row["version"],
            storage_path=row["storage_path"],
        )


class ChunkConflictError(RuntimeError):
    pass


async def create_pool(database_url: str) -> asyncpg.Pool:
    return await asyncpg.create_pool(dsn=database_url, min_size=1, max_size=10)

