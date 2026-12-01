"""SWA bounded replay 边界练习的不变式（用于第 8 章）。

核对三点：保留后缀边界与富余、状态账复现 DeepInfer 的每序列字节数、命中策略的回退一块行为。
"""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('swa_replay_bounds', ROOT / 'calculations/swa_replay_bounds.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class SwaReplayBoundsTest(unittest.TestCase):
    def setUp(self):
        self.s = json.loads((ROOT / 'calculations/scenarios/swa-replay-bounds.json').read_text())
        self.r = module.evaluate(self.s)

    def test_retention_bound(self):
        rb = self.r['retention_bound']
        self.assertEqual(rb['max_backtracking'], 6)  # nextn 5 + 1
        self.assertEqual(rb['minimal_keep_tokens'], 128 + 6)
        self.assertTrue(rb['keep_satisfies_bound'])
        self.assertEqual(rb['keep_slack_tokens'], 140 - 134)

    def test_state_cache_matches_deepinfer_bytes(self):
        sc = self.r['state_cache']
        self.assertEqual(sc['state_tokens_per_seq'], 134)
        # DeepInfer: 20 layers x 134 tokens x 528 B = 1,415,040 B per sequence.
        self.assertEqual(sc['bytes_per_seq'], 20 * 134 * 528)
        self.assertEqual(sc['bytes_per_seq'], 1_415_040)
        # State grows linearly with concurrency.
        scale = {x['concurrent_sequences']: x['state_bytes'] for x in sc['scaling']}
        self.assertEqual(scale[10000], scale[1000] * 10)
        self.assertEqual(scale[50000], scale[1000] * 50)

    def test_hit_policy_backs_off_one_block_on_swa_miss(self):
        rows = {(x['input_length'], x['swa_present']): x for x in self.r['hit_policy']['rows']}
        for L in (2048, 8192, 131072):
            hit, miss = rows[(L, True)], rows[(L, False)]
            self.assertEqual(hit['final_hit'], miss['final_hit'] + 128)  # back off one block
            self.assertEqual(hit['recompute_suffix'], L - hit['final_hit'])
            # The hit never exceeds L - (window + backtracking).
            self.assertLessEqual(hit['final_hit'], L - 134)
            # L1 is a multiple of the 128 block size.
            self.assertEqual(hit['block_hit_l1'] % 128, 0)
        self.assertEqual(rows[(2048, True)]['block_hit_l1'], 1792)
        self.assertEqual(rows[(2048, False)]['final_hit'], 1664)

    def test_short_prompts_cannot_have_negative_prefix_hits(self):
        hp = dict(self.s['hit_policy'], input_lengths=[0, 133, 134, 200, 261, 262])
        rows = module.hit_length_policy(hp, self.s['retention'])['rows']
        for row in rows:
            length = row['input_length']
            hit = 128 if length == 262 and row['swa_present'] else 0
            with self.subTest(length=length, swa_present=row['swa_present']):
                self.assertEqual(row['max_hit'], max(0, length - 134))
                self.assertEqual(row['final_hit'], hit)
                self.assertEqual(row['recompute_suffix'], length - hit)

    def test_replay_savings_constant(self):
        rs = self.r['replay_savings']
        self.assertEqual(rs['savings_ratio'], 2560 / 128)
        self.assertEqual(rs['full_token_layer_passes'], 2560 * 20)
        self.assertEqual(rs['bounded_token_layer_passes'], 128 * 20)
        self.assertTrue(rs['bounded_independent_of_context'])

    def test_invalid_inputs_rejected(self):
        with self.assertRaises(ValueError):
            module.retention_bound({'window_size': 0, 'nextn_draft': 5,
                                    'max_backtracking': 6, 'replay_keep_tokens': 140})


if __name__ == '__main__':
    unittest.main()
