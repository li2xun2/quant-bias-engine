# Quant Bias Cockpit — Desktop Web Client (`web_client/`)

面向 **Quant Bias Engine** 的旗舰级桌面/响应式 React 交易驾驶舱，严格遵循 [`docs/WEB_COCKPIT_SPEC.md`](../docs/WEB_COCKPIT_SPEC.md) 的 **Apple macOS Dark HIG × Linear Craft** 设计与工程规范。

## 核心设计原则

- **零 Emoji、零霓虹光晕**：全界面仅使用 `lucide-react` 1.5px 线性矢量图标与 Apple macOS Sonoma 深色表面层级（`#09090B` / `#111113` / `#1C1C1E` / `#141416` / `#2C2C2E`）。
- **金融数字零抖动**：全部价格、盈亏与层数指标强制使用 `SF Mono / JetBrains Mono` 等宽字体与 `tabular-nums`。
- **丝滑交互工艺**：Framer Motion `layoutId` 弹簧指示器、`⌘K / Ctrl+K` 命令面板、滑动确认安全市价平仓弹窗（Slide-to-Confirm）。

## 5 大独立工作视图

1. **总览 (`Overview`)**：实时总净值 Strip、V24a 回撤状态徽章、组合暴露进度条、迷你净值 Sparkline、实时持仓风险标尺 `[SL ← Entry → Now → BE]` 及滑动确认平仓。
2. **看盘 (`Terminal`)**：全高 TradingView Lightweight Charts K 线工作区（`Log-EMA20`、`Log-EMA52`、实时入场/SL/BE 线、历史开平仓标记）+ 右侧 320px 检查器（持仓状态、快捷控盘、1D 对数波浪目标阶梯）。
3. **控盘 (`Control Matrix`)**：全局总层数步进器 + 6 标的 Apple 分段控盘卡片（全面支持 V40a `SWING / SCALP / AUTO` 三态内核与可展开风控参数抽屉）。
4. **复盘 (`Analytics & Ledger`)**：KPI 汇总栏、累计净值曲线（Lightweight Charts）、分标的盈亏归因水平柱状图（Recharts）、可筛选可排序的中文化历史成交账本（点击任意行联动看盘）。
5. **研报与警报 (`AI Copilot & Alerts`)**：DeepSeek 多周期交叉验证 Markdown 研报副驾驶 + QQ 邮箱 24h 价格警报完整 CRUD 与测试邮件发送。

## 快速开始与构建

```bash
cd web_client
npm install

# 1. 本地开发预览（自动代理本机 http://127.0.0.1:18081 的 /api/*）
#    也可在顶部切换 Demo 模式或访问 ?demo=1 离线体验
npm run dev

# 2. 开源协议红线审计（严格 0 GPL / AGPL / SSPL / LGPL）
npm run audit:licenses

# 3. 生产构建（输出相对路径静态资源至 web_client/dist/）
npm run build
```

## 预览截图（桌面端 `1440×900` & 移动端）

| 1. 总览 (`Overview`) | 2. 看盘 (`Terminal`) | 3. 控盘 (`Control Matrix`) |
| :---: | :---: | :---: |
| ![Overview](docs/screenshots/01-overview-desktop.png) | ![Terminal](docs/screenshots/02-terminal-desktop.png) | ![Control](docs/screenshots/03-control-desktop.png) |

| 4. 复盘 (`Analytics & Ledger`) | 5. 研报与警报 (`AI & Alerts`) | 6. 移动端自适应 (`Mobile`) |
| :---: | :---: | :---: |
| ![Analytics](docs/screenshots/04-analytics-desktop.png) | ![Copilot](docs/screenshots/05-copilot-desktop.png) | ![Mobile](docs/screenshots/06-overview-mobile.png) |
