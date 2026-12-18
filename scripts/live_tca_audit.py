#!/usr/bin/env python3
"""
Live Transaction Cost Analysis (TCA) & Execution Slippage Auditor.
Audits real executed trades in Freqtrade SQLite DB for:
  1. Entry & Exit execution slippage (bps: requested vs actual fill)
  2. Realized fees + funding fees drag vs nominal turnover (bps)
  3. Exit-reason slippage breakdown (stoploss_on_exchange vs btc_leader_sl_sync vs TP)
  4. Per-pair & per-enter_tag live PnL attribution

Run safely inside the freqtrade container (avoids Windows host SQLite WAL cross-OS lock):
    docker exec freqtrade-gate python3 /freqtrade/scripts/live_tca_audit.py --markdown

Zero third-party dependencies (Python stdlib only; MIT-compatible).
"""

from __future__ import annotations

import argparse
import sqlite3
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List


def load_closed_trades(db_path: Path) -> List[Dict[str, Any]]:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        """
        SELECT id, pair, is_short, open_rate, open_rate_requested, close_rate, close_rate_requested,
               stake_amount, leverage, amount, fee_open, fee_open_cost, fee_close, fee_close_cost,
               funding_fees, close_profit, close_profit_abs, open_date, close_date,
               enter_tag, exit_reason
        FROM trades
        WHERE is_open = 0
        ORDER BY close_date ASC, id ASC
        """
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


def calc_slippage_bps(is_short: bool, requested: float | None, filled: float | None, is_entry: bool) -> float | None:
    """
    Positive bps = adverse slippage (paid more / sold lower than requested).
    Negative bps = price improvement.
    """
    if not requested or not filled or requested <= 0 or filled <= 0:
        return None
    # Entry LONG or Exit SHORT => buying (higher fill = adverse)
    is_buy = (not is_short) if is_entry else is_short
    diff = (filled - requested) / requested if is_buy else (requested - filled) / requested
    return diff * 10000.0


def audit_trades(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    total_trades = len(trades)
    wins = 0
    total_pnl = 0.0
    total_turnover = 0.0
    total_fee_cost = 0.0
    total_funding = 0.0
    entry_slips: List[float] = []
    exit_slips: List[float] = []

    by_exit: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"n": 0, "pnl": 0.0, "slips": []})
    by_pair: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"n": 0, "wins": 0, "pnl": 0.0, "fees": 0.0, "turnover": 0.0})
    by_tag: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"n": 0, "wins": 0, "pnl": 0.0})

    for t in trades:
        is_short = bool(t["is_short"])
        pnl = float(t["close_profit_abs"] or 0.0)
        stake = float(t["stake_amount"] or 0.0)
        lev = float(t["leverage"] or 10.0)
        nominal_rt = stake * lev * 2.0  # round-trip notional
        fee_open_c = float(t["fee_open_cost"] or 0.0)
        fee_close_c = float(t["fee_close_cost"] or 0.0)
        funding = float(t["funding_fees"] or 0.0)

        # Fallback estimate if fee_cost is null
        if fee_open_c == 0.0 and t["fee_open"]:
            fee_open_c = stake * lev * float(t["fee_open"])
        if fee_close_c == 0.0 and t["fee_close"]:
            fee_close_c = stake * lev * float(t["fee_close"])

        fee_sum = fee_open_c + fee_close_c
        total_pnl += pnl
        total_turnover += nominal_rt
        total_fee_cost += fee_sum
        total_funding += funding
        if pnl > 0:
            wins += 1

        es = calc_slippage_bps(is_short, t["open_rate_requested"], t["open_rate"], is_entry=True)
        xs = calc_slippage_bps(is_short, t["close_rate_requested"], t["close_rate"], is_entry=False)
        if es is not None:
            entry_slips.append(es)
        if xs is not None:
            exit_slips.append(xs)

        er = str(t["exit_reason"] or "unknown")
        by_exit[er]["n"] += 1
        by_exit[er]["pnl"] += pnl
        if xs is not None:
            by_exit[er]["slips"].append(xs)

        pair = str(t["pair"]).split(":")[0]
        by_pair[pair]["n"] += 1
        by_pair[pair]["pnl"] += pnl
        by_pair[pair]["fees"] += fee_sum
        by_pair[pair]["turnover"] += nominal_rt
        if pnl > 0:
            by_pair[pair]["wins"] += 1

        tag = str(t["enter_tag"] or "untagged")
        by_tag[tag]["n"] += 1
        by_tag[tag]["pnl"] += pnl
        if pnl > 0:
            by_tag[tag]["wins"] += 1

    eff_one_side_fee_bps = (total_fee_cost / total_turnover * 10000.0) if total_turnover > 0 else 0.0
    return {
        "total_trades": total_trades,
        "wins": wins,
        "win_rate": (wins / total_trades * 100.0) if total_trades else 0.0,
        "total_pnl": total_pnl,
        "total_turnover": total_turnover,
        "total_fee_cost": total_fee_cost,
        "total_funding": total_funding,
        "eff_one_side_fee_bps": eff_one_side_fee_bps,
        "entry_slip_avg": statistics.mean(entry_slips) if entry_slips else None,
        "entry_slip_med": statistics.median(entry_slips) if entry_slips else None,
        "entry_slip_n": len(entry_slips),
        "exit_slip_avg": statistics.mean(exit_slips) if exit_slips else None,
        "exit_slip_med": statistics.median(exit_slips) if exit_slips else None,
        "exit_slip_n": len(exit_slips),
        "by_exit": dict(by_exit),
        "by_pair": dict(by_pair),
        "by_tag": dict(by_tag),
    }


def fmt_bps(val: float | None) -> str:
    return f"{val:+.2f} bps" if val is not None else "N/A"


def render_markdown(res: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append("### 实盘交易成本与滑点对账报告（Live TCA Audit）")
    lines.append(
        f"- **已平仓实盘笔数**：`{res['total_trades']}` 笔（胜率 `{res['win_rate']:.1f}%`） | "
        f"**实盘已实现净盈亏**：`{res['total_pnl']:+.2f} USDT`"
    )
    lines.append(
        f"- **累计双边名义成交额**：`{res['total_turnover']:.1f} USDT` | "
        f"**实扣手续费**：`{res['total_fee_cost']:.3f} U`（折合单边 **`{res['eff_one_side_fee_bps']:.2f} bps`**，对比回测默认 `5.00 bps`） | "
        f"**资金费率净额**：`{res['total_funding']:+.3f} U`"
    )
    lines.append(
        f"- **入场滑点（{res['entry_slip_n']} 笔）**：均值 `{fmt_bps(res['entry_slip_avg'])}` / 中位数 `{fmt_bps(res['entry_slip_med'])}` "
        f"（负值=价格改善，正值=不利滑点）"
    )
    lines.append(
        f"- **出场滑点（{res['exit_slip_n']} 笔）**：均值 `{fmt_bps(res['exit_slip_avg'])}` / 中位数 `{fmt_bps(res['exit_slip_med'])}`"
    )

    lines.append("")
    lines.append("#### 1. 按出场原因拆解（检查止损/联动滑点）")
    lines.append("| 出场原因 | 笔数 | 净盈亏 (U) | 平均出场滑点 | 最大不利滑点 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: |")
    for reason, d in sorted(res["by_exit"].items(), key=lambda kv: kv[1]["n"], reverse=True):
        avg_s = statistics.mean(d["slips"]) if d["slips"] else None
        max_s = max(d["slips"]) if d["slips"] else None
        lines.append(
            f"| `{reason}` | {d['n']} | `{d['pnl']:+.2f}` | `{fmt_bps(avg_s)}` | `{fmt_bps(max_s)}` |"
        )

    lines.append("")
    lines.append("#### 2. 按品种实盘归因与费率审计")
    lines.append("| 品种 | 笔数 | 胜率 | 净盈亏 (U) | 实扣手续费 (U) | 有效单边费率 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for pair, d in sorted(res["by_pair"].items(), key=lambda kv: kv[1]["pnl"], reverse=True):
        wr = d["wins"] / d["n"] * 100.0 if d["n"] else 0.0
        bps = (d["fees"] / d["turnover"] * 10000.0) if d["turnover"] > 0 else 0.0
        lines.append(
            f"| {pair} | {d['n']} | {wr:.1f}% | `{d['pnl']:+.2f}` | `{d['fees']:.3f}` | `{bps:.2f} bps` |"
        )

    lines.append("")
    lines.append("#### 3. 按入场策略标签归因（SWING vs SCALP vs Scout）")
    lines.append("| 入场标签 | 笔数 | 胜率 | 净盈亏 (U) |")
    lines.append("| :--- | :---: | :---: | :---: |")
    for tag, d in sorted(res["by_tag"].items(), key=lambda kv: kv[1]["pnl"], reverse=True):
        wr = d["wins"] / d["n"] * 100.0 if d["n"] else 0.0
        lines.append(f"| `{tag}` | {d['n']} | {wr:.1f}% | `{d['pnl']:+.2f}` |")

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Live Freqtrade TCA & slippage auditor.")
    parser.add_argument(
        "--db",
        type=str,
        default="/freqtrade/user_data/tradesv3_live.sqlite",
        help="Path to SQLite DB (default inside container)",
    )
    parser.add_argument("--markdown", action="store_true", help="Output Markdown report")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"DB not found: {db_path}", file=sys.stderr)
        return 1
    trades = load_closed_trades(db_path)
    res = audit_trades(trades)
    print(render_markdown(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
