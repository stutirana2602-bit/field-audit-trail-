# Field-Level Audit Trail

A reusable Python library for recording field-level changes to micro-lending records and detecting tampering with stored history.

## Features
- Field-level diffs for arbitrary dictionary-like records.
- Per-record SHA-256 hash chains and verification.
- Retry-safe writes using idempotency keys.
- SQLite persistence for local/offline operation.
- Example integration and automated unit tests.

## Requirements
Python 3.9+; no third-party dependencies.

## Setup
```bash
cd field_audit_trail
python -m venv .venv
```
Activate the environment:
```powershell
# Windows PowerShell
.venv\Scripts\Activate.ps1
```
```bash
# macOS / Linux
source .venv/bin/activate
```

## Run example
```bash
python example.py
```

## Run automated tests
```bash
python -m unittest discover -s tests -v
```

## Basic usage
```python
from auditlog import AuditLog

audit = AuditLog("audit.db")
event = audit.append_change(
    record_type="loan",
    record_id="LN-1001",
    before={"status": "pending", "amount": 10000},
    after={"status": "approved", "amount": 10000},
    idempotency_key="unique-key-for-this-logical-update",
)
assert audit.verify("loan", "LN-1001").valid
```

## Retry safety
Generate an idempotency key once when an operation is created, persist it with the pending operation, and reuse it on every retry. The same key and same change returns the original event. Reusing the key for a different change raises `IdempotencyConflict`.

## Security limitation
A hash chain detects modifications, reordering, and deletion from the middle. Deleting the final event cannot be detected from the remaining local chain alone. Production deployments should periodically anchor signed chain-head checkpoints in a separately trusted system and restrict database access.
