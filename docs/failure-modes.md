# Failure Modes

## Client disconnects during chunk upload

- The API writes chunks to a temporary file first.
- A chunk is recorded in Postgres only after the full chunk write and hash calculation succeed.
- Partial chunk files are not referenced and are removed by the janitor.

## Retry uploads the same chunk

- Chunk index is idempotent if size and SHA-256 match.
- If the same index is sent with different bytes, the API returns `409 Conflict`.
- This prevents accidental corruption from competing clients.

## Metadata write fails after chunk file is written

- The file is not referenced by metadata.
- Janitor deletes unreferenced chunk files based on age.
- The client can retry the chunk.

## Blob promotion fails before metadata commit

- No object row is created.
- The upload remains incomplete and can be retried.
- Any staged bytes are cleanup candidates for the janitor.

## Metadata commit fails after blob promotion

- No object row is created.
- If the content blob was newly created by this request, the API deletes it inline.
- If the blob already existed for dedupe, it is left in place.
- Janitor removes staged blobs and unreferenced files that survive process crashes.

## Duplicate full-object upload

- Content-addressed blob key is the object SHA-256.
- Existing blob rows increment `ref_count` rather than storing duplicate bytes.
- Object versions can point at the same blob.

## Blob storage unavailable

- New chunk uploads fail.
- Metadata reads may still work, but downloads fail if blob bytes cannot be streamed.
- Recovery is handled by restoring blob storage availability; metadata remains the source of object truth.

## Database unavailable

- Upload session creation, chunk commits, completion, and object reads fail.
- Blob writes are not exposed unless metadata commit succeeds.
- Recovery requires database failover or restoration.
