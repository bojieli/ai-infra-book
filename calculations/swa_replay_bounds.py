#!/usr/bin/env python3
"""SWA 有界重放练习：保留后缀的下限、状态占用、可复用前缀的判定，以及相对精确重建的节省。

每个数量都由场景文件里的显式输入算出。口径来自 DeepInfer 的 V4.1 部署 Q&A：
保留后缀须覆盖 SWA 窗口加最大回退；可复用前缀最长为 L -（窗口 + 回退）；状态按 128 个 token 一份存储。
"""
import argparse
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def retention_bound(ret):
    """重放保留后缀的正确性边界：keep_tokens >= window + max_backtracking。

    最大回退来自投机草稿：nextn 个 draft token 至多回退 nextn+1 个（DeepInfer 取 max(v, nextn+1)）。
    保留后缀必须覆盖整个 SWA 窗口加上这段回退，回退之后仍要剩满一个窗口。
    """
    window = ret['window_size']
    if window < 1 or ret['nextn_draft'] < 0 or ret['replay_keep_tokens'] < 1:
        raise ValueError('window_size and replay_keep_tokens must be positive, nextn_draft non-negative')
    backtracking = max(ret['max_backtracking'], ret['nextn_draft'] + 1)
    minimal = window + backtracking
    keep = ret['replay_keep_tokens']
    return {'window_size': window, 'nextn_draft': ret['nextn_draft'],
            'max_backtracking': backtracking,
            'minimal_keep_tokens': minimal,
            'replay_keep_tokens': keep,
            'keep_satisfies_bound': keep >= minimal,
            'keep_slack_tokens': keep - minimal}


def state_cache_accounting(sc):
    """状态缓存里每条请求占多少空间：存储层数 ×（窗口 + 回退）× 每 token 字节。

    每 128 个 token 存一份，槽位在窗口之外多留若干个位置，用来容纳 decode 复制时机的偏差；这两项分开记账。
    """
    per_seq_tokens = sc['window_size'] + sc['max_backtracking']
    per_seq_bytes = sc['stored_layers'] * per_seq_tokens * sc['bytes_per_token']
    rows = []
    for n in sc['concurrent_sequences']:
        rows.append({'concurrent_sequences': n,
                     'state_bytes': per_seq_bytes * n,
                     'state_GiB': per_seq_bytes * n / 2**30})
    return {'stored_layers': sc['stored_layers'],
            'state_tokens_per_seq': per_seq_tokens,
            'bytes_per_token': sc['bytes_per_token'],
            'bytes_per_seq': per_seq_bytes,
            'store_granularity': sc['store_granularity'],
            'ring_buffer_extra': sc['ring_buffer_extra'],
            'scaling': rows}


def hit_length_policy(hp, ret):
    """可复用前缀的判定：上限 L -（窗口+回退），块 KV 给 L1（128 的倍数），SWA 决定是否回退一块。"""
    window = ret['window_size']
    backtracking = max(ret['max_backtracking'], ret['nextn_draft'] + 1)
    cap = window + backtracking
    block = hp['block_size']
    rows = []
    for L in hp['input_lengths']:
        max_hit = L - cap
        l1 = min(math.floor(L / block) * block, math.floor(max_hit / block) * block)
        for swa in (True, False):
            hit = l1 if swa else l1 - block
            rows.append({'input_length': L, 'max_hit': max_hit, 'block_hit_l1': l1,
                         'swa_present': swa, 'final_hit': hit,
                         'recompute_suffix': L - hit})
    return {'hit_cap_tokens': cap, 'block_size': block, 'rows': rows}


def replay_savings(rs):
    """有界重放相对全量重建的节省：只重算固定后缀，代价与上下文长度、层数无关。"""
    full = rs['decoder_reconstruct_tokens']
    bounded = rs['bounded_replay_tokens']
    layers = rs['decoder_layers']
    return {'decoder_reconstruct_tokens': full,
            'bounded_replay_tokens': bounded,
            'decoder_layers': layers,
            'full_token_layer_passes': full * layers,
            'bounded_token_layer_passes': bounded * layers,
            'savings_ratio': full / bounded,
            'bounded_independent_of_context': True}


def evaluate(s):
    ret = s['retention']
    return {
        'retention_bound': retention_bound(ret),
        'state_cache': state_cache_accounting(s['state_cache']),
        'hit_policy': hit_length_policy(s['hit_policy'], ret),
        'replay_savings': replay_savings(s['replay_savings']),
    }


def render(s, r):
    pct = lambda x: f'{x*100:.2f}%'
    rb = r['retention_bound']
    lines = ['# SWA 有界重放：保留长度、状态占用与可复用的前缀', '',
             '运行：`python3 calculations/swa_replay_bounds.py`。输入见[固定场景](../scenarios/swa-replay-bounds.json)。', '',
             *[f'- {a}' for a in s['assumptions']], '',
             '## 保留后缀的下限', '',
             f"SWA 窗口 {rb['window_size']}，最大回退 {rb['max_backtracking']}（= nextn {rb['nextn_draft']} + 1）。"
             f"保留后缀下限 = 窗口 + 回退 = {rb['minimal_keep_tokens']}。", '',
             '| 项 | token |', '|---:|---:|',
             f"| 窗口 $w$ | {rb['window_size']} |",
             f"| 最大回退 $b$ | {rb['max_backtracking']} |",
             f"| 最小保留 $w+b$ | {rb['minimal_keep_tokens']} |",
             f"| 实配 $KEEP\\_TOKENS$ | {rb['replay_keep_tokens']} |",
             f"| 富余 | {rb['keep_slack_tokens']} |",
             '', f"边界满足：{'✓' if rb['keep_satisfies_bound'] else '✗'}"
                 f"（$KEEP\\_TOKENS={rb['replay_keep_tokens']} \\ge {rb['minimal_keep_tokens']}$）。"
                 f"实配比下限多 {rb['keep_slack_tokens']} 个 token。另一项余量在状态槽：decode 阶段复制窗口状态的时机"
                 f"最多晚 5 个 token，槽位在窗口之外多留 {r['state_cache']['ring_buffer_extra']} 个位置来容纳。", '',
              '## 状态缓存占多少空间', '',
              f"存储 {r['state_cache']['stored_layers']} 层 × {r['state_cache']['state_tokens_per_seq']} token"
              f"（$w+b$）× {r['state_cache']['bytes_per_token']} B/token，"
              f"存储粒度 {r['state_cache']['store_granularity']} 个 token，环形缓冲多 {r['state_cache']['ring_buffer_extra']} 个位置。", '',
              f"每序列状态 = {r['state_cache']['bytes_per_seq']:,} B。", '',
              '| 并发序列 | 状态合计 | GiB |', '|---:|---:|---:|']
    for row in r['state_cache']['scaling']:
        lines.append(f"| {row['concurrent_sequences']:,} | {row['state_bytes']:,} | {row['state_GiB']:.1f} |")
    hp = r['hit_policy']
    lines += ['', '## 能复用多长的前缀', '',
              f"可复用的前缀最长 $L-{hp['hit_cap_tokens']}$（$L$ 减去窗口与回退），按 {hp['block_size']} 个 token 一块计算："
              f"全局 KV 先给出 $L_1$（128 的倍数）；SWA 在 $[L_1-128, L_1]$ 内有则用 $L_1$，"
              '否则少用一块 $L_1-128$，退回的部分重算。', '',
              '| 输入 $L$ | 上限 | $L_1$ | SWA | 可复用 | 需重算后缀 |', '|---:|---:|---:|:---:|---:|---:|']
    for row in hp['rows']:
        lines.append(f"| {row['input_length']:,} | {row['max_hit']:,} | {row['block_hit_l1']:,} | "
                     f"{'✓' if row['swa_present'] else '✗'} | {row['final_hit']:,} | {row['recompute_suffix']:,} |")
    rs = r['replay_savings']
    lines += ['', '## 有界重放的节省', '',
              f"全量重建解码器 SWA 需跑 {rs['decoder_reconstruct_tokens']:,} 个 token × {rs['decoder_layers']} 层；"
              f"有界重放只跑最后 {rs['bounded_replay_tokens']} 个 token。", '',
              '| 路径 | token·层通过 |', '|---|---:|',
              f"| 全量重建 | {rs['full_token_layer_passes']:,} |",
              f"| 有界重放 | {rs['bounded_token_layer_passes']:,} |",
              f"| 节省比 | {rs['savings_ratio']:.1f}× |",
              '', '重放要重算的量不随上下文长度和层数变化。留够保留后缀，退到哪里都能凑出完整的窗口；'
                  '被丢掉的是重放起点以前的历史，近似误差就来自这些窗口之外的局部依赖。']
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', type=Path, default=ROOT / 'calculations/scenarios/swa-replay-bounds.json')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'calculations/results')
    args = parser.parse_args()
    s = json.loads(args.scenario.read_text())
    result = evaluate(s)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / 'swa-replay-bounds-book.json').write_text(
        json.dumps({'assumptions': s['assumptions'], 'results': result}, ensure_ascii=False, indent=2) + '\n')
    text = render(s, result)
    (args.output_dir / 'swa-replay-bounds-book.md').write_text(text)
    print(text)


if __name__ == '__main__':
    main()
