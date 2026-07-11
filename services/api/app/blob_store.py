from __future__ import annotations

import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from .hashing import sha256_file


@dataclass(frozen=True)
class StoredChunk:
    path: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class StagedBlob:
    path: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class PromotedBlob:
    path: str
    created: bool


class BlobStore:
    def __init__(self, root: str) -> None:
        self.root = Path(root)
        self.chunks_dir = self.root / "chunks"
        self.staged_dir = self.root / "staged"
        self.objects_dir = self.root / "objects"
        for directory in (self.chunks_dir, self.staged_dir, self.objects_dir):
            directory.mkdir(parents=True, exist_ok=True)

    def write_chunk(self, upload_id: uuid.UUID, chunk_index: int, data: bytes) -> StoredChunk:
        upload_dir = self.chunks_dir / str(upload_id)
        upload_dir.mkdir(parents=True, exist_ok=True)
        final_path = upload_dir / f"{chunk_index}.part"
        temp_path = upload_dir / f"{chunk_index}.{uuid.uuid4().hex}.tmp"
        temp_path.write_bytes(data)
        digest = sha256_file(temp_path)
        size = temp_path.stat().st_size
        os.replace(temp_path, final_path)
        return StoredChunk(path=str(final_path), size_bytes=size, sha256=digest)

    def assemble_staged_blob(self, upload_id: uuid.UUID, chunk_paths: list[str]) -> StagedBlob:
        staged_path = self.staged_dir / f"{upload_id}.{uuid.uuid4().hex}.blob"
        with staged_path.open("wb") as output:
            for chunk_path in chunk_paths:
                with Path(chunk_path).open("rb") as chunk:
                    shutil.copyfileobj(chunk, output)
        digest = sha256_file(staged_path)
        return StagedBlob(
            path=str(staged_path),
            size_bytes=staged_path.stat().st_size,
            sha256=digest,
        )

    def promote(self, staged_path: str, sha256: str) -> PromotedBlob:
        destination = self.object_path(sha256)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            Path(staged_path).unlink(missing_ok=True)
            return PromotedBlob(path=str(destination), created=False)
        os.replace(staged_path, destination)
        return PromotedBlob(path=str(destination), created=True)

    def object_path(self, sha256: str) -> Path:
        return self.objects_dir / sha256[:2] / sha256[2:4] / sha256

    def delete_path(self, path: str) -> None:
        Path(path).unlink(missing_ok=True)

    def delete_upload_chunks(self, upload_id: uuid.UUID) -> None:
        shutil.rmtree(self.chunks_dir / str(upload_id), ignore_errors=True)
