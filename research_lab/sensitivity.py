"""Experiment 3B: vary the EMA profit floor and rerun with increased costs."""
import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from shutil import copyfile

from experiment3 import record, write_csv
from lab import ROOT, backtest, prepare
from report import results

GRID = {'Fixed250': 0.5, 'Target080': 0.8, 'Target090': 0.9, 'Target100': 1.0,
        'Target110': 1.1, 'Target120': 1.2, 'Target150': 1.5}
CASES = {'compare': .0005, 'fee10': .001, 'first': .0005, 'second': .0005, 'fee15': .0015}


def create(source, *, strategy_update=False):
    cfg = json.loads((source / 'config.json').read_text())
    run, image = prepare(cfg['exchange']['name'], True, source / 'data', profit_study=True)
    print(run, flush=True)
    old, new = [json.loads((p / 'manifest.json').read_text()) for p in (source, run)]
    if strategy_update:
        strategy = str(Path('strategies') / 'HumanBiasExecutionStrategy.py')
        new['prior_strategy_hash'] = old['hashes'][strategy]
        old['hashes'][strategy] = new['hashes'][strategy]
    if old['image'] != image or old['hashes'] != new['hashes'] or cfg['fee'] != CASES['compare']:
        raise ValueError('Experiment 3 inputs have changed')
    target = run / 'strategies' / 'threshold_variants.py'
    copyfile(ROOT / target.name, target)
    new['hashes'][str(target.relative_to(run))] = hashlib.sha256(target.read_bytes()).hexdigest()
    (run / 'manifest.json').write_text(json.dumps(new, indent=2))
    return run


def execute(source, run):
    image = json.loads((run / 'manifest.json').read_text())['image']
    for case, fee in CASES.items():
        ref = dict(results(source / ('compare' if case.startswith('fee') else case)))
        if not (run / case).exists():
            dates = [datetime.fromisoformat(ref['Target100'][k][:10]) for k in ('backtest_start', 'backtest_end')]
            backtest(run, image, *dates, case, list(GRID), fee=fee)
        data = dict(results(run / case))
        if set(data) != set(GRID):
            raise ValueError('Missing variant')
        for name, row in data.items():
            if fee == .0005 and name in ref and row['trades'] != ref[name]['trades']:
                raise ValueError(f'{case} {name}: baseline mismatch')
            if not row['trades'] or any(t['fee_open'] != fee or t['fee_close'] != fee for t in row['trades']):
                raise ValueError(f'{case} {name}: unexpected fee')
        print(case, 'verified', flush=True)


def monthly(trades, balance):
    from itertools import groupby
    ordered = sorted(trades, key=lambda t: t['close_timestamp'])
    for month, group in groupby(ordered, key=lambda t: t['close_date'][:7]):
        start = peak = balance
        drawdown = 0
        rows = list(group)
        for trade in rows:
            balance += trade['profit_abs']
            peak = max(peak, balance)
            drawdown = max(drawdown, 1 - balance / peak)
        yield dict(month=month, start=start, end=balance, net=balance-start,
                   return_pct=100*(balance/start-1), count=len(rows),
                   win_pct=100*sum(t['profit_abs']>0 for t in rows)/len(rows),
                   closed_dd_pct=100*drawdown)


def analyze(run, previous=None):
    cfg = json.loads((run / 'config.json').read_text())
    summary, months = [], []
    for case, fee in CASES.items():
        data = dict(results(run / case))
        old = dict(results(previous / case)) if previous else None
        log = (run / case / 'run.log').read_text(encoding='utf8', errors='replace')
        if 'ERROR - ' in log or 'Traceback (most recent call last)' in log:
            raise ValueError(f'Inspect {case} log')
        for name, floor in GRID.items():
            stats = data[name]
            trades = stats['trades']
            if old and old[name]['trades'] != trades:
                raise ValueError(f'{case} {name}: trades differ across versions')
            details = [record(name, t) for t in trades]
            net = sum(t['net'] for t in details)
            if abs(net - stats['profit_total_abs']) > .0001:
                raise ValueError('Net P&L mismatch')
            by_month = list(monthly(trades, cfg['dry_run_wallet']))
            best = max(by_month, key=lambda m: m['net'])
            key = dict(case=case, fee_pct=100*fee, threshold_pct=floor)
            months.extend(dict(**key, **m, share_pct=100*m['net']/net if net>0 else None) for m in by_month)
            summary.append(dict(**key, start=stats['backtest_start'][:10], end=stats['backtest_end'][:10],
                                count=len(trades), win_pct=100*stats['wins']/len(trades), net=net,
                                return_pct=100*stats['profit_total'], wallet_dd_pct=100*stats['wallet_stats']['max_drawdown_account'],
                                short_net=sum(t['net'] for t in details if t['side']=='SHORT'),
                                top_month=best['month'], without_top=net-best['net']))
    write_csv(run/'sensitivity.csv', summary)
    write_csv(run/'monthly.csv', months)
    render(run, summary, months, bool(previous))


def render(run, summary, months, matched):
    from html import escape
    by_key = {(r['case'],r['threshold_pct']):r for r in summary}
    base = summary[0]
    page = ['''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>实验 3B · 止盈门槛与交易成本</title><style>
    body{background:#f1f5f5;color:#183743;font:15px/1.65 system-ui,"Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;margin:2% auto;max-width:1070px;padding:12px}
    header,section{padding:22px 26px;margin:16px 0;background:white;border-radius:15px}header{background:#123d47;color:white}small{color:#a0e9dc;letter-spacing:.14em}h1,h2,p{margin:5px 0}h1{font-size:26px}h2{font-size:19px}p{color:#526974}.wrap{overflow:auto}table{border-collapse:collapse;white-space:nowrap;text-align:right;width:100%;margin:14px 0}th,td{padding:8px;border-bottom:1px solid #dbe4e6}th{background:#edf4f5;font-size:13px}th:first-child,td:first-child{text-align:left}strong{color:#016c54}summary{cursor:pointer;font-weight:600;padding:8px 0}details{border-top:1px solid #dce7ea}tr:hover{background:#f1faf6}@media(max-width:600px){header,section{padding:14px}}
    </style><header><small>QUANT LAB　/　SCALP　03B</small><h1>止盈门槛与交易成本</h1>''',
    f"{base['start']} 至 {base['end']} UTC　·　BTC / ETH / SOL　·　15 分钟　·　1,000 USDT</header>"]
    if matched:
        page.append('<p>版本核对通过：新旧两次运行的 35 组回测，逐笔成交记录一致。</p>')

    def table(head, rows):
        page.append('<div class="wrap"><table><thead><tr>'+''.join(f'<th>{escape(x)}</th>' for x in head.split())+'</tr></thead><tbody>')
        for row in rows:
            page.append('<tr>'+''.join(f'<td>{x}</td>' for x in row)+'</tr>')
        page.append('</tbody></table></div>')

    def result(c, f):
        r = by_key[c, f]
        s = f"{r['return_pct']:+.2f}%"
        if r['return_pct'] == max(by_key[c, x]['return_pct'] for x in GRID.values()):
            return f'<strong>{s} ★</strong>'
        return s

    page.append('<section><h2>全期净收益率 · 单边费率对照</h2><p>每列独立重跑，★ 标记该列最高净收益。费率影响到达盈利门槛的时点，因此成交笔数会改变。最后三列为钱包最大回撤。</p>')
    cases = ['compare','fee10','fee15']
    table('止盈门槛 0.05%费率 0.10%费率 0.15%费率 回撤·0.05% 回撤·0.10% 回撤·0.15%',
          [[f'{f:.1f}%']+[result(c,f) for c in cases]+[f"{by_key[c,f]['wallet_dd_pct']:.2f}%" for c in cases] for f in GRID.values()])
    page.append('</section><section><h2>分段验证与收益集中度</h2><p>按单边 0.05% 复跑，前后两段各自重置本金。右侧为全期统计，金额为 USDT。剔除最佳月只做净利润减法，不重新模拟。</p>')
    rows=[]
    for f in GRID.values():
        r=by_key['compare',f]
        rows.append([f'{f:.1f}%', result('first',f), result('second',f), r['count'], f"{r['win_pct']:.2f}%", f"{r['net']:.2f}",f"{r['short_net']:.2f}",f"{r['without_top']:.2f}"])
    table('门槛 前半段 后半段 笔数 胜率 净利润 空单净利 剔除最佳月',rows)
    page.append('</section><section><h2>按平仓月拆解 · 单边 0.05%</h2><p>首尾可能不是完整月份。回撤按月初余额及月内已平仓净值计算，不是钱包回撤。</p>')
    for f in GRID.values():
        page.append(f'<details {"open" if f in (1,1.1) else ""}><summary>门槛 {f:.1f}%</summary>')
        rows=[]
        for m in months:
            if m['case']=='compare' and m['threshold_pct']==f:
                share='—' if m['share_pct'] is None else f"{m['share_pct']:.1f}%"
                rows.append([escape(m['month']),f"{m['start']:.2f}",f"{m['end']:.2f}",f"{m['net']:+.2f}",f"{m['return_pct']:+.2f}%",m['count'],f"{m['win_pct']:.1f}%",f"{m['closed_dd_pct']:.2f}%",share])
        table('月份 期初 期末 净利润 月收益 笔数 胜率 月内回撤 贡献',rows)
        page.append('</details>')
    page.append('</section><p>保持固定 2.5% 初始止损、EMA20 回归与 24 小时退出。仅测试费用，不模拟滑点。重复使用同一历史样本，不是样本外验证。</p></html>')
    (run/'sensitivity.html').write_text('\n'.join(page), encoding='utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Experiment 3 run directory')
    parser.add_argument('--strategy-update', action='store_true', help='Allow only main strategy hash to change; replay checks still required')
    parser.add_argument('--reuse', type=Path)
    parser.add_argument('--previous', type=Path, help='Compare every trade against an earlier sensitivity study')
    args = parser.parse_args()
    run = args.reuse or create(args.source, strategy_update=args.strategy_update)
    execute(args.source, run)
    analyze(run, args.previous)
