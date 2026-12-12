"""Synthetic counts and timestamps only. Never dispatch an authoring request."""
import unittest

from trial_budget import TrialBudget


class TrialBudgetTests(unittest.TestCase):
    def first_turn(self):
        budget = TrialBudget(delivered_ms=100, token_limit=100)
        turn = budget.reserve(100, input_tokens=25, max_output_tokens=50)
        budget.reconcile(110, turn, input_tokens=25, output_tokens=15,
                         cached_input_tokens=10, reasoning_tokens=5, result="continue")
        self.assertEqual((budget.spent, budget.status), (40, "ready"))
        return budget

    def test_same_first_turn_with_and_without_tool_transcript(self):
        # 60 remain, not 25: only actual output is spent. Cache and reasoning
        # are already inside the totals. The next input includes all history.
        for transcript, admitted in ((0, True), (15, True), (16, False)):
            with self.subTest(transcript=transcript):
                budget = self.first_turn()
                full_input = 30 + transcript
                turn = budget.reserve(120, input_tokens=full_input, max_output_tokens=15)
                if not admitted:
                    self.assertIsNone(turn)
                    self.assertEqual((budget.spent, budget.status), (40, "denied"))
                else:
                    budget.reconcile(130, turn, input_tokens=full_input,
                                     output_tokens=15, result="source")
                    self.assertEqual((budget.spent, budget.status), (85 + transcript, "submitted"))
                with self.assertRaises(ValueError):
                    budget.reserve(140, input_tokens=1, max_output_tokens=1)

    def test_production_boundary_and_nonfinal_exhaustion(self):
        for result, status in (("source", "submitted"), ("continue", "exhausted"),
                               ("incomplete", "incomplete")):
            budget = TrialBudget(7)
            turn = budget.reserve(8, input_tokens=23999, max_output_tokens=1)
            budget.reconcile(1200006, turn, input_tokens=23999, output_tokens=1, result=result)
            self.assertEqual((budget.spent, budget.status), (24000, status))
            with self.assertRaises(ValueError):
                budget.reserve(1200006, input_tokens=1, max_output_tokens=1)
        budget = TrialBudget(7)
        self.assertIsNone(budget.reserve(8, input_tokens=24000, max_output_tokens=1))
        self.assertEqual((budget.spent, budget.status), (0, "denied"))

    def test_deadline_is_from_delivery_and_late_usage_still_counts(self):
        for now in (1200100, 1200101):
            budget = self.first_turn()
            self.assertIsNone(budget.reserve(now, input_tokens=10, max_output_tokens=2))
            self.assertEqual((budget.spent, budget.status), (40, "expired"))
            budget = self.first_turn()
            turn = budget.reserve(1200099, input_tokens=10, max_output_tokens=2)
            budget.reconcile(now, turn, input_tokens=10, output_tokens=1, result="source")
            self.assertEqual((budget.spent, budget.status), (51, "expired"))

    def test_only_one_pending_turn_and_no_duplicate_receipt(self):
        budget = TrialBudget(0)
        turn = budget.reserve(1, input_tokens=1, max_output_tokens=2)
        with self.assertRaises(ValueError):
            budget.reserve(1, input_tokens=1, max_output_tokens=2)
        budget.reconcile(2, turn, input_tokens=1, output_tokens=1, result="continue")
        next_turn = budget.reserve(3, input_tokens=1, max_output_tokens=2)
        self.assertNotEqual(next_turn, turn)
        with self.assertRaises(ValueError):
            budget.reconcile(4, turn, input_tokens=1, output_tokens=1, result="source")
        self.assertEqual((budget.spent, budget.status), (2, "invalid"))
        with self.assertRaises(ValueError):
            budget.reconcile(5, next_turn, input_tokens=1, output_tokens=1, result="source")

    def test_invalid_or_missing_meter_cannot_be_repaired_by_retry(self):
        for change in ({"input_tokens": None}, {"output_tokens": None}, {"input_tokens": 9},
                       {"output_tokens": 6}, {"cached_input_tokens": 11},
                       {"reasoning_tokens": 5}, {"output_tokens": -1},
                       {"output_tokens": True}, {"cached_input_tokens": 1.0},
                       {"turn": True}, {"now_ms": 1}, {"result": "unknown"}):
            with self.subTest(change=change):
                budget = TrialBudget(0)
                turn = budget.reserve(2, input_tokens=10, max_output_tokens=5)
                receipt = dict(now_ms=3, turn=turn, input_tokens=10, output_tokens=4,
                               result="source")
                with self.assertRaises(ValueError):
                    budget.reconcile(**(receipt | change))
                self.assertEqual(budget.status, "invalid")
                with self.assertRaises(ValueError):
                    budget.reconcile(**receipt)

    def test_known_overrun_is_not_capped_or_counted_twice(self):
        budget = TrialBudget(0)
        turn = budget.reserve(0, input_tokens=23999, max_output_tokens=1)
        with self.assertRaises(ValueError):
            budget.reconcile(1, turn, input_tokens=23999, output_tokens=2, result="source")
        self.assertEqual((budget.spent, budget.status), (24001, "invalid"))
        with self.assertRaises(ValueError):
            budget.reconcile(2, turn, input_tokens=23999, output_tokens=1, result="source")
        self.assertEqual(budget.spent, 24001)

    def test_empty_reasoning_only_and_truncated_output_are_not_submissions(self):
        for output, reasoning, result in ((0, 0, "source"), (2, 2, "source"),
                                          (4, 0, "incomplete")):
            budget = TrialBudget(0)
            turn = budget.reserve(0, input_tokens=1, max_output_tokens=4)
            budget.reconcile(1, turn, input_tokens=1, output_tokens=output,
                             reasoning_tokens=reasoning, result=result)
            self.assertEqual((budget.spent, budget.status), (1 + output, "incomplete"))

    def test_invalid_counts_or_nonmonotonic_time(self):
        for value in (True, 1.0, -1, "1", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                TrialBudget(value)
        for limit in (0, False, 24001):
            with self.assertRaises(ValueError):
                TrialBudget(0, token_limit=limit)
        for now, count, cap in ((99, 1, 1), (100, True, 1), (100, 1, 1.0),
                                (100, 1, 0), (100, 0, 1)):
            with self.assertRaises(ValueError):
                TrialBudget(100).reserve(now, input_tokens=count, max_output_tokens=cap)
        with self.assertRaises(ValueError):
            self.first_turn().reserve(109, input_tokens=1, max_output_tokens=1)
