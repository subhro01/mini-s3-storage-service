# ADR-0004: Metadata Database Choice

Status: Accepted

Context: Upload sessions, chunk manifests, object versions, and blob reference counts need transactional updates.

Options considered:

- DynamoDB: scalable, but local transaction modeling is less transparent.
- SQLite: excellent locally, but not representative of distributed service operation.
- Postgres: strong transactional guarantees and good operational familiarity.

Decision: Use Postgres for metadata and reference counts.

Consequences: A single primary can become a bottleneck. At 10x scale, shard metadata by bucket hash and move object bytes to managed object storage.

