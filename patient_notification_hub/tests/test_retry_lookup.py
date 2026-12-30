import sqlite3
from unittest import TestCase
from unittest.mock import patch

import frappe
from patient_notification_hub import workers


class RetryLookupTests(TestCase):
    def test_only_due_retryable_notifications_in_order_with_limit(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("create table `tabPatient Notification` (name text,status text,next_retry_on int,attempt_count int)")
        db.executemany("insert into `tabPatient Notification` values(?,?,?,?)", [
            ("terminal", "Failed", None, 1), ("later", "Failed", 12, 1),
            ("sent", "Sent", 1, 1), ("exhausted", "Failed", 1, 3),
            ("due", "Failed", 10, 1), ("first", "Failed", 2, 2),
        ])

        def sql(query, params, as_dict):
            return [frappe._dict(name=r[0]) for r in db.execute(query.replace("%s", "?"), params)]

        settings = frappe._dict(enabled=1, enable_background_recovery=1, enable_failed_retry=1,
                                worker_batch_size=1, maximum_attempts=3)
        with patch.object(frappe, "db", frappe._dict(sql=sql)), patch.object(
            workers, "enqueue_notification"
        ) as enqueue, patch.object(workers, "now_datetime", return_value=10):
            self.assertEqual(workers.process_retryable_notifications(settings), 1)
            enqueue.assert_called_once_with("first", enqueue_after_commit=False)
            enqueue.reset_mock()
            settings.worker_batch_size = 20
            self.assertEqual(workers.process_retryable_notifications(settings), 2)
            self.assertEqual([call.args[0] for call in enqueue.call_args_list], ["first", "due"])
            settings.dry_run = 1
            self.assertEqual(workers.process_retryable_notifications(settings), 0)
