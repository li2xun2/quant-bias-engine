"""Experiment 6: locked SCALP parameters, historical holdback and stress tests."""
import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from shutil import copyfile

from lab import ROOT, BASE, prepare, backtest
from report import results
from experiment2 import load_candles, excursion, write_csv
from experiment3 import record
from sensitivity import monthly

SHORT = ['E01P100','E03P100','E01P110','E03P110']
END = datetime(2026,12,15)
CUT = END - timedelta(days=90)
YEAR = END - timedelta(days=365)
CASES = {'prior275': (YEAR, CUT, None, SHORT+[BASE]),
         'annual365': (YEAR, END, None, SHORT+[BASE]),
         'recent180': (END-timedelta(days=180), END, None, SHORT+[BASE]),
         'replay90': (CUT, END, None, SHORT+[BASE]),
         'prior10bp': (YEAR, CUT, .001, SHORT),
         'prior15bp': (YEAR, CUT, .0015, SHORT)}


def create(source, data):
    run, image = prepare('gate', True, data, profit_study=True)
    print(run, flush=True)
    path = copyfile(ROOT/'regime_variants.py', run/'strategies/regime_variants.py')
    old, new = [json.loads((p/'manifest.json').read_text()) for p in (source,run)]
    new['hashes'][str(path.relative_to(run))] = hashlib.sha256(path.read_bytes()).hexdigest()
    if image != old['image'] or any(old['hashes'].get(k)!=v for k,v in new['hashes'].items()
                                    if Path(k).parts[0]!='data'):
        raise ValueError('Expected experiment 5 strategy, config and image')
    (run/'manifest.json').write_text(json.dumps(new,indent=2))
    return run


def execute(run, source):
    image = json.loads((run/'manifest.json').read_text())['image']
    def run_case(label):
        start,end,fee,models = CASES[label]
        folder = run/label
        if not folder.exists():
            backtest(run,image,start,end,label,models,fee=fee,market_timeout_ms=90000)
        data = dict(results(folder))
        log = (folder/'run.log').read_text(encoding='utf8',errors='replace')
        if 'ERROR - ' in log or 'Traceback (most recent call last)' in log or set(data)!=set(models):
            raise ValueError(f'Check {folder}')
        for name,d in data.items():
            if any(t['fee_open']!=(fee or .0005) or t['fee_close']!=(fee or .0005) for t in d['trades']):
                raise ValueError(f'Fee mismatch: {label} {name}')
        if label=='replay90':
            old = dict(results(source/'compare'))
            for name in models:
                if old[name]['trades']!=data[name]['trades']:
                    raise ValueError(f'Replay mismatch: {name}')
        print(label,'verified',flush=True)
    run_case('prior275')
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(run_case, list(CASES)[1:]))


def regime(btc, timestamp):
    # Use only BTC opens known before the entry, not the entry candle close.
    last = timestamp - 900_000
    ratio = btc[last][0] / btc[last - 7*86400_000][0]
    return 'up' if ratio >= 1.05 else 'down' if ratio <= .95 else 'range'


def streak(trades):
    worst = current = 0
    for t in sorted(trades,key=lambda t:t['close_timestamp']):
        current = current+1 if t['profit_abs'] < 0 else 0
        worst = max(current,worst)
    return worst


def conflict(t, main):
    active = [a for a in main if a['open_timestamp']<=t['open_timestamp']<a['close_timestamp']]
    same = [a for a in active if a['pair']==t['pair']]
    return dict(occupied=bool(same), opposite=any(a['is_short']!=t['is_short'] for a in same),
                full=len(active)>=3, blocked=bool(same) or len(active)>=3)


def analyze(run):
    # Same starting date: later candles must not change trades closed before the split.
    prior,annual = [dict(results(run/k)) for k in ('prior275','annual365')]
    for name in prior:
        early = [[t for t in batch[name]['trades'] if t['close_date'][:10]<CUT.date().isoformat()]
                 for batch in (prior,annual)]
        if early[0]!=early[1]:
            raise ValueError(f'Inconsistent history: {name}')
    prices = load_candles(run)
    summary, details, months, regimes = [], [], [], []
    for label in CASES:
        stats = dict(results(run/label))
        main = stats.get(BASE,{}).get('trades',[])
        for name,d in stats.items():
            key = dict(window=label, model=name)
            trades = d['trades']
            net = sum(t['profit_abs'] for t in trades)
            if abs(net-d['profit_total_abs'])>1e-5:
                raise ValueError('Profit attribution mismatch')
            groups = list(monthly(trades,d['starting_balance']))
            months.extend({**key, **row} for row in groups)
            row = dict(**key, start=d['backtest_start'][:10], end=d['backtest_end'][:10],
                       count=len(trades), net=net, return_pct=100*d['profit_total'],
                       wallet_dd=100*d['wallet_stats']['max_relative_drawdown'], closed_dd=100*d['max_relative_drawdown'],
                       sharpe=d['sharpe'], calmar=d['calmar'], win_pct=100*d['winrate'], loss_streak=streak(trades),
                       worst_net=min((t['profit_abs'] for t in trades),default=0),
                       liquidations=sum('liquidation' in t['exit_reason'] for t in trades),
                       without_top=net-max((m['net'] for m in groups),default=0),
                       **{coin:sum(t['profit_abs'] for t in trades if t['pair'].startswith(coin+'/'))
                          for coin in ('BTC','ETH','SOL')})
            rows = []
            for t in trades:
                item = dict(**key,pair=t['pair'],opened=t['open_date'],closed=t['close_date'],
                            side='short' if t['is_short'] else 'long', net=t['profit_abs'],
                            reason=t['exit_reason'], leverage=t['leverage'], stake=t['stake_amount'],
                            regime=regime(prices['BTC'],t['open_timestamp']))
                if name!=BASE:
                    record(name,t)
                    path = excursion(t,prices[t['pair'].split('/')[0]])
                    turnover = t['amount']*(t['open_rate']+t['close_rate'])
                    item.update(mae_pct=path['mae_pct'], margin_hit_pct=-path['mae_pct']*t['leverage'],
                                turnover=turnover, **conflict(t,main))
                rows.append(item)
            if name!=BASE:
                if any(r['leverage']!=10 for r in rows):
                    raise ValueError('Expected 10x for gap scenarios')
                details.extend(rows)
                row.update(worst_mae=min((r['mae_pct'] for r in rows),default=0),
                           margin_hit=max((r['margin_hit_pct'] for r in rows),default=0),
                           **{k:sum(r[k] for r in rows) if BASE in stats else None
                              for k in ('occupied','opposite','full','blocked')},
                           **{f'slip{bp}_pct':100*(net-bp/10000*sum(r['turnover'] for r in rows))/d['starting_balance']
                              for bp in (2,5,10)})
                if BASE not in stats:
                    for r in rows:
                        for field in ('occupied','opposite','full','blocked'):
                            r[field]=None
            for state in ('up','range','down'):
                subset=[r for r in rows if r['regime']==state]
                regimes.append(dict(**key,regime=state,count=len(subset),net=sum(r['net'] for r in subset),
                                    wins=sum(r['net']>0 for r in subset)))
            summary.append(row)
    fields = list(dict.fromkeys(k for r in summary for k in r))
    summary = [{k:r.get(k) for k in fields} for r in summary]
    for filename,rows in [('summary',summary), ('trades',details), ('monthly',months), ('regimes',regimes)]:
        write_csv(run/f'e6-{filename}.csv',rows)
    return summary, months, regimes


def render(run,summary,months,regimes):
    page = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>实验六 · 历史留出检验</title><style>
body{max-width:1200px;margin:3% auto;padding:0 4%;font:15px/1.7 system-ui;color:#183549;background:#f4f6f8}
h1,h2{line-height:1.35}small{color:#386475;letter-spacing:2px}article,section{padding:16px;background:white;border-radius:12px;margin:16px 0;overflow:auto}article{border-left:5px solid #b96130}
select{padding:8px;margin:4px 10px 4px 0;border:1px solid #b7cdd2;border-radius:6px;font:inherit}table{border-collapse:collapse;white-space:nowrap;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:right;border-bottom:1px solid #dde6eb;padding:8px}th{color:#385669}td:first-child,th:first-child{text-align:left}tr:hover,.on{background:#e7f4f3}.neg{color:#ae3926}strong{color:#045b58}
</style><small>TRACK B　 /　 SCALP　 /　 06</small><h1>波动过滤能否经受更长历史检验？</h1>
<p>Gate · BTC / ETH / SOL 永续 · 15m · 逐仓 · 每窗重置 1,000 USDT · 默认单边手续费 0.05%</p>
<article id="verdict"></article>
<label>短线模型 <select id="model"><option>E03P110</option><option>E01P110</option><option>E03P100</option><option>E01P100</option></select></label>
<label>明细窗口 <select id="window"></select></label>
<p>E01 为原始短线，E03 增加 4h 波动过滤；100 / 110 表示 1.0% / 1.1% 门槛。180 天和全年均包含原 90 天。历史留出早于选参期，并非未来盲测。</p>
<h2>同一模型跨窗口对照</h2><section id="overview"></section>
<h2 id="dates"></h2><section id="compare"></section>
<p>主线为相同账户配置下独立运行的 V41c 回测，并非组合收益。钱包及闭仓均取引擎的最大相对回撤（max_relative_drawdown），不是最大金额回撤对应的百分比。加费窗口重新跑成交；额外滑点仅按原进出成交额双边扣减，不改变信号、仓位或复利。</p>
<h2>交易风险与席位</h2><article id="risk"></article>
<p>浮亏按入场至退出前的 15m 高低价及退出价估计，不含退出所在整根 K 线，不能捕捉全部盘中路径。按 10 倍杠杆，若止损未成交且价格逆向跳动 5% / 8% / 10%，毛损约为初始保证金的 50% / 80% / 100%。未计维持保证金、费用和标记价格差，不能据此推算实际强平价或概率。</p>
<p>冲突仅将短线入场时间与主线持仓区间 [开仓, 平仓) 交叉匹配；同币或满 3 仓即标记，二者可重叠。不是撮合重放，不能作为实际拒单或损失。加费组不做席位匹配。</p>
<h2>市场状态与币种归因</h2><section id="market"></section><p id="coins"></p>
<p>按入场前一根 BTC 15m 开盘价相对 7 天前的变动分组，≥5% 上涨、≤−5% 下跌，其余震荡。只用于事后拆解，不改变入场。</p>
<h2>按 UTC 平仓月拆解</h2><section id="monthly"></section>
<p>首尾月份可能不完整，月内回撤从月初已平仓余额起算。剔除最佳月为直接扣减净利，不是重新回测。</p>
<details><summary>数据和复核说明</summary><p>原实验五快照优先。此前 15m 由 Gate 月度 1m 档案合成；部分窗口不足 15 根分钟数据，但无空 15m 桶。归档成交量精度与接口不同。早期资金费率按实际归档对齐至 8 小时结算点，重叠费率一致。1h 标记价及更高周期使用 Gate 接口。未使用实盘账户数据。</p></details>
<script>
const [data,months,states]=DATASET;
const labels={prior275:'早期 275 天',annual365:'全年 365 天',recent180:'近 180 天',replay90:'原 90 天',prior10bp:'早期 · 单边 0.10%',prior15bp:'早期 · 单边 0.15%'};
const el=id=>document.getElementById(id),fmt=x=>x==null?'—':typeof x==='number'?x.toFixed(2):x;
for(const [k,v] of Object.entries(labels)) el('window').add(new Option(v,k));
function table(id,head,rows,selected){el(id).innerHTML='<table><tr>'+head.split(' ').map(h=>`<th>${h}</th>`).join('')+'</tr>'+rows.map(row=>`<tr class="${row[0]===selected?'on':''}">`+row.map(v=>`<td class="${v<0?'neg':''}">${fmt(v)}</td>`).join('')+'</tr>').join('')+'</table>'}
function show(){
 const n=el('model').value,w=el('window').value,all=data.filter(x=>x.model===n),get=k=>all.find(x=>x.window===k),current=x=>x.model===n&&x.window===w,r=get(w);
 el('verdict').textContent=`${n}：原 90 天收益 ${fmt(get('replay90').return_pct)}%，早期 275 天 ${fmt(get('prior275').return_pct)}%，全年 ${fmt(get('annual365').return_pct)}%。早期钱包最大回撤 ${fmt(get('prior275').wallet_dd)}%。`;
 table('overview','窗口 笔数 收益% 钱包回撤% 连亏 剔除最佳月U 滑点2bp后% 5bp后% 10bp后%',all.map(x=>[labels[x.window],String(x.count),x.return_pct,x.wallet_dd,String(x.loss_streak),x.without_top,x.slip2_pct,x.slip5_pct,x.slip10_pct]),labels[w]);
 el('dates').textContent=labels[w]+'　'+r.start+' → '+r.end;
 table('compare','模型 笔数 胜率% 净利U 收益% 钱包回撤% 闭仓回撤% Sharpe Calmar',data.filter(x=>x.window===w).map(x=>[x.model.startsWith('Human')?'主线':x.model,String(x.count),x.win_pct,x.net,x.return_pct,x.wallet_dd,x.closed_dd,x.sharpe,x.calmar]),n);
 el('risk').textContent=`最大连续亏损 ${r.loss_streak} 笔，最差单笔 ${fmt(r.worst_net)} U。最深逆向价格变动 ${fmt(r.worst_mae)}%，约占单笔初始保证金 ${fmt(r.margin_hit)}%。引擎记录强平退出 ${r.liquidations} 笔，不代表无爆仓风险。`+(r.blocked==null?'':` ${r.count} 笔中，潜在冲突 ${r.blocked} 笔（同币 ${r.occupied}，其中反向 ${r.opposite}；满仓 ${r.full}）。`);
 table('market','状态 笔数 胜率% 净利U',states.filter(current).map(x=>[{up:'上涨',range:'震荡',down:'下跌'}[x.regime],String(x.count),x.count?100*x.wins/x.count:null,x.net]));
 el('coins').textContent=['BTC','ETH','SOL'].map(c=>c+' '+fmt(r[c])+' U').join('　 /　 ');
 table('monthly','月份 笔数 胜率% 期初U 期末U 盈亏U 收益% 月内回撤%',months.filter(current).map(x=>[x.month,String(x.count),x.win_pct,x.start,x.end,x.net,x.return_pct,x.closed_dd_pct]));
}
el('window').onchange=el('model').onchange=show;show();</script></html>'''
    payload=json.dumps([summary,months,regimes],allow_nan=False)
    (run/'experiment6.html').write_text(page.replace('DATASET',payload),encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path,help='Experiment 5 archive')
    parser.add_argument('--data',type=Path,default=ROOT/'runs/e6data')
    parser.add_argument('--reuse',type=Path)
    args=parser.parse_args()
    run=args.reuse.resolve() if args.reuse else create(args.source,args.data)
    execute(run,args.source)
    render(run,*analyze(run))
