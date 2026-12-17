"""Experiment 4. Replay a shared 30-day window and a separate 90-day panel."""
import argparse
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from shutil import copyfile

from experiment3 import record, write_csv
from lab import ROOT, backtest, prepare
from report import results
from sensitivity import monthly

RULES = ['原始短线', '5m 同向确认', '4h 斜率', '4h 斜率 + 5m', '4h 斜率 + 12h 衰竭过滤',
         '4h 斜率 + 日线收盘', '4h 斜率 + 日线收盘 + 5m']
PANELS = {'long90': [1,3,5,6], 'common30': list(range(1,8))}


def create(source, m5):
    run, image = prepare('gate', True, source/'data', profit_study=True)
    print(run, flush=True)
    old, new = [json.loads((p/'manifest.json').read_text()) for p in (source,run)]
    if old['image'] != image or any(old['hashes'].get(k) != v for k,v in new['hashes'].items()
                                   if not k.endswith('HumanBiasExecutionStrategy.py')):
        raise ValueError('Unexpected change from experiment 3B')
    (run/'m5').mkdir()
    files = [(ROOT/'timeframe_variants.py', run/'strategies')]
    for coin in ['BTC','ETH','SOL']:
        files.append((m5/f'{coin}_USDT_USDT-5m-futures.feather',run/'m5'))
    for src, folder in files:
        path = copyfile(src,folder/src.name)
        new['hashes'][str(path.relative_to(run))] = hashlib.sha256(path.read_bytes()).hexdigest()
    (run/'manifest.json').write_text(json.dumps(new,indent=2))
    return run


def execute(source, run):
    image = json.loads((run/'manifest.json').read_text())['image']
    ref = dict(results(source/'compare'))
    end = datetime.fromisoformat(ref['Target100']['backtest_end'][:10])
    for label, ids in PANELS.items():
        names = [f'M{i:02d}P{floor}' for floor in (100,110) for i in ids]
        start = end - timedelta(days=90 if label=='long90' else 30)
        if not (run/label).exists():
            backtest(run,image,start,end,label,names)
        data = dict(results(run/label))
        if set(data) != set(names):
            raise ValueError('Incomplete comparison')
        if label=='long90':
            for floor in (100,110):
                if ref[f'Target{floor}']['trades'] != data[f'M01P{floor}']['trades']:
                    raise ValueError('3B baseline mismatch')
        print(label,'verified',flush=True)


def analyze(run):
    summary, breakdown, details = [], [], []
    page = ['''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Quant Lab · 实验四</title><style>body{background:#eff4f5;color:#193942;max-width:1100px;margin:auto;padding:20px;font:15px/1.65 system-ui,"Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}section,header{background:white;border-radius:16px;margin:16px 0;padding:22px}header{background:#133c46;color:#fff}h1,h2,p{margin:6px 0}h1{font-size:26px}h2{font-size:20px}small{color:#87e2ca;letter-spacing:.15em}div{overflow:auto}table{border-collapse:collapse;text-align:right;width:100%;white-space:nowrap;font-size:14px}td,th{padding:9px;border-bottom:1px solid #e0e9e9}th{background:#edf3f5}td:first-child,th:first-child{text-align:left}tr.base{background:#def4ea}tr:hover{background:#fff6df}summary{cursor:pointer;font-weight:600;padding:10px}details{margin-top:12px}section p{color:#516d75}@media(max-width:600px){body{padding:6px}section,header{padding:12px}}</style>
    <header><small>QUANT LAB / SCALP　04</small><h1>多周期确认是否改善短线入场？</h1>Gate · BTC / ETH / SOL · 1,000 USDT · 单边费率 0.05% · 固定初始止损 2.5%</header>
    <section><b>如何读表</b><p>绿色行是同一门槛、同一窗口的基准。收益差以百分点计。每次独立初始化，30 天包含于 90 天中，不能相加或当作独立验证。钱包回撤与月内闭仓回撤口径不同。</p></section>''']
    def table(head, rows):
        page.append('<div><table><tr>'+''.join(f'<th>{s}</th>' for s in head.split())+'</tr>')
        for row in rows:
            css='base' if row[0].startswith('M01') else ''
            page.append(f'<tr class="{css}">'+''.join(f'<td>{v}</td>' for v in row)+'</tr>')
        page.append('</table></div>')
    for label in ('common30','long90'):
        log = (run/label/'run.log').read_text(encoding='utf8',errors='replace')
        if 'ERROR - ' in log or 'Traceback (most recent call last)' in log:
            raise ValueError('Inspect '+label+' log')
        data = dict(results(run/label))
        base = data['M01P100']
        title = '30 天 · 全部七组' if label=='common30' else '90 天 · 不使用 5 分钟的四组'
        page.append(f"<section><h2>{title}</h2><p>{base['backtest_start'][:10]} 至 {base['backtest_end'][:10]} UTC</p>")
        for floor in (100,110):
            page.append(f'<h3>止盈门槛 {floor/100:.1f}%</h3>')
            rows, monthly_rows = [], []
            for i in PANELS[label]:
                model=f'M{i:02d}P{floor}'
                d=data[model]
                trades=d['trades']
                key=dict(window=label,model=model,threshold_pct=floor/100,rule=RULES[i-1])
                net=sum(t['profit_abs'] for t in trades)
                if not trades or abs(net-d['profit_total_abs'])>.0001:
                    raise ValueError(model)
                delta=100*(d['profit_total']-data[f'M01P{floor}']['profit_total'])
                ret=100*d['profit_total']
                dd=100*d['wallet_stats']['max_drawdown_account']
                wins=100*d['wins']/len(trades)
                short=sum(t['profit_abs'] for t in trades if t['is_short'])
                summary.append(dict(**key,start=d['backtest_start'][:10],end=d['backtest_end'][:10],count=len(trades),
                                    win_pct=wins,return_pct=ret,delta_pp=delta,wallet_dd_pct=dd,net=net,short_net=short,long_net=net-short))
                details.extend(dict(**key,**record(model,t)) for t in trades)
                rows.append([model[:3]+' '+RULES[i-1],len(trades),f'{wins:.1f}%',f'{ret:+.2f}%',f'{delta:+.2f}',f'{dd:.2f}%',f'{short:+.2f}',f'{net-short:+.2f}'])
                for m in monthly(trades,1000):
                    share=100*m['net']/net if net>0 else None
                    breakdown.append(dict(**key,**m,share_pct=share))
                    monthly_rows.append([model[:3],m['month'],m['count'],f"{m['start']:.2f}",f"{m['end']:.2f}",f"{m['net']:+.2f}",f"{m['return_pct']:.2f}%",f"{m['win_pct']:.1f}%",f"{m['closed_dd_pct']:.2f}%",'—' if share is None else f'{share:.1f}%'])
            table('规则 笔数 胜率 净收益率 收益差 钱包回撤 空单净利 多单净利',rows)
            page.append('<details><summary>按月拆解 · UTC 平仓月</summary>')
            table('规则 月份 笔数 期初 期末 净盈亏 收益率 胜率 月内回撤 贡献',monthly_rows)
            page.append('</details>')
        page.append('</section>')
    page.append('''<section><h2>信号定义</h2><p>全组沿用原机械方向（4h EMA20/52、价格与日线 EMA20）、1h ADX、15m 布林带及 RSI 反转、EMA20 回归与 24 小时退出。附加条件只过滤信号，不改变 15 分钟执行周期。</p>
    <p>M02 要求信号结束前最后一根已收盘 5m K 线与交易同向。M03 要求 4h EMA20 相对三根前的斜率同向。M04 叠加两者。M05 在 M03 上排除已收盘 12h MACD 柱连续两次同向衰减。M06 在 M03 上要求上一日收盘位于日 EMA20 的交易方向一侧。M07 在 M06 上增加 M02。</p>
    <p>5m 收盘价和相应 15m 收盘价不一致、缺失或无量时，不接受 5m 确认。12h 使用历史 4h 数据预热，仅在完整收盘后可见。测试独立 SCALP 而非 AUTO 或 V41c 趋势系统。金额为 USDT，未额外模拟滑点。</p></section></html>''')
    (run/'experiment4.html').write_text('\n'.join(page),encoding='utf8')
    for file, rows in [('summary',summary),('monthly',breakdown),('trades',details)]:
        write_csv(run/f'm4-{file}.csv',rows)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('--m5',type=Path,default=ROOT/'runs/m5/data/gate/futures')
    parser.add_argument('--reuse',type=Path)
    args=parser.parse_args()
    run=args.reuse or create(args.source,args.m5)
    execute(args.source,run)
    analyze(run)
