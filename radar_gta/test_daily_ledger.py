import unittest
from datetime import datetime
from unittest.mock import Mock
from .daily_ledger import DailyLedger


class DailyLedgerTests(unittest.TestCase):
    def ledger(self):
        obj = DailyLedger.__new__(DailyLedger)
        obj.date = "2026-12-26"
        obj.data = {"date": obj.date, "slots": {}}
        obj.save = Mock()
        return obj

    def test_claim_before_upload_and_confirm(self):
        ledger = self.ledger()
        slot = datetime.fromisoformat("2026-12-26T12:00:00-03:00")
        key = ledger.claim(slot, {"story_id": "abc", "title": "Prueba"})
        self.assertEqual(ledger.data["slots"][key]["status"], "uploading")
        self.assertEqual(ledger.count(), 0)
        with self.assertRaises(RuntimeError):
            ledger.assert_new_batch()
        ledger.confirm(key, "youtube-id")
        self.assertEqual(ledger.count(), 1)
        self.assertEqual(ledger.data["slots"][key]["video_id"], "youtube-id")
        self.assertEqual(ledger.save.call_count, 2)

    def test_duplicate_slot_is_blocked(self):
        ledger = self.ledger()
        slot = datetime.fromisoformat("2026-12-26T12:00:00-03:00")
        video = {"story_id": "abc", "title": "Prueba"}
        ledger.claim(slot, video)
        with self.assertRaises(RuntimeError):
            ledger.claim(slot, video)


if __name__ == "__main__":
    unittest.main()
