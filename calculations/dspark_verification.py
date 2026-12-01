#!/usr/bin/env python3
"""DSpark 变长验证练习：期望接受长度、每轮验证几个的取舍，以及公开表格的接受比与并发转折点。

每个数量都由场景文件里的显式输入算出；期望接受长度按逐 token 接受率逐个相乘计算
（与 DeepInfer 实现 csrc/engine/scheduler.hpp 的口径一致），公开表格的吞吐列只作对照，不反推任何未知量。
"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def cumulative_acceptance(confidences):
    """逐 draft token 独立接受率 c_j 及其累乘前缀 p_k = Π_{j<=k} c_j。

    p_k 表示"前 k 个 draft token 全部被接受"的概率，也就是验证到第 k 个时能被接受的前缀长度。
    """
    if not confidences:
        raise ValueError('confidences must be non-empty')
    p = []
    acc = 1.0
    for c in confidences:
        if not (0.0 <= c <= 1.0):
            raise ValueError('each confidence must be in [0, 1]')
        acc *= c
        p.append(acc)
    return p


def expected_accepted(confidences):
    """期望接受长度 E = Σ_{k=1..K} p_k，其中 p_k 是前 k 个全被接受的概率。

    这是 DeepInfer 统计里 accepted length 的口径：验证 k 个 draft 时，期望被接受的输出 token 数。
    """
    p = cumulative_acceptance(confidences)
    return {'per_token_confidence': list(confidences),
            'cumulative_accept': p,
            'marginal_gain_per_token': list(p),
            'expected_accepted': sum(p),
            'draft_length': len(confidences)}


def select_prefix(confidences, verify_base_us, verify_per_token_us):
    """在逐 token 验证开销下选择验证长度 k，使平均每微秒得到的输出 (1 + E(k))/t(k) 最大。

    t(k) = verify_base_us + k * verify_per_token_us 是验证 k 个 token 的一轮耗时。E(k) 是期望接受的草稿数，目标模型每轮另给一个纠正或奖励 token。
    草稿末尾的 token 接受率太低，平均能得到的抵不过验证它的开销，就不该放进这一轮——
    这正是按把握决定验证长度的核心。
    """
    if verify_base_us < 0 or verify_per_token_us < 0:
        raise ValueError('verification latencies must be non-negative')
    p = cumulative_acceptance(confidences)
    rows = []
    e = 0.0
    for k, pk in enumerate(p, start=1):
        e += pk
        t = verify_base_us + k * verify_per_token_us
        rows.append({'k': k, 'expected_accepted': e, 'expected_output': 1 + e,
                     'step_time_us': t, 'effective_tokens_per_us': (1 + e) / t})
    best = max(rows, key=lambda x: x['effective_tokens_per_us'])
    full = rows[-1]
    return {'rows': rows, 'best_k': best['k'],
            'best_effective': best['effective_tokens_per_us'],
            'fixed_full_k': full['k'],
            'fixed_full_effective': full['effective_tokens_per_us'],
            'dynamic_vs_fixed_gain': best['effective_tokens_per_us'] / full['effective_tokens_per_us'] - 1.0}


def acceptance_efficiency(accepted, verified):
    """接受比：每验证一个草稿 token，平均有多少草稿 token 被接受。"""
    if verified <= 0:
        raise ValueError('verified must be positive')
    return accepted / verified


def published_table(table):
    """复算 DeepInfer 公开表格的派生量：接受比与吞吐变化，并核对公布的变化列。

    表格本身是测量值；这里只做除法得到效率，并定位动态验证相对固定-5 由负转正的并发度。
    """
    rows = []
    for r in table:
        gain = r['dyn_tput'] / r['fixed5_tput'] - 1.0
        rows.append({
            'conc': r['conc'],
            'fixed5_efficiency': acceptance_efficiency(r['fixed5_accepted'], r['fixed5_verified']),
            'dyn_efficiency': acceptance_efficiency(r['dyn_accepted'], r['dyn_verified']),
            'fixed5_tput': r['fixed5_tput'], 'dyn_tput': r['dyn_tput'],
            'gain': gain,
            'gain_matches_published': abs(gain - r['published_gain']) < 5e-4,
        })
    return rows


def break_even_concurrency(table):
    """线性插值定位吞吐增益由负转正的并发度（seqs/rank）。"""
    pts = sorted(table, key=lambda r: r['conc'])
    for a, b in zip(pts, pts[1:]):
        ga = a['dyn_tput'] / a['fixed5_tput'] - 1.0
        gb = b['dyn_tput'] / b['fixed5_tput'] - 1.0
        if ga <= 0.0 < gb:
            frac = (0.0 - ga) / (gb - ga)
            return {'between': [a['conc'], b['conc']],
                    'break_even_conc': a['conc'] + frac * (b['conc'] - a['conc'])}
    return {'between': None, 'break_even_conc': None}


def evaluate(s):
    return {
        'expected_accepted': expected_accepted(s['prefix_selection']['confidences']),
        'select_prefix': select_prefix(
            s['prefix_selection']['confidences'],
            s['prefix_selection']['verify_base_us'],
            s['prefix_selection']['verify_per_token_us']),
        'published_table': published_table(s['published_table']),
        'break_even': break_even_concurrency(s['published_table']),
    }


def render(s, r):
    pct = lambda x: f'{x*100:.2f}%'
    ea = r['expected_accepted']
    lines = ['# DSpark 变长验证：期望接受、验证几个最合算与公开表格', '',
             '运行：`python3 calculations/dspark_verification.py`。输入见[固定场景](../scenarios/dspark-verification.json)。', '',
             *[f'- {a}' for a in s['assumptions']], '',
             '## 期望接受长度（把各位置的概率逐个相乘）', '',
             f"逐 draft token 独立接受率 {ea['per_token_confidence']}，前缀全接受概率 $p_k=\\Pi_{{j\\le k}}c_j$，"
             f"期望接受长度 $E=\\sum_k p_k$。", '',
             '| 验证到第 $k$ 个 | 逐个相乘的 $p_k$（多验证一个的增量） | 累计期望 $E(k)$ |', '|---:|---:|---:|']
    e = 0.0
    for k, pk in enumerate(ea['cumulative_accept'], start=1):
        e += pk
        lines.append(f'| {k} | {pk:.4f} | {e:.4f} |')
    lines += ['', f"草稿长度 {ea['draft_length']}，全部验证的期望接受长度 {ea['expected_accepted']:.4f}。"
                  '草稿越靠后 $p_k$ 掉得越快，多验证一个，平均能多得到的越来越少。', '',
              '## 每轮验证几个最合算', '',
              f"验证 $k$ 个的一轮耗时 $t(k)=$ {s['prefix_selection']['verify_base_us']} + $k\\times$"
              f"{s['prefix_selection']['verify_per_token_us']} μs，每轮还会生成一个纠正或奖励 token，因此平均每微秒输出为 $(1+E(k))/t(k)$。", '',
              '| 验证长度 $k$ | $E(k)$ | 平均输出 $1+E(k)$ | $t(k)$ μs | 平均每微秒输出 token |', '|---:|---:|---:|---:|---:|']
    for row in r['select_prefix']['rows']:
        lines.append(f"| {row['k']} | {row['expected_accepted']:.4f} | {row['expected_output']:.4f} | {row['step_time_us']:.0f} | {row['effective_tokens_per_us']:.6f} |")
    sp = r['select_prefix']
    lines += ['', f"最划算的验证长度是 $k^*={sp['best_k']}$，而不是固定验证全部 {sp['fixed_full_k']} 个；"
                  f"平均每微秒的输出比固定验证多 {pct(sp['dynamic_vs_fixed_gain'])}。"
                  '草稿末尾的几个把握太小，不值得花时间验证——这就是按把握决定长度优于固定长度的原因。', '',
              '## 公开表格：平均每个验证 token 被接受多少、吞吐变了多少', '',
              '| 并发 seqs/rank | 固定-5 接受比 | 变长接受比 | 固定-5 tok/s/rank | 变长 tok/s/rank | 吞吐变化 | 与公布一致 |',
              '|---:|---:|---:|---:|---:|---:|:---:|']
    for row in r['published_table']:
        lines.append(f"| {row['conc']} | {row['fixed5_efficiency']:.3f} | {row['dyn_efficiency']:.3f} | "
                     f"{row['fixed5_tput']} | {row['dyn_tput']} | {pct(row['gain'])} | "
                     f"{'✓' if row['gain_matches_published'] else '✗'} |")
    be = r['break_even']
    if be['break_even_conc'] is not None:
        lines += ['', f"接受比 = 接受长度 / 验证长度。变长验证把验证长度从 5 压到 3.2–4.4，这一比值更高。"
                      f"吞吐在并发 {be['between'][0]}→{be['between'][1]} 之间由降转升，"
                      f"线性插值得到转折点约 {be['break_even_conc']:.1f} seqs/rank："
                      '请求少时，省下的验证时间抵不过接受长度的损失。']
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', type=Path, default=ROOT / 'calculations/scenarios/dspark-verification.json')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'calculations/results')
    args = parser.parse_args()
    s = json.loads(args.scenario.read_text())
    result = evaluate(s)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / 'dspark-verification-book.json').write_text(
        json.dumps({'assumptions': s['assumptions'], 'results': result}, ensure_ascii=False, indent=2) + '\n')
    text = render(s, result)
    (args.output_dir / 'dspark-verification-book.md').write_text(text)
    print(text)


if __name__ == '__main__':
    main()
