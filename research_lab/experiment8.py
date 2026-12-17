"""Experiment 8: V41c risk overlays on the frozen experiment 7 data."""
import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copyfile
from lab import BASE,ROOT,prepare,backtest
from experiment7 import WINDOWS,month_delta
from experiment6 import CUT,streak,monthly,results,write_csv

MODELS=[f'G{i:02}' for i in range(1,9)]


def create(source):
    run,image=prepare('gate',True,source/'data')
    print(run,flush=True)
    old,new=[json.loads((p/'manifest.json').read_text()) for p in (source,run)]
    if image!=old['image'] or any(old['hashes'].get(k)!=v for k,v in new['hashes'].items()):
        raise ValueError('Experiment 7 snapshot mismatch')
    path=copyfile(ROOT/'risk_variants.py',run/'strategies/risk_variants.py')
    new['hashes'][str(path.relative_to(run))]=hashlib.sha256(path.read_bytes()).hexdigest()
    (run/'manifest.json').write_text(json.dumps(new,indent=2))
    for name in ('backtest_results','freqaimodels','hyperopt_results','hyperopts','logs','notebooks','plot'):
        (run/name).mkdir(exist_ok=True)
    return run


def execute(run,source):
    manifest=json.loads((run/'manifest.json').read_text())
    for k,v in manifest['hashes'].items():
        if hashlib.sha256((run/k).read_bytes()).hexdigest()!=v:
            raise ValueError(f'Modified snapshot: {k}')
    def batch(job):
        window,i=job
        models=MODELS[i:i+2]
        label=f'{window}-{models[0]}'
        folder=run/label
        if not folder.exists():
            backtest(run,manifest['image'],*WINDOWS[window],label,models,market_timeout_ms=90000)
        log=(folder/'run.log').read_text(encoding='utf8',errors='replace')
        stats=dict(results(folder))
        if set(stats)!=set(models) or 'ERROR - ' in log or 'Traceback (most recent call last)' in log:
            raise ValueError(f'Inspect {folder}')
        if i==0 and stats['G01']['trades']!=dict(results(source/window))[BASE]['trades']:
            raise ValueError(f'{window} baseline mismatch')
        print(label,'verified',flush=True)
        return stats
    jobs=[(w,i) for w in WINDOWS for i in range(0,8,2)]
    data={w:{} for w in WINDOWS}
    with ThreadPoolExecutor(4) as pool:
        for (w,_),stats in zip(jobs,pool.map(batch,jobs)):
            data[w].update(stats)
    for name in MODELS:
        prefix=[[t for t in data[w][name]['trades'] if t['close_date'][:10]<CUT.date().isoformat()]
                for w in ('annual365','prior275')]
        if prefix[0]!=prefix[1]:
            raise ValueError(f'{name}: prefix differs')
    return data


def include_half(run,half,data):
    original,control=[json.loads((p/'manifest.json').read_text()) for p in (run,half)]
    if original['image']!=control['image'] or any(control['hashes'].get(k)!=v for k,v in original['hashes'].items()):
        raise ValueError('Control snapshot differs')
    for k,v in control['hashes'].items():
        if hashlib.sha256((half/k).read_bytes()).hexdigest()!=v:
            raise ValueError(f'Modified control: {k}')
    for label in WINDOWS:
        log=(half/label/'run.log').read_text(encoding='utf8',errors='replace')
        control_data=dict(results(half/label))
        if set(control_data)!={'G09'} or 'ERROR - ' in log or 'Traceback (most recent call last)' in log:
            raise ValueError(f'Inspect {half/label}')
        data[label].update(control_data)
    prefix=[[t for t in data[w]['G09']['trades'] if t['close_date'][:10]<CUT.date().isoformat()]
            for w in ('annual365','prior275')]
    if prefix[0]!=prefix[1]:
        raise ValueError('Control prefix differs')


def analyze(run,data):
    summaries,months,details=[],[],[]
    for window,models in data.items():
        ref=models['G01']
        baseline=list(monthly(ref['trades'],ref['starting_balance']))
        for name in sorted(models):
            d=models[name]
            key=dict(window=window,model=name)
            trades=d['trades']
            if any(t['is_open'] or t['fee_open']!=.0005 or t['fee_close']!=.0005 for t in trades):
                raise ValueError(f'Unexpected fill in {key}')
            section=list(monthly(trades,d['starting_balance']))
            timeline=month_delta(section,baseline)
            months.extend({**key,**m} for m in timeline)
            net=sum(t['profit_abs'] for t in trades)
            if abs(net-d['profit_total_abs'])>1e-5 or abs(sum(m['delta_net'] for m in timeline)-net+ref['profit_total_abs'])>1e-5:
                raise ValueError(f'Profit mismatch in {key}')
            adds=0
            for t in trades:
                orders=[o for o in t['orders'] if o['ft_is_entry']]
                adds+=len(orders)-1
                details.append(dict(**key,adds=len(orders)-1,**{k:t[k] for k in (
                    'pair','open_date','close_date','is_short','leverage','stake_amount','enter_tag','exit_reason','profit_abs')}))
            dd=100*d['wallet_stats']['max_relative_drawdown']
            summaries.append(dict(**key,count=len(trades),adds=adds,win=100*d['winrate'],net=net,
                                  ret=100*d['profit_total'],delta=100*(d['profit_total']-ref['profit_total']),
                                  wallet_dd=dd,dd_saving=100*ref['wallet_stats']['max_relative_drawdown']-dd,
                                  closed_dd=100*d['max_relative_drawdown'],sharpe=d['sharpe'],calmar=d['calmar'],
                                  streak=streak(trades),worst=min(t['profit_abs'] for t in trades),
                                  liquidations=sum('liquidation' in t['exit_reason'] for t in trades),
                                  without_top=net-max(m['net'] for m in section),
                                  **{c:sum(t['profit_abs'] for t in trades if t['pair'].startswith(c+'/'))
                                     for c in ('BTC','ETH','SOL')}))
    for label,rows in [('summary',summaries),('monthly',months),('trades',details)]:
        write_csv(run/f'e8-{label}.csv',rows)
    return summaries,months


def render(run,summary,months):
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>实验八 · 主线回撤控制</title><style>
body{max-width:1230px;margin:3% auto;padding:0 4%;background:#f5f7f7;color:#16344b;font:15px/1.65 system-ui}h1,h2{line-height:1.3}small{letter-spacing:2px;color:#126860}section,article{background:white;padding:16px;margin:16px 0;border-radius:12px;overflow:auto}article{border-left:5px solid #138477}table{width:100%;white-space:nowrap;border-collapse:collapse;font-variant-numeric:tabular-nums}td,th{padding:9px;text-align:right;border-bottom:1px solid #dbe6ec}td:first-child,th:first-child{text-align:left}tr:hover,.on{background:#e8f6f3}button{cursor:pointer;color:#056862;text-decoration:underline;background:none;border:none;font:inherit}select{padding:7px;font:inherit;border-radius:6px}.neg{color:#b34421}.ok{color:#00726c;font-weight:bold}
</style><small>TRACK B　 /　 V41c　 /　 08</small><h1>主线最大钱包回撤能否降至 25%？</h1>
<p>Gate 永续 · BTC / ETH / SOL · 初始 1,000 USDT · 15m 逐仓 · 单边 0.05% · 未额外模拟滑点</p>
<label>窗口　<select id="period"><option value="annual365">全年 365 天</option><option value="prior275">早期 275 天</option><option value="replay90">末段 90 天</option></select></label>　<span id="dates"></span>
<article id="verdict"></article><section id="overview"></section>
<p>点击组号查看风险与归因。收益差 = 本组收益率 − 原版；回撤降幅 = 原版回撤 − 本组回撤，单位均为百分点。钱包、闭仓回撤均取最大相对回撤。25% 为历史评估目标，不是强制止损或未来回撤上限。</p>
<h2 id="chosen"></h2><article id="rule"></article><section id="detail"></section>
<h2>跨窗口表现</h2><section id="windows"></section>
<h2>按 UTC 平仓月拆解</h2><section id="month"></section>
<p>月内回撤仅按平仓记录、从月初余额计算。首尾月可能不完整。剔除最佳月为扣减单月净利，不重新复利。</p>
<details><summary>口径、数据和限制</summary><p>所有方案继承 V41c 原有风险控制、止损及退出。仅限制新增仓位，不主动平掉存量。触发回撤使用初始本金和此前已实现盈亏，同一时刻的平仓合并后更新高水位，不使用当前时间戳尚未确认的交易。它与计入浮盈浮亏的钱包回撤不同。新增缩仓低于最小下单额时不下单。</p>
<p>G09 为查看原定八组结果后追加的探索性对照。全部窗口复用实验六、七的行情，包含早期分钟归档聚合及资金费率拼接。窗口各自重置，互相重叠，不可相加。只作样本内比较，没有未来盲测或实盘验证。引擎强平退出次数不是风险概率。</p></details>
<script>
const [data,months]=DATASET;
const labels={annual365:'2025-12-15 → 2026-12-15',prior275:'2025-12-15 → 2026-09-16',replay90:'2026-09-16 → 2026-12-15'};
const rules={G09:['固定半仓（追加）','查看 G01–G08 后追加的探索性对照。所有新开仓和加仓金额乘以 0.5，不改变杠杆或止损。'],G01:['主线原版','不叠加控制。保留 V41c 自带的回撤减速和波动保护。'],G02:['三连亏暂停','最近三次平仓均亏损时，从最后一次平仓起暂停新开仓 24 小时，允许原单加仓。'],G03:['三连亏减半','同样的 24 小时内，新开仓和加仓金额减半。'],G04:['5% 降仓','已实现回撤达到 5% 时，新开仓和加仓乘以 0.70；低于阈值恢复。'],G05:['10% 禁加仓','已实现回撤达到 10% 时停加仓；新开仓沿用原版。'],G06:['波动缩仓','标的 4h ATR 占比高于此前中位数的 1.5 倍时，新开仓和加仓再减半。'],G07:['同向最多两币','同方向已有两笔持仓则不再新开该方向，原单仍允许加仓。'],G08:['分级保护','已实现回撤达到 5% / 10% / 15% 分别乘以 0.75 / 0.50 / 0.25；后两级禁止加仓。回撤修复至 12% / 7% / 3% 逐级恢复。']};
const el=id=>document.getElementById(id),fmt=x=>x==null?'—':typeof x==='number'?x.toFixed(2):x;
let chosen='G08';
function table(id,head,rows){el(id).innerHTML='<table><tr>'+head.split(' ').map(x=>`<th>${x}</th>`).join('')+'</tr>'+rows.map(r=>`<tr class="${r[0]===chosen?'on':''}">`+r.map(x=>`<td class="${x<0?'neg':''}">${rules[x]?`<button onclick="show('${x}')">${x}</button>`:fmt(x)}</td>`).join('')+'</tr>').join('')+'</table>'}
function show(n){chosen=n;const w=el('period').value,rows=data.filter(x=>x.window===w),d=rows.find(x=>x.model===n),hit=rows.filter(x=>x.wallet_dd<=25),best=[...rows].sort((a,b)=>a.wallet_dd-b.wallet_dd)[0];
 el('dates').textContent=labels[w];el('verdict').textContent=`钱包回撤 ≤ 25%：${hit.length?hit.map(x=>x.model).join('、'):'无'}。最低回撤 ${best.model}：${fmt(best.wallet_dd)}%，收益 ${fmt(best.ret)}%，相对原版收益差 ${fmt(best.delta)} 个百分点。`;
 table('overview','方案 规则 笔数 加仓次数 收益% 收益差 钱包回撤% 回撤降幅 闭仓回撤% Sharpe Calmar',rows.map(r=>[r.model,rules[r.model][0],String(r.count),String(r.adds),r.ret,r.delta,r.wallet_dd,r.dd_saving,r.closed_dd,r.sharpe,r.calmar]));
 el('chosen').textContent=n+' · '+rules[n][0];el('rule').textContent=rules[n][1];
 table('detail','净利U 胜率% 最长连亏 最差单笔U 强平退出 BTC ETH SOL 剔除最佳月U',[[d.net,d.win,String(d.streak),d.worst,String(d.liquidations),d.BTC,d.ETH,d.SOL,d.without_top]]);
 table('windows','日期 收益% 原版收益% 钱包回撤% 原版回撤% 净利U',data.filter(x=>x.model===n).map(x=>[labels[x.window],x.ret,x.ret-x.delta,x.wallet_dd,x.wallet_dd+x.dd_saving,x.net]));
 table('month','月份 笔数 胜率% 期初U 期末U 净利U 原版U 差额U 收益% 月内回撤%',months.filter(x=>x.window===w&&x.model===n).map(x=>[x.month,String(x.count),x.win_pct,x.start,x.end,x.net,x.ref_net,x.delta_net,x.return_pct,x.closed_dd_pct]));}
el('period').onchange=()=>show(chosen);show(chosen);</script></html>'''
    (run/'experiment8.html').write_text(page.replace('DATASET',json.dumps([summary,months],allow_nan=False)),encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path,help='Experiment 7 archive')
    parser.add_argument('--reuse',type=Path)
    parser.add_argument('--half',type=Path,help='Optional separate half_run.py archive')
    args=parser.parse_args()
    run=args.reuse.resolve() if args.reuse else create(args.source)
    data=execute(run,args.source)
    if args.half:
        include_half(run,args.half,data)
    render(run,*analyze(run,data))
