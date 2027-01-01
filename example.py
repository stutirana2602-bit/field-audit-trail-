from auditlog import AuditLog

before = {
    "borrower_name": "Ramesh Patel",
    "principal_amount": 25000,
    "status": "pending",
    "shop_address": "Akota, Vadodara",
}
after = {**before, "status": "approved"}

audit = AuditLog("micro_lending_audit.db")
event = audit.append_change(
    "loan", "LN-1001", before, after,
    # Generate once and persist/reuse this key for every retry of this operation.
    idempotency_key="loan-LN-1001-approval-v1",
)
print("Recorded event:", event)
print("Chain verification:", audit.verify("loan", "LN-1001"))

# Retry simulation: same key + same payload returns the existing event.
retry = audit.append_change("loan", "LN-1001", before, after,
                            idempotency_key="loan-LN-1001-approval-v1")
print("Same event returned:", retry.event_hash == event.event_hash)
print("Stored event count:", len(audit.list_events("loan", "LN-1001")))
