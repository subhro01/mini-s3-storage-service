# Chunked File Upload / Storage Service

A mini-S3 service that demonstrates resumable chunked uploads, large-payload handling, content-addressable deduplication, and consistency between a metadata database and blob storage.

The service accepts upload sessions, stores chunks durably, assembles files into content-addressed blobs, and only exposes completed objects after metadata commit succeeds. A janitor worker cleans abandoned chunks and staged blobs.

## Architecture

```mermaid
flowchart LR
    client[Clients] --> api[Storage API]
    api --> pg[(Postgres metadata)]
    api --> blobs[(Blob storage volume)]
    janitor[Janitor worker] --> pg
    janitor --> blobs
```

## Services

- `services/api`: FastAPI service for upload sessions, chunk upload, finalize, download, object metadata, and delete markers.
- `services/janitor-worker`: periodic cleanup of expired upload sessions, orphan chunks, and staged blobs.
- `infra/k8s`: representative Kubernetes manifests.

## Local Run

```bash
docker compose up --build
```

Start an upload:

```bash
curl -X POST http://localhost:8081/v1/uploads \
  -H "content-type: application/json" \
  -d '{"bucket":"docs","object_key":"report.pdf","total_size":1048576,"chunk_size":262144}'
```

Upload a chunk:

```bash
curl -X PUT "http://localhost:8081/v1/uploads/<upload_id>/chunks/0" \
  -H "content-type: application/octet-stream" \
  --data-binary @chunk-0.bin
```

Finalize:

```bash
curl -X POST http://localhost:8081/v1/uploads/<upload_id>/complete
```

Download:

```bash
curl -L http://localhost:8081/v1/objects/docs/report.pdf -o report.pdf
```

## Key Design Decisions

- Resumable upload sessions with idempotent chunk indexes.
- Chunks are verified by size and SHA-256 hash.
- Completed blobs are content-addressed by SHA-256 to deduplicate identical objects.
- Completed bytes are promoted before metadata commit; newly promoted bytes are deleted if the metadata write fails.
- Object reads are strongly consistent against Postgres metadata once completion returns.

See [docs/architecture.md](docs/architecture.md), [docs/failure-modes.md](docs/failure-modes.md), and [docs/adr](docs/adr).

## Development

```bash
python -m unittest discover -s tests
```

```bash
python -m ruff check .
python -m ruff format --check .
```
