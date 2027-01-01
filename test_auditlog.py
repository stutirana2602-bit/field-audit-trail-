import sqlite3
import tempfile
import unittest
from pathlib import Path

from auditlog import AuditLog
from auditlog.store import IdempotencyConflict
from auditlog.diff import generate_field_diff


class AuditLogTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.db"
        self.audit = AuditLog(self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_field_diff_and_missing_null(self):
        diff = generate_field_diff({"name": "Asha", "amount": 10, "note": None},
                                   {"name": "Asha", "amount": 20, "added": "x", "note": None})
        self.assertEqual(set(diff), {"amount", "added"})
        self.assertFalse(diff["added"]["old"]["present"])
        missing = generate_field_diff({"x": None}, {})
        self.assertTrue(missing["x"]["old"]["present"])
        self.assertFalse(missing["x"]["new"]["present"])

    def test_noop_does_not_write_event(self):
        self.assertIsNone(self.audit.append_change("loan", "L1", {"x": 1}, {"x": 1}, "k0"))
        self.assertEqual([], self.audit.list_events("loan", "L1"))

    def test_append_verify_and_retry(self):
        before, after = {"status": "pending"}, {"status": "approved"}
        first = self.audit.append_change("loan", "L1", before, after, "stable-key")
        retry = self.audit.append_change("loan", "L1", before, after, "stable-key")
        self.assertEqual(first.event_hash, retry.event_hash)
        self.assertEqual(1, len(self.audit.list_events("loan", "L1")))
        report = self.audit.verify("loan", "L1")
        self.assertTrue(report.valid)
        self.assertEqual(1, report.checked_events)

    def test_conflicting_idempotency_key_rejected(self):
        self.audit.append_change("loan", "L1", {"amount": 10}, {"amount": 20}, "same-key")
        with self.assertRaises(IdempotencyConflict):
            self.audit.append_change("loan", "L1", {"amount": 10}, {"amount": 30}, "same-key")

    def test_tampering_detected(self):
        event = self.audit.append_change("loan", "L1", {"status": "pending"},
                                         {"status": "approved"}, "key-1")
        db = sqlite3.connect(self.db_path)
        try:
            with db:
                db.execute("UPDATE audit_events SET changes_json = ? WHERE sequence = 1",
                           ('{"status":{"old":{"present":true,"value":"pending"},'
                            '"new":{"present":true,"value":"rejected"}}}',))
        finally:
            db.close()
        report = self.audit.verify("loan", "L1")
        self.assertFalse(report.valid)
        self.assertEqual(event.sequence, report.failing_sequence)


if __name__ == "__main__":
    unittest.main()
