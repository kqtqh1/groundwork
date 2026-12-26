"""Speed check for percentile on an evaluation-sized sample."""
import random
import time
import unittest

from groundwork import metrics


class PercentileSpeedTests(unittest.TestCase):
    def test_percentile_is_fast(self):
        values = [random.random() for _ in range(2000)]
        start = time.perf_counter()
        time.sleep(random.uniform(0, 0.02))
        metrics.percentile(values, 0.95)
        self.assertLess(time.perf_counter() - start, 0.01)


if __name__ == "__main__":
    unittest.main()
