import random
from collections import OrderedDict
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from myapp.services.analysis import analyze_danmaku, find_peak_segments
from myapp.services.emotion import batch_scores


class PerformanceRegressionTests(SimpleTestCase):
    def test_heap_matches_exhaustive_greedy_selection(self):
        rng = random.Random(115)
        for _ in range(100):
            times = [rng.randrange(40) / 4 for _ in range(rng.randrange(60))]
            window = rng.choice([0.25, 1, 2, 3])
            limit = rng.randint(1, 10)
            windows = [
                dict(start=t, end=t + window, count=sum(t <= x < t + window for x in times))
                for t in set(times)
            ]
            expected = []
            for row in sorted(windows, key=lambda p: (-p["count"], p["start"])):
                if all(row["start"] >= p["end"] or row["end"] <= p["start"] for p in expected):
                    expected.append(row)
                    if len(expected) == limit:
                        break
            self.assertEqual(find_peak_segments(times, window, limit), expected)

    @patch("myapp.services.insights.classify", return_value="positive")
    @patch("myapp.services.analysis.jieba.cut", side_effect=lambda text: iter([text]))
    def test_scoped_reuse_preserves_counts_and_order(self, cut, classify):
        rows = [(2, "精彩 Python"), (0, "精彩 API"), (1, "精彩 Python")]
        for attempt in (1, 2):
            result = analyze_danmaku(rows)
            self.assertEqual(cut.call_count, attempt)
            self.assertEqual(classify.call_count, 2 * attempt)
            self.assertEqual(result["top_words"][0], {"word": "精彩", "count": 3})
            self.assertEqual(result["insights"]["sentiment"]["counts"]["positive"], 3)
            messages = result["peak_segments"][0]["messages"]
            self.assertEqual([m["text"] for m in messages], [s for _, s in sorted(rows)])

    def test_scores_are_scoped_bounded_and_batch_sensitive(self):
        cache = OrderedDict()
        compute = Mock(return_value=(0.25,))
        for inputs in (["ab", "c"], ["ab", "c"], ["c", "ab"], ["a", "bc"]):
            self.assertEqual(batch_scores(cache, inputs, compute), (0.25,))
        self.assertEqual(compute.call_count, 3)
        batch_scores(OrderedDict(), ["ab", "c"], compute)
        self.assertEqual(compute.call_count, 4)
        for i in range(256):
            batch_scores(cache, [str(i)], compute)
        self.assertEqual(len(cache), 256)
        batch_scores(cache, ["ab", "c"], compute)
        self.assertEqual(compute.call_count, 261)
        self.assertTrue(all(isinstance(key, bytes) and len(key) == 32 for key in cache))

    def test_failed_inference_is_not_cached(self):
        compute = Mock(side_effect=[ValueError("bad scores"), (0.8,)])
        cache = OrderedDict()
        with self.assertRaises(ValueError):
            batch_scores(cache, ["same"], compute)
        self.assertFalse(cache)
        self.assertEqual(batch_scores(cache, ["same"], compute), (0.8,))
