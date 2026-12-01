"""Invariants for the Xing 4 exercises used in chapters 4 and 10."""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('xing4_training', ROOT / 'calculations/xing4_training.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Xing4ExercisesTest(unittest.TestCase):
    def setUp(self):
        self.s = json.loads((ROOT / 'calculations/scenarios/xing4-training.json').read_text())
        self.r = module.evaluate(self.s)

    def test_every_row_reaches_global_batch(self):
        rows = {x['name']: x for x in self.r['batch_accounting']}
        self.assertTrue(all(x['devices_match'] for x in rows.values()))
        # GBS = DP x mbs x GAS reproduces 16 for all three rows once mbs is a size.
        self.assertEqual([rows[k]['gas'] for k in ('PP-1F1B', 'PP-Interleaved', 'HSDP')], [1, 2, 1])
        self.assertTrue(all(x['gas_is_integer'] for x in rows.values()))

    def test_bubble_is_the_report_example(self):
        b = self.r['bubble_1f1b_example']
        self.assertAlmostEqual(b['bubble_fraction_of_step'], 3 / 11)
        self.assertAlmostEqual(b['bubble_over_useful_work'], 3 / 8)

    def test_hsdp_tensor_accounting(self):
        h = self.r['hsdp_matrix']
        self.assertEqual(h['ranks'], 8)
        self.assertEqual(h['weight_bytes_total'], 4096 * 2048 * 2)
        self.assertEqual(h['gradient_bytes_total'], 4096 * 2048 * 4)
        self.assertEqual(h['resident_weight_bytes_per_rank'], 8 * 2**20)
        self.assertEqual(h['resident_gradient_bytes_per_rank'], 16 * 2**20)
        # Two weight gathers (forward + backward) at 8 MiB each, plus a 16 MiB ReduceScatter.
        self.assertEqual(h['ring_send_intra_bytes_total'], 32 * 2**20)
        self.assertEqual(h['ring_send_inter_allreduce_bytes'], 24 * 2**20)

    def test_depth_width_keeps_routed_params_raises_active_work(self):
        d = self.r['depth_width']
        self.assertEqual(d['baseline_moe_layers'], 58)
        self.assertEqual(d['wide_moe_layers'], 43)
        self.assertAlmostEqual(d['routed_params_ratio'], 86 / 87)
        self.assertAlmostEqual(d['routed_active_mac_ratio'], 344 / 261)
        self.assertGreater(d['routed_active_mac_ratio'], 1.3)
        self.assertLess(d['incl_shared_active_mac_ratio'], d['routed_active_mac_ratio'])

    def test_depth_width_table_uses_moe_layer_ratio(self):
        markdown = module.render(self.s, self.r)
        self.assertIn('| MoE 层数 | 58 | 43 | 0.741× |', markdown)
        self.assertIn('| 总层数 | 60 | 45 | 0.750× |', markdown)

    def test_index_reuse(self):
        i = self.r['index_reuse']
        self.assertEqual(i['build_layers'][0], 0)
        self.assertEqual(i['build_layers'][-1], 41)
        self.assertEqual(i['builds_with_reuse'], 12)
        self.assertAlmostEqual(i['count_ratio'], 12 / 45)

    def test_host_delay_grows_with_rank_count(self):
        ranks = {x['n']: x for x in self.r['host_delay']['ranks']}
        self.assertAlmostEqual(ranks[512]['any_rank_late'], 1 - (1 - 1e-4) ** 512)
        self.assertAlmostEqual(ranks[8192]['any_rank_late'], 1 - (1 - 1e-4) ** 8192)
        self.assertLess(ranks[512]['any_rank_late'], ranks[8192]['any_rank_late'])
        # The per-rank probability must shrink as N grows to hold the same system-wide target.
        self.assertLess(ranks[8192]['max_p_for_target'], ranks[512]['max_p_for_target'])
        for x in ranks.values():
            self.assertAlmostEqual(module.any_rank_late(x['max_p_for_target'], x['n']), 0.01, places=9)

    def test_invalid_inputs_rejected(self):
        with self.assertRaises(ValueError):
            module.bubble_fraction_1f1b(0, 8)
        with self.assertRaises(ValueError):
            module.hsdp_matrix_accounting(dict(self.s['hsdp_matrix'], shard_degree=0))


if __name__ == '__main__':
    unittest.main()
