# Quant Lab · 独立回测

打开 Docker Desktop，双击 `run.bat`，成功后自动打开最新报告。需要 Python 3.11、已安装的 `freqtradeorg/freqtrade:stable` 和交易所公共接口网络。无须填密钥。

PowerShell：

```powershell
cd D:\freqtrade-gate\research_lab
python lab.py
python lab.py --exchange binance --start 20261001 --end 20261212 --walk
```

默认 Gate 20261001 至 20261212，日期为 UTC 零点边界。仅复制本地 BTC、ETH 永续的 15m、1h、4h、1d、标记价格与资金费率数据，不下载行情。Gate ETH 日线在默认起点前不足 80 天，注意报告预热警告。命令只运行 backtesting，容器只挂载单次实验目录，不接入实盘账户或人工方向。每次运行占用独立磁盘空间。

原策略采用机械方向；NoTilt 取消配权；FreshTilt 每次重新计算配权；TrendER 仅过滤 4h 20 根效率低于 0.25 的趋势入场。新增对照需在 variants.py 定义并注册到 lab.py 的 MODELS。

滚动模式训练 28 天，按净收益率减最大回撤率选第一名，测试未来 14 天，再前移 14 天。尾部不足整窗跳过。各窗重新初始化 100 USDT，不拼接资金曲线；曾被研究过的历史区间不能视为最终盲测。当前不含未来函数审计。压力测试基于原交易绝对盈亏，额外成本按双边名义仓位近似，不模拟重新下单或复利。

`runs/时间戳/` 保留 config、策略与行情副本、SHA256 清单、镜像 ID、各窗命令、日志、ZIP、summary.csv 和 report.html。latest.html 仅在报告成功生成时更新。可用 `python report.py runs/时间戳` 重新生成完整实验报告。排错先看对应窗口 run.log。

## 分段月度收益拆解规范（PR 必选）

- 严禁仅凭单个“总收益率”评估策略。`report.py` 已内置**按月分段收益拆解表**（期初/期末净值、月盈亏、月收益率、笔数、胜率、月内最大回撤、盈利占比、盈利月份占比、最强单月占比及剔除最强单月后剩余净利）。
- 提交社区 PR 或归档实验结论时，请务必在仓库根目录执行以下命令并将生成的 Markdown 表格贴入 PR 描述或 `RESEARCH_LOG.md`：

```powershell
python scripts/monthly_breakdown.py --zip <回测结果.zip> --markdown
```

## 第一阶段 · SCALP 短线基准

在 `research_lab` 目录运行。下例将公开行情缓存到独立目录，无需账户或 `.env`。已有完整行情时可跳过下载，省略 `--data-root` 则读取仓库的 `user_data/data`。

```powershell
$cache = (New-Item -ItemType Directory -Force runs/history).FullName
foreach ($window in @('20260621-20261216', '20260908-20261216')) {
    $frames = if ($window.StartsWith('202606')) { @('1h','4h','1d') } else { @('15m') }
    docker run --rm -v "${cache}:/lab" freqtradeorg/freqtrade:stable download-data --userdir /lab --exchange gate --trading-mode futures --pairs BTC/USDT:USDT ETH/USDT:USDT SOL/USDT:USDT -t @frames --timerange $window
    if ($LASTEXITCODE) { throw '行情下载失败' }
}
python lab.py --scalp --data-root runs/history/data --start 20260916 --end 20261215
```

日期为 UTC。Gate 本次返回的 15m 限制为最近 10,000 根，资金费率限制为 180 天。后续运行需滚动更新示例日期或使用归档。检查三币种的 15m、1h、4h、1d、标记价格和资金费率覆盖，给各周期预留至少 80 根预热 K 线。下载命令即使部分缺失也可能返回成功。

`--scalp` 单独运行 ScalpBaseline，不参与 `--walk` 选优。初始 1,000 USDT，最多三个持仓，单边费率 0.05%。沿用原回测的机械方向（4h EMA20/52 和日线 EMA20 过滤），共用当前 SCALP 信号、仓位与退出逻辑。没有人工切换方向或人工退出。报告会逐笔核对方向与 `scalp_mr_long`、`scalp_mr_short` 标签。原有趋势对照仍使用默认命令。

上述 90 天窗口实测 95 笔，69 胜，净收益 +8.48%，最大闭仓回撤 6.15%。这是当前代码的基准，未重建 V29a 原始 180 天交易记录。详见 `runs/<时间戳>/report.html`、`summary.csv` 和 `compare/` 的交易 ZIP。未做样本外或未来函数审计。

离线信号测试（同一目录）

```powershell
$strategy = (Resolve-Path ../user_data/strategies).Path
docker run --rm --network none -v "${PWD}:/lab:ro" -v "${strategy}:/strategy:ro" -w /lab -e PYTHONPATH=/strategy --entrypoint python freqtradeorg/freqtrade:stable -m unittest test_scalp
```

## 实验二 · 逐笔价格路径与止损对照

以下命令使用第一阶段的回测目录。目录名为本次运行示例，可替换为自己的基准及实验目录。使用同一 Docker 镜像、行情快照、原策略和交易配置。默认运行全区间 12 组对照，并按天数对半分段复跑原版和固定 2.5%。每段独立初始化资金。

```powershell
python experiment2.py runs/20261217-002529-875126
# 已完成回测时可离线重建报告
python experiment2.py runs/20261217-002529-875126 --reuse runs/20261217-003546-055670
```

- 原版 2.5% 按有利价格更新止损。实验把固定止损和跟踪止损各设为 1%、1.5%、2%、2.5%。固定组只在成交时通过 `after_fill` 设定止损。其余四组也只在成交时设置，使用上一根已完成的 15m ATR(14) 的 1.5 或 2 倍，或者使用此前 6 根或 1 根 K 线极值外加 0.1 ATR。后三类初始距离最多 2.5%。
- `experiment2.html` 汇总所有对照、分段结果和逐笔筛选。`stop-comparison.csv` 保存各组指标。`all-paths.csv` 保存全区间各组逐笔结果。`baseline-paths.csv` 按币种、方向、开仓时间与价格匹配原版及固定 2.5% 的交易，空白表示无匹配。
- 对齐基准的完整交易记录后再统计。浮盈、浮亏按方向调整后的价格变化计算，不加杠杆。使用开仓至平仓前的完整 K 线，另计两个实际成交价。排除退出 K 线极值避免引入平仓后的价格，因此 MFE 与 MAE 的绝对值可能低估。回吐按 MFE 减离场毛价格变动计算。金额采用引擎返回的净盈亏，单位 USDT。
- 离线测试沿用前述测试命令，在 `-m unittest` 后指定 `test_scalp test_experiment2`。这些对照均为样本内研究，不更新交易端配置。

## 实验三 · 固定初始止损下的止盈对照

在 `research_lab` 目录执行，参数为实验二的存档目录。全期和两个独立子区间均校验 T01 与原 Fixed250 交易逐笔一致。新回测需访问交易所公开接口，单独重建报告可离线完成。

```powershell
python experiment3.py runs/20261217-003546-055670
python experiment3.py runs/20261217-003546-055670 --reuse runs/20261217-005435-703185
```

- T01 至 T04 在回归 15m EMA20 时检查 `current_profit / leverage` 是否达到 0.5%、0.8%、1%、1.5%。T05 在 0.5% 至 1% 之间尝试减半一次，剩余部分按 T03 退出。若首次信号已满足 T03，则直接全部退出。
- T06 在 T01 上增加覆盖双边手续费的止损。T07 用 1.5 倍 ATR 跟踪替代均线退出。两者按已收盘的 15m 价格有利变动达到 0.5% 触发。T08 同时检查 15m 与 1h EMA20。所有方案初始止损距离 2.5%，最长持仓规则 24 小时。
- `experiment3.html` 可筛选窗口及交易。`profit-comparison.csv` 汇总三个窗口，`profit-trades.csv` 仅导出全期订单，含分批平仓数量占比。净利润以引擎计入所有成交后的结果为准。窗口重叠，不将分段与全期相加。离线单元测试可在前述测试命令中追加 `test_experiment3`。

## 实验 3B · EMA 止盈门槛和费用敏感性（Track B）

用实验三存档重跑 7 个门槛、3 档全期费率和正常费用下两个半期。`--fee` 按单边收取，直接参与信号及成交计算。`--strategy-update` 仅在基准主策略文件已更新时使用，保留旧哈希；数据、镜像和其他文件仍须匹配。正常费用下与实验三重复的方案必须逐笔相同。

```powershell
python sensitivity.py runs/20261217-005435-703185 --strategy-update
# 用已完成的新旧两次实验 3B 目录比较全量逐笔记录
python sensitivity.py runs/20261217-005435-703185 --reuse runs/20261217-223427-576058 --previous runs/20261217-222827-854738
```

实验目录下 `sensitivity.html` 展示对照和按月盈亏，`sensitivity.csv` 与 `monthly.csv` 覆盖全部场景。月度按 UTC 平仓时间统计，回撤逐月重新初始化。半年或季度趋势不能由首尾不完整月份推断。本实验只用于同一样本内的敏感性检查。离线测试命令追加 `test_sensitivity`。

## 实验四 · 多周期入场过滤（Track B）

使用实验 3B 完整目录及同交易所的 BTC、ETH、SOL 5m 永续 Feather 行情。在 `research_lab` 下运行：

```powershell
python experiment4.py runs/20261217-223427-576058 --m5 runs/m5/data/gate/futures
# 使用已有回测重建报告
python experiment4.py runs/20261217-223427-576058 --reuse runs/20261217-224519-099177
```

90 天面板仅测试不需要 5m 的四组；其最后 30 天单独重置并比较全部七组。先核实 5m 覆盖共同窗口及至少 80 根 15m 的预热期，不得将缺失行情当作未触发。此次数据覆盖 2026-11-14 起的共同区间；11-30 06:45、12-04 19:30 UTC 两个 15m 时点三个标的收盘价与 5m 末根不一致，均不允许 5m 确认。12h 动能用历史 4h 合成，以右端时间对齐，避免仅靠 80 根 4h 预热不足。5m 仅使用信号收盘前最后一根，执行周期仍为 15m。原始机械方向已含 4h 与日线，新增过滤不替代它们。不评估 AUTO 或 V41c 趋势引擎。

输出 `experiment4.html`、`m4-summary.csv`、`m4-monthly.csv`、`m4-trades.csv`。时间窗口有重叠，不应合并统计。测试列表追加 `test_experiment4`。

## 实验五 · 环境过滤与缩仓（Track B）

```powershell
python experiment5.py runs/20261217-223427-576058
python experiment5.py runs/20261217-223427-576058 --reuse runs/20261217-225359-298702
```

目录名为本次示例，替换为本机的 3B 与实验五目录。全期、前段、后段各跑 20 个短线模型和一组主线回测；两档 E01 必须与 3B 的 Target100/110 逐笔相同。所有短线方案保持入场锚定止损 2.5%、回归 EMA20 且净收益除杠杆达到 1.0% / 1.1%、24 小时退出。以下规则互斥测试，不叠加：

- E01 无新增过滤；E02 要求 1h ADX < 25；E03 要求 4h ATR 占比不超过前 60 根中位数的 1.5 倍（最少 20 根）。
- E04 要求 15m CHOP ≥ 45；E05 要求布林带宽除收盘价不超过前 96 根中位数的 1.5 倍；E06 要求 20 根量比 ≤ 2；E07 要求 20 根净变动绝对值与路径长度之比 ≤ 0.4。
- E08 排除信号前两根连续逆拟开仓方向且各自实体 ≥ 1 ATR；E09 在 1h ADX < 25 时要求 CHOP ≥ 45，否则要求 4h EMA20 对数斜率同向。
- E10 不过滤信号，在 1h ADX ≥ 25 或量比 > 2 时将拟开仓金额减半，受最小下单额约束。实际成交额还会受余额和交易精度影响。

打开 `experiment5.html` 切换窗口和门槛，点击模型查看按月拆解。`e5-summary.csv`、`e5-monthly.csv`、`e5-trades.csv` 包含三个重叠窗口的结果（不可合并）。主线仅对照同配置下的回测路径。离线测试列表追加 `test_experiment5`。

## 实验六 · 锁定参数的历史留出和压力测试（Track B）

冻结实验五镜像、配置和策略，先验证 2025-12-15 → 2026-09-16，再检验全年、近 180 天、原 90 天。275 天是反向历史留出，不是未来盲测；后三个窗口互相重叠，不相加。加费只在早期窗口重跑短线。命令均在 `research_lab` 下执行，替换本地实验目录示例：

```powershell
$source = (Resolve-Path runs/20261217-225359-298702).Path
python gate_archive.py
# 准备高周期与标记价。Gate 接口可能拒绝长历史的附带资金费率请求；资金费率另从月度归档拼接。
foreach ($name in @('e6history','e6hours')) {
    $cache = (New-Item -ItemType Directory -Force "runs/$name").FullName
    $frames = if ($name -eq 'e6history') { @('4h','1d') } else { @('1h') }
    $start = if ($name -eq 'e6history') { '20250915' } else { '20251201' }
    docker run --rm -v "${cache}:/lab" freqtradeorg/freqtrade:stable download-data --userdir /lab --exchange gate --trading-mode futures --pairs BTC/USDT:USDT ETH/USDT:USDT SOL/USDT:USDT -t @frames --timerange "${start}-20261216"
}
$out=(New-Item -Force -Type Directory runs/e6data/gate/futures).FullName
docker run --rm --network none -v "${PWD}/runs:/runs:ro" -v "${source}/data/gate/futures:/old:ro" -v "${out}:/out" -v "${PWD}/join_gate.py:/join.py:ro" --entrypoint python freqtradeorg/freqtrade:stable /join.py
if ($LASTEXITCODE) { throw '拼接校验失败' }
python experiment6.py $source
# 已有结果只需重建报告：
python experiment6.py $source --reuse runs/20261217-231231-982165
```

归档月份与窗口针对本次实验固定。接口可取历史会滚动，复跑请保留原始快照。分钟聚合不填造分时成交，存在少量不足 15 根的非空桶及成交量精度差异；重叠行情采用实验五原始快照，费率仅允许偏离整点 5 秒内，禁止缺桶与重复。90 天必须与原实验逐笔相同，全年在分界前已平仓的记录也必须与早期窗口一致。

`experiment6.html` 及 `e6-{summary,monthly,regimes,trades}.csv` 中的回撤取最大相对回撤。逐笔文件只列短线；主线仅作为背景和席位对照。额外滑点按成交名义金额静态扣减。席位按独立路径入场时匹配，不模拟联合撮合。市场环境按入场前 BTC 7 日变动 ±5% 标记。测试列表追加 `test_experiment6`。

## 实验七 · 短线开关与共享钱包（Track B）

```powershell
python experiment7.py runs/20261217-231231-982165
python experiment7.py runs/20261217-231231-982165 --reuse runs/20261217-234535-849602
```

使用实验六快照，不再拉取 K 线。全期、早期和末段均要求 F01 与 E01P100、主线与原 V41c 回测逐笔一致。三个时段均已看过，不能称为新的样本外检验。各窗独立重置 1,000 U，不拼接收益。参数为研究假设，没有更改生产策略。

- F01 为 1.0% 止盈门槛、入场锚定 2.5% 止损；F02 只在 1h ADX < 25、15m CHOP ≥ 45 时交易；F03 额外要求已收盘日线 EMA20 斜率同向；F04 在 BTC 12h 涨跌达到 ±3% 时禁止逆向短线。
- F05 在最近三笔已平仓交易均亏损后暂停 24h，跨币种统计，排除同一时间戳的平仓；F06 用前期 4h ATR 占比中位数除以当前值，原仓位乘数截断在 0.5–1.0，仍受最小下单额限制。
- F07、F08 在 V41c 同币同根无入场信号时追加 F01 信号，以 `_lab7` 标签隔离退出逻辑，原 AUTO 短线不变。F07 新增单至少留一个空位，F08 不额外预留；使用同一钱包、3 个总席位和主线层数限制。不是先跑主线再按事后空闲时间补单。
- `experiment7.html`、`e7-summary.csv`、`e7-monthly.csv`、`e7-attribution.csv`、`e7-trades.csv`。归因按币种、开仓时间、方向、入场标签配对。增量净利 = 新增短线净利 − 缺失的原交易净利 + 新出现的原逻辑交易净利 + 共同交易净利变化。该恒等式拆分资金路径差异，不能证明每一笔缺失都由抢占席位导致。测试列表追加 `test_experiment7`。

## 实验八 · V41c 仓位与回撤控制（Track B）

```powershell
# 使用实验七快照，以下目录均为本机示例
python experiment8.py runs/20261217-234535-849602
# 查看最初八组结果后，独立增加固定半仓对照
python half_run.py runs/20261217-234535-849602
python experiment8.py runs/20261217-234535-849602 --reuse runs/20261217-235741-685951 --half runs/20261218-000114-129004
```

每窗独立 1,000 U，最多 3 仓，原信号、止损、退出、杠杆和 V41c 原生保护不变。G01 与实验七主线逐笔一致；所有组校验全年在切点前已平仓的交易与早期窗口一致。样本已反复研究，不是新盲测。低于最小单额的缩仓请求跳过，不强制削减存量。

- G02 / G03 按账户最近 3 笔平仓均亏损，从最后一次起 24h 内分别暂停新开仓（不限制加仓）或将新开仓及加仓金额减半。
- G04 已实现回撤 ≥ 5% 时新开仓和加仓乘 0.7；G05 已实现回撤 ≥ 10% 禁止加仓。G06 标的 4h ATR 占比超过前期中位数 1.5 倍时新开仓、加仓再减半；G07 同方向最多两币，允许原单加仓。
- G08 已实现回撤达 5/10/15% 时分别乘 0.75/0.5/0.25，后两级禁止加仓；修复到 12/7/3% 逐级恢复。G09 为事后追加的探索对照，所有开仓和加仓乘 0.5，非杠杆减半。
- 新增回撤触发条件仅统计当前时间戳之前已平仓净利，同时间戳合并后更新高水位。评估用钱包最大相对回撤，含浮动盈亏，与触发条件不同。25% 仅为研究目标，非硬性止损。

输出 `experiment8.html`、`e8-summary.csv`、`e8-monthly.csv`、`e8-trades.csv`。离线测试列表追加 `test_experiment8`。
