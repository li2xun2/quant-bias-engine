"""Experiment 5: regime filters on two profit floors plus the production reference."""
import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from shutil import copyfile

from lab import BASE, ROOT, backtest, prepare
from report import results
from experiment3 import record, write_csv
from sensitivity import monthly

MODELS = [f'E{i:02}P{floor}' for floor in (100,110) for i in range(1,11)] + [BASE]
WINDOWS = ('compare','first','second')


def create(source):
    run, image = prepare('gate', True, source/'data', profit_study=True)
    print(run, flush=True)
    old,new = [json.loads((d/'manifest.json').read_text()) for d in (source,run)]
    if image != old['image'] or any(old['hashes'].get(k) != v for k,v in new['hashes'].items()
                                    if not k.endswith('HumanBiasExecutionStrategy.py')):
        raise ValueError('Unexpected difference from 3B')
    path = copyfile(ROOT/'regime_variants.py',run/'strategies/regime_variants.py')
    new['hashes'][str(path.relative_to(run))] = hashlib.sha256(path.read_bytes()).hexdigest()
    (run/'manifest.json').write_text(json.dumps(new,indent=2))
    return run


def execute(source,run):
    image = json.loads((run/'manifest.json').read_text())['image']
    for label in WINDOWS:
        ref = dict(results(source/label))
        dates = [datetime.fromisoformat(ref['Target100'][k][:10]) for k in ('backtest_start','backtest_end')]
        if not (run/label).exists():
            backtest(run,image,*dates,label,MODELS)
        stats = dict(results(run/label))
        log = (run/label/'run.log').read_text(encoding='utf8',errors='replace')
        if set(stats) != set(MODELS) or 'ERROR - ' in log or 'Traceback (most recent call last)' in log:
            raise ValueError(f'Inspect {label} run.log')
        for floor in (100,110):
            if ref[f'Target{floor}']['trades'] != stats[f'E01P{floor}']['trades']:
                raise ValueError(f'{label}: replay mismatch')
        print(label,'verified',flush=True)


RULES = ['原始短线', '1h ADX < 25', '4h ATR% ≤ 1.5 倍中位数', 'CHOP ≥ 45',
         '布林带宽过滤', '量比 ≤ 2', 'ER ≤ 0.4', '排除连续冲击', '分环境方向', '高风险缩仓']


def analyze(run):
    summary, months, trades = [], [], []
    for window in WINDOWS:
        stats = dict(results(run/window))
        for name in MODELS:
            d = stats[name]
            key = dict(window=window, model=name)
            rows = list(monthly(d['trades'], d['starting_balance']))
            months.extend({**key, **row} for row in rows)
            coins = dict(BTC=0, ETH=0, SOL=0)
            for t in d['trades']:
                if name != BASE:
                    record(name, t)
                coins[t['pair'].split('/')[0]] += t['profit_abs']
                trades.append(dict(**key, **{k: t[k] for k in (
                    'pair', 'is_short', 'open_date', 'close_date', 'open_rate', 'close_rate',
                    'stake_amount', 'leverage', 'enter_tag', 'exit_reason', 'profit_abs')}))
            net = sum(coins.values())
            if abs(net - d['profit_total_abs']) > 1e-5:
                raise ValueError(f'{name}: attribution mismatch')
            ref = stats['E01' + name[3:]] if name != BASE else None
            summary.append(dict(**key, rule=RULES[int(name[1:3])-1] if ref else '主线回测',
                                start=d['backtest_start'][:10], end=d['backtest_end'][:10],
                                count=len(d['trades']), win_pct=100*d['winrate'], net=net,
                                return_pct=100*d['profit_total'],
                                delta_pp=100*(d['profit_total']-ref['profit_total']) if ref else None,
                                wallet_dd=100*d['wallet_stats']['max_drawdown_account'],
                                closed_dd=100*d['max_drawdown_account'], sharpe=d['sharpe'],
                                calmar=d['calmar'], **coins,
                                without_top=net-max((m['net'] for m in rows), default=0)))
    for label, data in [('summary', summary), ('monthly', months), ('trades', trades)]:
        write_csv(run/f'e5-{label}.csv', data)
    render(run, summary, months)


def render(run, summary, months):
    page = '''<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>实验五 · 市场环境</title>
<style>body{font:15px/1.7 system-ui;background:#f3f7fa;color:#143047;margin:4%}
section{overflow:auto;background:white;border-radius:12px;margin:16px 0}table{width:100%;border-collapse:collapse}
td,th{white-space:nowrap;text-align:right;padding:10px;border-bottom:1px solid #ddd}th{background:#163852;color:white}
td:first-child{text-align:left}tr:hover{background:#e4f5ef}select{font:inherit;padding:6px;margin-right:12px}
button{color:#006a67;background:none;border:none;cursor:pointer;text-decoration:underline;font:bold 14px system-ui}</style>
<small>TRACK B　 /　 SCALP　 /　 05</small><h1>市场环境过滤与动态缩仓</h1>
<p>Gate 永续 · 15m · 初始 1,000 USDT · 单边 0.05% · 无额外滑点。窗口独立重置，不能加总。重复使用历史样本，不是样本外验证。</p>
<select id="period" aria-label="窗口"><option value="compare">全期</option><option value="first">前段</option><option value="second">后段</option></select>
<select id="floor" aria-label="止盈门槛"><option value="110">1.1%</option><option value="100">1.0%</option></select>
<strong id="dates"></strong><p id="headline"></p><section id="overview"></section>
<p>点击模型查看 UTC 平仓月度拆解。差值为相对同门槛 E01 的收益百分点。主线含不同仓位及退出逻辑，仅作背景对照。金额均为 USDT。</p>
<h2 id="chosen"></h2><section id="details"></section>
<p>月内回撤以该月期初净值为起点，仅计已平仓交易。首尾月份可能不完整。剔除最佳月为净利直接相减，未重新复利回测。</p>
<script>
const [data,months] = DATASET;
const el = id => document.getElementById(id);
const fmt = x => x == null ? '—' : typeof x === 'number' ? x.toFixed(2) : x;
function table(id,head,rows){
 el(id).innerHTML='<table><tr>'+head.split(' ').map(h=>`<th>${h}</th>`).join('')+'</tr>'+rows.map(r=>'<tr>'+r.map(x=>`<td>${fmt(x)}</td>`).join('')+'</tr>').join('')+'</table>';
}
function detail(name){
 el('chosen').textContent=name+' · 月度归因';
 table('details','月份 笔数 胜率% 期初 期末 净利 收益% 月内回撤%',months.filter(m=>m.window===el('period').value && m.model===name).map(m=>[m.month,String(m.count),m.win_pct,m.start,m.end,m.net,m.return_pct,m.closed_dd_pct]));
}
function show(){
 const rows=data.filter(r=>r.window===el('period').value && (r.delta_pp===null || r.model.endsWith(el('floor').value)));
 const best=rows.filter(r=>r.delta_pp!==null).sort((a,b)=>b.return_pct-a.return_pct)[0];
 el('dates').textContent=best.start+' → '+best.end;
 el('headline').textContent=`短线收益最高：${best.model} · ${fmt(best.return_pct)}%　相对基准 ${fmt(best.delta_pp)} 个百分点　钱包回撤 ${fmt(best.wallet_dd)}%`;
 table('overview','模型 规则 笔数 胜率% 净利 收益% 差值 钱包回撤% 平仓回撤% Sharpe Calmar BTC ETH SOL 剔除最佳月',rows.map(r=>[
 `<button onclick="detail('${r.model}')">${r.model}</button>`,r.rule,String(r.count),r.win_pct,r.net,r.return_pct,r.delta_pp,r.wallet_dd,r.closed_dd,r.sharpe,r.calmar,r.BTC,r.ETH,r.SOL,r.without_top]));
 detail(best.model);
}
el('period').onchange=el('floor').onchange=show;show();
</script></html>'''
    (run/'experiment5.html').write_text(page.replace('DATASET', json.dumps([summary, months], allow_nan=False)), encoding='utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Experiment 3B archive')
    parser.add_argument('--reuse', type=Path)
    args = parser.parse_args()
    run = args.reuse.resolve() if args.reuse else create(args.source)
    execute(args.source, run)
    analyze(run)
