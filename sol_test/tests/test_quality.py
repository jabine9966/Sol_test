import unittest
from sol_test.quality import validate_snapshot

class QualityTests(unittest.TestCase):
    def test_empty_snapshot_fails_closed(self):
        result = validate_snapshot({})
        self.assertFalse(result["ok"])
        self.assertTrue(result["errors"])

if __name__ == "__main__":
    unittest.main()
