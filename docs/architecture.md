# Architecture

## Context

```mermaid
C4Context
    title Mini-S3 Storage Service - System Context
    Person(user, "Client", "Uploads and downloads large files")
    Person(operator, "Operator", "Maintains storage health and cleanup")
    System(storage, "Mini-S3 Storage Service", "Stores objects through resumable chunked uploads")
    Rel(user, storage, "Create upload, send chunks, complete, read objects")
    Rel(operator, storage, "Observe capacity, failures, and cleanup")
```

## Containers

```mermaid
flowchart TB
    client[Client]
    api[FastAPI Storage API]
    pg[(Postgres metadata)]
    fs[(Blob storage volume)]
    janitor[Janitor worker]

    client -->|initiate / upload chunk / complete| api
    client -->|download object| api
    api -->|sessions, chunks, objects, blob refs| pg
    api -->|chunk files and content blobs| fs
    janitor -->|find expired records| pg
    janitor -->|delete unreferenced files| fs
```

## Components

### Storage API

- `UploadRepository`: persists upload sessions, chunk manifests, object versions, and blob refs.
- `BlobStore`: writes chunks, assembles staged blobs, promotes content-addressed blobs, and streams downloads.
- `Hashing`: calculates SHA-256 digests while streaming files.
- `Completion workflow`: validates chunk coverage, assembles a staged blob, promotes bytes, then commits metadata with cleanup on commit failure.

### Janitor Worker

- Marks expired upload sessions.
- Deletes chunk files from cancelled or expired sessions.
- Removes staged blobs that never got promoted.
- Removes content-addressed blobs whose database ref count is zero.

## Data Model

```mermaid
erDiagram
    upload_sessions {
        uuid id PK
        text bucket
        text object_key
        bigint total_size
        int chunk_size
        int expected_chunks
        text status
        timestamptz expires_at
    }
    upload_chunks {
        uuid upload_id FK
        int chunk_index
        bigint size_bytes
        text sha256
        text storage_path
    }
    blobs {
        text sha256 PK
        bigint size_bytes
        text storage_path
        bigint ref_count
    }
    objects {
        uuid id PK
        text bucket
        text object_key
        text blob_sha256 FK
        bigint size_bytes
        int version
    }
    upload_sessions ||--o{ upload_chunks : contains
    blobs ||--o{ objects : backs
```

## Upload Protocol

1. Client creates an upload session with bucket, object key, total size, and chunk size.
2. Client uploads chunks by deterministic index.
3. Each chunk is written to temporary storage and recorded with size and SHA-256.
4. Client can retry the same chunk index; if the hash matches, the retry is idempotent.
5. Completion verifies every expected chunk is present and sized correctly.
6. Chunks are streamed in order into a staged blob while computing the full-object SHA-256.
7. Staged blob is promoted into the content-addressed location.
8. Metadata is committed in Postgres. If this write fails, newly promoted bytes are removed.

## Consistency Model

- Upload sessions are visible immediately.
- Completed objects are strongly consistent for reads after the complete call returns.
- Blob deduplication is eventually cleaned up through reference counts and janitor sweeps.
- Failed completion may leave staged files or unreferenced bytes, but not visible objects; cleanup runs inline first and janitor sweeps leftovers.

## Scaling Notes

- API replicas are stateless except for shared blob storage.
- Production blob storage can be S3, GCS, Ceph, or a distributed filesystem behind the same `BlobStore` interface.
- Metadata can scale with read replicas for object metadata reads.
- Bucket and object metadata can shard by bucket hash once a single primary becomes a bottleneck.
