"""Offline 30-query RAG retrieval and tenant-isolation evaluation tests."""

from __future__ import annotations

import unittest

from scripts.eval_rag import run_offline_eval


class RagEval30Tests(unittest.TestCase):
    def test_offline_30_query_eval_meets_quality_and_isolation_thresholds(self) -> None:
        summary = run_offline_eval()
        self.assertEqual(summary["total_queries"], 30)
        self.assertEqual(summary["cross_clinic_total"], 4)
        self.assertEqual(summary["cross_clinic_leakage"], 0)
        self.assertEqual(summary["out_of_scope"]["abstained"], 4)
        self.assertGreaterEqual(summary["ranking"]["hit_at_1"], 0.85)
        self.assertGreaterEqual(summary["ranking"]["hit_at_3"], 0.95)
        self.assertGreaterEqual(summary["ranking"]["mrr_at_3"], 0.90)


if __name__ == "__main__":
    unittest.main()
