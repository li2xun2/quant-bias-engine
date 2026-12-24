import base64
import json
import math
import mimetypes
import os
import sqlite3
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

BIAS_FILE = Path("/data/bias.json")
ALERTS_FILE = Path("/data/alerts.json")
ATH_FILE = Path("/data/equity_ath.json")
LIVE_DB_FILE = Path("/data/tradesv3_live.sqlite")
INDEX_HTML_FILE = Path(__file__).parent / "index.html"
WEB_DIST_DIR = Path(os.environ.get("WEB_DIST_DIR", "/web_dist"))
TOKEN = os.environ.get("BIAS_PANEL_TOKEN", "ChangeMe123!")

FT_API_BASE = os.environ.get("FT_API_BASE", "http://freqtrade:8080/api/v1").rstrip("/")
FT_USER = os.environ.get("FREQTRADE__API_SERVER__USERNAME", "trader")
FT_PASS = os.environ.get("FREQTRADE__API_SERVER__PASSWORD", "ChangeMe123!")

AI_API_BASE = os.environ.get("AI_API_BASE", "http://host.docker.internal:3425/v1").rstrip("/")
AI_API_KEY = os.environ.get("AI_API_KEY", "").strip()
AI_MODEL = os.environ.get("AI_MODEL", "raccoon/sn-deepseek-v4-1-flash-1017-p").strip()
AI_FALLBACK_MODEL = os.environ.get("AI_FALLBACK_MODEL", "workbuddy/deepseek-v4-pro").strip()

WAVE_CACHE = {"ts": 0.0, "data": {}}
WAVE_CACHE_TTL = 900  # 15 分钟缓存
AI_CACHE = {"ts": 0.0, "data": None}
AI_CACHE_TTL = 600  # 10 分钟缓存


def pair_to_gate_contract(pair: str) -> str:
    return pair.split(":")[0].replace("/", "_")


def fetch_gate_1d_candles(contract: str, limit: int = 120):
    url = f"https://api.gateio.ws/api/v4/futures/usdt/candlesticks?contract={contract}&interval=1d&limit={limit}"
    last_err = None
    for _ in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "QuantBiasEngine/1.0"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            candles = []
            for item in raw:
                dt = datetime.fromtimestamp(int(item["t"]), tz=timezone.utc).strftime("%m-%d")
                candles.append({
                    "date": dt,
                    "open": float(item["o"]),
                    "high": float(item["h"]),
                    "low": float(item["l"]),
                    "close": float(item["c"]),
                })
            return candles
        except Exception as e:
            last_err = e
            time.sleep(0.5)
    raise last_err


def compute_zigzag(candles, pct: float):
    if len(candles) < 5:
        return []
    pivots = []
    direction = 0
    last_idx = 0
    last_price = candles[0]["close"]

    for i in range(1, len(candles)):
        h = candles[i]["high"]
        l = candles[i]["low"]
        if direction == 0:
            if h >= last_price * (1.0 + pct):
                pivots.append(("L", candles[last_idx]["date"], last_price))
                direction, last_idx, last_price = 1, i, h
            elif l <= last_price * (1.0 - pct):
                pivots.append(("H", candles[last_idx]["date"], last_price))
                direction, last_idx, last_price = -1, i, l
        elif direction == 1:
            if h > last_price:
                last_idx, last_price = i, h
            elif l <= last_price * (1.0 - pct):
                pivots.append(("H", candles[last_idx]["date"], last_price))
                direction, last_idx, last_price = -1, i, l
        else:
            if l < last_price:
                last_idx, last_price = i, l
            elif h >= last_price * (1.0 + pct):
                pivots.append(("L", candles[last_idx]["date"], last_price))
                direction, last_idx, last_price = 1, i, h

    pivots.append(("H" if direction == 1 else "L", candles[last_idx]["date"], last_price))
    return pivots


def analyze_wave(pair: str):
    contract = pair_to_gate_contract(pair)
    # 传统低波动标的（黄金、纳指）使用 3.5% 日线拐点，加密与高 Beta MSTR 使用 8% 拐点
    pct = 0.035 if pair.startswith(("XAU", "QQQ")) else 0.08
    candles = fetch_gate_1d_candles(contract, limit=120)
    if len(candles) < 10:
        return {"ok": False, "error": "K线不足"}
    last_close = candles[-1]["close"]
    pivs = compute_zigzag(candles, pct=pct)
    if len(pivs) < 3:
        return {"ok": False, "error": "暂未形成明显日线三浪结构", "last": last_close}

    # 跳过最后一个尚未反转确认的末端实时点 pivs[-1]，取最近一组已确认成型的三拐点 (A -> B -> C)
    confirmed = pivs[:-1] if len(pivs) >= 4 else pivs
    for k in range(len(confirmed) - 1, 1, -1):
        pA, pB, pC = confirmed[k - 2], confirmed[k - 1], confirmed[k]
        if pA[0] == "H" and pB[0] == "L" and pC[0] == "H":
            # V25a：对数波浪等比扩展目标（永不为负，严格满足反转坐标对称性）
            ratio = pB[2] / max(pA[2], 1e-9)
            t1 = pC[2] * (ratio ** 1.000)
            t2 = pC[2] * (ratio ** 1.272)
            t3 = pC[2] * (ratio ** 1.618)
            return {
                "ok": True,
                "dir": "DOWN",
                "pct": pct,
                "last": last_close,
                "A": {"date": pA[1], "price": pA[2]},
                "B": {"date": pB[1], "price": pB[2]},
                "C": {"date": pC[1], "price": pC[2]},
                "t1": t1,
                "t2": t2,
                "t3": t3,
                "invalid": pC[2],
                "invalidated": last_close > pC[2],
            }
        if pA[0] == "L" and pB[0] == "H" and pC[0] == "L":
            ratio = pB[2] / max(pA[2], 1e-9)
            t1 = pC[2] * (ratio ** 1.000)
            t2 = pC[2] * (ratio ** 1.272)
            t3 = pC[2] * (ratio ** 1.618)
            return {
                "ok": True,
                "dir": "UP",
                "pct": pct,
                "last": last_close,
                "A": {"date": pA[1], "price": pA[2]},
                "B": {"date": pB[1], "price": pB[2]},
                "C": {"date": pC[1], "price": pC[2]},
                "t1": t1,
                "t2": t2,
                "t3": t3,
                "invalid": pC[2],
                "invalidated": last_close < pC[2],
            }
    return {"ok": False, "error": "未匹配到标准 A->B->C 浪型", "last": last_close}


def get_all_waves(force: bool = False):
    now = time.time()
    if (not force) and WAVE_CACHE["data"] and (now - WAVE_CACHE["ts"] < WAVE_CACHE_TTL):
        return WAVE_CACHE["data"]
    bias_data = read_bias()
    pairs = [p for p in bias_data.keys() if p != "_global"]

    def _run(pair):
        try:
            return pair, analyze_wave(pair)
        except Exception as e:
            return pair, {"ok": False, "error": str(e)}

    res = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for pair, val in ex.map(_run, pairs):
            res[pair] = val

    WAVE_CACHE["ts"] = now
    WAVE_CACHE["data"] = res
    return res


def _fetch_gate_klines(contract: str, interval: str, limit: int = 80):
    url = f"https://api.gateio.ws/api/v4/futures/usdt/candlesticks?contract={contract}&interval={interval}&limit={limit}"
    req = urllib.request.Request(url, headers={"User-Agent": "QuantBiasEngine/1.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    return [
        {
            "t": int(x["t"]),
            "o": float(x["o"]),
            "h": float(x["h"]),
            "l": float(x["l"]),
            "c": float(x["c"]),
        }
        for x in raw
    ]


def _ema_list(vals, period: int):
    if not vals:
        return []
    k = 2.0 / (period + 1.0)
    out = [vals[0]]
    for v in vals[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


MACRO_ANCHOR_CACHE = {}  # pair -> {"ts": float, "data": dict}
MACRO_ANCHOR_TTL = 300  # 5 分钟缓存


def _analyze_pair_4h_12h(pair: str, force: bool = False):
    now = time.time()
    cached = MACRO_ANCHOR_CACHE.get(pair)
    if (not force) and cached and (now - cached["ts"] < MACRO_ANCHOR_TTL):
        return dict(cached["data"])

    contract = pair_to_gate_contract(pair)
    # 必须拉足 360 根 4H（60 天 = 120 根 12H），确保 4H EMA169 与 12H EMA52/MACD 完全收敛零误差
    k4 = _fetch_gate_klines(contract, "4h", limit=360)
    if len(k4) < 60:
        return {"pair": pair, "error": "K线不足"}
    closes = [x["c"] for x in k4]
    highs = [x["h"] for x in k4]
    lows = [x["l"] for x in k4]
    log_c = [math.log(max(c, 1e-9)) for c in closes]

    ema20_4h = math.exp(_ema_list(log_c, 20)[-1])
    ema52_4h = math.exp(_ema_list(log_c, 52)[-1])
    vegas_144 = _ema_list(closes, 144)[-1]
    vegas_169 = _ema_list(closes, 169)[-1]
    last = closes[-1]
    hi10 = max(highs[-10:])
    lo10 = min(lows[-10:])
    log_hi, log_lo = math.log(max(hi10, 1e-9)), math.log(max(lo10, 1e-9))
    fib382 = math.exp(log_lo + 0.382 * (log_hi - log_lo))
    fib618 = math.exp(log_lo + 0.618 * (log_hi - log_lo))

    # 严格对齐 UTC 00:00 / 12:00 收盘的 12H K 线（4H 起始 08:00 收于 12:00，起始 20:00 收于 00:00）
    c12_px = []
    c12_log = []
    for i, bar in enumerate(k4):
        hr = (int(bar["t"]) // 3600) % 24
        if hr in (8, 20) or i == len(k4) - 1:
            c12_px.append(bar["c"])
            c12_log.append(log_c[i])

    macd_12h_state = "数据不足"
    dif_12h = 0.0
    dea_12h = 0.0
    ema26_12h = 0.0
    ema52_12h = 0.0
    zero_axis_3bar = 0.0
    zero_axis_status = "未知"

    if len(c12_px) >= 35:
        # 1. 对数 MACD 判断动能衰竭（供 V25a/Copilot）
        e12_l = _ema_list(c12_log, 12)
        e26_l = _ema_list(c12_log, 26)
        dif_l = [a - b for a, b in zip(e12_l, e26_l)]
        dea_l = _ema_list(dif_l, 9)
        hist_l = [a - b for a, b in zip(dif_l, dea_l)]
        h1, h2, h3 = hist_l[-4], hist_l[-3], hist_l[-2]
        if h3 < 0 and h3 > h2 > h1:
            macd_12h_state = "空头缩脚衰竭(防反抽)"
        elif h3 < 0 and h3 < h2:
            macd_12h_state = "空头放量加速"
        elif h3 > 0 and h3 < h2 < h1:
            macd_12h_state = "多头缩脚衰竭"
        elif h3 > 0 and h3 > h2:
            macd_12h_state = "多头放量加速"
        else:
            macd_12h_state = "零轴附近粘合震荡"

        # 2. 标准价格坐标 12H MACD & 12H EMA26/52（对齐 TradingView / 交易所原生指标）
        e12_p = _ema_list(c12_px, 12)
        e26_p = _ema_list(c12_px, 26)
        e52_p = _ema_list(c12_px, 52)
        dif_p = [a - b for a, b in zip(e12_p, e26_p)]
        dea_p = _ema_list(dif_p, 9)
        dif_12h = dif_p[-1]
        dea_12h = dea_p[-1]
        ema26_12h = e26_p[-1]
        ema52_12h = e52_p[-1]

        # 二分反推：若维持 3 根 12H 收盘在此价位，使 12H DIF 正式归零轴的价格
        prev_c12 = c12_px[:-1]
        lo_p, hi_p = last * 0.5, last * 1.8
        for _ in range(36):
            mid_p = 0.5 * (lo_p + hi_p)
            test_arr = prev_c12 + [mid_p, mid_p, mid_p]
            if (_ema_list(test_arr, 12)[-1] - _ema_list(test_arr, 26)[-1]) < 0:
                lo_p = mid_p
            else:
                hi_p = mid_p
        zero_axis_3bar = 0.5 * (lo_p + hi_p)

        if dif_12h >= 0:
            zero_axis_status = "已站上零轴(多头)"
        elif abs(dif_12h) / max(last, 1e-9) < 0.025:
            zero_axis_status = "逼近零轴(警戒)"
        else:
            zero_axis_status = "零轴下方(空头)"

    res = {
        "pair": pair,
        "last": round(last, 4),
        "vs_4h_ema20_pct": round((last / ema20_4h - 1.0) * 100.0, 2),
        "vs_4h_ema52_pct": round((last / ema52_4h - 1.0) * 100.0, 2),
        "4h_ema20": round(ema20_4h, 4),
        "4h_ema52": round(ema52_4h, 4),
        "4h_vegas_144": round(vegas_144, 4),
        "4h_vegas_169": round(vegas_169, 4),
        "12h_ema26": round(ema26_12h, 4),
        "12h_ema52": round(ema52_12h, 4),
        "12h_dif": round(dif_12h, 2),
        "12h_dea": round(dea_12h, 2),
        "12h_zero_axis_3bar": round(zero_axis_3bar, 4),
        "12h_zero_axis_status": zero_axis_status,
        "log_fib382": round(fib382, 4),
        "log_fib618": round(fib618, 4),
        "4h_swing_hi": round(hi10, 4),
        "4h_swing_lo": round(lo10, 4),
        "12h_log_macd": macd_12h_state,
    }
    MACRO_ANCHOR_CACHE[pair] = {"ts": now, "data": res}
    return dict(res)


RANKER_CACHE = {"ts": 0.0, "data": None}
RANKER_TTL = 300


def get_pair_ranker(force: bool = False):
    """横向对比各标的距 1D EMA20 压力墙与 12H EMA52 大周期止损距离，输出空头/多头最优性价比选币雷达。"""
    now = time.time()
    if (not force) and RANKER_CACHE["data"] and (now - RANKER_CACHE["ts"] < RANKER_TTL):
        return RANKER_CACHE["data"]

    pairs = ["BTC/USDT:USDT", "ETH/USDT:USDT", "SOL/USDT:USDT", "MSTR/USDT:USDT", "XAU/USDT:USDT"]

    def _eval_one(p):
        try:
            ma = _analyze_pair_4h_12h(p, force=force)
            if "error" in ma:
                return None
            k1d = _fetch_gate_klines(pair_to_gate_contract(p), "1d", limit=60)
            c1d = [x["c"] for x in k1d]
            log_1d = [math.log(max(v, 1e-9)) for v in c1d]
            e20_1d = math.exp(_ema_list(log_1d, 20)[-1]) if len(log_1d) >= 20 else ma["last"]
            last = float(ma["last"])
            e52_12h = float(ma.get("12h_ema52") or last)
            dif_12h = float(ma.get("12h_dif") or 0.0)

            dist_1d = (e20_1d / last - 1.0) * 100.0  # >0 表示现价在 1D EMA20 下方，数字越小越贴近压力墙
            dist_12h_sl = (e52_12h / last - 1.0) * 100.0  # >0 表示空单到 12H EMA52 的止损距离
            dif_pct = (dif_12h / max(last, 1e-9)) * 100.0

            # 计算空头撞墙性价比评分 (0~100)
            score = 50
            if last < e20_1d:
                score += 18
                # 越贴近 1D EMA20 压力墙（0% ~ 4%），止损越近、赔率越高
                if 0.0 <= dist_1d <= 3.5:
                    score += 22
                elif dist_1d <= 7.0:
                    score += 12
                elif dist_1d > 12.0:
                    score -= 10  # 半山腰追空扣分
            else:
                # 刚突破 1D EMA20 1.5% 内属于假突破狙击区，超过 3% 则偏多不建议盲空
                if dist_1d >= -1.5:
                    score += 15
                else:
                    score -= 25

            # 12H EMA52 止损成本评估（越窄越划算）
            if 0.5 <= dist_12h_sl <= 6.5:
                score += 15
            elif dist_12h_sl <= 10.5:
                score += 6
            elif dist_12h_sl > 14.0:
                score -= 12

            score = max(0, min(100, int(round(score))))
            if score >= 80:
                verdict = "最优狙击空（贴近1D墙 · 止损近）"
            elif score >= 65:
                verdict = "可做空（结构尚可）"
            elif score >= 45:
                verdict = "半山腰 / 止损偏宽"
            else:
                verdict = "偏多结构 / 暂不盲空"

            return {
                "pair": p,
                "last": round(last, 4),
                "ema20_1d": round(e20_1d, 4),
                "dist_1d_pct": round(dist_1d, 2),
                "ema52_12h": round(e52_12h, 4),
                "dist_12h_sl_pct": round(dist_12h_sl, 2),
                "dif_12h_pct": round(dif_pct, 2),
                "zero_axis_status": ma.get("12h_zero_axis_status", "未知"),
                "short_score": score,
                "verdict": verdict,
            }
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=5) as ex:
        rows = [r for r in ex.map(_eval_one, pairs) if r is not None]
    rows.sort(key=lambda r: r["short_score"], reverse=True)
    res = {
        "ok": True,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "items": rows,
    }
    RANKER_CACHE["ts"] = now
    RANKER_CACHE["data"] = res
    return res


def _call_deepseek(messages):
    if not AI_API_KEY:
        raise RuntimeError("未配置 AI_API_KEY，请在 .env 中填入 Magpie/DeepSeek 密钥")
    models_to_try = [AI_MODEL]
    if AI_FALLBACK_MODEL and AI_FALLBACK_MODEL != AI_MODEL:
        models_to_try.append(AI_FALLBACK_MODEL)

    # 若 AI 网关在本机/内网（如 host.docker.internal:3425），强制绕过系统代理直连，避免被 Clash 代理卡死超时
    is_local_ai = any(h in AI_API_BASE for h in ("host.docker.internal", "127.0.0.1", "localhost"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if is_local_ai else urllib.request.build_opener()

    last_err = None
    for model in models_to_try:
        try:
            payload = json.dumps({
                "model": model,
                "messages": messages,
                "temperature": 0.2,
                "max_tokens": 1100,
            }).encode("utf-8")
            req = urllib.request.Request(
                f"{AI_API_BASE}/chat/completions",
                data=payload,
                headers={
                    "Authorization": f"Bearer {AI_API_KEY}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with opener.open(req, timeout=28) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"].strip()
            return model, content
        except Exception as e:
            last_err = f"{model}: {e}"
    raise RuntimeError(last_err or "DeepSeek API 调用失败")


def generate_ai_brief(force: bool = False):
    now = time.time()
    if (not force) and AI_CACHE["data"] and (now - AI_CACHE["ts"] < AI_CACHE_TTL):
        return AI_CACHE["data"]

    bias_data = read_bias()
    core_pairs = [p for p in ("BTC/USDT:USDT", "ETH/USDT:USDT", "SOL/USDT:USDT", "MSTR/USDT:USDT") if p in bias_data]
    waves = get_all_waves(force=False)

    def _safe_4h(p):
        try:
            return _analyze_pair_4h_12h(p)
        except Exception as e:
            return {"pair": p, "error": str(e)}

    with ThreadPoolExecutor(max_workers=4) as ex:
        snap = list(ex.map(_safe_4h, core_pairs))

    # 组装精简结构化遥测发给 DeepSeek
    telemetry = []
    for item in snap:
        p = item["pair"]
        cfg = bias_data.get(p, {})
        w = waves.get(p, {})
        item["live_bias"] = cfg.get("bias", "NEUTRAL")
        item["live_mode"] = cfg.get("mode", "SWING")
        if w.get("ok"):
            item["1d_wave"] = f"{w['dir']} T1={round(w['t1'],2)} invalid={round(w['invalid'],2)}"
        telemetry.append(item)

    sys_prompt = (
        "你是顶级加密货币量化策略总监，专门为一个「人机协同对数坐标双核合约系统（V41c：AUTO方向 + AUTO长短核 + BTC龙头止损护航）」提供只读辅助决策交叉验证。"
        "系统有两个引擎：SWING(长线V25a，吃大趋势波段) 和 SCALP(短线V29a，84%胜率专打15m 2.5σ极端反抽回EMA20)。"
        "请你严格基于用户提供的实时多周期对数坐标遥测数据，输出极度精炼、可直接执行的中文研判（不超过450字），必须包含以下4点：\n"
        "1. 【当前市场体制】：明确判断属于单边熊 / 弱势调整 / 宽幅震荡 / 真牛市。\n"
        "2. 【推荐组合配置】：明确建议 AUTO+AUTO / SHORT+SWING / SHORT+SCALP / LONG+SCALP / NEUTRAL，并点评当前实盘配置是否合理。\n"
        "3. 【核心多空分水岭】：点出 BTC、ETH、SOL 最关键的压力/支撑与反转失效价位。\n"
        "4. 【Pre-Mortem 交易失败精确原因】：假设现在按主方向开单最终亏损打损，请一针见血列出最可能致死的 2 个精确价位与微观结构失效条件（例如：BTC 放量收复某 4H 颈线、ETH/BTC 强弱背离领涨、或 12H Log-MACD 缩脚逼空）。严禁废话和模棱两可，直击要点。"
    )
    user_prompt = f"当前 UTC 时间: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}\n实时多周期量化遥测 JSON:\n{json.dumps(telemetry, ensure_ascii=False)}"

    t0 = time.time()
    model_used, brief = _call_deepseek([
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_prompt},
    ])
    elapsed = round(time.time() - t0, 1)
    res = {
        "ok": True,
        "model": model_used,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "elapsed_sec": elapsed,
        "brief": brief,
    }
    AI_CACHE["ts"] = now
    AI_CACHE["data"] = res
    return res


HTML_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Freqtrade 多标的组合与波浪控制台</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; background: #0d1117; color: #e6edf3; margin: 0; padding: 16px; }
  .wrap { max-width: 600px; margin: 0 auto; }
  h1 { font-size: 20px; margin-bottom: 6px; }
  .sub { color: #8b949e; font-size: 13px; margin-bottom: 14px; }
  .card { background: #161b22; border: 1px solid #30363d; border-radius: 12px; padding: 14px; margin-bottom: 14px; }
  .global { border-color: #388bfd; background: #131c2e; }
  .row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; gap: 8px; }
  .pair { font-weight: 700; font-size: 16px; }
  .badge { padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; }
  .LONG { background: #133925; color: #3fb950; }
  .SHORT { background: #3d1419; color: #f85149; }
  .NEUTRAL { background: #21262d; color: #8b949e; }
  .btns { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; margin-bottom: 12px; }
  button { border: 1px solid #30363d; border-radius: 8px; padding: 10px; font-weight: 600; cursor: pointer; background: #21262d; color: #e6edf3; }
  button.long:hover, button.long.active { background: #238636; border-color: #2ea043; }
  button.short:hover, button.short.active { background: #da3633; border-color: #f85149; }
  button.neutral:hover, button.neutral.active { background: #484f58; }
  input { width: 100%; box-sizing: border-box; background: #0d1117; border: 1px solid #30363d; color: #e6edf3; border-radius: 8px; padding: 8px; margin-bottom: 10px; }
  .grid3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; }
  .field label { display: block; font-size: 11px; color: #8b949e; margin-bottom: 4px; }
  .field input { margin-bottom: 0; }
  .wave-box { margin-top: 12px; padding-top: 10px; border-top: 1px dashed #30363d; font-size: 12px; color: #c9d1d9; }
  .wave-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
  .wave-tag { font-weight: 700; padding: 2px 8px; border-radius: 6px; font-size: 11px; }
  .wave-down { background: #3d1419; color: #ff7b72; }
  .wave-up { background: #133925; color: #3fb950; }
  .wave-targets { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6px; margin-top: 6px; }
  .wt { background: #0d1117; border: 1px solid #21262d; border-radius: 6px; padding: 6px; text-align: center; }
  .wt small { display: block; color: #8b949e; font-size: 10px; }
  .wt b { color: #79c0ff; font-size: 13px; }
  .warn { color: #f85149; font-weight: 700; margin-top: 6px; }
  #msg { font-size: 13px; color: #58a6ff; min-height: 20px; margin-bottom: 10px; }
</style>
</head>
<body>
<div class="wrap">
  <h1>Gate 组合控制台 · BTC / ETH / SOL / XAU / MSTR / QQQ</h1>
  <div class="sub">V30 长短双核（SWING V25a / SCALP V29a）· 对数波浪雷达 · DeepSeek AI 交叉研判</div>
  <div style="display:flex;gap:8px;margin-bottom:10px">
    <input id="token" type="password" style="margin-bottom:0" placeholder="输入控制口令 (默认 ChangeMe123!)" onkeydown="if(event.key==='Enter'){localStorage.setItem('bias_token',this.value);load();}" />
    <button style="white-space:nowrap;padding:8px 14px" onclick="localStorage.setItem('bias_token',document.getElementById('token').value);load();">解锁</button>
    <button style="white-space:nowrap;padding:8px 12px" onclick="load(true)">刷新波浪</button>
  </div>
  <div id="msg"></div>
  <div class="card" style="border-color:#8957e5;background:#161426">
    <div class="row" style="margin-bottom:8px">
      <span class="pair">🤖 DeepSeek AI 多周期交叉研判</span>
      <button id="ai-btn" style="flex:0 0 auto;padding:6px 12px;background:#8957e5;border-color:#d2a8ff;color:#fff" onclick="askAI(true)">立即研判</button>
    </div>
    <div id="ai-box" style="font-size:12.5px;line-height:1.65;color:#c9d1d9;white-space:pre-wrap">点击「立即研判」，将实时 1D 对数波浪、4H 压力墙与 12H MACD 衰竭状态发给小浣熊 DeepSeek 生成辅助决策建议（仅参考，不自动下单）。</div>
  </div>
  <div id="global-box"></div>
  <div id="list"></div>
</div>
<script>
  const tokenInput = document.getElementById('token');
  tokenInput.value = localStorage.getItem('bias_token') || '';
  tokenInput.addEventListener('change', () => {
    localStorage.setItem('bias_token', tokenInput.value);
    load();
  });

  function fmt(v) {
    if (v === null || v === undefined) return '-';
    return v >= 1000 ? v.toFixed(1) : v.toFixed(2);
  }

  function renderWaveHtml(w) {
    if (!w) return '<div class="wave-box" style="color:#8b949e">波浪测算加载中...</div>';
    if (!w.ok) return `<div class="wave-box" style="color:#8b949e">日线波浪雷达：${w.error || '暂无数据'}</div>`;
    const isDown = w.dir === 'DOWN';
    const cls = isDown ? 'wave-down' : 'wave-up';
    const dirLabel = isDown ? '日线下跌浪 (A→B→C)' : '日线上涨浪 (A→B→C)';
    const invWarn = w.invalidated ? `<div class="warn">⚠️ 现价 ${fmt(w.last)} 已突破失效位 C(${fmt(w.invalid)})，注意复核大方向！</div>` : '';
    return `
      <div class="wave-box">
        <div class="wave-head">
          <span class="wave-tag ${cls}">${dirLabel}</span>
          <span style="color:#8b949e">现价 ${fmt(w.last)} | 失效位 C: <b>${fmt(w.invalid)}</b></span>
        </div>
        <div style="color:#8b949e;font-size:11px">拐点：A(${w.A.date}) ${fmt(w.A.price)} → B(${w.B.date}) ${fmt(w.B.price)} → C(${w.C.date}) ${fmt(w.C.price)}</div>
        <div class="wave-targets">
          <div class="wt"><small>T1 等距 (1.0x)</small><b>${fmt(w.t1)}</b></div>
          <div class="wt"><small>T2 强延伸 (1.272x)</small><b>${fmt(w.t2)}</b></div>
          <div class="wt"><small>T3 黄金 (1.618x)</small><b>${fmt(w.t3)}</b></div>
        </div>
        ${invWarn}
      </div>
    `;
  }

  async function load(forceWave = false) {
    const res = await fetch('/api/bias', { headers: { 'X-Token': tokenInput.value } });
    if (res.status === 401) {
      document.getElementById('msg').textContent = '请输入正确的控制口令';
      return;
    }
    document.getElementById('msg').textContent = '';
    const data = await res.json();
    let waves = {};
    try {
      const wres = await fetch('/api/waves' + (forceWave ? '?force=1' : ''), { headers: { 'X-Token': tokenInput.value } });
      if (wres.ok) waves = await wres.json();
    } catch (e) {}

    const gMax = (data._global && data._global.max_total_layers) ? data._global.max_total_layers : 10.0;
    document.getElementById('global-box').innerHTML = `
      <div class="card global">
        <div class="row" style="margin-bottom:0">
          <span class="pair">全局组合总层数上限（五标的合计）</span>
          <input id="global_max" type="number" min="1" max="10" step="0.5" value="${gMax}" style="width:90px;margin-bottom:0" onchange="saveGlobal(Number(this.value))" />
        </div>
      </div>
    `;

    const list = document.getElementById('list');
    list.innerHTML = '';
    for (const [pair, cfg] of Object.entries(data)) {
      if (pair === '_global') continue;
      const bias = (cfg.bias || 'NEUTRAL').toUpperCase();
      const mode = (cfg.mode || 'SWING').toUpperCase();
      const initL = cfg.initial_layers ?? 1.0;
      const addL = cfg.add_layers ?? 0.5;
      const maxL = cfg.max_layers ?? 3.5;
      const id = pair.replace(/[^a-zA-Z0-9]/g, '_');
      const card = document.createElement('div');
      card.className = 'card';
      card.innerHTML = `
        <div class="row">
          <span class="pair">${pair}</span>
          <span class="badge ${bias}">${bias} · ${mode==='SCALP'?'短线SCALP':'长线SWING'} · 首${initL}层 / +${addL}层 / 顶${maxL}层</span>
        </div>
        <div class="btns">
          <button class="long ${bias==='LONG'?'active':''}" onclick="save('${pair}','LONG','${mode}','${id}')">只做多 LONG</button>
          <button class="neutral ${bias==='NEUTRAL'?'active':''}" onclick="save('${pair}','NEUTRAL','${mode}','${id}')">观望 / 平仓</button>
          <button class="short ${bias==='SHORT'?'active':''}" onclick="save('${pair}','SHORT','${mode}','${id}')">只做空 SHORT</button>
          <button style="${bias==='AUTO'?'background:#0e7490;border-color:#22d3ee;color:#fff':''}" onclick="save('${pair}','AUTO','${mode}','${id}')">🤖 全自动 AUTO</button>
        </div>
        <div class="btns" style="margin-top:-2px">
          <button style="${mode==='SWING'?'background:#1f6feb;border-color:#58a6ff;color:#fff':''}" onclick="save('${pair}','${bias}','SWING','${id}')">📈 长线趋势 SWING (V25a)</button>
          <button style="${mode==='SCALP'?'background:#8957e5;border-color:#d2a8ff;color:#fff':''}" onclick="save('${pair}','${bias}','SCALP','${id}')">⚡ 短线回归 SCALP (V29a)</button>
        </div>
        <div class="grid3">
          <div class="field">
            <label>首仓层数</label>
            <input id="init_${id}" type="number" min="0.5" max="10" step="0.5" value="${initL}" onchange="save('${pair}','${bias}','${mode}','${id}')" />
          </div>
          <div class="field">
            <label>每次加仓(层)</label>
            <input id="add_${id}" type="number" min="0.5" max="5" step="0.5" value="${addL}" onchange="save('${pair}','${bias}','${mode}','${id}')" />
          </div>
          <div class="field">
            <label>单标的上限(层)</label>
            <input id="max_${id}" type="number" min="1" max="10" step="0.5" value="${maxL}" onchange="save('${pair}','${bias}','${mode}','${id}')" />
          </div>
        </div>
        ${renderWaveHtml(waves[pair])}
      `;
      list.appendChild(card);
    }
  }

  async function saveGlobal(max_total_layers) {
    const res = await fetch('/api/bias', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Token': tokenInput.value },
      body: JSON.stringify({ _global: true, max_total_layers })
    });
    if (res.ok) {
      document.getElementById('msg').textContent = `已更新五标的合计总上限 -> ${max_total_layers} 层`;
      load();
    }
  }

  async function askAI(force = false) {
    const box = document.getElementById('ai-box');
    const btn = document.getElementById('ai-btn');
    btn.disabled = true;
    btn.textContent = '研判中...';
    box.textContent = '正在拉取 Gate 实时 4H/12H/1D 对数遥测并请求 DeepSeek 分析...';
    try {
      const res = await fetch('/api/ai_brief' + (force ? '?force=1' : ''), { headers: { 'X-Token': tokenInput.value } });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        box.textContent = '研判失败：' + (data.error || res.status);
      } else {
        box.textContent = `[模型: ${data.model} · ${data.updated_at}]\n\n${data.brief}`;
      }
    } catch (e) {
      box.textContent = '网络异常：' + e;
    } finally {
      btn.disabled = false;
      btn.textContent = '重新研判';
    }
  }

  async function save(pair, bias, mode, id) {
    const initial_layers = Number(document.getElementById('init_' + id).value);
    const add_layers = Number(document.getElementById('add_' + id).value);
    const max_layers = Number(document.getElementById('max_' + id).value);
    const res = await fetch('/api/bias', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Token': tokenInput.value },
      body: JSON.stringify({ pair, bias, mode, initial_layers, add_layers, max_layers })
    });
    if (res.ok) {
      document.getElementById('msg').textContent = `已更新 ${pair} -> ${bias} / ${mode} (首${initial_layers}层, +${add_layers}层, 单顶${max_layers}层)`;
      load();
    } else {
      document.getElementById('msg').textContent = '更新失败，请检查口令或参数范围';
    }
  }
  load();
</script>
</body>
</html>
"""


def read_bias():
    if not BIAS_FILE.exists():
        return {}
    return json.loads(BIAS_FILE.read_text(encoding="utf-8"))


def write_bias(data):
    tmp = BIAS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(BIAS_FILE)


def read_alerts():
    if not ALERTS_FILE.exists():
        return []
    try:
        arr = json.loads(ALERTS_FILE.read_text(encoding="utf-8"))
        return arr if isinstance(arr, list) else []
    except Exception:
        return []


def write_alerts(rules):
    tmp = ALERTS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(rules, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ALERTS_FILE)


def _ft_request(endpoint: str, method: str = "GET", payload=None, timeout: int = 10):
    auth = base64.b64encode(f"{FT_USER}:{FT_PASS}".encode("utf-8")).decode("ascii")
    headers = {"Authorization": f"Basic {auth}"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(f"{FT_API_BASE}/{endpoint.lstrip('/')}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _aggregate_klines(raw, group_size: int):
    if group_size <= 1 or not raw:
        return raw
    out = []
    # Align from the tail so the latest bar is always fresh
    rem = len(raw) % group_size
    start = rem if rem else 0
    for i in range(start, len(raw), group_size):
        chunk = raw[i : i + group_size]
        if not chunk:
            continue
        out.append({
            "t": chunk[0]["t"],
            "o": chunk[0]["o"],
            "h": max(x["h"] for x in chunk),
            "l": min(x["l"] for x in chunk),
            "c": chunk[-1]["c"],
        })
    return out


def _compute_wave_overlay(raw, pair: str, tf: str):
    """Compute non-repainting ZigZag wave trend pivots + log-scale targets for any timeframe."""
    if len(raw) < 12:
        return [], None, None
    base_pct = {
        "15m": 0.014,
        "1h": 0.025,
        "4h": 0.048,
        "1d": 0.080,
        "3d": 0.110,
        "1w": 0.140,
    }.get(tf, 0.04)
    if pair.startswith(("XAU", "QQQ")):
        base_pct *= 0.45

    pivots = []  # (kind, idx, price)
    direction = 0
    last_idx = 0
    last_px = raw[0]["c"]

    for i in range(1, len(raw)):
        h, l = raw[i]["h"], raw[i]["l"]
        if direction == 0:
            if h >= last_px * (1.0 + base_pct):
                pivots.append(("L", last_idx, last_px))
                direction, last_idx, last_px = 1, i, h
            elif l <= last_px * (1.0 - base_pct):
                pivots.append(("H", last_idx, last_px))
                direction, last_idx, last_px = -1, i, l
        elif direction == 1:
            if h > last_px:
                last_idx, last_px = i, h
            elif l <= last_px * (1.0 - base_pct):
                pivots.append(("H", last_idx, last_px))
                direction, last_idx, last_px = -1, i, l
        else:
            if l < last_px:
                last_idx, last_px = i, l
            elif h >= last_px * (1.0 + base_pct):
                pivots.append(("L", last_idx, last_px))
                direction, last_idx, last_px = 1, i, h

    if direction != 0:
        pivots.append(("H" if direction == 1 else "L", last_idx, last_px))

    if len(pivots) < 2:
        return [], None, None

    # Deduplicate same-timestamp pivots just in case
    clean = []
    for kind, idx, px in pivots:
        t = raw[idx]["t"]
        if clean and clean[-1]["time"] == t:
            continue
        clean.append({"time": t, "value": round(px, 4), "kind": kind, "label": "顶" if kind == "H" else "底"})

    # Label the last confirmed A -> B -> C wave leg if available
    wave_targets = None
    confirmed = clean[:-1] if len(clean) >= 4 else clean
    if len(confirmed) >= 3:
        pA, pB, pC = confirmed[-3], confirmed[-2], confirmed[-1]
        pA["label"] = "浪A"
        pB["label"] = "浪B"
        pC["label"] = "浪C"
        if pA["kind"] == "H" and pB["kind"] == "L" and pC["kind"] == "H":
            ratio = pB["value"] / max(pA["value"], 1e-9)
            wave_targets = {
                "dir": "DOWN",
                "t1": round(pC["value"] * (ratio ** 1.0), 4),
                "t1618": round(pC["value"] * (ratio ** 1.618), 4),
                "invalid": pC["value"],
            }
        elif pA["kind"] == "L" and pB["kind"] == "H" and pC["kind"] == "L":
            ratio = pB["value"] / max(pA["value"], 1e-9)
            wave_targets = {
                "dir": "UP",
                "t1": round(pC["value"] * (ratio ** 1.0), 4),
                "t1618": round(pC["value"] * (ratio ** 1.618), 4),
                "invalid": pC["value"],
            }

    # Predictive a -> b -> c wave projection + Fib 0.618/0.786 split levels + Contracting Triangle check
    wave_projection = None
    if len(clean) >= 3 and len(raw) >= 10:
        bar_sec = max(60, int(raw[-1]["t"] - raw[-2]["t"]))
        # Detect contracting triangle on latest 4 pivots (lower highs + higher lows)
        triangle_detected = False
        if len(clean) >= 4:
            p4 = clean[-4:]
            hs = [x["value"] for x in p4 if x["kind"] == "H"]
            ls = [x["value"] for x in p4 if x["kind"] == "L"]
            if len(hs) >= 2 and len(ls) >= 2 and hs[-1] < hs[-2] and ls[-1] > ls[-2]:
                triangle_detected = True

        # Main impulse leg (P1 -> P2) and current counter leg a (P2 -> P3)
        p1, p2, p3 = clean[-3], clean[-2], clean[-1]
        is_up_main = p2["value"] > p1["value"]
        main_span = abs(p2["value"] - p1["value"])
        leg_a_span = abs(p3["value"] - p2["value"])

        if main_span > 1e-9 and leg_a_span > 1e-9:
            if is_up_main:
                # Up main leg (P1->P2), down counter leg a (P2->P3): project b bounce up, then c drop down
                fib_382 = round(p2["value"] - 0.382 * main_span, 4)
                fib_500 = round(p2["value"] - 0.500 * main_span, 4)
                fib_618 = round(p2["value"] - 0.618 * main_span, 4)
                fib_786 = round(p2["value"] - 0.786 * main_span, 4)
                b_px = round(p3["value"] + 0.45 * leg_a_span, 4)
                c_raw = b_px * (p3["value"] / max(p2["value"], 1e-9))
                # Only clamp above p1 when p1 is actually below p3 (still inside main leg retracement)
                if p1["value"] < p3["value"]:
                    c_px = round(max(p1["value"] + 0.06 * main_span, min(c_raw, p3["value"] * 0.992)), 4)
                else:
                    c_px = round(c_raw, 4)
                proj_dir = "DOWN"
            else:
                # Down main leg (P1->P2), up counter leg a (P2->P3): project b pullback down, then c rally up
                fib_382 = round(p2["value"] + 0.382 * main_span, 4)
                fib_500 = round(p2["value"] + 0.500 * main_span, 4)
                fib_618 = round(p2["value"] + 0.618 * main_span, 4)
                fib_786 = round(p2["value"] + 0.786 * main_span, 4)
                b_px = round(p3["value"] - 0.45 * leg_a_span, 4)
                c_raw = b_px * (p3["value"] / max(p2["value"], 1e-9))
                if p1["value"] > p3["value"]:
                    c_px = round(min(p1["value"] - 0.06 * main_span, max(c_raw, p3["value"] * 1.008)), 4)
                else:
                    c_px = round(c_raw, 4)
                proj_dir = "UP"

            t_a = int(raw[-1]["t"]) if p3["time"] >= raw[-1]["t"] else int(p3["time"])
            step_bars = max(4, min(14, int(round(max(1, (p3["time"] - p2["time"]) / bar_sec) * 0.65))))
            t_b = int(raw[-1]["t"]) + step_bars * bar_sec
            t_c = t_b + int(round(step_bars * 1.4)) * bar_sec

            wave_projection = {
                "dir": proj_dir,
                "triangle_detected": triangle_detected,
                "fib_382": fib_382,
                "fib_500": fib_500,
                "fib_618": fib_618,
                "fib_786": fib_786,
                "path": [
                    {"time": t_a, "value": p3["value"], "label": "当前a"},
                    {"time": t_b, "value": b_px, "label": "预演b(弱反抽)"},
                    {"time": t_c, "value": c_px, "label": "预演c(目标区)"},
                ],
            }

    return clean, wave_targets, wave_projection


def _compute_liquidity_zones(raw, wave_pivots, pair: str):
    """Identify top 2 overhead Resistance/Supply liquidity zones and top 2 Support/Demand zones."""
    if len(raw) < 20:
        return []
    last_close = raw[-1]["c"]
    # ATR(14) for natural zone thickness
    trs = []
    for i in range(1, len(raw)):
        h, l, pc = raw[i]["h"], raw[i]["l"], raw[i - 1]["c"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    atr14 = sum(trs[-14:]) / max(len(trs[-14:]), 1)
    half_band = max(atr14 * 0.35, last_close * (0.002 if pair.startswith(("XAU", "QQQ")) else 0.0035))
    cluster_tol = half_band * 2.4

    # Collect candidate swing highs/lows from local 5-bar fractals + wave_pivots with timestamps
    highs = []  # (price, ts, src)
    lows = []
    for i in range(2, len(raw) - 2):
        h = raw[i]["h"]
        l = raw[i]["l"]
        t = raw[i]["t"]
        if h >= raw[i - 1]["h"] and h >= raw[i - 2]["h"] and h >= raw[i + 1]["h"] and h >= raw[i + 2]["h"]:
            highs.append((h, t, "fractal"))
        if l <= raw[i - 1]["l"] and l <= raw[i - 2]["l"] and l <= raw[i + 1]["l"] and l <= raw[i + 2]["l"]:
            lows.append((l, t, "fractal"))
    for wp in (wave_pivots or []):
        if wp["kind"] == "H":
            highs.append((wp["value"], wp["time"], "wave"))
        else:
            lows.append((wp["value"], wp["time"], "wave"))

    def cluster_levels(items):
        # Each cluster: {mean, score, fractal_hits, wave_hits, last_ts}
        clusters = []
        for lv, ts, src in sorted(items, key=lambda x: x[0]):
            w = 2 if src == "wave" else 1
            placed = False
            for c in clusters:
                if abs(lv - c["mean"]) <= cluster_tol:
                    new_score = c["score"] + w
                    c["mean"] = (c["mean"] * c["score"] + lv * w) / new_score
                    c["score"] = new_score
                    if src == "wave":
                        c["wave_hits"] += 1
                    else:
                        c["fractal_hits"] += 1
                    if ts > c["last_ts"]:
                        c["last_ts"] = ts
                    placed = True
                    break
            if not placed:
                clusters.append({
                    "mean": lv,
                    "score": w,
                    "fractal_hits": 0 if src == "wave" else 1,
                    "wave_hits": 1 if src == "wave" else 0,
                    "last_ts": ts,
                })
        return clusters

    res_clusters = [c for c in cluster_levels(highs) if last_close * 1.001 < c["mean"] <= last_close * 1.20]
    sup_clusters = [c for c in cluster_levels(lows) if last_close * 0.80 <= c["mean"] < last_close * 0.999]
    res_clusters.sort(key=lambda c: (abs(c["mean"] - last_close) / max(c["score"], 1)))
    sup_clusters.sort(key=lambda c: (abs(c["mean"] - last_close) / max(c["score"], 1)))

    def fmt_ts(ts_val):
        try:
            return datetime.fromtimestamp(int(ts_val), tz=timezone.utc).strftime("%m-%d %H:%M UTC")
        except Exception:
            return "-"

    def strength_label(score):
        if score >= 7:
            return "极强"
        if score >= 4:
            return "较强"
        return "常规"

    zones = []
    for idx, c in enumerate(res_clusters[:2], 1):
        mid = c["mean"]
        lo = round(mid - half_band, 4)
        hi = round(mid + half_band, 4)
        cnt = c["score"]
        fh, wh = c["fractal_hits"], c["wave_hits"]
        dist_pct = round((mid / last_close - 1.0) * 100.0, 2)
        zones.append({
            "kind": "resistance",
            "low": lo,
            "high": hi,
            "touches": cnt,
            "fractal_hits": fh,
            "wave_hits": wh,
            "last_test": fmt_ts(c["last_ts"]),
            "dist_pct": dist_pct,
            "band_width": round(half_band * 2, 4),
            "strength": strength_label(cnt),
            "label": f"阻力/流动性{idx} (×{cnt})",
            "reason": (
                f"历史 {fh} 次 5K 局部高点" + (f" + {wh} 次波浪主顶" if wh > 0 else "") +
                "在此密集受阻聚类，上方堆积大量空头止损单与追多突破单（买方流动性 BSL），"
                "主力常借此扫损后反转，或放量站稳上方则触发逼空加速。"
            ),
        })
    for idx, c in enumerate(sup_clusters[:2], 1):
        mid = c["mean"]
        lo = round(mid - half_band, 4)
        hi = round(mid + half_band, 4)
        cnt = c["score"]
        fh, wh = c["fractal_hits"], c["wave_hits"]
        dist_pct = round((mid / last_close - 1.0) * 100.0, 2)
        zones.append({
            "kind": "support",
            "low": lo,
            "high": hi,
            "touches": cnt,
            "fractal_hits": fh,
            "wave_hits": wh,
            "last_test": fmt_ts(c["last_ts"]),
            "dist_pct": dist_pct,
            "band_width": round(half_band * 2, 4),
            "strength": strength_label(cnt),
            "label": f"支撑/流动性{idx} (×{cnt})",
            "reason": (
                f"历史 {fh} 次 5K 局部低点" + (f" + {wh} 次波浪主底" if wh > 0 else "") +
                "在此密集承接聚类，下方堆积大量多头止损单（卖方流动性 SSL），"
                "缩量回踩此区易获支撑反弹，放量跌破则易触发连环止损瀑布。"
            ),
        })
    return zones


def _compute_price_channel(raw, pair: str):
    """Detect recent parallel / narrow price channel (OLS regression + 95th-pct envelope)."""
    n = min(60, len(raw))
    if n < 20:
        return None
    seg = raw[-n:]
    xs = list(range(n))
    ys = [b["c"] for b in seg]
    x_mean = (n - 1) / 2.0
    y_mean = sum(ys) / n
    sxx = sum((x - x_mean) ** 2 for x in xs)
    if sxx <= 1e-9 or y_mean <= 1e-9:
        return None
    sxy = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = y_mean - slope * x_mean

    preds = [intercept + slope * x for x in xs]
    ss_res = sum((y - p) ** 2 for y, p in zip(ys, preds))
    ss_tot = sum((y - y_mean) ** 2 for y in ys)
    r2 = max(0.0, 1.0 - ss_res / ss_tot) if ss_tot > 1e-12 else 0.0

    # Use 95th percentile of upper/lower wick deviations so a single outlier wick doesn't distort the channel
    up_devs = sorted(b["h"] - p for b, p in zip(seg, preds))
    dn_devs = sorted(p - b["l"] for b, p in zip(seg, preds))
    idx95 = min(n - 1, max(0, int(round(0.95 * (n - 1)))))
    up_off = max(0.0, up_devs[idx95])
    dn_off = max(0.0, dn_devs[idx95])

    mid_start, mid_end = preds[0], preds[-1]
    width_pct = ((up_off + dn_off) / max(mid_end, 1e-9)) * 100.0
    slope_total_pct = ((mid_end - mid_start) / max(mid_start, 1e-9)) * 100.0

    narrow_thresh = 2.6 if pair.startswith(("XAU", "QQQ")) else 5.2
    is_narrow = width_pct <= narrow_thresh

    if abs(slope_total_pct) < (0.8 if pair.startswith(("XAU", "QQQ")) else 1.8):
        kind = "flat_narrow" if is_narrow else "flat_wide"
        name = "水平窄通道" if is_narrow else "横盘宽通道"
    elif slope > 0:
        kind = "up_narrow" if is_narrow else "up_wide"
        name = "上升窄通道" if is_narrow else "上升通道"
    else:
        kind = "down_narrow" if is_narrow else "down_wide"
        name = "下降窄通道" if is_narrow else "下降通道"

    t0, t1 = int(seg[0]["t"]), int(seg[-1]["t"])
    return {
        "kind": kind,
        "is_narrow": is_narrow,
        "width_pct": round(width_pct, 2),
        "r2": round(r2, 2),
        "label": f"{name} · 宽{width_pct:.1f}%",
        "upper": [
            {"time": t0, "value": round(mid_start + up_off, 4)},
            {"time": t1, "value": round(mid_end + up_off, 4)},
        ],
        "mid": [
            {"time": t0, "value": round(mid_start, 4)},
            {"time": t1, "value": round(mid_end, 4)},
        ],
        "lower": [
            {"time": t0, "value": round(mid_start - dn_off, 4)},
            {"time": t1, "value": round(mid_end - dn_off, 4)},
        ],
    }


def get_pair_chart_data(pair: str, timeframe: str = "15m", limit: int = 320):
    tf = timeframe if timeframe in ("15m", "1h", "4h", "1d", "3d", "1w") else "15m"
    limit = max(60, min(500, int(limit)))
    contract = pair_to_gate_contract(pair)
    if tf == "1w":
        raw = _fetch_gate_klines(contract, "7d", limit=min(limit, 200))
    elif tf == "3d":
        raw_1d = _fetch_gate_klines(contract, "1d", limit=min(limit * 3, 600))
        raw = _aggregate_klines(raw_1d, 3)
    elif tf == "1d":
        raw = _fetch_gate_klines(contract, "1d", limit=min(limit, 300))
    else:
        raw = _fetch_gate_klines(contract, tf, limit=min(limit, 360))
    closes = [x["c"] for x in raw]
    log_c = [math.log(max(c, 1e-9)) for c in closes]
    e20 = [math.exp(v) for v in _ema_list(log_c, 20)]
    e52 = [math.exp(v) for v in _ema_list(log_c, 52)]

    candles = [
        {"time": x["t"], "open": x["o"], "high": x["h"], "low": x["l"], "close": x["c"]}
        for x in raw
    ]
    ema20 = [{"time": raw[i]["t"], "value": round(e20[i], 4)} for i in range(len(raw))]
    ema52 = [{"time": raw[i]["t"], "value": round(e52[i], 4)} for i in range(len(raw))]
    wave_pivots, wave_targets, wave_projection = _compute_wave_overlay(raw, pair, tf)
    zones = _compute_liquidity_zones(raw, wave_pivots, pair)
    channel = _compute_price_channel(raw, pair)
    macro_anchors = None
    try:
        ma = _analyze_pair_4h_12h(pair, force=False)
        if "error" not in ma:
            macro_anchors = ma
    except Exception:
        macro_anchors = None

    # Read open & recent closed trades for this pair from live SQLite (read-only)
    open_trade = None
    markers = []
    if LIVE_DB_FILE.exists() and raw:
        min_t = raw[0]["t"]
        try:
            con = sqlite3.connect(f"file:{LIVE_DB_FILE}?mode=ro", uri=True, timeout=5)
            rows = con.execute(
                "SELECT id, is_short, is_open, open_rate, close_rate, stop_loss, open_date, close_date, close_profit_abs "
                "FROM trades WHERE pair=? ORDER BY id DESC LIMIT 30",
                (pair,),
            ).fetchall()
            con.close()
            for r in rows:
                tid, is_short, is_open, open_r, close_r, sl, od, cd, pnl = r
                if is_open and open_trade is None:
                    open_trade = {
                        "trade_id": tid,
                        "is_short": bool(is_short),
                        "open_rate": float(open_r or 0.0),
                        "stop_loss": float(sl or 0.0),
                    }
                if od:
                    try:
                        ots = int(datetime.fromisoformat(str(od).replace("Z", "+00:00")).replace(tzinfo=timezone.utc).timestamp())
                        if ots >= min_t:
                            markers.append({
                                "time": ots,
                                "position": "aboveBar" if is_short else "belowBar",
                                "color": "#ff4d6a" if is_short else "#00d68f",
                                "shape": "arrowDown" if is_short else "arrowUp",
                                "text": f"#{tid} {'空' if is_short else '多'}",
                            })
                    except Exception:
                        pass
                if (not is_open) and cd:
                    try:
                        cts = int(datetime.fromisoformat(str(cd).replace("Z", "+00:00")).replace(tzinfo=timezone.utc).timestamp())
                        if cts >= min_t:
                            p_val = float(pnl or 0.0)
                            markers.append({
                                "time": cts,
                                "position": "belowBar" if is_short else "aboveBar",
                                "color": "#22d3ee" if p_val >= 0 else "#f59e0b",
                                "shape": "circle",
                                "text": f"平 {p_val:+.2f}U",
                            })
                    except Exception:
                        pass
        except Exception:
            pass

    markers.sort(key=lambda m: m["time"])
    return {
        "ok": True,
        "pair": pair,
        "timeframe": tf,
        "candles": candles,
        "ema20": ema20,
        "ema52": ema52,
        "wave_pivots": wave_pivots,
        "wave_targets": wave_targets,
        "wave_projection": wave_projection,
        "zones": zones,
        "channel": channel,
        "macro_anchors": macro_anchors,
        "open_trade": open_trade,
        "markers": markers,
    }


def get_history_analytics():
    starting_cap = 100.0
    trades = []
    curve = []
    pair_pnl = {}
    wins = 0
    gross_win = 0.0
    gross_loss = 0.0

    if LIVE_DB_FILE.exists():
        try:
            con = sqlite3.connect(f"file:{LIVE_DB_FILE}?mode=ro", uri=True, timeout=5)
            rows = con.execute(
                "SELECT id, pair, is_short, open_rate, close_rate, stake_amount, leverage, "
                "close_profit_abs, close_profit, open_date, close_date, enter_tag, exit_reason "
                "FROM trades WHERE is_open=0 ORDER BY close_date ASC, id ASC"
            ).fetchall()
            con.close()

            cum_eq = starting_cap
            seen_ts = set()
            for r in rows:
                tid, pair, is_short, o_r, c_r, stake, lev, pnl_abs, pnl_pct, od, cd, etag, ereason = r
                pnl = float(pnl_abs or 0.0)
                pct = float(pnl_pct or 0.0) * 100.0
                cum_eq += pnl
                if pnl > 0:
                    wins += 1
                    gross_win += pnl
                elif pnl < 0:
                    gross_loss += abs(pnl)
                sym = pair.split("/")[0]
                pair_pnl[sym] = round(pair_pnl.get(sym, 0.0) + pnl, 3)

                ts = 0
                if cd:
                    try:
                        ts = int(datetime.fromisoformat(str(cd).replace("Z", "+00:00")).replace(tzinfo=timezone.utc).timestamp())
                    except Exception:
                        ts = 0
                if ts > 0:
                    while ts in seen_ts:
                        ts += 1
                    seen_ts.add(ts)
                    if not curve:
                        curve.append({"time": ts - 3600, "value": round(starting_cap, 2)})
                    curve.append({"time": ts, "value": round(cum_eq, 2)})

                trades.append({
                    "trade_id": tid,
                    "pair": pair,
                    "symbol": sym,
                    "is_short": bool(is_short),
                    "open_rate": float(o_r or 0.0),
                    "close_rate": float(c_r or 0.0),
                    "stake_amount": float(stake or 0.0),
                    "leverage": float(lev or 10.0),
                    "profit_abs": round(pnl, 4),
                    "profit_pct": round(pct, 2),
                    "open_date": str(od or "")[:16],
                    "close_date": str(cd or "")[:16],
                    "enter_tag": str(etag or "-"),
                    "exit_reason": str(ereason or "-"),
                })
        except Exception as e:
            return {"ok": False, "error": str(e)}

    total_n = len(trades)
    win_rate = round((wins / total_n * 100.0), 1) if total_n > 0 else 0.0
    pf = round(gross_win / gross_loss, 2) if gross_loss > 1e-6 else (99.0 if gross_win > 0 else 0.0)
    total_realized = round(sum(t["profit_abs"] for t in trades), 3)
    trades.reverse()  # newest first for ledger table
    return {
        "ok": True,
        "stats": {
            "starting_capital": starting_cap,
            "total_trades": total_n,
            "wins": wins,
            "losses": total_n - wins,
            "win_rate": win_rate,
            "profit_factor": pf,
            "total_realized": total_realized,
            "pair_pnl": pair_pnl,
        },
        "equity_curve": curve,
        "trades": trades,
    }


def get_live_portfolio():
    out = {
        "ok": False,
        "state": "offline",
        "runmode": "live",
        "equity": 0.0,
        "starting_capital": 100.0,
        "realized_profit": 0.0,
        "unrealized_profit": 0.0,
        "used_layers": 0.0,
        "dd_throttled": False,
        "equity_ath": 0.0,
        "open_trades": [],
    }
    try:
        cfg = _ft_request("show_config", timeout=6)
        bal = _ft_request("balance", timeout=6)
        st = _ft_request("status", timeout=6)
        prof = _ft_request("profit", timeout=6)
        out["ok"] = True
        out["state"] = str(cfg.get("state", "running"))
        out["runmode"] = str(cfg.get("runmode", "live"))
        open_trades = st if isinstance(st, list) else []
        out["open_trades"] = open_trades

        unreal = sum(float(t.get("profit_abs") or 0.0) for t in open_trades)
        starting_cap = float(bal.get("starting_capital") or prof.get("starting_balance") or 100.0)
        realized = float(prof.get("profit_closed_coin") or 0.0)
        wallet_total = float(bal.get("total") or 0.0)
        bot_total = float(bal.get("total_bot") or 0.0)
        # 若配置了 available_capital 硬锁，优先使用机器人托管净值（total_bot / starting_cap + realized + unreal），
        # 绝不把账户里人工额外存入的闲置 USDT 混入机器人净值与层数计算。
        if bot_total > 0 and (wallet_total - bot_total) > 5.0:
            equity = starting_cap + realized + unreal
        else:
            equity = bot_total if bot_total > 0 else wallet_total

        nom_total = sum(float(t.get("stake_amount") or 0.0) * float(t.get("leverage") or 10.0) for t in open_trades)
        out["equity"] = round(equity, 4)
        out["wallet_total"] = round(wallet_total, 4)
        out["starting_capital"] = round(starting_cap, 4)
        out["realized_profit"] = round(realized, 4)
        out["unrealized_profit"] = round(unreal, 4)
        out["used_layers"] = round(nom_total / max(equity, 1.0), 3)

        if ATH_FILE.exists():
            try:
                ath = json.loads(ATH_FILE.read_text(encoding="utf-8"))
                out["equity_ath"] = float(ath.get("equity_ath") or 0.0)
                out["dd_throttled"] = bool(ath.get("throttled") or False)
            except Exception:
                pass
    except Exception as e:
        out["error"] = str(e)
    return out


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, content_type="application/json"):
        raw = body.encode("utf-8") if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Token, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.end_headers()
        self.wfile.write(raw)

    def _proxy_freqtrade(self, method: str):
        """Transparently proxy /api/v1/* to internal freqtrade:8080 so Android APK & RPC clients work identically."""
        target_url = f"http://freqtrade:8080{self.path}"
        headers = {}
        for h in ("Authorization", "Content-Type", "Accept"):
            if self.headers.get(h):
                headers[h] = self.headers.get(h)
        body = None
        if method in ("POST", "PUT", "DELETE"):
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b""
        req = urllib.request.Request(target_url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read()
                ct = resp.headers.get("Content-Type", "application/json")
                self.send_response(resp.status)
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Token, Authorization")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
                self.end_headers()
                self.wfile.write(raw)
        except HTTPError as e:
            raw = e.read()
            self.send_response(e.code)
            self.send_header("Content-Type", e.headers.get("Content-Type", "application/json"))
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(raw)
        except Exception as e:
            self._send(502, {"error": f"freqtrade upstream error: {e}"})

    def _auth(self):
        return self.headers.get("X-Token", "") == TOKEN

    def do_OPTIONS(self):
        self._send(200, {"ok": True})

    def do_DELETE(self):
        if urlparse(self.path).path.startswith("/api/v1/"):
            return self._proxy_freqtrade("DELETE")
        self._send(404, {"error": "not found"})

    def _serve_static_file(self, file_path: Path):
        raw = file_path.read_bytes()
        ctype, _ = mimetypes.guess_type(str(file_path))
        if not ctype:
            ctype = "application/octet-stream"
        if ctype.startswith(("text/", "application/javascript", "application/json", "image/svg")):
            ctype = f"{ctype}; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        if "/assets/" in str(file_path).replace("\\", "/"):
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        else:
            self.send_header("Cache-Control", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(raw)

    def _serve_spa_index(self):
        dist_index = WEB_DIST_DIR / "index.html"
        if dist_index.is_file():
            return self._serve_static_file(dist_index)
        html = INDEX_HTML_FILE.read_text(encoding="utf-8") if INDEX_HTML_FILE.exists() else HTML_PAGE
        self._send(200, html, "text/html")

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/v1/"):
            return self._proxy_freqtrade("GET")
        if parsed.path == "/legacy":
            html = INDEX_HTML_FILE.read_text(encoding="utf-8") if INDEX_HTML_FILE.exists() else HTML_PAGE
            return self._send(200, html, "text/html")
        if parsed.path in ("/", "/graph", "/trade", "/dashboard", "/backtest", "/overview", "/terminal", "/control", "/analytics", "/copilot"):
            return self._serve_spa_index()
        elif parsed.path == "/api/bias":
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})
            self._send(200, read_bias())
        elif parsed.path == "/api/alerts":
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})
            self._send(200, read_alerts())
        elif parsed.path == "/api/live_portfolio":
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})
            self._send(200, get_live_portfolio())
        elif parsed.path == "/api/history":
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})
            self._send(200, get_history_analytics())
        elif parsed.path == "/api/candles":
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})
            qs = parse_qs(parsed.query or "")
            pair = (qs.get("pair") or ["BTC/USDT:USDT"])[0]
            tf = (qs.get("timeframe") or ["15m"])[0]
            limit = int((qs.get("limit") or ["200"])[0])
            try:
                self._send(200, get_pair_chart_data(pair, tf, limit))
            except Exception as e:
                self._send(500, {"ok": False, "error": str(e)})
        elif parsed.path == "/api/waves":
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})
            force = "force=1" in (parsed.query or "")
            self._send(200, get_all_waves(force=force))
        elif parsed.path == "/api/ranker":
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})
            force = "force=1" in (parsed.query or "")
            self._send(200, get_pair_ranker(force=force))
        elif parsed.path == "/api/ai_brief":
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})
            force = "force=1" in (parsed.query or "")
            try:
                self._send(200, generate_ai_brief(force=force))
            except Exception as e:
                self._send(500, {"ok": False, "error": str(e)})
        else:
            # Serve built React static assets from WEB_DIST_DIR (with path-traversal guard)
            if WEB_DIST_DIR.is_dir() and not parsed.path.startswith("/api/"):
                rel = parsed.path.lstrip("/")
                if rel:
                    candidate = (WEB_DIST_DIR / rel).resolve()
                    try:
                        candidate.relative_to(WEB_DIST_DIR.resolve())
                        if candidate.is_file():
                            return self._serve_static_file(candidate)
                    except ValueError:
                        pass
            self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path.startswith("/api/v1/"):
            return self._proxy_freqtrade("POST")
        if not self._auth():
            return self._send(401, {"error": "unauthorized"})
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        payload = json.loads(raw_body or "{}")

        if path == "/api/alerts":
            if not isinstance(payload, list):
                return self._send(400, {"error": "alerts payload must be a list"})
            write_alerts(payload)
            return self._send(200, {"ok": True, "rules": payload})

        if path == "/api/alerts/test":
            try:
                from notifier import send_email
                ok = send_email("Quant Bias Cockpit 测试邮件", "来自 :18081 Obsidian 控制台的实时连通性测试成功！")
                return self._send(200, {"ok": ok})
            except Exception as e:
                return self._send(500, {"ok": False, "error": str(e)})

        if path == "/api/forceexit":
            tid = payload.get("tradeid")
            if not tid:
                return self._send(400, {"error": "missing tradeid"})
            try:
                res = _ft_request("forceexit", method="POST", payload={"tradeid": str(tid), "ordertype": "market"}, timeout=15)
                return self._send(200, {"ok": True, "result": res})
            except Exception as e:
                return self._send(500, {"ok": False, "error": str(e)})

        if path != "/api/bias":
            return self._send(404, {"error": "not found"})

        data = read_bias()
        if payload.get("_global"):
            g_max = max(1.0, min(10.0, float(payload.get("max_total_layers", 10.0))))
            data["_global"] = {"max_total_layers": g_max}
            write_bias(data)
            return self._send(200, {"ok": True, "data": data})

        pair = payload.get("pair")
        bias = str(payload.get("bias", "NEUTRAL")).upper()
        mode = str(payload.get("mode", "SWING")).upper()
        if mode not in ("SWING", "SCALP", "AUTO"):
            mode = "SWING"
        initial_layers = max(0.5, min(10.0, float(payload.get("initial_layers", 1.0))))
        add_layers = max(0.5, min(5.0, float(payload.get("add_layers", 0.5))))
        max_layers = max(initial_layers, min(10.0, float(payload.get("max_layers", 3.5))))
        if not pair or bias not in ("LONG", "SHORT", "NEUTRAL", "AUTO"):
            return self._send(400, {"error": "invalid payload"})

        prev = data.get(pair, {}) if isinstance(data.get(pair), dict) else {}
        entry = {
            "bias": bias,
            "mode": mode,
            "initial_layers": initial_layers,
            "add_layers": add_layers,
            "max_layers": max_layers,
        }
        if "manual_sl" in payload:
            msl = payload.get("manual_sl")
            if msl is not None and str(msl).strip() != "":
                val = float(msl)
                if val > 0:
                    entry["manual_sl"] = val
        elif prev.get("manual_sl"):
            entry["manual_sl"] = prev["manual_sl"]

        if "note" in payload:
            entry["note"] = str(payload.get("note") or "")
        elif prev.get("note"):
            entry["note"] = prev["note"]

        data[pair] = entry
        write_bias(data)
        self._send(200, {"ok": True, "data": data})


if __name__ == "__main__":
    try:
        from notifier import start_notifier_daemon
        start_notifier_daemon()
    except Exception as e:
        print(f"[server] notifier start err: {e}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8081), Handler).serve_forever()
