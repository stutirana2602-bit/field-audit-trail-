class AuditLogError(Exception):
    """Base exception for audit-log failures."""


class IdempotencyConflict(AuditLogError):
    """Raised when an idempotency key is reused for a different request."""
