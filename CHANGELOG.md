# CHANGELOG

## 2.2.0 — 2026-12-08 可读性与可操作性升级 + SAA/TAA 计算修正

**变更性质：minor（新增输出规范与模板结构，并修正两处计算口径；不改变评级、SAA 矩阵与阈值）**

### 输出可读性（三模式通用）
- `SKILL.md` 新增“输出可读性与可操作性（强制）”：一页看懂（结论/理由/风险/下一步/数据截止）、术语白话对照表、行动五要素（做什么/条件/多少/暂停/不做会怎样）、默认动作必须明确、每节一句人话。
- `analyze-mode.md`：第 1 节前置“一页看懂”；第 2—8 节每节增加“这对普通人意味着什么”；新增白话解释要求。
- `recommend-mode.md`：表格前新增“先看这里（白话版）”与“下一步怎么做”；新增白话解释要求。
- `portfolio-output.md`：新增三套模板通用的输出可读性规范与普通读者自检。
- `one-page-status.md`：卡片上方新增白话版状态说明；新增 pp/回撤/风险预算使用率/未核实项的读法。
- `initial-config-report.md`：新增第 0 节“一页看懂”；新增“怎么用这份清单（3 步）”。
- `periodic-review.md`：新增第 0 节“一句话结论与下一步”。
- `portfolio-execution.md`：新增“动作怎么写才可操作（给普通人）”及示例。

### 计算与口径修正
- `scripts/saa_taa.py`：估值分位 >90% 时，权益上限不再被下限反向抬高（修正为按上限 −5pp、下限 −2pp 计算）；`target` 现同时包含 TAA 与估值约束，估值上限压缩基准时基准回落到区间内并由现金吸收差额；多项 TAA 加仓只能动用现金和负向偏离腾出的额度，超出部分按比例缩放，保证权重合计 100%；新增 `taa_requested`（请求值）、`taa_applied`（资金闭合后实际值）、`taa_effective`（再经估值约束后的最终偏离）。
- `scene-router.md` / `portfolio-input.md` / `portfolio-decision.md`：明确区分“策略期限”（决定离场纪律）与“配置期限档”（决定 SAA 查表），避免把 1—3 个月策略套进 SAA“短期”行。

### 测试与评测
- `tests/run_tests.py`：新增估值高位上限、TAA 反映到目标区间、多项 TAA 资金闭合三组断言；测试由 46 项增至 49 项，全部通过。
- `evals/evals.json`：新增“大白话解释”“一页纸状态卡”两条行为期望，由 19 条增至 21 条。

## 2.1.0 — 2026-12-04 计算层修复：资金闭合 + 枚举归一 + 决策脚本

**变更性质：minor（修正计算脚本的正确性缺陷，并补齐决策层脚本；不改变评级与文档口径）**

- **资金闭合约束**：`rebalance_check.py` 增加 `Σ买入 ≤ Σ卖出 + (new_cash − topup)` 校验。卖出被冷却期或最小交易额拦截时，对应买入按可用资金收缩，杜绝"无资金来源的买入"（旧版 `cooldown_block`、`small_lot_rounding` 会输出不可执行买盘）。
- **递延卖出修正**：仅当确有低配买盘、且新增资金足以把低配拉回偏离带内时才递延卖出；低配列表为空时不再误判递延。
- **现金缓冲报表**：新增 `projected_pct`，状态按补足后预计值判定，避免"已补现金仍报 0% 低"的矛盾；新增 `investable_cash_cny`、`net_trade_cny`、`unallocated_cash_cny`、`funding_ok`。
- **输入校验**：新增目标权重合计 = 100%、资产市值 = `portfolio_value − new_cash` 的一致性告警。
- **枚举归一**：`capital_scale` 接受 `small/小资金` 等中英文别名；`drawdown_monitor.py` 的期限接受 `短期/中期/长期`，避免中文期限被静默当作长期纪律。
- **分层纪律**：`satellite` 层资产默认跳过权重再平衡（与 `account-layering.md` 一致）。
- **新增决策脚本**：`target_pressure.py`（M0.1 目标压力）、`saa_taa.py`（SAA 查表 + 估值分位 + TAA）、`risk_budget.py`（组合波动/风险贡献/行业暴露/相关性合并）。
- **测试**：新增资金闭合、目标合计、satellite 跳过不变量，以及目标压力/SAA/TAA/风险预算数值断言；用例增至 20 个、断言增至 46 项。

## 2.0.0 — 2026-11-16 架构升级：场景路由层 + 产品通道层 + 离场纪律

**变更性质：major（架构性升级，解决 v1.0.0-v1.2.0 的三大结构性失配）**

**诊断来源**：22 版实盘计划实操反馈（2026-11-03 → 11-16）+《技能诊断报告：股票研究与组合配置 在「投资建议」与「配置组合」上的问题》

### 核心修复：两层路由架构

```
M0 模式路由 → M0.1 场景路由（强制门禁，新增）→ M1 数据采集
                │
                ├─ 第一层：场景路由层（所有产品共用的组合纪律）
                │   ├─ 6 个硬阈值维度：策略期限 / 资金规模 / 目标类型 / 账户结构 / 问卷完整度 / 标的类型
                │   ├─ 强制目标可行性预检（不可行直接拒绝出方案）
                │   └─ 加载纪律包：短周期（-3%/-5%/-7%）vs 长期（8%/12%/20%）
                │
                └─ 第二层：产品通道层（每个标的独立选分析方法，新增 3 条）
                    ├─ 个股 → analyze-个股（现有六维评分卡，保留）
                    ├─ ETF → analyze-ETF（ETF 六维：跟踪指数估值/CR10/费率规模流动性/跟踪误差/拥挤度/份额变化）
                    ├─ 债券 → analyze-债券（久期/票息/信用/流动性等）
                    └─ 商品 → analyze-商品（跟踪指数/费率/相关性等）
```

### 新增文件（8 个）

| 文件 | 行数 | 解决的诊断问题 |
|---|---|---|
| `references/scene-router.md` | ~270 | 架构根因（A2、B7、B3、B5、A7、B2） |
| `references/exit-discipline.md` | ~200 | **最大功能空缺**（A3、B4）——v1.2.0 references 里没有一条写"持仓后什么时候必须卖" |
| `references/account-layering.md` | ~150 | B2 资金分层 + B6 现金三分类 |
| `references/analyze-etf-mode.md` | ~270 | A1 ETF 无分析通道（原个股六维评分卡 45 分对 ETF 无输入）+ A8 相对强弱口径分裂 |
| `references/analyze-bond-mode.md` | ~150 | 债券分析完全空白 |
| `references/analyze-commodity-mode.md` | ~100 | 商品只有 SAA 桶无分析 |
| `references/clause-design.md` | ~110 | A5 AND 条款悬空（三条硬约束：事件/状态分置 + 可达性预检 + 失效日+替代条款） |
| `references/daily-minimum.md` | ~100 | B8 日更契约 + 版本膨胀（9 字段必选 + 版本收敛规则） |

### 修改文件（9 个）

| 文件 | 变更 |
|---|---|
| `SKILL.md` | 工作流插入 M0.1；路由判据表扩展为 analyze-个股/ETF/债券/商品 四条 + 混合标的路由；评分卡节前置说明"本节为个股专用" |
| `portfolio-input.md` | 新增 §0 场景输入层（scene_result YAML 强制前置）；分层采集 vs 单一采集切换；问卷完整度三种采集策略 |
| `portfolio-decision.md` | §4 风险预算新增：4.2 回撤阈值按场景路由加载、4.3 权益二级拆分 + 行业暴露上限 + 相关性合并风险源、4.4 降档不得自动回补（强化） |
| `portfolio-execution.md` | §6 成本估算重写为两套：小资金（max(5 元, 万 2.5) + 整手近似）vs 大资金（万 2.5 双边 + 精确比例）；成本不再"只写备注不改变权重" |
| `portfolio-tracking.md` | 新增 §3.5 分层回撤检查顺序（satellite 优先→core→reserve→汇总）；§5 重写为分层状态卡 |
| `compliance.md` | §2 问卷门禁从硬门禁改为三级降级（完整→正式 SAA、部分→约束版 SAA、全缺→教学示例模式） |
| `deviation-band.md` | 新增 §1.1 动作分类四分法（再平衡/风险降档/策略终止/合规强制）；偏离带、换手、冷却期**仅约束"再平衡"** |
| `realtime-microstructure.md` | 新增 §5.2 证据累积升级（连续 3 日同向 L1/L2 → 强制执行层复核 + 二选一结论）；新增 §二.1 相对强弱三级降级（ETF→指数→同ETF代理→自身波动）；新增 §4.1 因子按期限路由收敛（短周期 3 核心因子 + 触发式展开） |
| `saa-matrix.md` | 未修改（矩阵本身正确，权益二级拆分在 portfolio-decision.md §4 补充，不改变 saa-matrix 的 4 类资产结构） |

### 核心修复与诊断问题的对应

| 诊断问题 | v1.2.0 状态 | v2.0.0 修复 |
|---|---|---|
| A2 目标不可行却无门禁 | 跑 22 版后发现年化 +120% 数学不可行 | M0.1 强制预检 → 不可行直接拒绝 |
| A3 无离场纪律 |  references 1095 行里没有一条写"持仓后什么时候必须卖" | exit-discipline.md → 止损口径（收盘严格比较）+ 时间止损 + 目标落空处置树 |
| A1 ETF 45 分空转 | 个股六维对 ETF 45 分无输入 → 评级 B66 一条平线 | analyze-ETF 通道 → 六维全部有真实输入 |
| B2 一套规则锁死两层 | 永久底仓 + 短线卫星共用 8% 回撤和 10pp 换手 → 规则互相冲突 | scene-router + account-layering → 按层加载独立纪律 |
| B5 小资金永远不触发再平衡 | 1000 元最小交易额 = 5000 元组合 20% | portfolio-execution.md 小资金整手模式 → 场景路由后自动切换 |
| B7 问卷硬门禁关死 22 版 | 全缺→不出权重 → 组合配置内容为 0 | compliance.md 三级降级 → 全缺→教学示例模式 |
| B4 清仓绕不开换手约束 | satellite 清仓 37% > 10pp → 技能外绕开 | deviation-band.md 四分法 → 策略终止不受换手约束 |
| A4 连续 3 期维持 | 11/12-11/16 四连版"维持" | realtime-microstructure.md §5.2 → 强制二选一结论 |
| B1 单一行业暴露 37.6% 合规 | saa-matrix 只有 4 桶，权益无内部分拆 | portfolio-decision.md §4.3 → 行业暴露 ≤25% |

### 保留不动的文件（11 个）

`analyze-mode.md`（个股模板保留）、`recommend-mode.md`（候选池流程保留）、`data-sources.md`（接口映射保留，ETF/债券数据源后续补充）、`portfolio-output.md`（模板保留）、`questionnaires/*`（问卷内容保留，改的是门禁逻辑）、`scripts/*`（计算辅助保留）、`evals/*`（行为期望保留）、`tests/*`（黄金用例保留，需重新跑）

---

## 变更规则
- 规则变更（矩阵、阈值、裁决顺序、数据降级口径）→ minor 版本 + 本文件记录理由。
- 仅文案/排版 → patch 版本。
- 每次变更必须同步本文件与 `SKILL.md` 第八节所列文件；跨文件引用一律使用合并后的文件名（`portfolio-*.md` / `compliance.md`）。

---

## 1.2.0 — 2026-11-06 技能更名

**变更性质：patch（仅命名与触发词，不改变任何规则与阈值）**
- 目录名同步改为 `股票研究与组合配置/`；`SKILL.md` 的 frontmatter `name`、H1 标题、目录树、系统提示词骨架同步更新。
- 触发词新增“股票研究”“组合配置”，保留原有“股票分析、估值、选股、资产配置、再平衡、SAA/TAA”等，避免老调用失效。
- `evals/evals.json` 的 `skill_name` 同步更新，用例与期望输出不变。
- 更名理由：原名称只覆盖 analyze，无法体现 recommend 与 portfolio 两类能力；新名称覆盖个股研究与组合配置，且不含“投顾/荐股”暗示。
- 注：1.1.0 记录中出现的旧目录名 `股票价值分析/` 为历史存档，现行路径以本条目为准。

## 1.1.0 — 2026-11-06 并入组合投顾模块，统一为三模式技能包

**变更性质：minor（新增模式，不破坏 analyze/recommend 既有契约）**

- **模式统一**：`SKILL.md` 由两模式（analyze / recommend）扩展为三模式（analyze / recommend / portfolio），frontmatter description 与触发词同步更新。
- **定位扩展**：核心问题由三件事扩展为四件（新增“组合怎么配”）；铁律由六条扩展为八条（新增“组合先适当性”“默认不动作”）；口诀同步。
- **输入契约**：新增 `portfolio:` 参数块（`capacity_level`、`willingness_level`、`capital_type`、`loss_tolerance`、`max_drawdown_pct`、`currency`、`holdings`、`constraints`）。
- **输出契约**：新增 portfolio 输出类型（画像 + 目标权重区间 + 偏离带 + 触发阈值 + 研究性执行清单 + 状态卡）；未完成适当性问卷时只解释框架、不出权重。
- **工作流**：M0 改为三模式路由；新增 M8（组合配置与再平衡）；新增“模式三”执行流程；批量个股结论可作为组合个股仓位输入，但不得跳过适当性与风险预算。
- **目录重构**（原独立包 `investment-advisory` 撤销，全部并入本技能）：

  ```text
  股票价值分析/
  ├── SKILL.md / CHANGELOG.md / FIX_PLAN.md / evals/
  ├── references/  data-sources.md, compliance.md, analyze-mode.md,
  │                recommend-mode.md, realtime-microstructure.md,
  │                portfolio-input.md, portfolio-decision.md,
  │                portfolio-execution.md, portfolio-tracking.md, portfolio-output.md
  ├── assets/      questionnaires/, matrices/, templates/
  ├── scripts/     rebalance_check.py, drawdown_monitor.py, state_summary.py, calc_erp.py
  └── tests/       cases/, expected/
  ```

- **文件归并与命名**：`01-input-layer.md` → `portfolio-input.md`、`02-decision-engine.md` → `portfolio-decision.md`、`03-execution.md` → `portfolio-execution.md`、`04-tracking-rebalance.md` → `portfolio-tracking.md`、`06-templates.md` → `portfolio-output.md`；`07-compliance.md` → `compliance.md`（扩展为三模式通用硬门禁）。
- **数据层合并**：`data-sources.md` 增补“组合配置模块数据可得性”章节（ETF 日线、指数 403、估值分位、申万行业、国债/信用利差/ETF 溢价/份额不可得、波动与相关性），并统一刷新与过期规则。
- **口径修正**：SAA 矩阵全档现金 ≥ 2%，`rebalance_check.py` 的 `cash_buffer_pct` 默认 2%；目标权重缺失时返回 `data_incomplete` 且动作清零、换手 0。
- **校验清单**：质量校验清单新增 6 条 portfolio 检查项；参考文件指引表与目录树按合并后结构重写。
- **验证**：`tests/cases/portfolio_cases.json` 8 个黄金用例在合并后目录复跑通过（含 conservative/balanced/aggressive/rebalance_trigger/data_missing/drawdown_8/drawdown_12/drawdown_20）。

## 1.0.0 — 2026-11-06 组合投顾模块（历史记录）

> 以下为原独立包 `investment-advisory` v1.0.0 的内容记录，已并入本技能 1.1.0，仅作历史存档。

- 建立四层闭环（L1 输入 / L2 决策 / L3 执行 / L4 跟踪）与横向支撑。
- 合规门禁前置：未完成适当性问卷不出权重；输出限定为研究性参考。
- SAA 矩阵（5 风险等级 × 3 期限，4 类资产），并叠加估值分位约束。
- TAA 边界：单类 ±5pp、单次总换手 ≤ 10pp、4 类信号、经验阈值声明。
- 风险预算：波动目标 + 单资产风险贡献 ≤ 30% + 三档回撤触发。
- 冲突裁决固定优先级：合规 > 流动性 > 风险预算 > 估值 > TAA > SAA。
- 执行层纳入 ETF 溢价/限购/跟踪误差/未成交处理。
- 再平衡口径统一：绝对 5pp / 相对 25% / 冷却期 20 交易日 / 现金流优先。
- 数据可得性矩阵：逐字段标注可得、不可得、替代与降级。
- 输出模板收敛为 3 套；新增 4 个脚本与 5 个黄金用例。
- 变更同步清单：矩阵/阈值/接口状态变更需同步 SKILL、references、assets、tests。
