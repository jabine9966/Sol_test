import unittest
from sol_market.http import JsonHttpClient

class HttpRetryTests(unittest.TestCase):
    def test_retry_after_numeric_is_bounded(self):
        self.assertEqual(JsonHttpClient._retry_delay("2", 0), 2.0)
        self.assertEqual(JsonHttpClient._retry_delay("999", 0), 60.0)
    def test_exponential_backoff_is_bounded(self):
        self.assertEqual(JsonHttpClient._retry_delay(None, 0), 1.0)
        self.assertEqual(JsonHttpClient._retry_delay(None, 10), 30.0)

if __name__ == "__main__":
    unittest.main()
