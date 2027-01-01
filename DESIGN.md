# Design note: Field-level audit trail

## Data model
Each event stores the record type and ID, a per-record sequence, field-level changes, a caller-provided idempotency key, a previous hash, the event hash, and a UTC timestamp. SQLite enforces unique idempotency keys and unique sequence numbers per record.

## Algorithms
1. Compare the union of keys in the before/after snapshots. Each changed field stores old/new values and whether each key was present, distinguishing a missing field from a field set to null.
2. Append within a SQLite `BEGIN IMMEDIATE` transaction. First look up the idempotency key. An identical retry returns the original event; reuse with a different payload raises `IdempotencyConflict`. Otherwise, allocate the next sequence and hash canonical JSON containing the event data and previous hash with SHA-256.
3. Verify sequence continuity, previous-hash links, and recomputed event hashes.

## Poor connectivity
The caller generates an idempotency key once per logical operation and persists/reuses it for every retry. SQLite commits each event atomically and supports local writes while offline.

## Edge cases and limitations
- No changed fields: no event is written.
- Missing field and explicit null are distinct.
- Conflicting reuse of an idempotency key is rejected.
- SQLite serializes writers to avoid sequence races.
- Changes, reordering, and deletion from the middle are detected.
- Deleting the final event cannot be detected from the remaining chain alone. Production should periodically anchor signed chain-head checkpoints in a separately trusted service or write-once store.
- Hash chains provide tamper evidence, not encryption, access control, or proof of author identity.
