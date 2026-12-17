# Quant Bias Engine — Android Mobile App (APK) Design & Engineering Specification

> **For Human Designers, Flutter/Mobile Contributors, and AI Coding Agents**:
> This document is the single source of truth for building an institutional-grade Android `.apk` companion app for **Quant Bias Engine** (`quant-bias-engine`). The backend (`:18080` Freqtrade REST API + `:18081` Bias Control Panel API) is already live and decoupled. Build the mobile client directly against the API contracts below.

---

## 1. Product Goal & Design Philosophy

Replace the minimalist web admin table with a **sleek, high-craft dark-mode quantitative trading cockpit** designed for one-handed mobile operation over private mesh networks (EasyTier / Tailscale / ZeroTier).

### Visual Direction ("Obsidian Terminal × Linear Craft")
- **Theme**: Deep obsidian dark-first UI (OLED-friendly, zero visual clutter, high contrast for numeric data).
- **Color Tokens**:
  - Background Canvas: `#090C10`
  - Elevated Card Surface: `#11161F` with `1px` subtle border `rgba(255, 255, 255, 0.07)`
  - Glass Highlight / Modal: `rgba(22, 29, 41, 0.88)` + `backdrop-filter: blur(16px)`
  - Primary Text: `#F0F6FC` | Secondary Muted: `#8B949E`
  - Semantic Signals:
    - **LONG / Profit**: `#00D68F` (Emerald)
    - **SHORT / Loss / Danger**: `#FF4D6A` (Crimson)
    - **AUTO / AI / Active Mode**: `#22D3EE` (Electric Cyan)
    - **SCALP / Warning**: `#A855F7` (Violet) / `#F59E0B` (Amber)
    - **NEUTRAL / Flat**: `#64748B` (Slate)
- **Typography**:
  - UI Labels: `Inter` / `Noto Sans SC`
  - All Prices, PnL, Ratios, Layers: **`JetBrains Mono`** with `font-variant-numeric: tabular-nums` (zero jitter when live prices tick).
- **Interaction Craft**:
  - Haptic feedback on bias toggles (`LONG / NEUTRAL / SHORT / AUTO`).
  - **Slide-to-Confirm** (never single-tap!) for destructive actions (`Force Exit Trade`, `Emergency Close All`).
  - Smooth `220ms cubic-bezier(0.22, 1, 0.36, 1)` transitions; skeleton shimmer loaders (never blocking spinners).

---

## 2. Tech Stack & Open-Source License Redline

> **MANDATORY LICENSE RULE**: Strictly **NO GPL / AGPL / SSPL** dependencies. Only **MIT / Apache-2.0 / BSD-2-Clause / BSD-3-Clause / ISC / Zlib / MPL-2.0** packages are permitted.

### Recommended Stack (Pick One)
1. **Option A (Preferred — Native Performance)**: **Flutter 3.24+** (`BSD-3-Clause`)
   - State: `riverpod` (MIT) | HTTP: `dio` (MIT) | Charts: `fl_chart` (MIT) | Secure Storage: `flutter_secure_storage` (BSD-3-Clause)
   - Build target: `flutter build apk --release --split-per-abi`
2. **Option B (Fastest Web-to-APK)**: **React 18 + Vite + Tailwind CSS + Capacitor 6** (all `MIT`)
   - Build target: `npm run build && npx cap sync android && ./gradlew assembleRelease`

---

## 3. Information Architecture (4 Bottom Tabs)

```text
┌──────────────────────────────────────────────────────────┐
│  [1] 持仓总览      [2] 策略控盘      [3] AI 雷达     [4] 警报设置 │
│  (Portfolio)     (Control)       (AI & Wave)    (Alerts)  │
└──────────────────────────────────────────────────────────┘
```

### Tab 1 · 持仓总览 (`Portfolio`)
1. **Hero Equity Card**:
   - Live Total Balance (`USDT`), Total Realized + Unrealized PnL (`+USDT` & `+%`).
   - **Portfolio Exposure Meter**: Used Layers / Global Max Layers (e.g., `2.46 / 10.0 层`) rendered as a sleek segmented progress bar.
   - **V24a Drawdown Status Pill**: Green `Full Speed (1.0x)` or Amber `DD Throttled (0.6x)`.
2. **Open Positions List** (from `GET :18080/api/v1/status`):
   - Each card displays: Pair, `LONG/SHORT` pill, `SWING/SCALP` tag, Entry Price vs Live Price, Unrealized PnL (`USDT` & `%`), Margin & Nominal Size.
   - **Visual Risk Bar**: Horizontal range bar showing `[Exchange SL] <--- [Entry] ---> [Current] ---> [BE +2%/+3.5%]`.
   - Tap to expand full order details; **Slide-to-Confirm `市价平仓 (Force Exit)`**.
3. **Quick Trade History Drawer**: Last 20 closed trades with Win/Loss badge, duration, and realized PnL.

### Tab 2 · 策略控盘 (`Control Matrix`)
1. **Global Layer Cap Bar**: Interactive stepper (`1.0 ~ 10.0 层`) calling `POST :18081/api/bias` with `{"_global": true, "max_total_layers": X}`.
2. **Per-Pair Control Cards** (`BTC`, `ETH`, `SOL`, `XAU`, `MSTR`, `QQQ`):
   - **4-Way Segmented Direction Control**: `LONG` | `NEUTRAL` | `SHORT` | `🤖 AUTO`
   - **2-Way Engine Mode Pill**: `📈 SWING (V25a+V33b)` | `⚡ SCALP (V29a)`
   - **Collapsible Risk Drawer**: `initial_layers`, `add_layers`, `max_layers`, optional `manual_sl` (major-low wide SL anchor), and `note`.
   - Instant optimistic update + toast confirmation.

### Tab 3 · AI 雷达 (`Wave Radar & DeepSeek Copilot`)
1. **DeepSeek AI Cross-Validation Briefing Card** (`GET :18081/api/ai_brief`):
   - One-tap **"刷新 AI 研报"** button (`?force=1`), model badge (`DeepSeek`), timestamp, and clean rendered Markdown summary (macro consensus, conflict alerts, risk tips).
2. **1D Log-Scale Elliott Wave Radar Cards** (`GET :18081/api/waves`):
   - Visual `A → B → C` pivot badge, Invalidation Price `C` warning banner (if breached), and horizontal target ladder (`T1 1.0x`, `T2 1.272x`, `T3 1.618x`) showing where current price sits.

### Tab 4 · 警报与连接 (`Alerts & Settings`)
1. **Connection Profiles** (stored encrypted in Android Keystore):
   - Freqtrade Engine URL (e.g., `http://<easytier-ip>:18080`) + Basic Auth (`username` / `password`)
   - Bias Panel URL (e.g., `http://<easytier-ip>:18081`) + `X-Token`
   - Live connection latency indicator (`Online · 18ms` / `Offline`).
2. **Price Alert Rules**: View/manage price alerts (`BTC <= 40,800`, `BTC >= 45,500`, etc.) synced with backend `alerts.json` + QQ Mail status indicator.

---

## 4. Backend API Contracts (Live & Ready)

### A. Bias Control Panel API (`:18081`)
- **Auth Header**: `X-Token: <BIAS_PANEL_TOKEN>`

| Method & Path | Description | Payload / Response |
| :--- | :--- | :--- |
| `GET /api/bias` | Get all pair configs & `_global` cap | `{ "_global": {"max_total_layers": 10.0}, "BTC/USDT:USDT": {"bias": "AUTO", "mode": "SWING", "initial_layers": 1.0, "add_layers": 0.5, "max_layers": 2.0, "manual_sl": null} }` |
| `POST /api/bias` | Update single pair config | `{"pair": "BTC/USDT:USDT", "bias": "AUTO", "mode": "SWING", "initial_layers": 1.0, "add_layers": 0.5, "max_layers": 2.0}` (`bias` ∈ `LONG \| SHORT \| NEUTRAL \| AUTO`) |
| `POST /api/bias` | Update global max layers | `{"_global": true, "max_total_layers": 10.0}` |
| `GET /api/waves` | 1D Log-Scale Wave Radar (`?force=1` to bypass 15m cache) | `{ "BTC/USDT:USDT": {"ok": true, "dir": "DOWN", "last": 45127, "A": {...}, "B": {...}, "C": {...}, "t1": ..., "t2": ..., "t3": ..., "invalid": ..., "invalidated": false} }` |
| `GET /api/ai_brief` | DeepSeek read-only MTF briefing (`?force=1` to bypass 10m cache) | `{ "ok": true, "model": "raccoon/sn-deepseek-v4-1-flash-1017-p", "updated_at": "...", "brief": "<markdown>" }` |

### B. Freqtrade Engine REST API (`:18080`)
- **Auth Header**: `Authorization: Basic <base64(username:password)>` (or JWT via `POST /api/v1/token/login`)

| Method & Path | Description |
| :--- | :--- |
| `GET /api/v1/ping` | Health check (`{"status": "pong"}`) |
| `GET /api/v1/show_config` | Bot state (`running`/`stopped`), strategy name, `runmode` |
| `GET /api/v1/balance` | Account USDT balance (`total`, `free`, `used`) |
| `GET /api/v1/status` | Array of all currently open trades (`trade_id`, `pair`, `is_short`, `open_rate`, `current_rate`, `stop_loss_abs`, `stake_amount`, `leverage`, `profit_pct`, `profit_abs`, `enter_tag`) |
| `GET /api/v1/trades?limit=20` | Historical closed trades |
| `POST /api/v1/forceexit` | Market close a trade: `{"tradeid": 28, "ordertype": "market"}` |
| `POST /api/v1/forceenter` | Manual entry (bot takes over SL/TP): `{"pair": "BTC/USDT:USDT", "side": "long", "stakeamount": 6.0, "ordertype": "market"}` |

---

## 5. Security & Contribution Guidelines

1. **Zero Hardcoded Secrets**: Never commit API keys, passwords, tokens, or private IPs. All credentials must be entered by the user at runtime and stored in encrypted device storage.
2. **Network Privacy**: The app is intended to connect over private LAN / EasyTier / Tailscale; support HTTP for private RFC1918 / `100.64.0.0/10` IPs (`android:usesCleartextTraffic="true"` scoped to private networks or HTTPS).
3. **PR Workflow**:
   - Place mobile client source under `mobile_app/` in a feature branch (e.g., `feat/mobile-apk-flutter`).
   - Include a screenshot/screen-recording of the 4 tabs in your PR description.
   - Optional: add `.github/workflows/build-apk.yml` to automatically attach a debug/release `.apk` artifact on every PR.


---

## 附录：长周期 K 线与可开关波浪趋势划线接口契约（v1.2 更新）

`GET /api/candles?pair=BTC/USDT:USDT&timeframe=15m|1h|4h|1d|3d|1w&limit=360`（需 `X-Token`）现已扩展支持：
- **更长周期与历史深度**：新增 `3d`（3 日线聚合）与 `1w`（周线），`limit` 最高支持 `500` 根；
- **波浪趋势折线与拐点箭头（前端可一键开关）**：
  - `wave_pivots`: `Array<{ time: number, value: number, kind: "H"|"L", label: string }>`（串联折线并在顶点/底点标出箭头与 `浪A / 浪B / 浪C / 顶 / 底` 标签）；
  - `wave_targets`: `{ dir: "UP"|"DOWN", t1: number, t1618: number, invalid: number } | null`（可选叠加对数波浪扩展目标虚线）。
- **Android 客户端建议**：在 K 线工具栏同步增加 `3D / 1W` 周期选项及「波浪划线」开关（持久化至本地偏好），与 Web 桌面驾驶舱保持一致体验。
- **支撑/阻力流动性色带（前端可一键开关）**：
  - `zones`: `Array<{ kind: "resistance"|"support", low: number, high: number, touches: number, label: string }>`（按 5-bar 分形高低点 + 波浪主拐点聚类 + `0.35×ATR(14)` 带宽，返回当前价上方最多 2 个强阻力/卖方流动性区与下方最多 2 个强支撑/买方流动性区）。
