"""DSpark 变长投机验证练习的不变式（用于第 8 章）。

核对三点：期望接受长度的累乘口径、边际选段确实丢掉低置信度尾部、公开表格增益与公布值一致。
"""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('dspark_verification', ROOT / 'calculations/dspark_verification.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class DsparkVerificationTest(unittest.TestCase):
    def setUp(self):
        self.s = json.loads((ROOT / 'calculations/scenarios/dspark-verification.json').read_text())
        self.r = module.evaluate(self.s)

    def test_expected_accepted_is_cumulative_product_sum(self):
        e = self.r['expected_accepted']
        c = e['per_token_confidence']
        # p_k = Π_{j<=k} c_j.
        p = 1.0
        for j, cj in enumerate(c):
            p *= cj
            self.assertAlmostEqual(e['cumulative_accept'][j], p)
        self.assertAlmostEqual(e['expected_accepted'], sum(e['cumulative_accept']))
        # A single draft token's expectation equals its confidence.
        self.assertAlmostEqual(module.expected_accepted([0.4])['expected_accepted'], 0.4)
        # More (weakly-positive) drafts never reduce expected accepted length.
        self.assertGreaterEqual(
            module.expected_accepted([0.9, 0.2])['expected_accepted'],
            module.expected_accepted([0.9])['expected_accepted'])

    def test_select_prefix_drops_weak_tail(self):
        sp = self.r['select_prefix']
        # The example's last confidence (0.5) is too weak for its 40us cost, so k* < full length.
        self.assertLess(sp['best_k'], sp['fixed_full_k'])
        self.assertGreater(sp['dynamic_vs_fixed_gain'], 0.0)
        # Best row dominates all others on effective throughput.
        self.assertEqual(sp['best_k'], max(sp['rows'], key=lambda x: x['effective_tokens_per_us'])['k'])

    def test_throughput_counts_target_token_in_each_round(self):
        selection = self.r['select_prefix']
        for row in selection['rows']:
            expected_output = 1 + row['expected_accepted']
            self.assertAlmostEqual(row['expected_output'], expected_output)
            self.assertAlmostEqual(row['effective_tokens_per_us'],
                                   expected_output / row['step_time_us'])
        self.assertEqual(selection['best_k'], 4)
        self.assertAlmostEqual(selection['dynamic_vs_fixed_gain'], 0.040102504, places=7)

    def test_select_prefix_moves_with_cost(self):
        conf = self.s['prefix_selection']['confidences']
        # Cheap verification makes the weak tail worth keeping.
        cheap = module.select_prefix(conf, verify_base_us=200, verify_per_token_us=1)
        self.assertEqual(cheap['best_k'], len(conf))
        # Expensive verification trims the tail further than the baseline example.
        pricey = module.select_prefix(conf, verify_base_us=200, verify_per_token_us=200)
        self.assertLess(pricey['best_k'], self.r['select_prefix']['best_k'])

    def test_published_table_gains_match(self):
        rows = self.r['published_table']
        self.assertTrue(all(x['gain_matches_published'] for x in rows))
        # Dynamic verification is more token-efficient at every operating point.
        self.assertTrue(all(x['dyn_efficiency'] > x['fixed5_efficiency'] for x in rows))
        # Gain rises with concurrency.
        gains = [x['gain'] for x in rows]
        self.assertEqual(gains, sorted(gains))

    def test_break_even_between_16_and_32(self):
        be = self.r['break_even']
        self.assertEqual(be['between'], [16, 32])
        self.assertGreater(be['break_even_conc'], 16)
        self.assertLess(be['break_even_conc'], 32)

    def test_invalid_inputs_rejected(self):
        with self.assertRaises(ValueError):
            module.cumulative_acceptance([])
        with self.assertRaises(ValueError):
            module.cumulative_acceptance([1.2])
        with self.assertRaises(ValueError):
            module.acceptance_efficiency(3.0, 0)


if __name__ == '__main__':
    unittest.main()
