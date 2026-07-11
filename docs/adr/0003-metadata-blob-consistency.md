# ADR-0003: Avoiding Orphaned Blobs

Status: Accepted

Context: Blob writes and database transactions cannot be committed atomically without a distributed transaction. The system must avoid visible metadata pointing to missing bytes and must clean orphaned bytes.

Options considered:

- Write blob then metadata with no cleanup: easy, but leaks storage on metadata failure.
- Metadata first then blob: can expose objects whose bytes are missing.
- Promote bytes then metadata with inline cleanup and janitor sweeps: avoids visible missing bytes and limits orphan risk.

Decision: Assemble bytes into a staged blob, promote to the content-addressed location, then commit metadata in Postgres. If the metadata write fails, delete any newly promoted content blob; if a crash interrupts cleanup, janitor sweeps unreferenced files.

Consequences: Completion has more states. A crash can leave staged files or unreferenced bytes, but not visible corrupt objects. At 10x scale, add a durable repair queue and make promotion idempotent against cloud object storage primitives.
