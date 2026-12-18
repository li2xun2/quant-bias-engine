#!/usr/bin/env python3
"""
V33b 14-Factor IC (RankIC), Decay & Collinearity Auditor.
Evaluates the 14 direction-free OHLCV features used in the V33b Meta-Labeling Random Forest:
  - Full-sample Spearman RankIC vs trade return (profit_ratio)
  - Full-sample ROC-AUC vs binary win/loss
  - First-Half vs Second-Half RankIC decay check (detects factor decay / sign-flip)
  - High-collinearity pair warnings (|Spearman corr| >= 0.70)

Run inside freqtrade container:
    docker exec freqtrade-gate python3 /freqtrade/scripts/factor_ic_audit.py --markdown

Zero extra dependencies beyond Freqtrade container's built-in numpy/pandas/scipy/sklearn (BSD/MIT).
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train_meta_model import FEATURE_COLS, USER_DATA, build_dataset


def resolve_backtest_zip(zip_arg: str | None) -> Path:
    if zip_arg:
        return Path(zip_arg).resolve()
    res_dir = USER_DATA / "backtest_results"
    last_file = res_dir / ".last_result.json"
    if last_file.exists():
        meta = json.loads(last_file.read_text(encoding="utf-8"))
        cand = res_dir / str(meta.get("latest_backtest", ""))
        if cand.exists():
            return cand
    zips = sorted(res_dir.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not zips:
        raise FileNotFoundError(f"No backtest zip found in {res_dir}")
    return zips[0]


def load_trades_from_zip(zip_path: Path, strategy: str | None = None) -> Tuple[str, pd.DataFrame]:
    with zipfile.ZipFile(zip_path) as zf:
        jns = [n for n in zf.namelist() if n.endswith(".json") and not n.endswith("_config.json") and not n.endswith(".meta.json")]
        payload = json.loads(zf.read(jns[0]).decode("utf-8"))
    strats = payload.get("strategy", {})
    sname = strategy if (strategy and strategy in strats) else next(iter(strats.keys()))
    df = pd.DataFrame(strats[sname]["trades"])
    df["open_dt"] = pd.to_datetime(df["open_timestamp"], unit="ms", utc=True)
    df["close_dt"] = pd.to_datetime(df["close_timestamp"], unit="ms", utc=True)
    return sname, df.sort_values("open_dt").reset_index(drop=True)


def spearman_ic(x: pd.Series, y: pd.Series) -> float:
    valid = x.notna() & y.notna()
    if valid.sum() < 10:
        return 0.0
    xv = x[valid]
    yv = y[valid]
    if xv.nunique() < 2 or yv.nunique() < 2:
        return 0.0
    return float(xv.corr(yv, method="spearman"))


def main() -> int:
    parser = argparse.ArgumentParser(description="V33b 14-Factor IC & Decay Auditor")
    parser.add_argument("--zip", dest="zip_path", type=str, default=None, help="Backtest .zip path")
    parser.add_argument("--strategy", type=str, default="HumanBiasExecutionStrategy", help="Strategy name")
    parser.add_argument("--markdown", action="store_true", help="Output GitHub Markdown report")
    args = parser.parse_args()

    zp = resolve_backtest_zip(args.zip_path)
    sname, trades = load_trades_from_zip(zp, args.strategy)

    # Attach profit_ratio cleanly before building features
    ds = build_dataset(trades)
    swing = trades[~trades["enter_tag"].astype(str).str.startswith(("range_box_", "scalp_mr_"))].reset_index(drop=True)
    ds = ds.merge(swing[["open_dt", "profit_ratio", "profit_abs", "pair"]], on="open_dt", how="left").drop_duplicates(subset=["open_dt", "close_dt"]).reset_index(drop=True)

    n = len(ds)
    half = n // 2
    ds_h1 = ds.iloc[:half]
    ds_h2 = ds.iloc[half:]

    rows: List[Dict[str, Any]] = []
    for col in FEATURE_COLS:
        ic_all = spearman_ic(ds[col], ds["profit_ratio"])
        ic_h1 = spearman_ic(ds_h1[col], ds_h1["profit_ratio"])
        ic_h2 = spearman_ic(ds_h2[col], ds_h2["profit_ratio"])
        valid = ds[col].notna()
        try:
            auc_raw = roc_auc_score(ds.loc[valid, "y_win"], ds.loc[valid, col])
            auc_eff = max(auc_raw, 1.0 - auc_raw)
        except Exception:
            auc_eff = 0.50

        same_sign = (ic_h1 * ic_h2) > 0
        abs_ic = abs(ic_all)
        if abs_ic >= 0.10 and same_sign:
            status = "核心真因子（前后一致）"
        elif abs_ic >= 0.06 and same_sign:
            status = "稳健辅助因子"
        elif (not same_sign) and max(abs(ic_h1), abs(ic_h2)) >= 0.10:
            status = "衰减/符号反转警告"
        else:
            status = "弱信号/边缘噪声"

        rows.append(
            {
                "factor": col,
                "ic_all": ic_all,
                "ic_h1": ic_h1,
                "ic_h2": ic_h2,
                "auc": auc_eff,
                "same_sign": same_sign,
                "status": status,
            }
        )

    rows.sort(key=lambda r: abs(r["ic_all"]), reverse=True)

    # Collinearity check
    corr_mat = ds[FEATURE_COLS].corr(method="spearman")
    collinear_pairs: List[Tuple[str, str, float]] = []
    for i in range(len(FEATURE_COLS)):
        for j in range(i + 1, len(FEATURE_COLS)):
            cval = float(corr_mat.iloc[i, j])
            if abs(cval) >= 0.70:
                collinear_pairs.append((FEATURE_COLS[i], FEATURE_COLS[j], cval))
    collinear_pairs.sort(key=lambda x: abs(x[2]), reverse=True)

    print(f"### V33b 14 因子 IC / RankIC 衰减与共线性诊断报告")
    print(
        f"- **审计样本**：`{zp.name}` · `{sname}` | **SWING 样本数**：`{n}` 笔（前半 `{half}` 笔 vs 后半 `{n - half}` 笔）"
    )
    print("")
    print("#### 1. 单因子 RankIC（Spearman）与前后半程稳定性")
    print("| 因子名称 | 全样本 RankIC | 前半程 IC | 后半程 IC | 方向一致 | 区分度 AUC | 健康度诊断 |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: | :--- |")
    for r in rows:
        sign_str = "是" if r["same_sign"] else "否"
        print(
            f"| `{r['factor']}` | **`{r['ic_all']:+.3f}`** | `{r['ic_h1']:+.3f}` | `{r['ic_h2']:+.3f}` | "
            f"{sign_str} | `{r['auc']:.3f}` | {r['status']} |"
        )

    print("")
    print("#### 2. 高共线性冗余因子预警（`|Spearman Corr| >= 0.70`）")
    if collinear_pairs:
        print("| 因子 A | 因子 B | Spearman 相关系数 | 建议 |")
        print("| :--- | :--- | :---: | :--- |")
        for a, b, cv in collinear_pairs:
            print(f"| `{a}` | `{b}` | **`{cv:+.3f}`** | 高度共线，后续重训可考虑去冗余降维 |")
    else:
        print("- 无 `|Corr| >= 0.70` 的高共线因子对，特征空间正交度良好。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
