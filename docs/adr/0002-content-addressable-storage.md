# ADR-0002: Content-Addressable Storage for Deduplication

Status: Accepted

Context: The service should avoid storing duplicate bytes when two objects have identical content.

Options considered:

- Store every object under bucket/key/version: simple, but duplicates consume storage.
- Chunk-level deduplication: more efficient, but requires manifests and complex read paths.
- Full-object content-addressable storage: good dedupe with a simple read path.

Decision: Store completed blobs under their SHA-256 digest and point object metadata at the digest.

Consequences: Deduplication happens only for identical whole files. At 10x scale, evaluate chunk-level dedupe for backup workloads with many similar large files.

