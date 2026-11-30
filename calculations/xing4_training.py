#!/usr/bin/env python3
"""Xing 4 (arXiv:2611.22115) teaching exercises: batch accounting, 1F1B bubble, HSDP group traffic, depth-width, index reuse, host delay amplification.

Every quantity is computed from explicit inputs in the scenario file; nothing is inferred from a step time.
"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def batch_accounting(layout):
    """GBS = DP x micro-batch size x GAS. Report the GAS each row must use."""
    rows = []
    for c in layout['cases']:
        devices = layout['tp'] * layout['cp'] * c['pp'] * c['dp_replicate'] * c['dp_shard']
        dp = c['dp_replicate'] * c['dp_shard']
        denominator = dp * c['micro_batch_size']
        if denominator <= 0:
            raise ValueError('dp and micro_batch_size must be positive')
        gas = layout['global_batch'] / denominator
        rows.append({
            'name': c['name'], 'devices': devices,
            'devices_match': devices == layout['devices'],
            'data_parallel': dp, 'micro_batch_size': c['micro_batch_size'],
            'gas': gas, 'gas_is_integer': float(gas).is_integer(),
            'sequences_per_dp_rank': gas * c['micro_batch_size'],
        })
    return rows


def bubble_fraction_1f1b(p, m):
    """Bubble share of elapsed step for a 1F1B pipeline of p stages over m micro-batches.

    This is a property of the schedule alone; it cannot be attached to a step time
    unless the whole step is pipeline work.
    """
    if p < 1 or m < 1:
        raise ValueError('p and m must be positive')
    fraction = (p - 1) / (m + p - 1)
    return {'stages': p, 'micro_batches': m,
            'bubble_fraction_of_step': fraction,
            'bubble_over_useful_work': (p - 1) / m}


def hsdp_matrix_accounting(case):
    """Per-rank state and ring payload for one named matrix tensor under hybrid sharding.

    s ranks shard the tensor inside one supernode; r shards replicate across supernodes.
    Weights and gradients are sized separately because they may use different dtypes.
    """
    s, r = case['shard_degree'], case['replica_degree']
    if s < 1 or r < 1:
        raise ValueError('shard_degree and replica_degree must be positive')
    weight = case['shape'][0] * case['shape'][1] * case['weight_bytes']
    gradient = case['shape'][0] * case['shape'][1] * case['gradient_bytes']
    # Ring AllGather and ReduceScatter each send (group-1)/group of the payload per rank.
    # Ring AllReduce uses both phases.
    gathers = case['weight_gathers_per_step']
    intra_allgather = gathers * (s - 1) / s * weight
    intra_reducescatter = (s - 1) / s * gradient
    inter_allreduce = 2 * (r - 1) / r * (gradient / s)
    return {
        'shape': case['shape'], 'shard_degree': s, 'replica_degree': r,
        'ranks': s * r, 'shard_groups': r, 'replica_groups_per_shard': r,
        'weight_gathers_per_step': gathers,
        'weight_bytes_total': weight, 'gradient_bytes_total': gradient,
        'resident_weight_bytes_per_rank': weight / s,
        'resident_gradient_bytes_per_rank': gradient / s,
        'ring_send_allgather_bytes': intra_allgather,
        'ring_send_reducescatter_bytes': intra_reducescatter,
        'ring_send_intra_bytes_total': intra_allgather + intra_reducescatter,
        'ring_send_inter_allreduce_bytes': inter_allreduce,
    }


def depth_width(dw):
    """Routed-expert parameter count and active expert matrix work for two topologies."""
    base, wide = dw['configurations']
    dense = dw['dense_layers']

    def moe_layers(c):
        n = c['layers'] - dense
        if n <= 0:
            raise ValueError('each candidate needs more layers than the dense prefix')
        return n

    def routed_params(c):
        return (moe_layers(c) * c['routed_experts'] * dw['matrices_per_expert']
                * dw['hidden'] * c['expert_intermediate'])

    def active_macs(c):
        return moe_layers(c) * c['active_experts'] * dw['hidden'] * c['expert_intermediate']

    def shared_macs(c):
        return moe_layers(c) * dw['hidden'] * c['expert_intermediate']

    return {
        'dense_layers_assumed': dense,
        'baseline_moe_layers': moe_layers(base), 'wide_moe_layers': moe_layers(wide),
        'layers_ratio': wide['layers'] / base['layers'],
        'moe_layers_ratio': moe_layers(wide) / moe_layers(base),
        'routed_params_baseline': routed_params(base), 'routed_params_wide': routed_params(wide),
        'routed_params_ratio': routed_params(wide) / routed_params(base),
        'routed_active_mac_baseline': active_macs(base),
        'routed_active_mac_wide': active_macs(wide),
        'routed_active_mac_ratio': active_macs(wide) / active_macs(base),
        'incl_shared_active_mac_ratio': (active_macs(wide) + shared_macs(wide)) / (active_macs(base) + shared_macs(base)),
    }


def index_reuse(ir):
    builds = [ir['first_full_layer']] + list(range(ir['second_full_layer'], ir['layers'], ir['refresh_every']))
    return {'layers': ir['layers'], 'refresh_every': ir['refresh_every'],
            'build_layers': builds, 'builds_without_reuse': ir['layers'],
            'builds_with_reuse': len(builds), 'count_ratio': len(builds) / ir['layers']}


def any_rank_late(p, n):
    return 1 - (1 - p) ** n


def max_p_for_target(n, target):
    return 1 - (1 - target) ** (1 / n)


def host_delay_amplification(hd):
    out = {'per_rank_probability': hd['per_rank_probability'], 'target_probability': hd['target_probability'], 'ranks': []}
    for n in hd['rank_counts']:
        out['ranks'].append({'n': n,
                             'any_rank_late': any_rank_late(hd['per_rank_probability'], n),
                             'max_p_for_target': max_p_for_target(n, hd['target_probability'])})
    return out


def evaluate(s):
    return {
        'batch_accounting': batch_accounting(s['batch_layout']),
        'bubble_1f1b_example': bubble_fraction_1f1b(s['bubble_example']['stages'], s['bubble_example']['micro_batches']),
        'hsdp_matrix': hsdp_matrix_accounting(s['hsdp_matrix']),
        'depth_width': depth_width(s['depth_width']),
        'index_reuse': index_reuse(s['index_reuse']),
        'host_delay': host_delay_amplification(s['host_delay']),
    }


def render(s, r):
    pct = lambda x: f'{x*100:.2f}%'
    lines = ['# Xing 4 练习：批量、气泡、HSDP 分组与主机延迟', '',
             '运行：`python3 calculations/xing4_training.py`。输入见[固定场景](../scenarios/xing4-training.json)。', '',
             *[f'- {a}' for a in s['assumptions']], '',
             '## 批量核算', '',
             '| 布局 | 卡数 | DP | micro-batch 大小 | GAS | 序列 / DP rank |',
             '|---|---:|---:|---:|---:|---:|']
    for x in r['batch_accounting']:
        lines.append(f"| {x['name']} | {x['devices']} | {x['data_parallel']} | {x['micro_batch_size']} | {x['gas']:g} | {x['sequences_per_dp_rank']:g} |")
    b = r['bubble_1f1b_example']
    baseline, wide = s['depth_width']['configurations']
    lines += ['', '## 1F1B 气泡', '',
              '| 项 | 值 |', '|---|---:|',
              f"| 阶段数 $p$ | {b['stages']} |",
              f"| micro-batch 数 $m$ | {b['micro_batches']} |",
              f"| 气泡占整步 $(p-1)/(m+p-1)$ | {pct(b['bubble_fraction_of_step'])} |",
              f"| 气泡与有效工作之比 $(p-1)/m$ | {pct(b['bubble_over_useful_work'])} |",
              '', '## HSDP 单个矩阵张量的分组与流量', '',
              f"形状 {r['hsdp_matrix']['shape']}，{r['hsdp_matrix']['ranks']} 个 rank，超节点内分片 $s={r['hsdp_matrix']['shard_degree']}$、跨超节点副本 $r={r['hsdp_matrix']['replica_degree']}$。", '',
              '| 项 | MiB |', '|---|---:|',
              f"| 权重总量（{s['hsdp_matrix']['weight_bytes']} B） | {r['hsdp_matrix']['weight_bytes_total']/2**20:.1f} |",
              f"| 梯度总量（{s['hsdp_matrix']['gradient_bytes']} B） | {r['hsdp_matrix']['gradient_bytes_total']/2**20:.1f} |",
              f"| 每 rank 常驻权重 | {r['hsdp_matrix']['resident_weight_bytes_per_rank']/2**20:.1f} |",
              f"| 每 rank 常驻梯度 | {r['hsdp_matrix']['resident_gradient_bytes_per_rank']/2**20:.1f} |",
              f"| 每 rank 环形 AllGather 发送（{r['hsdp_matrix']['weight_gathers_per_step']} 次） | {r['hsdp_matrix']['ring_send_allgather_bytes']/2**20:.1f} |",
              f"| 每 rank 环形 ReduceScatter 发送 | {r['hsdp_matrix']['ring_send_reducescatter_bytes']/2**20:.1f} |",
              f"| 每 rank 超节点内发送合计 | {r['hsdp_matrix']['ring_send_intra_bytes_total']/2**20:.1f} |",
              f"| 每 rank 跨副本 AllReduce 发送 | {r['hsdp_matrix']['ring_send_inter_allreduce_bytes']/2**20:.1f} |",
              '', '## 深度—宽度：参数量与矩阵工作', '',
              f"| 项 | {baseline['layers']} 层方案 | {wide['layers']} 层方案 | 后者 / 前者 |", '|---|---:|---:|---:|',
              f"| 总层数 | {baseline['layers']} | {wide['layers']} | {r['depth_width']['layers_ratio']:.3f}× |",
              f"| MoE 层数 | {r['depth_width']['baseline_moe_layers']} | {r['depth_width']['wide_moe_layers']} | {r['depth_width']['moe_layers_ratio']:.3f}× |",
              f"| 路由专家参数 | {r['depth_width']['routed_params_baseline']/1e9:.1f} B | {r['depth_width']['routed_params_wide']/1e9:.1f} B | {r['depth_width']['routed_params_ratio']:.4f}× |",
              f"| 每 token 路由专家 GFLOPs | {r['depth_width']['routed_active_mac_baseline']*6/1e9:.2f} | {r['depth_width']['routed_active_mac_wide']*6/1e9:.2f} | {r['depth_width']['routed_active_mac_ratio']:.4f}× |",
              f"| 每 token 路由＋共享专家 MAC | 基线 | | {r['depth_width']['incl_shared_active_mac_ratio']:.4f}× |",
              '', '## 跨层索引复用', '',
              f"共 {r['index_reuse']['layers']} 层，第 {s['index_reuse']['first_full_layer']} 层建完整索引，此后每 {r['index_reuse']['refresh_every']} 层刷新一次：", '',
              f"- 建索引的层：{r['index_reuse']['build_layers']}",
              f"- 逐层建索引 {r['index_reuse']['builds_without_reuse']} 次 → 复用后 {r['index_reuse']['builds_with_reuse']} 次，次数比 {r['index_reuse']['count_ratio']:.3f}×", '',
              '## 主机延迟随规模放大', '',
              f"给定每 rank 在一次同步点被主机打断的概率 $p={r['host_delay']['per_rank_probability']:g}$，目标上限 $={pct(r['host_delay']['target_probability'])}$。", '',
              '| rank 数 | 至少一个 rank 迟到 | 要满足目标的 $p$ 上限 |', '|---:|---:|---:|']
    for x in r['host_delay']['ranks']:
        lines.append(f"| {x['n']} | {pct(x['any_rank_late'])} | {x['max_p_for_target']:.3e} |")
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', type=Path, default=ROOT / 'calculations/scenarios/xing4-training.json')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'calculations/results')
    args = parser.parse_args()
    s = json.loads(args.scenario.read_text())
    result = evaluate(s)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / 'xing4-training-book.json').write_text(json.dumps({'assumptions': s['assumptions'], 'results': result}, ensure_ascii=False, indent=2) + '\n')
    text = render(s, result)
    (args.output_dir / 'xing4-training-book.md').write_text(text)
    print(text)


if __name__ == '__main__':
    main()
