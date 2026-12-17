"""Experiment 7: SCALP gates and incremental shared-wallet attribution."""
import argparse
import hashlib
import json
from pathlib import Path
from shutil import copyfile
from experiment6 import ROOT, BASE, YEAR, CUT, END, prepare, backtest, results, write_csv, monthly, record

MODELS = [f'F{i:02}' for i in range(1,9)] + [BASE]
WINDOWS = {'annual365':(YEAR,END),'prior275':(YEAR,CUT),'replay90':(CUT,END)}


def create(source):
    run,image = prepare('gate',True,source/'data',profit_study=True)
    print(run,flush=True)
    old,new = [json.loads((p/'manifest.json').read_text()) for p in (source,run)]
    if image != old['image'] or any(old['hashes'].get(k)!=v for k,v in new['hashes'].items()):
        raise ValueError('Experiment 6 snapshot mismatch')
    path = copyfile(ROOT/'allocation_variants.py',run/'strategies/allocation_variants.py')
    new['hashes'][str(path.relative_to(run))] = hashlib.sha256(path.read_bytes()).hexdigest()
    (run/'manifest.json').write_text(json.dumps(new,indent=2))
    return run


def execute(run,source):
    manifest = json.loads((run/'manifest.json').read_text())
    for k,v in manifest['hashes'].items():
        if hashlib.sha256((run/k).read_bytes()).hexdigest()!=v:
            raise ValueError(f'Modified snapshot: {k}')
    for label,(start,end) in WINDOWS.items():
        folder=run/label
        if not folder.exists():
            backtest(run,manifest['image'],start,end,label,MODELS,market_timeout_ms=90000)
        log=(folder/'run.log').read_text(encoding='utf8',errors='replace')
        data=dict(results(folder))
        if 'ERROR - ' in log or 'Traceback (most recent call last)' in log or set(data)!=set(MODELS):
            raise ValueError(f'Inspect {folder}')
        ref=dict(results(source/label))
        for name,original in [('F01','E01P100'),(BASE,BASE)]:
            if data[name]['trades']!=ref[original]['trades']:
                raise ValueError(f'{label} {name} replay mismatch')
        if label=='prior275':
            annual = dict(results(run/'annual365'))
            for name in MODELS:
                first = [[t for t in batch[name]['trades'] if t['close_date'][:10]<CUT.date().isoformat()]
                         for batch in (annual,data)]
                if first[0]!=first[1]:
                    raise ValueError(f'{name}: divergent prefix')
        print(label,'verified',flush=True)


def index_trades(trades):
    result = {(t['pair'],t['open_timestamp'],t['is_short'],t['enter_tag']):t for t in trades}
    if len(result)!=len(trades):
        raise ValueError('Ambiguous entry key')
    return result


def attribution(main, combined):
    base = index_trades(main)
    native = index_trades([t for t in combined if not t['enter_tag'].endswith('_lab7')])
    added = [t for t in combined if t['enter_tag'].endswith('_lab7')]
    missed = base.keys()-native.keys()
    fresh = native.keys()-base.keys()
    shared = base.keys() & native.keys()
    data = dict(extra_count=len(added), extra_net=sum(t['profit_abs'] for t in added),
                missing_count=len(missed), missing_effect=-sum(base[k]['profit_abs'] for k in missed),
                new_count=len(fresh), new_effect=sum(native[k]['profit_abs'] for k in fresh),
                shared_count=len(shared), shared_effect=sum(native[k]['profit_abs']-base[k]['profit_abs'] for k in shared))
    data['delta_net'] = sum(t['profit_abs'] for t in combined)-sum(t['profit_abs'] for t in main)
    if abs(data['delta_net']-sum(data[k] for k in ('extra_net','missing_effect','new_effect','shared_effect')))>1e-5:
        raise ValueError('Unreconciled attribution')
    return data


def month_delta(rows,baseline):
    report = {m['month']:m for m in rows}
    reference = {m['month']:m['net'] for m in baseline}
    return [{**report.get(k, dict(month=k, count=0, net=0, start=None, end=None,
                                  return_pct=None, win_pct=None, closed_dd_pct=None)),
             'ref_net':reference.get(k,0),
             'delta_net':report.get(k,{}).get('net',0)-reference.get(k,0)}
            for k in sorted(report.keys() | reference.keys())]


def analyze(run):
    summary,months,bridges,details = [],[],[],[]
    for label in WINDOWS:
        stats = dict(results(run/label))
        for name in MODELS:
            d = stats[name]
            key = dict(window=label,model=name)
            trades = d['trades']
            ref = stats[BASE if name in ('F07','F08',BASE) else 'F01']
            monthly_rows = list(monthly(trades,d['starting_balance']))
            comparison = month_delta(monthly_rows, monthly(ref['trades'],ref['starting_balance']))
            months.extend({**key,**m} for m in comparison)
            increments = sorted((m['delta_net'] for m in comparison), reverse=True)
            if abs(sum(increments)-d['profit_total_abs']+ref['profit_total_abs'])>1e-5:
                raise ValueError('Monthly difference mismatch')
            if name in ('F07','F08'):
                bridges.append({**key,**attribution(ref['trades'],trades)})
            for t in trades:
                added = t['enter_tag'].endswith('_lab7')
                if name in MODELS[:6] or added:
                    record(name,{**t,'enter_tag':t['enter_tag'].removesuffix('_lab7')})
                group = ('standalone' if name in MODELS[:6] else 'extra' if added else
                         'auto_scalp' if t['enter_tag'].startswith('scalp_mr_') else 'other_main')
                details.append(dict(**key,group=group,**{k:t[k] for k in ('pair','open_date','close_date',
                                    'is_short','enter_tag','exit_reason','profit_abs','stake_amount')}))
            net = sum(t['profit_abs'] for t in trades)
            if abs(net-d['profit_total_abs'])>1e-5:
                raise ValueError('Net mismatch')
            summary.append(dict(**key,positive_months=sum(x>1e-7 for x in increments),
                                months=len(increments),delta_ex_top2=sum(increments[2:]),count=len(trades),win=100*d['winrate'],net=net,
                                ret=100*d['profit_total'],delta=100*(d['profit_total']-ref['profit_total']),
                                dd=100*d['wallet_stats']['max_relative_drawdown'],
                                closed=100*d['max_relative_drawdown'],sharpe=d['sharpe'],calmar=d['calmar'],
                                without_top=net-max((m['net'] for m in monthly_rows),default=0),
                                **{c:sum(t['profit_abs'] for t in trades if t['pair'].startswith(c+'/'))
                                   for c in ('BTC','ETH','SOL')}))
    for filename,rows in [('summary',summary),('monthly',months),('attribution',bridges),('trades',details)]:
        write_csv(run/f'e7-{filename}.csv',rows)
    return summary,months,bridges


def render(run,summary,months,bridges):
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>实验七 · 短线能否为主线增收</title><style>
body{max-width:1200px;margin:3% auto;padding:0 4%;background:#f4f6f7;color:#15344a;font:15px/1.7 system-ui}h1,h2{line-height:1.3}small{letter-spacing:2px;color:#05746f}article,section{background:white;padding:16px;border-radius:12px;margin:16px 0;overflow:auto}article{border-left:5px solid #117873}table{width:100%;white-space:nowrap;border-collapse:collapse;font-variant-numeric:tabular-nums}td,th{text-align:right;border-bottom:1px solid #dde6ee;padding:9px}td:first-child,th:first-child{text-align:left}tr:hover{background:#e7f4f3}button{background:none;border:none;color:#006e67;text-decoration:underline;font:inherit;cursor:pointer}select{font:inherit;padding:7px;background:white;color:inherit;border-radius:6px}.neg{color:#ac422e}strong{color:#007168}
</style><small>TRACK B　 /　 SCALP　 /　 07</small><h1>短线能否为主线带来额外收益？</h1>
<p>Gate 永续 · BTC / ETH / SOL · 15m · 初始 1,000 USDT · 单边 0.05% · 逐仓，最多 3 仓。未加额外滑点。</p>
<label>回测窗口　<select id="period"><option value="annual365">全年 365 天</option><option value="prior275">早期 275 天</option><option value="replay90">原 90 天</option></select></label>　<span id="range"></span>
<article id="finding"></article><h2>同一钱包：与 V41c 对照</h2><section id="joint"></section>
<p>F07、F08 保留主线原有 AUTO 短线，只有该币同一根 K 线没有主线信号时才补充 F01 信号。F07 要求新增短线入场后仍空出至少 1 个席位；F08 不额外预留。均受原仓位限制，不能保证后续主线订单不受影响。</p>
<h2>新增收益从哪里来？</h2><section id="bridge"></section>
<p>单位 USDT。组合净变化 = 新增短线净利 − 未再出现的主线交易原净利 + 新出现的主线交易净利 + 共同交易净利变化。表中已对缺失项取负。按币种、开仓时刻、方向和标签匹配。路径变化还包含余额、复利、加仓与退出差异，不能全算作抢占席位。</p>
<h2>独立短线：与 F01 对照</h2><section id="solo"></section>
<p>共同规则：2.5% 入场固定止损，回归 EMA20 且净利除杠杆 ≥ 1%，24 小时退出。差值为相对各自基准的收益百分点。回撤取最大相对回撤。点击任一模型查看按月、按币种明细。</p>
<h2 id="chosen"></h2><p id="coins"></p><section id="monthly"></section><p id="audit"></p>
<details><summary>各组过滤规则与统计边界</summary><p>F02：1h ADX &lt; 25 且 15m CHOP ≥ 45。F03：额外要求已收盘日线 EMA20 斜率同向。F04：BTC 过去 12 小时涨幅 ≥ 3% 禁空，跌幅 ≥ 3% 禁多。F05：全账户最近三笔已平仓交易均亏损，从最后一次平仓起暂停 24 小时，同时间戳平仓不参与判断。F06：按 4h ATR 占比历史中位数与当前值之比缩放原仓位，限制在 50%–100%，受最小下单额约束。</p>
<p>独立重置，窗口重叠不可相加。三个窗口均已在实验六查看，并非样本外验证。月度按 UTC 平仓时间，可能存在不完整月份。剔除最佳月仅扣减净利。行情拼接口径同实验六。</p></details>
<script>
const [rows,months,bridges]=DATASET;
const rules={F01:'短线基准',F02:'仅震荡',F03:'日线斜率同向',F04:'BTC 强势禁逆向',F05:'三连亏暂停',F06:'波动缩仓',F07:'预留一席',F08:'不额外预留',HumanBiasExecutionStrategy:'V41c 原版'};
const el=id=>document.getElementById(id),fmt=v=>v==null?'—':typeof v==='number'?v.toFixed(2):v;
function table(id,head,body){el(id).innerHTML='<table><tr>'+head.split(' ').map(h=>`<th>${h}</th>`).join('')+'</tr>'+body.map(row=>'<tr>'+row.map(v=>`<td class="${v<0?'neg':''}">${fmt(v)}</td>`).join('')+'</tr>').join('')+'</table>'}
const active=r=>r.window===el('period').value;
let selected='F07';
function detail(n){selected=n;const d=rows.filter(active).find(x=>x.model===n);el('chosen').textContent=rules[n]+' · 平仓月度拆解';el('coins').textContent=['BTC','ETH','SOL'].map(c=>c+' '+fmt(d[c])+' U').join('　 /　 ')+'　剔除最佳月后 '+fmt(d.without_top)+' U';
 el('audit').textContent=`相对基准增收 ${d.positive_months} / ${d.months} 个月；扣除增量最大的两个月，剩余差额 ${fmt(d.delta_ex_top2)} U（直接相减，未重新复利）。`;
 table('monthly','月份 笔数 胜率% 期初U 期末U 净利U 基准U 差额U 收益% 月内回撤%',months.filter(r=>active(r)&&r.model===n).map(r=>[r.month,String(r.count),r.win_pct,r.start,r.end,r.net,r.ref_net,r.delta_net,r.return_pct,r.closed_dd_pct]));}
function show(){const items=rows.filter(active),b=bridges.filter(active);el('range').textContent={annual365:'2025-12-15 → 2026-12-15',prior275:'2025-12-15 → 2026-09-16',replay90:'2026-09-16 → 2026-12-15'}[el('period').value];
 el('finding').textContent=b.map(r=>`${r.model}：新增短线 ${r.extra_count} 笔，直接净利 ${fmt(r.extra_net)} U，组合相对主线净变化 ${fmt(r.delta_net)} U。`).join('　');
 function group(id,models){table(id,'模型 规则 笔数 胜率% 净利U 收益% 差值 钱包回撤% 平仓回撤% Sharpe Calmar',models.map(n=>{const r=items.find(x=>x.model===n);return [`<button onclick="detail('${n}')">${n.startsWith('Human')?'主线':n}</button>`,rules[n],String(r.count),r.win,r.net,r.ret,r.delta,r.dd,r.closed,r.sharpe,r.calmar]}))}
 group('joint',['HumanBiasExecutionStrategy','F07','F08']);group('solo',['F01','F02','F03','F04','F05','F06']);
 table('bridge','方案 新增短线笔数 直接净利 缺失笔数 缺失影响 新出现笔数 新出现影响 共同笔数 共同变化 组合净变化',b.map(r=>[r.model,String(r.extra_count),r.extra_net,String(r.missing_count),r.missing_effect,String(r.new_count),r.new_effect,String(r.shared_count),r.shared_effect,r.delta_net]));detail(selected)}
el('period').onchange=show;show();</script></html>'''
    (run/'experiment7.html').write_text(page.replace('DATASET',json.dumps([summary,months,bridges],allow_nan=False)),encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path,help='Experiment 6 archive')
    parser.add_argument('--reuse',type=Path)
    args=parser.parse_args()
    run=args.reuse.resolve() if args.reuse else create(args.source)
    execute(run,args.source)
    render(run,*analyze(run))
