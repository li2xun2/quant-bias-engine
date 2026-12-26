import json
import logging
import os
import time as _time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd
import talib.abstract as ta
from pandas import DataFrame

try:
    import joblib
except Exception:
    joblib = None

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, informative

logger = logging.getLogger(__name__)

BIAS_FILE = Path("/freqtrade/user_data/bias.json")
SYNC_LOG_FILE = Path("/freqtrade/user_data/sync_events.json")
ML_MODEL_FILE = Path("/freqtrade/user_data/models/meta_rf_v33b.joblib")


class HumanBiasExecutionStrategy(IStrategy):
    """
    BTC + ETH + 黄金(XAU) 双体制自适应组合策略（主趋势长线 + 全天候箱体横盘）
    - 全局组合风控：三标的合计名义仓位严格不超过 _global.max_total_layers（默认 10 层）
    - 引擎 1【主趋势长线（优先）】：
        1) 通道 A（1.0 层）：4H 横盘筹码箱体 / EMA20&52 / 斐波那契 / MACD 多重共振 + 15m 滞涨/企稳
        2) 通道 B（0.5 层）：15m 强实体破位防踏空先遣小仓
        3) 止损/移动止盈：4H 结构前高/前低动态止损 + 顺势 >= 3.5% 保本 + 阶梯移动止盈
    - 引擎 2【全天候空仓横盘箱体（0.3 层小仓，不补仓）】：
        1) 四重箱体检测：1H ADX < 22 + 15m CHOP > 55 + 6H 振幅 0.6%~2.8% + 上下沿各至少测试 2 次
        2) 高出箱体上沿收阴做空、低出箱体下沿收阳做多
        3) 宽止损（-2.2%）+ 快止盈（回归箱体中轴 >= +0.4% 或 +0.9% 落袋）；若 1H ADX > 28 变盘且逆大势则自动撤退
    """

    INTERFACE_VERSION = 3
    can_short = True
    timeframe = "15m"
    startup_candle_count = 80

    stoploss = -0.85
    use_custom_stoploss = True

    position_adjustment_enable = True
    max_entry_position_adjustment = 4

    minimal_roi = {"0": 100}

    plot_config = {
        "main_plot": {
            "ema20": {"color": "#f0b90b"},
            "ema20_4h": {"color": "#58a6ff"},
            "ema52_4h": {"color": "#bc8cff"},
            "box_mid_4h": {"color": "#ffa657", "type": "line"},
            "range_high": {"color": "#8b949e", "type": "line"},
            "range_low": {"color": "#8b949e", "type": "line"},
            "struct_sl_short": {"color": "#f85149", "type": "line"},
            "struct_sl_long": {"color": "#3fb950", "type": "line"},
        },
        "subplots": {
            "4H MACD": {
                "macd_4h": {"color": "#58a6ff"},
                "macdsignal_4h": {"color": "#ffa657"},
                "macdhist_4h": {"color": "#8b949e", "type": "bar"},
            },
            "Regime (ADX / CHOP)": {
                "adx_1h": {"color": "#f85149"},
                "chop": {"color": "#3fb950"},
            },
        },
    }

    _bias_cache: Dict[str, Any] = {}
    _bias_mtime: float = 0.0
    _ratio_cache: Optional[pd.DataFrame] = None
    _equity_ath: float = 0.0
    _dd_throttled: bool = False
    _ath_loaded: bool = False
    _ml_bundle: Optional[Dict[str, Any]] = None
    _ml_mtime: float = 0.0
    _btc_sl_long_ts: Optional[datetime] = None
    _btc_sl_short_ts: Optional[datetime] = None
    _sync_ex: Any = None
    _sync_last_ts: float = 0.0
    _missing_pos_strikes: Dict[int, int] = {}

    def _get_sync_exchange(self):
        """V47: 实盘专用懒加载 Gate CCXT 客户端（回测/模拟盘永不初始化）。"""
        if self._sync_ex is not None:
            return self._sync_ex
        import ccxt

        ex_cfg = (self.config or {}).get("exchange", {})
        api_key = os.environ.get("FREQTRADE__EXCHANGE__KEY") or ex_cfg.get("key") or ""
        secret = os.environ.get("FREQTRADE__EXCHANGE__SECRET") or ex_cfg.get("secret") or ""
        if not api_key or not secret:
            return None
        self._sync_ex = ccxt.gate(
            {
                "apiKey": api_key,
                "secret": secret,
                "enableRateLimit": True,
                "timeout": 15000,
                "options": {"defaultType": "swap", "fetchMarkets": ["swap"]},
            }
        )
        return self._sync_ex

    def _append_sync_event(self, level: str, title: str, detail: str) -> None:
        try:
            items = []
            if SYNC_LOG_FILE.exists():
                raw = json.loads(SYNC_LOG_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    items = raw
            items.insert(
                0,
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "level": level,
                    "title": title,
                    "detail": detail,
                },
            )
            SYNC_LOG_FILE.write_text(json.dumps(items[:80], ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def bot_loop_start(self, current_time: datetime, **kwargs) -> None:
        """
        V47 实盘双自愈守护（每 60 秒执行一次，回测与 dry_run 完全跳过）：
        1) 自动清理 Gate 交易所 `auto_cancelled` 幽灵止损单，防止 Freqtrade 陷入 AUTO_ORDER_NOT_FOUND 死循环；
        2) 自动检测用户在 Gate App 手动平仓/止盈/止损（连续 2 次=120s 确认交易所 0 持仓防抖）：
           自动撤销残留止损触发单 -> 拉取真实成交均价精准结单（manual_gate_app_sync）-> 刷新钱包余额 -> 立即释放槽位恢复原策略运行。
        """
        if self._is_backtest() or bool((self.config or {}).get("dry_run", False)):
            return
        now_mono = _time.monotonic()
        if now_mono - self._sync_last_ts < 60.0:
            return
        self._sync_last_ts = now_mono

        try:
            open_trades = Trade.get_open_trades()
        except Exception:
            return
        if not open_trades:
            self._missing_pos_strikes.clear()
            return

        # 1) 自愈 Gate `auto_cancelled` 幽灵止损单
        healed = 0
        try:
            for t in open_trades:
                for o in list(t.orders or []):
                    if o.ft_is_open and str(o.status or "").lower() == "auto_cancelled":
                        o.status = "canceled"
                        o.ft_is_open = False
                        healed += 1
                        logger.warning(
                            f"[V47-SelfHeal] Cleared Gate auto_cancelled ghost order "
                            f"{o.order_id} for Trade #{t.id} ({t.pair})"
                        )
            if healed:
                Trade.commit()
        except Exception as e:
            logger.warning(f"[V47-SelfHeal] Ghost order cleanup skipped: {e}")

        # 2) 检测交易所外部手动平仓（需连续 2 次确认 0 持仓，彻底杜绝网络抖动误判）
        try:
            ex = self._get_sync_exchange()
            if ex is None:
                return
            positions = ex.fetch_positions()
            if not isinstance(positions, list):
                return
        except Exception as e:
            logger.warning(f"[V47-Sync] fetch_positions failed (skipping strike): {e}")
            return

        live_pos_keys = set()
        for p in positions:
            try:
                contracts = abs(float(p.get("contracts") or 0.0))
                if contracts > 0:
                    side_str = str(p.get("side") or "").lower()
                    live_pos_keys.add((str(p.get("symbol") or ""), side_str))
            except Exception:
                continue

        now_utc = datetime.now(timezone.utc)
        closed_any = False
        active_ids = {t.id for t in open_trades}
        for tid in list(self._missing_pos_strikes.keys()):
            if tid not in active_ids:
                self._missing_pos_strikes.pop(tid, None)

        for t in open_trades:
            try:
                if t.open_date_utc is None:
                    continue
                open_utc = t.open_date_utc if t.open_date_utc.tzinfo else t.open_date_utc.replace(tzinfo=timezone.utc)
                if (now_utc - open_utc).total_seconds() < 90.0:
                    continue
                # 若仍有未成交入场挂单，跳过
                has_open_entry = any(
                    o.ft_is_open and o.ft_order_side == t.entry_side for o in (t.orders or [])
                )
                if has_open_entry:
                    continue

                expected_side = "short" if t.is_short else "long"
                if (t.pair, expected_side) in live_pos_keys:
                    self._missing_pos_strikes.pop(t.id, None)
                    continue

                strikes = self._missing_pos_strikes.get(t.id, 0) + 1
                self._missing_pos_strikes[t.id] = strikes
                logger.info(
                    f"[V47-Sync] Trade #{t.id} ({t.pair} {expected_side}) absent on Gate "
                    f"(strike {strikes}/2)"
                )
                if strikes < 2:
                    continue

                # 连续 2 次确认已在交易所平仓 -> 撤销残留止损触发单
                try:
                    for trig in ex.fetch_open_orders(t.pair, params={"trigger": True}):
                        try:
                            ex.cancel_order(trig["id"], t.pair, params={"trigger": True})
                        except Exception:
                            pass
                    for oo in ex.fetch_open_orders(t.pair):
                        try:
                            ex.cancel_order(oo["id"], t.pair)
                        except Exception:
                            pass
                except Exception as e:
                    logger.warning(f"[V47-Sync] Orphan order cancel warning for {t.pair}: {e}")

                # 拉取真实外部平仓成交均价与时间
                close_rate = None
                close_dt = now_utc.replace(tzinfo=None)
                try:
                    since_ms = int(open_utc.timestamp() * 1000)
                    my_trades = ex.fetch_my_trades(t.pair, since=since_ms, limit=30)
                    exit_side = "buy" if t.is_short else "sell"
                    exit_fills = [
                        mt
                        for mt in my_trades
                        if str(mt.get("side") or "").lower() == exit_side
                        and float(mt.get("amount") or 0) > 0
                        and float(mt.get("price") or 0) > 0
                    ]
                    if exit_fills:
                        # 取最近一次集中平仓（最后成交前 5 分钟内的同向平仓成交）
                        last_ts = max(int(mt.get("timestamp") or 0) for mt in exit_fills)
                        recent_fills = [
                            mt for mt in exit_fills if last_ts - int(mt.get("timestamp") or 0) <= 300_000
                        ]
                        tot_amt = sum(float(mt["amount"]) for mt in recent_fills)
                        if tot_amt > 0:
                            close_rate = (
                                sum(float(mt["amount"]) * float(mt["price"]) for mt in recent_fills) / tot_amt
                            )
                        if last_ts > 0:
                            close_dt = datetime.fromtimestamp(last_ts / 1000.0, tz=timezone.utc).replace(tzinfo=None)
                except Exception as e:
                    logger.warning(f"[V47-Sync] fetch_my_trades fallback for {t.pair}: {e}")

                if close_rate is None or close_rate <= 0:
                    try:
                        ticker = ex.fetch_ticker(t.pair)
                        close_rate = float(ticker.get("last") or t.open_rate)
                    except Exception:
                        close_rate = float(t.open_rate)

                # 关闭残留 DB 订单并精准结单
                for o in list(t.orders or []):
                    if o.ft_is_open:
                        o.status = "canceled"
                        o.ft_is_open = False

                prof = t.calculate_profit(close_rate)
                t.close_rate = float(close_rate)
                t.close_date = close_dt
                t.is_open = False
                t.exit_reason = "manual_gate_app_sync"
                t.exit_order_status = "closed"
                t.close_profit = float(prof.total_profit_ratio)
                t.close_profit_abs = float(prof.total_profit)
                t.realized_profit = float(prof.total_profit)
                self._missing_pos_strikes.pop(t.id, None)
                closed_any = True

                rate_str = f"{close_rate:.2f}" if close_rate >= 10 else f"{close_rate:.4f}"
                msg = (
                    f"Trade #{t.id} {t.pair} ({'空' if t.is_short else '多'}) 已在 Gate 手动平仓 "
                    f"@ {rate_str}，自动结单 PnL={prof.total_profit:+.2f} USDT，槽位已释放"
                )
                logger.warning(f"[V47-Sync] {msg}")
                self._append_sync_event("info", f"自动同步外部平仓 · {t.pair.split('/')[0]}", msg)
            except Exception as e:
                logger.warning(f"[V47-Sync] Reconcile error on Trade #{t.id}: {e}")

        if closed_any:
            try:
                Trade.commit()
                if self.wallets:
                    self.wallets.update()
            except Exception as e:
                logger.warning(f"[V47-Sync] Commit/wallet update warning: {e}")

    def _load_bias_map(self) -> Dict[str, Any]:
        if not BIAS_FILE.exists():
            return {}
        try:
            mtime = BIAS_FILE.stat().st_mtime
            if mtime != self._bias_mtime:
                self._bias_cache = json.loads(BIAS_FILE.read_text(encoding="utf-8"))
                self._bias_mtime = mtime
        except Exception:
            pass
        return self._bias_cache

    def _get_global_max_layers(self) -> float:
        if self._is_backtest():
            return 10.0
        g = self._load_bias_map().get("_global", {})
        return max(1.0, min(float(g.get("max_total_layers", 10.0)), 10.0))

    def _get_pair_config(self, pair: str) -> Dict[str, Any]:
        cfg = self._load_bias_map().get(pair, {})
        if isinstance(cfg, str):
            return {"bias": cfg.upper(), "mode": "SWING", "initial_layers": 1.0, "add_layers": 0.5, "max_layers": 3.5}
        mode = str(cfg.get("mode", "SWING")).upper()
        if mode not in ("SWING", "SCALP", "AUTO"):
            mode = "SWING"
        manual_sl = cfg.get("manual_sl")
        try:
            manual_sl = float(manual_sl) if manual_sl is not None and float(manual_sl) > 0 else None
        except Exception:
            manual_sl = None
        manual_tp = cfg.get("manual_tp")
        try:
            manual_tp = float(manual_tp) if manual_tp is not None and float(manual_tp) > 0 else None
        except Exception:
            manual_tp = None
        fixed_notional = cfg.get("fixed_notional_usdt")
        try:
            fixed_notional = float(fixed_notional) if fixed_notional is not None and float(fixed_notional) > 0 else None
        except Exception:
            fixed_notional = None
        return {
            "bias": str(cfg.get("bias", "NEUTRAL")).upper(),
            "mode": mode,
            "initial_layers": max(0.5, min(float(cfg.get("initial_layers", 1.0)), 10.0)),
            "add_layers": max(0.5, min(float(cfg.get("add_layers", 0.5)), 5.0)),
            "max_layers": max(1.0, min(float(cfg.get("max_layers", 3.5)), 10.0)),
            "manual_sl": manual_sl,
            "manual_tp": manual_tp,
            "tp_auto_neutral": bool(cfg.get("tp_auto_neutral", True)),
            "fixed_layers": bool(cfg.get("fixed_layers", False)),
            "fixed_notional_usdt": fixed_notional,
            "pyramid_enable": bool(cfg.get("pyramid_enable", False)),
            "pyramid_trigger_pct": max(0.015, float(cfg.get("pyramid_trigger_pct", 0.030))),
            "pyramid_add_notional": max(50.0, float(cfg.get("pyramid_add_notional", 300.0))),
            "pyramid_max_notional": max(100.0, float(cfg.get("pyramid_max_notional", 900.0))),
        }

    def _is_backtest(self) -> bool:
        return bool(self.dp and self.dp.runmode.value in ("backtest", "hyperopt"))

    def _get_account_equity(self) -> float:
        if self.wallets:
            total = self.wallets.get_total_stake_amount()
            if total and total > 0:
                return float(total)
        return 100.0

    def _get_portfolio_used_layers(self) -> float:
        equity = self._get_account_equity()
        try:
            open_trades = Trade.get_open_trades()
        except Exception:
            return 0.0
        total_notional = sum(float(t.stake_amount) * float(t.leverage or 1.0) for t in open_trades)
        return total_notional / equity

    def leverage(
        self,
        pair: str,
        current_time: datetime,
        current_rate: float,
        proposed_leverage: float,
        max_leverage: float,
        entry_tag: Optional[str],
        side: str,
        **kwargs,
    ) -> float:
        target = self._get_global_max_layers()
        return max(3.0, min(target, 10.0, max_leverage))

    def confirm_trade_entry(
        self,
        pair: str,
        order_type: str,
        amount: float,
        rate: float,
        time_in_force: str,
        current_time: datetime,
        entry_tag: Optional[str],
        side: str,
        **kwargs,
    ) -> bool:
        # V47b: 实盘人机协同防原位重开冷却锁
        # 若该币种刚被用户在 Gate App 或面板手动平仓/止盈（manual_gate_app_sync / force_exit），
        # 同方向强制冷却 2 小时，必须等待新结构/新反抽后再按逻辑进场（反方向不限制）。
        if not self._is_backtest():
            try:
                closed = Trade.get_trades_proxy(pair=pair, is_open=False)
                if closed:
                    last_tr = max(closed, key=lambda x: x.id)
                    reason = str(last_tr.exit_reason or "").lower()
                    same_dir = bool(last_tr.is_short) == (str(side).lower() == "short")
                    if (
                        reason in ("manual_gate_app_sync", "force_exit", "manual_tp_target")
                        and same_dir
                        and last_tr.close_date_utc is not None
                    ):
                        close_utc = (
                            last_tr.close_date_utc
                            if last_tr.close_date_utc.tzinfo
                            else last_tr.close_date_utc.replace(tzinfo=timezone.utc)
                        )
                        now_utc = (
                            current_time
                            if current_time.tzinfo
                            else current_time.replace(tzinfo=timezone.utc)
                        )
                        elapsed = now_utc - close_utc
                        if timedelta(0) <= elapsed < timedelta(hours=2):
                            remain_min = int((timedelta(hours=2) - elapsed).total_seconds() // 60)
                            logger.info(
                                f"[V47b-Cooldown] {pair} ({side}) 刚手动平仓，同向冷却剩余 {remain_min}m，暂不原位重开"
                            )
                            return False
            except Exception as e:
                logger.warning(f"[V47b-Cooldown] check skipped for {pair}: {e}")

        equity = self._get_account_equity()
        new_layers = (amount * rate) / equity
        used_layers = self._get_portfolio_used_layers()
        return (used_layers + new_layers) <= (self._get_global_max_layers() + 0.05)

    def _get_eth_btc_tilt(self, pair: str, side: str, current_time: datetime) -> float:
        """
        V11：基于 ETH/BTC 4H 合成汇率的相对强弱动态配权（严格无未来函数）
        - 做空时：若 ETH/BTC < 4H EMA20（ETH 弱势），空 ETH 权重 1.25x、空 BTC 0.75x；反之亦然
        - 做多时：镜像反转（买强不买弱）
        """
        if pair not in ("BTC/USDT:USDT", "ETH/USDT:USDT") or not self.dp:
            return 1.0

        df = self._ratio_cache if self._is_backtest() else None
        if df is None:
            df_btc = self.dp.get_pair_dataframe("BTC/USDT:USDT", "4h")
            df_eth = self.dp.get_pair_dataframe("ETH/USDT:USDT", "4h")
            if df_btc is None or df_eth is None or len(df_btc) < 25 or len(df_eth) < 25:
                return 1.0
            merged = df_eth[["date", "close"]].merge(
                df_btc[["date", "close"]], on="date", suffixes=("_eth", "_btc")
            )
            if len(merged) < 25:
                return 1.0
            merged["ratio"] = merged["close_eth"] / merged["close_btc"].replace(0, 1e-9)
            merged["ema20"] = ta.EMA(merged["ratio"], timeperiod=20)
            merged["eth_weaker"] = (merged["ratio"] < merged["ema20"]).shift(1)
            df = merged
            if self._is_backtest():
                self._ratio_cache = df

        ts = pd.Timestamp(current_time)
        if df["date"].dt.tz is not None and ts.tzinfo is None:
            ts = ts.tz_localize(df["date"].dt.tz)
        sub = df[df["date"] <= ts]
        if len(sub) == 0 or pd.isna(sub["eth_weaker"].iloc[-1]):
            return 1.0

        eth_weaker = bool(sub["eth_weaker"].iloc[-1])
        if side == "short":
            return (1.25 if eth_weaker else 0.75) if pair == "ETH/USDT:USDT" else (0.75 if eth_weaker else 1.25)
        else:
            return (0.75 if eth_weaker else 1.25) if pair == "ETH/USDT:USDT" else (1.25 if eth_weaker else 0.75)

    def custom_stake_amount(
        self,
        pair: str,
        current_time: datetime,
        current_rate: float,
        proposed_stake: float,
        min_stake: Optional[float],
        max_stake: float,
        leverage: float,
        entry_tag: Optional[str],
        side: str,
        **kwargs,
    ) -> float:
        # 手动强制开单（如测试 0.1 层）时，严格尊重调用方指定的 proposed_stake
        if entry_tag == "force_entry" and proposed_stake and proposed_stake > 0:
            stake = float(proposed_stake)
            if min_stake:
                stake = max(stake, min_stake)
            return min(stake, max_stake)

        is_mstr = pair.startswith("MSTR")
        pair_cfg = {} if self._is_backtest() else self._get_pair_config(pair)
        if self._is_backtest():
            base_layers = 0.5 if is_mstr else 1.0
        else:
            # V48b 实盘人工指定固定名义仓位（如首仓 300U 名义）：跳过全部防御缩仓连乘，严格按设定金额实打实下单
            fixed_notional = pair_cfg.get("fixed_notional_usdt")
            if (
                fixed_notional is not None
                and fixed_notional > 0
                and not (entry_tag and entry_tag.startswith(("range_box_", "scalp_mr_")))
            ):
                stake = float(fixed_notional) / max(float(leverage or 10.0), 1.0)
                if min_stake:
                    stake = max(stake, min_stake)
                return min(stake, max_stake)
            base_layers = pair_cfg["initial_layers"]

        if entry_tag and entry_tag.startswith("range_box_"):
            # 全天候箱体横盘单：固定 0.3 层小仓位
            desired_layers = 0.3
        elif entry_tag and entry_tag.startswith("scalp_mr_"):
            # V30 短线均值回归（SCALP）引擎：固定轻仓（常规 0.5 层，高 Beta MSTR 0.3 层）
            desired_layers = 0.3 if is_mstr else min(base_layers, 0.5)
        elif entry_tag and entry_tag.startswith("scout_"):
            # 防踏空破位先遣单：常规 0.5 层，高 Beta 标的(MSTR)降为 0.3 层（fixed_layers 开启时按设定满额）
            desired_layers = base_layers if pair_cfg.get("fixed_layers") else (0.3 if is_mstr else 0.5)
        else:
            desired_layers = base_layers

        # V11~V43a 防御缩仓与动态配权（fixed_layers=True 时跳过连乘打折，按人工设定层数实打实执行）
        if (not pair_cfg.get("fixed_layers")) and not (entry_tag and entry_tag.startswith("range_box_")):
            desired_layers *= self._get_eth_btc_tilt(pair, side, current_time)
            # V15d：带 1.5x 死区的极端波动风暴熔断缩层（绝不放大杠杆，仅在 >1.5x 10日波动中位数时平滑降仓至 0.55x）
            desired_layers *= self._get_volatility_storm_scale(pair, current_time)
            # V24a：净值曲线回撤减速器（距高水位回撤 >= 10% 降速至 0.60x，修复至 <= 5% 恢复满仓）
            desired_layers *= self._get_dd_throttle_scale()
            # V33b：轻量级随机森林元标签防御性缩仓（仅作用于主趋势 SWING 单，绝不放大杠杆，弱信号缩至 0.50x）
            if not (entry_tag and entry_tag.startswith("scalp_mr_")):
                desired_layers *= self._get_ml_meta_scale(pair, side, entry_tag, current_time)
                # V42b：3 日线宏观战略逆风缩仓（顺 3D Log-EMA20 满仓 1.0x，逆 3D 缩仓 0.60x，不拦单）
                desired_layers *= self._get_macro_3d_scale(pair, side, current_time)
                # V43a：1D 压力/支撑墙性价比倾斜（贴近 1D Log-EMA20 [-3.5%, +1.5%] 撞墙狙击区 1.20x，远离 >12% 追单缩仓 0.80x）
                desired_layers *= self._get_wall_proximity_scale(pair, side, current_time)

        if not self._is_backtest():
            pair_max_layers = self._get_pair_config(pair)["max_layers"]
            desired_layers = min(desired_layers, pair_max_layers)

        remaining_layers = max(0.0, self._get_global_max_layers() - self._get_portfolio_used_layers())
        layers = min(desired_layers, remaining_layers)
        if layers < 0.15:
            return 0.0

        equity = self._get_account_equity()
        stake = equity * (layers / leverage)
        if min_stake:
            stake = max(stake, min_stake)
        return min(stake, max_stake)

    def _get_dd_throttle_scale(self) -> float:
        """
        V24a 净值曲线回撤减速器（组合级相关性风控）：
        实盘持久化高水位至 user_data/equity_ath.json（重启不丢失），
        当净值距高水位回撤 >= 10% 时自动降速至 0.60x，修复至 <= 5% 恢复 1.0x 满仓。
        """
        equity = self._get_account_equity()
        ath_file = BIAS_FILE.parent / "equity_ath.json"

        if (not self._is_backtest()) and (not self._ath_loaded):
            self._ath_loaded = True
            if ath_file.exists():
                try:
                    saved = json.loads(ath_file.read_text(encoding="utf-8"))
                    self._equity_ath = float(saved.get("equity_ath", 0.0))
                    self._dd_throttled = bool(saved.get("throttled", False))
                except Exception:
                    pass

        changed = False
        if equity > self._equity_ath:
            self._equity_ath = equity
            changed = True

        if self._equity_ath > 0:
            dd = (self._equity_ath - equity) / self._equity_ath
            if dd >= 0.10 and not self._dd_throttled:
                self._dd_throttled = True
                changed = True
            elif dd <= 0.05 and self._dd_throttled:
                self._dd_throttled = False
                changed = True

        if changed and (not self._is_backtest()):
            try:
                ath_file.write_text(
                    json.dumps({"equity_ath": round(self._equity_ath, 4), "throttled": self._dd_throttled}),
                    encoding="utf-8",
                )
            except Exception:
                pass

        return 0.60 if self._dd_throttled else 1.0

    def _get_volatility_storm_scale(self, pair: str, current_time: datetime) -> float:
        """
        V15d 极端波动风暴熔断缩层（零固定阈值、跨资产自适应、严格无未来函数）：
        仅当标的 4H ATR% 超过自身过去 10 天（60 根 4H）中位数的 1.5 倍时，
        才平滑缩减开仓层数（最低 0.55x）；正常趋势加速期（<= 1.5x）保持 1.0x 满层。
        """
        if not self.dp:
            return 1.0
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if df is None or len(df) == 0 or "atr_pct_4h" not in df.columns:
            return 1.0

        ts = pd.Timestamp(current_time)
        if df["date"].dt.tz is not None and ts.tzinfo is None:
            ts = ts.tz_localize(df["date"].dt.tz)
        sub = df[df["date"] <= ts]
        if len(sub) == 0:
            return 1.0

        atr_pct = sub["atr_pct_4h"].iloc[-1]
        med = sub["atr_pct_med_4h"].iloc[-1]
        if pd.isna(atr_pct) or pd.isna(med) or float(atr_pct) <= 1e-6 or float(med) <= 1e-6:
            return 1.0

        deadzone = 1.5
        ratio = float(atr_pct) / float(med)
        if ratio <= deadzone:
            return 1.0
        return max(0.55, deadzone / ratio)

    def _load_ml_bundle(self) -> Optional[Dict[str, Any]]:
        """热加载 V33b 轻量级随机森林元标签模型（按 mtime 自动重载，缺失或禁用时静默返回 None）。"""
        if os.environ.get("V33_DISABLE_ML") == "1" or joblib is None or not ML_MODEL_FILE.exists():
            return None
        try:
            mtime = ML_MODEL_FILE.stat().st_mtime
            if self._ml_bundle is None or mtime != self._ml_mtime:
                self._ml_bundle = joblib.load(ML_MODEL_FILE)
                self._ml_mtime = mtime
            return self._ml_bundle
        except Exception:
            return None

    def _get_ml_meta_scale(self, pair: str, side: str, entry_tag: Optional[str], current_time: datetime) -> float:
        """
        V33b 防御性元标签缩仓器（毫秒级纯 CPU 推理，绝不放大杠杆）：
        - 仅对主趋势 SWING 单生效，去方向特征（纯多周期市场结构打分）
        - 预测胜率 p >= base_p：保持 1.00x 满层
        - 预测胜率 p <  base_p：平滑缩仓至 max(0.50, p / base_p)
        - 模型缺失、特征缺失或任何异常：无缝兜底返回 1.00x（退回原版 V25a）
        """
        bundle = self._load_ml_bundle()
        if not bundle or not self.dp:
            return 1.0
        try:
            df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
            if df is None or len(df) == 0:
                return 1.0

            ts = pd.Timestamp(current_time)
            if df["date"].dt.tz is not None and ts.tzinfo is None:
                ts = ts.tz_localize(df["date"].dt.tz)
            sub = df[df["date"] < ts] if self._is_backtest() else df[df["date"] <= ts]
            if len(sub) == 0:
                sub = df[df["date"] <= ts]
            if len(sub) == 0:
                return 1.0

            r = sub.iloc[-1]
            sgn = -1.0 if side == "short" else 1.0
            log_c = float(np.log(max(float(r["close"]), 1e-9)))
            log_e20_15m = float(np.log(max(float(r["ema20"]), 1e-9)))
            log_e20_4h = float(np.log(max(float(r["ema20_4h"]), 1e-9)))
            log_e52_4h = float(np.log(max(float(r["ema52_4h"]), 1e-9)))
            atr_pct = float(r["atr_pct_4h"])
            atr_med = float(r["atr_pct_med_4h"])

            feat_map = {
                "is_scout": 1.0 if (entry_tag and entry_tag.startswith("scout_")) else 0.0,
                "log_ema_spread_4h": (log_e20_4h - log_e52_4h) * sgn,
                "log_ema_slope_4h": float(r["log_ema20_slope_4h"]) * sgn,
                "dist_ema20_15m": (log_c - log_e20_15m) * sgn,
                "dist_ema20_4h": (log_c - log_e20_4h) * sgn,
                "atr_ratio_4h": atr_pct / (atr_med + 1e-9),
                "adx_1h": float(r["adx_1h"]),
                "adx_4h": float(r["adx_4h"]),
                "rsi_15m_s": (float(r["rsi"]) - 50.0) * sgn,
                "rsi_4h_s": (float(r["rsi_4h"]) - 50.0) * sgn,
                "macd_hist_4h_s": float(r["macdhist_4h"]) * sgn,
                "macd_hist_12h_s": float(r["macdhist_12h_4h"]) * sgn,
                "vol_ratio_15m": float(r["vol_ratio"]),
                "body_ratio_15m": float(r["body_ratio"]),
            }
            cols = bundle["feature_cols"]
            vals = [feat_map[c] for c in cols]
            if any(pd.isna(v) or not np.isfinite(v) for v in vals):
                return 1.0

            x_df = pd.DataFrame([vals], columns=cols)
            p = float(bundle["model"].predict_proba(x_df)[0, 1])
            base_p = max(float(bundle.get("base_win_rate", 0.30)), 0.15)
            return 1.0 if p >= base_p else max(0.50, p / base_p)
        except Exception:
            return 1.0

    @informative("1d")
    def populate_indicators_1d(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # V25a：对数坐标 EMA（满足 1/P 反转对称性）
        log_c = np.log(dataframe["close"].clip(lower=1e-9))
        dataframe["ema20"] = np.exp(ta.EMA(log_c, timeperiod=20))
        # V42b：3 日线 Log-EMA20（等价 60 日对数均线，用于宏观逆风缩仓 0.60x）
        tp_3d = min(60, max(20, len(dataframe) - 5))
        dataframe["ema60"] = np.exp(ta.EMA(log_c, timeperiod=tp_3d))
        return dataframe

    def _get_macro_3d_scale(self, pair: str, side: str, current_time: datetime) -> float:
        """V42b: 顺 3 日线 Log-EMA20 满仓 1.0x，逆 3 日线自动缩仓 0.60x（严格无未来函数）。"""
        if not self.dp:
            return 1.0
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if df is None or len(df) == 0 or "ema60_1d" not in df.columns or "close_1d" not in df.columns:
            return 1.0
        ts = pd.Timestamp(current_time)
        if df["date"].dt.tz is not None and ts.tzinfo is None:
            ts = ts.tz_localize(df["date"].dt.tz)
        sub = df[df["date"] <= ts]
        if len(sub) == 0:
            return 1.0
        last = sub.iloc[-1]
        c_1d = last.get("close_1d")
        e60_1d = last.get("ema60_1d")
        if pd.isna(c_1d) or pd.isna(e60_1d) or float(e60_1d) <= 0:
            return 1.0
        is_3d_bull = float(c_1d) > float(e60_1d)
        aligned = (not is_3d_bull) if side == "short" else is_3d_bull
        return 1.0 if aligned else 0.60

    def _get_wall_proximity_scale(self, pair: str, side: str, current_time: datetime) -> float:
        """
        V43a 1D 压力/支撑墙性价比倾斜（严格无未来函数）：
        - 做空时价格贴近 1D Log-EMA20（[-3.5%, +1.5%] 撞墙黄金区，止损极近）倾斜 1.20x；
        - 远离 1D Log-EMA20 超过 12%（半山腰追单）自动缩仓至 0.80x；多头完全对称。
        """
        if not self.dp:
            return 1.0
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if df is None or len(df) == 0 or "ema20_1d" not in df.columns:
            return 1.0
        ts = pd.Timestamp(current_time)
        if df["date"].dt.tz is not None and ts.tzinfo is None:
            ts = ts.tz_localize(df["date"].dt.tz)
        sub = df[df["date"] <= ts]
        if len(sub) == 0:
            return 1.0
        last = sub.iloc[-1]
        e20_1d = last.get("ema20_1d")
        c = float(last.get("close", 0.0))
        if pd.isna(e20_1d) or float(e20_1d) <= 0 or c <= 0:
            return 1.0
        dist = (c / float(e20_1d)) - 1.0
        if side == "short":
            if -0.035 <= dist <= 0.015:
                return 1.20
            if dist < -0.120:
                return 0.80
        else:
            if -0.015 <= dist <= 0.035:
                return 1.20
            if dist > 0.120:
                return 0.80
        return 1.0

    @informative("4h")
    def populate_indicators_4h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        log_c = np.log(dataframe["close"].clip(lower=1e-9))
        log_e20 = pd.Series(ta.EMA(log_c, timeperiod=20), index=dataframe.index)
        dataframe["ema20"] = np.exp(log_e20)
        dataframe["ema52"] = np.exp(ta.EMA(log_c, timeperiod=52))
        dataframe["log_ema20_slope"] = log_e20 - log_e20.shift(3)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        # V15d：4H 标准化波动率及其 10 天滚动中位数（严格 shift(1) 防未来函数）
        atr_pct = dataframe["atr"] / dataframe["close"].replace(0, 1e-9)
        dataframe["atr_pct"] = atr_pct.shift(1)
        dataframe["atr_pct_med"] = atr_pct.rolling(60, min_periods=20).median().shift(1)

        m, ms, mh = ta.MACD(log_c, fastperiod=12, slowperiod=26, signalperiod=9)
        dataframe["macd"] = m
        dataframe["macdsignal"] = ms
        dataframe["macdhist"] = mh

        dataframe["swing_high"] = dataframe["high"].rolling(10).max()
        dataframe["swing_low"] = dataframe["low"].rolling(10).min()
        # V23：牛市慢涨急跌专属宽结构低点（14 根 4H = 56h）
        dataframe["swing_low_bull"] = dataframe["low"].rolling(14).min()

        hi4 = dataframe["high"].rolling(4).max()
        lo4 = dataframe["low"].rolling(4).min()
        is_box = (hi4 - lo4) <= (dataframe["atr"] * 2.6)

        dataframe["box_high"] = np.where(is_box, hi4, np.nan)
        dataframe["box_low"] = np.where(is_box, lo4, np.nan)
        dataframe["box_mid"] = np.where(is_box, (hi4 + lo4) / 2.0, np.nan)

        # V12：由 4H K线内部合成标准 12H K线计算 12H MACD（100% 兼容不支持原生 12h 的 Gate 合约）
        df_12h = (
            dataframe[["date", "close"]]
            .set_index("date")
            .resample("12h")
            .last()
            .dropna()
        )
        if len(df_12h) >= 35:
            log_c12 = np.log(df_12h["close"].clip(lower=1e-9))
            _, _, h12_arr = ta.MACD(log_c12, fastperiod=12, slowperiod=26, signalperiod=9)
            h12 = pd.Series(h12_arr, index=df_12h.index)
            df_12h["bear_exhaust_12h"] = (h12 < 0) & (h12 > h12.shift(1)) & (h12.shift(1) > h12.shift(2))
            df_12h["bull_exhaust_12h"] = (h12 > 0) & (h12 < h12.shift(1)) & (h12.shift(1) < h12.shift(2))
            # 严格 shift(1) 仅使用已完全收盘的 12H 柱体，防未来函数
            df_12h["bear_exhaust_12h"] = df_12h["bear_exhaust_12h"].shift(1).fillna(False)
            df_12h["bull_exhaust_12h"] = df_12h["bull_exhaust_12h"].shift(1).fillna(False)
            df_12h["macdhist_12h"] = h12.shift(1)
            aligned = df_12h[["bear_exhaust_12h", "bull_exhaust_12h", "macdhist_12h"]].reindex(
                dataframe["date"], method="ffill"
            )
            dataframe["bear_exhaust_12h"] = aligned["bear_exhaust_12h"].fillna(False).values
            dataframe["bull_exhaust_12h"] = aligned["bull_exhaust_12h"].fillna(False).values
            dataframe["macdhist_12h"] = aligned["macdhist_12h"].values
        else:
            dataframe["bear_exhaust_12h"] = False
            dataframe["bull_exhaust_12h"] = False
            dataframe["macdhist_12h"] = np.nan

        dataframe["box_high"] = dataframe["box_high"].ffill().shift(1)
        dataframe["box_low"] = dataframe["box_low"].ffill().shift(1)
        dataframe["box_mid"] = dataframe["box_mid"].ffill().shift(1)
        return dataframe

    @informative("1h")
    def populate_indicators_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        log_c = np.log(dataframe["close"].clip(lower=1e-9))
        dataframe["ema20"] = np.exp(ta.EMA(log_c, timeperiod=20))
        # 1H ADX：用于区分单边趋势市（> 25）与横盘震荡市（< 22）
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        log_c = np.log(dataframe["close"].clip(lower=1e-9))
        dataframe["ema20"] = np.exp(ta.EMA(log_c, timeperiod=20))
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        bollinger = ta.BBANDS(dataframe, timeperiod=20, nbdevup=2.0, nbdevdn=2.0)
        dataframe["bb_lower"] = bollinger["lowerband"]
        dataframe["bb_upper"] = bollinger["upperband"]
        # V30 短线均值回归引擎（SCALP）专用 2.5σ 极端布林带
        bb25 = ta.BBANDS(dataframe, timeperiod=20, nbdevup=2.5, nbdevdn=2.5)
        dataframe["bb_upper_25"] = bb25["upperband"]
        dataframe["bb_lower_25"] = bb25["lowerband"]

        # 4H 结构止损线 & V25a 对数坐标斐波那契（反转对称严格不变）
        dataframe["struct_sl_short"] = dataframe["swing_high_4h"] * 1.003
        dataframe["struct_sl_long"] = dataframe["swing_low_4h"] * 0.997
        dataframe["struct_sl_long_bull"] = dataframe["swing_low_bull_4h"] * 0.997

        log_hi = np.log(dataframe["swing_high_4h"].clip(lower=1e-9))
        log_lo = np.log(dataframe["swing_low_4h"].clip(lower=1e-9))
        log_span = (log_hi - log_lo).clip(lower=1e-9)
        dataframe["fib_382_short"] = np.exp(log_lo + log_span * 0.382)
        dataframe["fib_500_short"] = np.exp(log_lo + log_span * 0.500)
        dataframe["fib_618_short"] = np.exp(log_lo + log_span * 0.618)
        dataframe["fib_382_long"] = np.exp(log_hi - log_span * 0.382)
        dataframe["fib_500_long"] = np.exp(log_hi - log_span * 0.500)
        dataframe["fib_618_long"] = np.exp(log_hi - log_span * 0.618)

        # 4H 多重共振打分（横盘箱体 + 4H EMA20/52 + 斐波那契 + 4H MACD）
        hit_box_short = (
            dataframe["box_low_4h"].notna()
            & (dataframe["high"] >= dataframe["box_low_4h"] * 0.998)
            & (dataframe["close"] <= dataframe["box_high_4h"] * 1.005)
        )
        hit_ema4h_short = (
            (dataframe["high"] >= dataframe["ema20_4h"] * 0.996)
            | (dataframe["high"] >= dataframe["ema52_4h"] * 0.996)
        )
        hit_fib_short = dataframe["high"] >= dataframe["fib_382_short"]
        macd_bear_4h = (dataframe["macdhist_4h"] < 0) | (dataframe["macdhist_4h"] < dataframe["macdhist_4h"].shift(16))

        dataframe["short_confluence"] = (
            hit_box_short.astype(int)
            + hit_ema4h_short.astype(int)
            + hit_fib_short.astype(int)
            + macd_bear_4h.astype(int)
        )

        hit_box_long = (
            dataframe["box_high_4h"].notna()
            & (dataframe["low"] <= dataframe["box_high_4h"] * 1.002)
            & (dataframe["close"] >= dataframe["box_low_4h"] * 0.995)
        )
        hit_ema4h_long = (
            (dataframe["low"] <= dataframe["ema20_4h"] * 1.004)
            | (dataframe["low"] <= dataframe["ema52_4h"] * 1.004)
        )
        hit_fib_long = dataframe["low"] <= dataframe["fib_382_long"]
        macd_bull_4h = (dataframe["macdhist_4h"] > 0) | (dataframe["macdhist_4h"] > dataframe["macdhist_4h"].shift(16))

        dataframe["long_confluence"] = (
            hit_box_long.astype(int)
            + hit_ema4h_long.astype(int)
            + hit_fib_long.astype(int)
            + macd_bull_4h.astype(int)
        )

        # 15m 破位先遣单特征
        bar_range = (dataframe["high"] - dataframe["low"]).replace(0, 1e-9)
        body_ratio = (dataframe["close"] - dataframe["open"]).abs() / bar_range
        dataframe["body_ratio"] = body_ratio
        dataframe["vol_ratio"] = dataframe["volume"] / (dataframe["volume"].rolling(20).mean() + 1e-9)
        valid_size = bar_range >= (dataframe["atr"] * 0.6)

        dataframe["prev_6_low"] = dataframe["low"].shift(1).rolling(6).min()
        dataframe["prev_6_high"] = dataframe["high"].shift(1).rolling(6).max()

        dataframe["bear_breakout"] = (
            (dataframe["close"] < dataframe["open"])
            & (body_ratio >= 0.50)
            & valid_size
            & (dataframe["close"] < dataframe["prev_6_low"])
        )
        dataframe["bull_breakout"] = (
            (dataframe["close"] > dataframe["open"])
            & (body_ratio >= 0.50)
            & valid_size
            & (dataframe["close"] > dataframe["prev_6_high"])
        )

        # === 全天候四重箱体检测引擎（1H ADX + 15m CHOP + 6H 水平箱体 + 触边共识次数） ===
        # 1) Choppiness Index (CHOP, 14周期): > 55 为震荡横盘，> 61.8 为强横盘
        tr = ta.TRANGE(dataframe)
        tr_sum_14 = tr.rolling(14).sum()
        hl_14 = (dataframe["high"].rolling(14).max() - dataframe["low"].rolling(14).min()).replace(0, 1e-9)
        dataframe["chop"] = 100.0 * np.log10((tr_sum_14 / hl_14).clip(lower=1.0)) / np.log10(14.0)

        # 2) 过去 24 根 15m K 线（6 小时）水平箱体边界
        dataframe["range_high"] = dataframe["high"].shift(1).rolling(24).max()
        dataframe["range_low"] = dataframe["low"].shift(1).rolling(24).min()
        dataframe["range_mid"] = (dataframe["range_high"] + dataframe["range_low"]) / 2.0
        box_span = (dataframe["range_high"] - dataframe["range_low"]).clip(lower=1e-9)
        box_pct = box_span / dataframe["close"].replace(0, 1e-9)

        # 3) 触边共识认证：统计过去 24 根中触及上沿 20% 带与下沿 20% 带的次数（各 >= 2 次）
        near_top = (dataframe["high"] >= (dataframe["range_high"] - box_span * 0.20)).astype(int)
        near_bot = (dataframe["low"] <= (dataframe["range_low"] + box_span * 0.20)).astype(int)
        top_touches = near_top.shift(1).rolling(24).sum()
        bot_touches = near_bot.shift(1).rolling(24).sum()

        # 四重箱体成立条件（周六日天然大概率满足，工作日横盘期也会自动捕获）
        dataframe["is_valid_box"] = (
            (dataframe["adx_1h"] < 22.0)
            & (dataframe["chop"] > 55.0)
            & (box_pct >= 0.006)
            & (box_pct <= 0.028)
            & (top_touches >= 2)
            & (bot_touches >= 2)
        )

        return dataframe

    @staticmethod
    def _mechanical_directions(dataframe: DataFrame):
        allow_long = (dataframe["ema20_4h"] > dataframe["ema52_4h"]) & (
            dataframe["close"] > (dataframe["ema20_1d"] * 1.010)
        )
        allow_short = (dataframe["ema20_4h"] < dataframe["ema52_4h"]) & (dataframe["close"] < dataframe["ema20_1d"])
        return allow_long, allow_short

    @staticmethod
    def _scalp_entries(dataframe: DataFrame, allow_long, allow_short) -> DataFrame:
        spike_up = (
            (dataframe["high"] >= dataframe["bb_upper_25"])
            | (dataframe["high"].shift(1) >= dataframe["bb_upper_25"].shift(1))
        )
        rsi_hi = (dataframe["rsi"] >= 68) | (dataframe["rsi"].shift(1) >= 70)
        rej_short = (dataframe["close"] < dataframe["open"]) & (dataframe["adx_1h"] < 35)

        spike_dn = (
            (dataframe["low"] <= dataframe["bb_lower_25"])
            | (dataframe["low"].shift(1) <= dataframe["bb_lower_25"].shift(1))
        )
        rsi_lo = (dataframe["rsi"] <= 32) | (dataframe["rsi"].shift(1) <= 30)
        rej_long = (dataframe["close"] > dataframe["open"]) & (dataframe["adx_1h"] < 35)

        for side, mask in (
            ("short", allow_short & spike_up & rsi_hi & rej_short),
            ("long", allow_long & spike_dn & rsi_lo & rej_long),
        ):
            signal = mask & (dataframe["volume"] > 0)
            dataframe.loc[signal, f"enter_{side}"] = 1
            dataframe.loc[signal, "enter_tag"] = f"scalp_mr_{side}"
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        pair = metadata["pair"]
        is_mstr = pair.startswith("MSTR")
        is_us_equity = pair.startswith(("MSTR", "QQQ"))
        max_sl_dist = 0.085 if is_mstr else 0.065

        if self._is_backtest():
            allow_long, allow_short = self._mechanical_directions(dataframe)
            bias = "AUTO"
            mode = "AUTO"
        else:
            pair_cfg = self._get_pair_config(pair)
            bias = pair_cfg["bias"]
            mode = pair_cfg["mode"]
            if bias == "AUTO":
                allow_long, allow_short = self._mechanical_directions(dataframe)
            else:
                allow_long = bias == "LONG"
                allow_short = bias == "SHORT"

            # 非对称跨资产宏观护栏 + V46 加密龙头 BTC 方向一致性护栏：
            # 1) QQQ：BTC 空头格局下，QQQ 在 AUTO 模式下禁止自动追多（自动转观望）；
            # 2) ETH/SOL/MSTR：作为加密小弟，AUTO 模式下禁止逆龙头 BTC 大势或逆 BTC 现有持仓反向开单！
            if bias == "AUTO" and pair.startswith(("QQQ/", "ETH/", "SOL/", "MSTR/")) and self.dp:
                btc_df, _ = self.dp.get_analyzed_dataframe("BTC/USDT:USDT", self.timeframe)
                btc_bear = False
                btc_bull = False
                if btc_df is not None and len(btc_df) > 0:
                    b_last = btc_df.iloc[-1]
                    if pd.notna(b_last.get("ema20_4h")) and pd.notna(b_last.get("ema52_4h")) and pd.notna(b_last.get("ema20_1d")):
                        b_close = float(b_last["close"])
                        b_e20_4h = float(b_last["ema20_4h"])
                        b_e52_4h = float(b_last["ema52_4h"])
                        b_e20_1d = float(b_last["ema20_1d"])
                        btc_bear = (b_e20_4h < b_e52_4h) and (b_close < b_e20_1d)
                        btc_bull = (b_e20_4h > b_e52_4h) and (b_close > b_e20_1d * 1.010)
                if self._btc_same_dir_open(is_short=True):
                    btc_bear = True
                if self._btc_same_dir_open(is_short=False):
                    btc_bull = True

                if btc_bear:
                    allow_long = False
                if (not pair.startswith("QQQ/")) and btc_bull:
                    allow_short = False

            # === V30 独立短线均值回归核（SCALP）：15m 2.5σ 极值插针反打回 15m Log-EMA20 ===
            if mode == "SCALP":
                return self._scalp_entries(dataframe, allow_long, allow_short)

        dist_to_long_sl = (dataframe["close"] - dataframe["struct_sl_long"]) / dataframe["close"]
        dist_to_short_sl = (dataframe["struct_sl_short"] - dataframe["close"]) / dataframe["close"]
        if not self._is_backtest():
            manual_sl = pair_cfg.get("manual_sl")
            if manual_sl is not None and manual_sl > 0:
                if bias == "LONG":
                    dist_to_long_sl = (dataframe["close"] - float(manual_sl)) / dataframe["close"]
                elif bias == "SHORT":
                    dist_to_short_sl = (float(manual_sl) - dataframe["close"]) / dataframe["close"]

        # === 引擎 2：全天候空仓横盘箱体（0.3 层小仓；美股标的 MSTR/QQQ 易跳空，且严格遵循人工方向：NEUTRAL 停手、LONG 不空、SHORT 不多） ===
        if (not is_us_equity) and bias != "NEUTRAL":
            if bias in ("AUTO", "SHORT"):
                dataframe.loc[
                    (
                        dataframe["is_valid_box"]
                        & (dataframe["high"] >= dataframe["range_high"] * 0.999)
                        & (dataframe["close"] < dataframe["open"])
                        & (dataframe["rsi"] > 58)
                        & (dataframe["volume"] > 0)
                    ),
                    ["enter_short", "enter_tag"],
                ] = (1, "range_box_short")

            if bias in ("AUTO", "LONG"):
                dataframe.loc[
                    (
                        dataframe["is_valid_box"]
                        & (dataframe["low"] <= dataframe["range_low"] * 1.001)
                        & (dataframe["close"] > dataframe["open"])
                        & (dataframe["rsi"] < 42)
                        & (dataframe["volume"] > 0)
                    ),
                    ["enter_long", "enter_tag"],
                ] = (1, "range_box_long")

        # === 引擎 1：全天候主趋势模块（优先级高于横盘单） ===
        # 通道 B：防踏空先遣小仓
        dataframe.loc[
            (
                allow_long
                & dataframe["bull_breakout"]
                & (dataframe["close"] > dataframe["ema20"])
                & (dataframe["rsi"] < 70)
                & (dist_to_long_sl > 0.004)
                & (dist_to_long_sl <= max_sl_dist)
                & (dataframe["volume"] > 0)
            ),
            ["enter_long", "enter_tag"],
        ] = (1, "scout_15m_long_breakout")

        dataframe.loc[
            (
                allow_short
                & dataframe["bear_breakout"]
                & (dataframe["close"] < dataframe["ema20"])
                & (dataframe["rsi"] > 30)
                & (dist_to_short_sl > 0.004)
                & (dist_to_short_sl <= max_sl_dist)
                & (dataframe["volume"] > 0)
            ),
            ["enter_short", "enter_tag"],
        ] = (1, "scout_15m_short_breakout")

        # 通道 A：标准多重共振入场
        hit_long_zone = (
            (dataframe["low"] <= dataframe["ema20"])
            | (dataframe["low"] <= dataframe["ema20_1h"])
            | (dataframe["long_confluence"] >= 2)
            | (dataframe["low"] <= dataframe["bb_lower"])
        )
        dataframe.loc[
            (
                allow_long
                & hit_long_zone
                & (dataframe["rsi"] < 46)
                & (dataframe["close"] > dataframe["open"])
                & (dist_to_long_sl > 0.004)
                & (dist_to_long_sl <= max_sl_dist)
                & (dataframe["volume"] > 0)
            ),
            ["enter_long", "enter_tag"],
        ] = (1, "mtf_15m_long_confluence")

        hit_short_zone = (
            (dataframe["high"] >= dataframe["ema20"])
            | (dataframe["high"] >= dataframe["ema20_1h"])
            | (dataframe["short_confluence"] >= 2)
            | (dataframe["high"] >= dataframe["bb_upper"])
        )
        dataframe.loc[
            (
                allow_short
                & hit_short_zone
                & (dataframe["rsi"] > 54)
                & (dataframe["close"] < dataframe["open"])
                & (dist_to_short_sl > 0.004)
                & (dist_to_short_sl <= max_sl_dist)
                & (dataframe["volume"] > 0)
            ),
            ["enter_short", "enter_tag"],
        ] = (1, "mtf_15m_short_confluence")

        # === V40a 零冲突自动长短双核（mode == AUTO）：在 1D 与 4H 冲突的 SWING 闲置期自动激活 SCALP ===
        if mode == "AUTO":
            conflict_bear = (dataframe["close"] < dataframe["ema20_1d"]) & (dataframe["ema20_4h"] >= dataframe["ema52_4h"])
            conflict_bull = (dataframe["close"] > dataframe["ema20_1d"] * 1.010) & (dataframe["ema20_4h"] <= dataframe["ema52_4h"])
            if bias == "LONG":
                conflict_bear = False
            elif bias == "SHORT":
                conflict_bull = False
            elif bias == "NEUTRAL":
                conflict_bear = False
                conflict_bull = False
            if allow_long is False:
                conflict_bull = False
            if allow_short is False:
                conflict_bear = False
            no_sig = (dataframe["enter_long"] != 1) & (dataframe["enter_short"] != 1)
            self._scalp_entries(dataframe, no_sig & conflict_bull, no_sig & conflict_bear)

        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    def confirm_trade_exit(
        self,
        pair: str,
        trade: Trade,
        order_type: str,
        amount: float,
        rate: float,
        time_in_force: str,
        exit_reason: str,
        current_time: datetime,
        **kwargs,
    ) -> bool:
        if pair.startswith("BTC/") and "stop" in str(exit_reason or "").lower():
            open_r = float(trade.open_rate or rate)
            is_loss = (rate > open_r) if trade.is_short else (rate < open_r)
            if is_loss:
                if trade.is_short:
                    self._btc_sl_short_ts = current_time
                else:
                    self._btc_sl_long_ts = current_time

        # V48: 触及人工指定目标价自动止盈后，自动将该币种切换为 NEUTRAL 观望，杜绝在顶部原地接盘重开
        if (not self._is_backtest()) and str(exit_reason or "") == "manual_tp_target":
            try:
                cfg = self._get_pair_config(pair)
                if cfg.get("tp_auto_neutral", True) and BIAS_FILE.exists():
                    raw = json.loads(BIAS_FILE.read_text(encoding="utf-8"))
                    if isinstance(raw.get(pair), dict):
                        raw[pair]["bias"] = "NEUTRAL"
                        raw[pair]["note"] = f"已触及目标价 {cfg.get('manual_tp')} 自动止盈，转观望"
                        tmp = BIAS_FILE.with_suffix(".tmp")
                        tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
                        tmp.replace(BIAS_FILE)
                        self._bias_cache = raw
                        self._bias_mtime = BIAS_FILE.stat().st_mtime
                        self._append_sync_event(
                            "info",
                            f"目标价自动止盈 · {pair.split('/')[0]}",
                            f"Trade #{trade.id} {pair} 到达目标价 @ {rate:.4g} 已止盈落袋，自动切为 NEUTRAL 观望",
                        )
                        logger.warning(f"[V48-TP] {pair} hit manual_tp @ {rate}, auto-switched bias to NEUTRAL")
            except Exception as e:
                logger.warning(f"[V48-TP] auto-neutral update failed for {pair}: {e}")
        return True

    def _get_recent_btc_sl_ts(self, is_short: bool) -> Optional[datetime]:
        """V39b：同时兼容回测内存事件与实盘交易所止损（stoploss_on_exchange）异步成交记录。"""
        ts = self._btc_sl_short_ts if is_short else self._btc_sl_long_ts
        if not self._is_backtest():
            try:
                closed = Trade.get_trades_proxy(pair="BTC/USDT:USDT", is_open=False)
                if closed:
                    last_btc = max(closed, key=lambda x: x.id)
                    if (
                        bool(last_btc.is_short) == is_short
                        and last_btc.close_date_utc is not None
                        and "stop" in str(last_btc.exit_reason or "").lower()
                        and float(last_btc.close_profit or 0.0) < 0.0
                    ):
                        db_ts = last_btc.close_date_utc
                        if ts is None or db_ts > ts:
                            ts = db_ts
            except Exception:
                pass
        return ts

    def _btc_same_dir_open(self, is_short: bool) -> bool:
        """V41c: 判断龙头 BTC 当前是否持有同向仓位护航（仅用于加密关联标的防提前插针扫损）。"""
        try:
            for t in Trade.get_trades_proxy(is_open=True):
                if t.pair.startswith("BTC/") and bool(t.is_short) == is_short:
                    return True
        except Exception:
            pass
        return False

    def custom_exit_price(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        proposed_rate: float,
        current_profit: float,
        exit_tag: Optional[str],
        **kwargs,
    ) -> float:
        """
        紧急联动止损（btc_leader_sl_sync）与人工方向退出（manual_bias_exit）绝不能用普通限价单挂在盘口踏空！
        给予 0.5% 激进保护价（空单买平上浮 0.5% / 多单卖平下浮 0.5%），确保交易所按最优对手价瞬间 100% 吃单成交。
        """
        if exit_tag in ("btc_leader_sl_sync", "manual_bias_exit", "manual_tp_target"):
            return proposed_rate * 1.005 if trade.is_short else proposed_rate * 0.995
        return proposed_rate

    def custom_exit(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        current_rate: float,
        current_profit: float,
        **kwargs,
    ) -> Optional[str]:
        # === V48 人机协同目标价自动止盈（manual_tp，仅实盘生效，回测零影响） ===
        if not self._is_backtest():
            manual_tp = self._get_pair_config(pair).get("manual_tp")
            if manual_tp is not None and manual_tp > 0:
                if (not trade.is_short) and current_rate >= float(manual_tp):
                    return "manual_tp_target"
                if trade.is_short and current_rate <= float(manual_tp):
                    return "manual_tp_target"

        if not self.dp:
            return None
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if len(df) == 0:
            return None
        last = df.iloc[-1]
        lev = float(trade.leverage or 10.0)
        price_move = current_profit / lev

        is_box_trade = bool(trade.enter_tag and trade.enter_tag.startswith("range_box_"))
        is_scalp_trade = bool(trade.enter_tag and trade.enter_tag.startswith("scalp_mr_"))

        # === V39b 加密龙头 BTC 联动止损保护（仅作用于加密关联标的 ETH/SOL/MSTR，绝不动黄金/纳指） ===
        if (not is_box_trade) and (not is_scalp_trade) and pair.startswith(("ETH/", "SOL/", "MSTR/")) and price_move < 0.010:
            btc_sl_ts = self._get_recent_btc_sl_ts(bool(trade.is_short))
            if btc_sl_ts is not None and trade.open_date_utc is not None:
                t_now = current_time.replace(tzinfo=None)
                t_sl = btc_sl_ts.replace(tzinfo=None)
                t_open = trade.open_date_utc.replace(tzinfo=None)
                if t_open <= t_sl and timedelta(0) <= (t_now - t_sl) <= timedelta(minutes=30):
                    return "btc_leader_sl_sync"

        # === 0. V30 短线均值回归核（SCALP）：回归 15m Log-EMA20 落袋 / 24h 时间止损 ===
        if is_scalp_trade:
            if trade.open_date_utc and (current_time - trade.open_date_utc) >= timedelta(hours=24):
                return "mr_timeout_24h"
            mid = float(last["ema20"])
            if trade.is_short and current_rate <= mid and price_move >= 0.005:
                return "mr_tp_mid"
            if (not trade.is_short) and current_rate >= mid and price_move >= 0.005:
                return "mr_tp_mid"
            if not self._is_backtest():
                bias = self._get_pair_config(pair)["bias"]
                if bias != "AUTO":
                    if (not trade.is_short) and bias != "LONG":
                        return "manual_bias_exit"
                    if trade.is_short and bias != "SHORT":
                        return "manual_bias_exit"
            return None

        # === 1. 全天候箱体横盘单：宽止损 + 快止盈（回归中轴或 +0.9% 落袋，变盘 ADX > 28 逆势撤退，切 NEUTRAL 立刻离场） ===
        if is_box_trade:
            if (not self._is_backtest()) and self._get_pair_config(pair)["bias"] == "NEUTRAL":
                return "manual_bias_exit"
            if price_move >= 0.009:
                return "box_tp_fast"
            if trade.is_short and price_move >= 0.004 and current_rate <= float(last["range_mid"]):
                return "box_tp_mid"
            if (not trade.is_short) and price_move >= 0.004 and current_rate >= float(last["range_mid"]):
                return "box_tp_mid"
            # 若 1H ADX 突破 28 说明横盘结束进入强单边：如果与大方向相反，果断平仓不扛单
            if float(last["adx_1h"]) >= 28.0:
                bias = "AUTO" if self._is_backtest() else self._get_pair_config(pair)["bias"]
                if bias == "AUTO":
                    against_trend = (trade.is_short and last["ema20_4h"] > last["ema52_4h"]) or (
                        (not trade.is_short) and last["ema20_4h"] < last["ema52_4h"]
                    )
                else:
                    against_trend = (trade.is_short and bias == "LONG") or ((not trade.is_short) and bias == "SHORT")
                if against_trend:
                    return "box_breakout_escape"
            return None

        # === 2. 主趋势长线单：大方向反转/切换为观望时离场 ===
        bias = "AUTO" if self._is_backtest() else self._get_pair_config(pair)["bias"]
        if bias == "AUTO":
            if (not trade.is_short) and last["ema20_4h"] < last["ema52_4h"]:
                return "trend_4h_flip_exit"
            if trade.is_short and last["ema20_4h"] > last["ema52_4h"]:
                return "trend_4h_flip_exit"
        else:
            if (not trade.is_short) and bias != "LONG":
                return "manual_bias_exit"
            if trade.is_short and bias != "SHORT":
                return "manual_bias_exit"

        return None

    def adjust_trade_position(
        self,
        trade: Trade,
        current_time: datetime,
        current_rate: float,
        current_profit: float,
        min_stake: Optional[float],
        max_stake: float,
        current_entry_rate: float,
        current_exit_rate: float,
        current_entry_profit: float,
        current_exit_profit: float,
        **kwargs,
    ) -> Optional[float]:
        # 箱体横盘 0.3 层与短线均值回归（SCALP）单不做逆势补仓
        if trade.enter_tag and trade.enter_tag.startswith(("range_box_", "scalp_mr_")):
            return None

        cfg = (
            {"bias": "BACKTEST", "initial_layers": 1.0, "add_layers": 0.5, "max_layers": 3.5}
            if self._is_backtest()
            else self._get_pair_config(trade.pair)
        )
        if not self._is_backtest() and cfg["bias"] != "AUTO":
            if (trade.is_short and cfg["bias"] != "SHORT") or (not trade.is_short and cfg["bias"] != "LONG"):
                return None

        lev = float(trade.leverage or 10.0)
        equity = self._get_account_equity()
        cur_notional = float(trade.stake_amount) * lev
        pair_layers = cur_notional / equity
        portfolio_layers = self._get_portfolio_used_layers()

        if not self.dp:
            return None
        df, _ = self.dp.get_analyzed_dataframe(trade.pair, self.timeframe)
        if len(df) == 0:
            return None
        last = df.iloc[-1]
        price_move = current_profit / lev
        filled_entries = trade.select_filled_orders(trade.entry_side)
        adds_done = max(0, len(filled_entries) - 1)

        # === V49 顺势浮盈滚仓（Winner Pyramiding，仅实盘显式启用 pyramid_enable 时生效，回测零影响） ===
        # 核心铁律：必须老仓已顺势走出 >= +3.0% 浮盈（老仓已自动保本托底）+ 距上次成交 >= 2 小时
        # + 15m 确认破位加速或反抽均线受阻，才自动顺势滚仓；加完后合并均价仍保持 ~+2% 浮盈，瞬间保本绝不伤本金。
        if (
            (not self._is_backtest())
            and cfg.get("pyramid_enable", False)
            and cfg.get("mode") == "SWING"
            and price_move >= float(cfg.get("pyramid_trigger_pct", 0.030))
        ):
            max_notional = float(cfg.get("pyramid_max_notional", 900.0))
            add_notional = float(cfg.get("pyramid_add_notional", 300.0))
            room_notional = max_notional - cur_notional
            if room_notional >= 30.0:
                # 冷却：距最后一笔成交 >= 2 小时，防止单根 K 线连击
                last_fill_ts = None
                for o in filled_entries:
                    dt_o = o.order_filled_utc or o.order_date_utc
                    if dt_o is not None:
                        dt_u = dt_o if dt_o.tzinfo else dt_o.replace(tzinfo=timezone.utc)
                        if last_fill_ts is None or dt_u > last_fill_ts:
                            last_fill_ts = dt_u
                now_u = current_time if current_time.tzinfo else current_time.replace(tzinfo=timezone.utc)
                cooldown_ok = (last_fill_ts is None) or ((now_u - last_fill_ts) >= timedelta(hours=2))

                if cooldown_ok:
                    if trade.is_short:
                        sig_ok = (last["close"] < last["open"]) and (
                            bool(last.get("bear_breakout", False)) or int(last.get("short_confluence", 0)) >= 2
                        )
                    else:
                        sig_ok = (last["close"] > last["open"]) and (
                            bool(last.get("bull_breakout", False)) or int(last.get("long_confluence", 0)) >= 2
                        )

                    if sig_ok:
                        target_add_notional = min(add_notional, room_notional)
                        add_layers_req = target_add_notional / max(equity, 1.0)
                        if portfolio_layers + add_layers_req <= self._get_global_max_layers() + 0.05:
                            add_stake = target_add_notional / lev
                            if (not min_stake or add_stake >= min_stake) and add_stake <= max_stake:
                                msg = (
                                    f"Trade #{trade.id} {trade.pair} 浮盈 {price_move*100:+.2f}% 触发顺势滚仓 "
                                    f"+{target_add_notional:.0f}U 名义（合并至 {cur_notional+target_add_notional:.0f}U），全仓自动保本"
                                )
                                logger.warning(f"[V49-Pyramid] {msg}")
                                self._append_sync_event("info", f"顺势浮盈滚仓 · {trade.pair.split('/')[0]}", msg)
                                return add_stake
            return None

        if pair_layers + cfg["add_layers"] > cfg["max_layers"] + 1e-6:
            return None
        if portfolio_layers + cfg["add_layers"] > self._get_global_max_layers() + 1e-6:
            return None

        if adds_done >= 2:
            return None

        is_scout = bool(trade.enter_tag and trade.enter_tag.startswith("scout_"))

        if trade.is_short:
            if current_rate >= float(last["struct_sl_short"]) or last["close"] >= last["open"]:
                return None
            score = int(last["short_confluence"])
            if is_scout and adds_done == 0 and price_move <= -0.008 and score >= 2:
                pass
            elif price_move <= -0.015 and score >= 3:
                pass
            else:
                return None
        else:
            if current_rate <= float(last["struct_sl_long"]) or last["close"] <= last["open"]:
                return None
            score = int(last["long_confluence"])
            if is_scout and adds_done == 0 and price_move <= -0.008 and score >= 2:
                pass
            elif price_move <= -0.015 and score >= 3:
                pass
            else:
                return None

        add_stake = equity * (cfg["add_layers"] / lev)
        if min_stake and add_stake < min_stake:
            return None
        return add_stake if add_stake <= max_stake else None

    def custom_stoploss(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        current_rate: float,
        current_profit: float,
        after_fill: bool,
        **kwargs,
    ) -> Optional[float]:
        lev = float(trade.leverage or 10.0)
        price_move = current_profit / lev

        # 全天候箱体 0.3 层小仓单：宽止损（标的 -2.2%）防假突破扫损
        if trade.enter_tag and trade.enter_tag.startswith("range_box_"):
            return -(0.022 * lev)

        # V30 短线均值回归（SCALP）单：固定标的 -2.5% 防插针硬止损
        if trade.enter_tag and trade.enter_tag.startswith("scalp_mr_"):
            return -(0.025 * lev)

        manual_sl = None if self._is_backtest() else self._get_pair_config(pair).get("manual_sl")

        # === V41c 加密跟随 BTC 龙头止损保护（仅作用于 ETH/SOL/MSTR，绝不动 XAU/QQQ；人工指定 manual_sl 时优先守 manual_sl） ===
        if pair.startswith(("ETH/", "SOL/", "MSTR/")) and manual_sl is None:
            be_thresh = 0.035 if trade.is_short else 0.020
            if price_move < be_thresh and self._btc_same_dir_open(bool(trade.is_short)):
                return -(0.100 * lev)

        max_cap = 0.085 if pair.startswith("MSTR") else 0.070
        stop_dist_price = max_cap
        last = None

        if self.dp:
            df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
            if len(df) > 0:
                last = df.iloc[-1]

        # === 分支 1：空头引擎（支持实盘 manual_sl 优先覆盖，其余保持 V15d 不动） ===
        if trade.is_short:
            if manual_sl is not None and manual_sl > current_rate:
                stop_dist_price = min(0.082, (manual_sl - current_rate) / current_rate)
                if price_move >= 0.020:
                    breakeven_dist = max(0.002, price_move - 0.002)
                    stop_dist_price = min(stop_dist_price, breakeven_dist)
                if price_move >= 0.035:
                    stop_dist_price = min(stop_dist_price, 0.015)
                return -(max(0.002, stop_dist_price) * lev)

            if last is not None:
                struct_sl = float(last["struct_sl_short"])
                if struct_sl > current_rate:
                    stop_dist_price = min(max_cap, (struct_sl - current_rate) / current_rate)
                else:
                    stop_dist_price = 0.002

            if price_move >= 0.035:
                breakeven_dist = max(0.002, price_move - 0.003)
                stop_dist_price = min(stop_dist_price, breakeven_dist)

            if price_move >= 0.040 and last is not None and bool(last.get("bear_exhaust_12h_4h", False)):
                stop_dist_price = min(stop_dist_price, 0.018)

            return -(max(0.002, stop_dist_price) * lev)

        # === 分支 2：多头双态自适应引擎（V23：自动识别“真牛市主多” vs “熊市一步三回头反弹多”） ===
        ema20_1d = last.get("ema20_1d") if last is not None else None
        is_bull_regime = pd.notna(ema20_1d) and (current_rate >= float(ema20_1d) * 1.010)

        if manual_sl is not None and manual_sl < current_rate:
            # 人工指定长线大前低宽止损锚（如 12-05 大底），防止调整多一步三回头被小针精准打损；
            # 顺势盈利 >= +2.0% 后依然自动触发 V23 保本与追踪锁利！
            stop_dist_price = min(0.082, (current_rate - manual_sl) / current_rate)
            if price_move >= 0.020:
                breakeven_dist = max(0.002, price_move - 0.002)
                stop_dist_price = min(stop_dist_price, breakeven_dist)
            if price_move >= 0.040:
                stop_dist_price = min(stop_dist_price, 0.015)
            return -(max(0.002, stop_dist_price) * lev)

        if is_bull_regime:
            # 2A. 真牛市主多（V22b）：宽结构低点(14根4H)抗插针 + 保本 4.5% + 12H 衰竭收紧 3.0%(@6%)
            bull_cap = 0.085 if pair.startswith("MSTR") else 0.075
            stop_dist_price = bull_cap
            if last is not None:
                struct_sl = float(last.get("struct_sl_long_bull", last["struct_sl_long"]))
                if struct_sl < current_rate:
                    stop_dist_price = min(bull_cap, (current_rate - struct_sl) / current_rate)
                else:
                    stop_dist_price = 0.002

            if price_move >= 0.045:
                breakeven_dist = max(0.002, price_move - 0.003)
                stop_dist_price = min(stop_dist_price, breakeven_dist)

            if price_move >= 0.060 and last is not None and bool(last.get("bull_exhaust_12h_4h", False)):
                stop_dist_price = min(stop_dist_price, 0.030)
        else:
            # 2B. 熊市逆势反弹多（一步三回头专防模式）：紧结构(10根4H) + 2.0%快保本 + 4.0%起 1.5%紧追踪落袋
            if last is not None:
                struct_sl = float(last["struct_sl_long"])
                if struct_sl < current_rate:
                    stop_dist_price = min(max_cap, (current_rate - struct_sl) / current_rate)
                else:
                    stop_dist_price = 0.002

            if price_move >= 0.020:
                breakeven_dist = max(0.002, price_move - 0.003)
                stop_dist_price = min(stop_dist_price, breakeven_dist)

            if price_move >= 0.040:
                stop_dist_price = min(stop_dist_price, 0.015)
            elif price_move >= 0.028 and last is not None and bool(last.get("bull_exhaust_12h_4h", False)):
                stop_dist_price = min(stop_dist_price, 0.015)

        return -(max(0.002, stop_dist_price) * lev)
