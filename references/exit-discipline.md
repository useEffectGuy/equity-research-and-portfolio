# 离场纪律：止损、止盈、时间止损与目标落空处置

## 定位

**v2.0.0 新增**。这是诊断报告中**最严重的功能空缺**（A3）——v1.2.0 的 1095 行 references 里没有一条写"持仓后什么时候必须卖"。两套离场纪律包由场景路由层（`scene-router.md` 的 `strategy_horizon` + `account_structure`）自动加载，与 `references/account-layering.md` 的 core-satellite-reserve 三层框架配合使用。

离场纪律的核心原则：**进之前先想怎么出**。短期策略靠纪律退出（止损+时间止损），长期策略靠评估退出（季度复核）。satellite 层的离场规则**严格**，core 层的离场规则**宽松**。

---

## 一、通用规则（所有场景共用，v2.0.0 核心修复）

### 1.1 止损口径定义（解决诊断 A3 的核心争议）

> 本口径基于诊断报告实盘**两次实证**（11/13、11/16）得出，是硬性结论。

| 条件 | 处理 | 案例 |
|---|---|---|
| **原始收盘价严格小于止损阈值（不按两位小数四舍五入）** | 止损**有效**，触发卖出指令 | 0.98 止损线 + 收盘 0.975 → 触发卖出 |
| **盘中触及止损阈值但收盘未跌破** | 止损**无效**，只登记 L2 预警（附理由） | 0.98 止损线 + 盘中最低 0.974 + 收盘 0.985 → 不触发，登记"盘中假跌破" |

**11/16 实证复盘**：
```
盘中 09:31—09:54：连续 20 分钟 510880 < 0.98（最低 0.974）
收盘：0.985
按旧口径（盘中触及即止损）：09:35 左右卖在 0.975-0.976
按统一口径（原始收盘价严格比较）：收盘 0.985 > 0.98 → 不触发 → 避免卖在日内低点 0.9%
```

**纪律**：盘中信号噪声极大，止损必须用**收盘确认**。没有例外。

### 1.2 止损与再平衡的优先级

```
# 合规强制 > 止损/风险降档 > 策略终止 > 再平衡 > 其他常规动作
if 止损触发:
    # 止损属于"风险降档"动作分类（见 deviation-band.md §1 动作分类四分法）
    # 风险降档 → 不受"单次总换手 ≤ 10pp"和"20 日冷却期"约束
    → 立即执行，计入 satellite 层的减仓/清仓
    → 卖出资金自动流入 reserve 层（operating_buffer 优先补到 3%，剩余 → strategic_cash/idle_cash）
```

### 1.3 目标落空的处置树（解决诊断 A3 空白）

```yaml
# 处置树（satellite 层专用，目标类型 = 绝对收益时强制使用）
goal_not_met_tree:
  # 到期日检查
  step_1: "到期日（scene_result.target_routing 中 satellite 层的 time_stop_deadline）检查目标是否达成"
  
  step_2: "若达成 → 执行止盈规则（见 §二/§三 各纪律包的 take_profit）"
  
  step_3: "若未达成 → 分别审查展期条件与投资逻辑是否被证伪；目标压力比不得用于判断方向"
    展期审查（全部满足才可申请）:
      - 按新期限重新运行 M0.1，状态为 calculated，且不属于 extreme_pressure
      - 扣成本后的有效目标仍为正，收益来源有可核实依据且未被证伪
      - 三层滤网未连续 ≥ 3 日收敛于负面方向
    → 申请展期，条件:
      - satellite 层**最多展期 1 次**（core 层无限制但需季度复核）
      - 展期必须重新计算 `target_pressure_ratio`；该比率只是压力指标，不是展期通过率或达成概率
      - 若问卷为"部分"或"全缺"，展期时**必须重新追问用户补做问卷**
    投资逻辑被证伪（满足任一）:
      - 原收益来源或关键假设被新证据证伪
      - 三层滤网连续 ≥ 3 日收敛于负面方向
      - satellite 层累计 L1 信号 ≥ 5 次
    → 按对应纪律立即清仓，不看盈亏
```

### 1.4 展期与清仓的动作分类归位

| 动作 | 归为动作分类中的哪一类 | 受哪些约束 |
|---|---|---|
| 到期清仓（目标达成或落空） | **策略终止** | 不受 10pp 换手、20 日冷却期约束，仅受流动性和冲击成本约束 |
| 止损清仓（-7% 触发） | **风险降档** | 不受 10pp 换手、20 日冷却期约束 |
| 止损减仓（-5% 触发） | **风险降档** | 不受 10pp 换手约束，但减仓后剩余 satellite 仓位仍受纪律约束 |
| 展期后继续持有 | 不属于四类动作 | 不是"维持"（维持是默认状态），也不是"再平衡" |

---

## 二、短周期纪律包（scene_horizon = 超短/短期，或 satellite 层）

### 2.1 适用条件

- scene_result.strategy_horizon = ultra_short / short（超短 < 1 月，短期 1-3 月）
- scene_result.account_structure = core_satellite-reserve 分层 **且** assigned_layer = satellite
- scene_result.account_structure = 单一策略（全部仓位加载短周期纪律）

### 2.2 回撤与止损阈值

| 阈值（从 satellite 层**滚动起始日**计，不用滚动高点） | 动作 |
|---|---|
| 单只 satellite 标的 **-3%** 且收盘跌破 | 执行层复核（不改评级），复核产出二选一结论："减仓至 50%" 或 "维持至 Y 条件" |
| satellite 层整体 **-5%** 或 单只 **-5%** 且收盘跌破 | satellite 层**减半仓**，转入 reserve 层 |
| satellite 层整体 **-7%** 或 单只 **-7%** 且收盘跌破 | satellite 层**全部清仓**，转入 reserve 层 |

> 为什么**不用滚动高点**？短周期（< 3 月）策略的波动以**日**计，"滚动高点"（可能是策略启动第一天的高点）在 15 日内没有意义。短周期止损用**策略启动日**作为基准，计算简单、口径明确。

### 2.3 时间止损（必须有明确到期日）

```yaml
time_stop:
  # 前置条件
  trigger: "satellite 层有明确到期日（scene_result.target_routing.holdings[].time_stop_deadline）"
  
  # 到期日当天（收盘前 30 分钟）执行
  action: |
    1. 检查目标是否达成
    2. 若达成 → 止盈清仓（归为"策略终止"）
    3. 若未达成 → 走 §1.3 目标落空处置树
       - 投资逻辑被证伪 → 立即清仓
       - 展期审查通过 → 申请展期（最多 1 次，重算目标压力 + 重问问卷）
  
  # 到期日不是交易日 → 顺延到下一个交易日开盘前
  deadline_rollover: "到期日为非交易日 → 顺延至下一个交易日，顺延期间纪律继续有效"
```

### 2.4 止盈规则

```yaml
take_profit:
  condition: "satellite 层按同一成本口径估算的净持有期收益率达到 scene_result.target_pressure.effective_target_period_pct"
  action: "立即止盈清仓（归为'策略终止'）"
  note: |
    止盈是 satellite 层的退出条件之一，但**不等于"赚到了就立刻跑"**：
    - 目标收益 15 日 +5%，第 10 日就到 +5% → 可以止盈，也可以持有到期（但持有到期期间纪律继续有效）
    - 建议：satellite 层目标达成后立即止盈，避免"赚到了又亏回去"的心理博弈
```

### 2.5 短周期纪律包自检

- [ ] 止损阈值用**策略启动日**而非滚动高点？
- [ ] 止损口径是"原始收盘价严格比较"，盘中触及只登记 L2？
- [ ] satellite 层有**明确的 time_stop_deadline**（不是"短期"这种模糊表述）？
- [ ] 目标落空处置树覆盖了"时间不够"和"方向错了"两种情况？
- [ ] 清仓归为"策略终止"或"风险降档"，**不受 10pp 换手约束**？

---

## 三、长期纪律包（scene_horizon = 中期/长期，或 core 层）

### 3.1 适用条件

- scene_result.strategy_horizon = mid / long（中期 3-7 年，长期 > 7 年）
- scene_result.account_structure = core_satellite-reserve 分层 **且** assigned_layer = core
- scene_result.account_structure = 单一策略（全部仓位加载长期纪律）

### 3.2 回撤与止损阈值（沿用 portfolio-decision.md §4 的 v1.2.0 设计）

| 阈值（从**滚动高点**计） | 动作 |
|---|---|
| core 层权益 **-8%** | 执行层复核，**不强制调仓**；季度评估时必须纳入考量 |
| core 层权益 **-12%** | 权益权重 −10pp（转入 reserve 层债券/现金），记录理由 |
| core 层权益 **-20%** | 权益 −20pp，暂停新增建议，等待复核 |

### 3.3 降档后**不得自动回补**

```yaml
no_auto_reentry_after_degrade:
  # v1.2.0 原有规则，保留并强化
  reentry_condition: |
    同时满足以下全部条件才允许讨论恢复：
    1. 连续 20 个交易日无新低（滚动高点回撤 < 触发阈值）
    2. 权益估值分位回落至 < 80%（不追高）
    3. 季度评估通过（core 层季度必评）
  # 不满足时 → 继续维持降档状态
  # 满足时 → 先讨论再决定，不是"自动恢复"
```

### 3.4 core 层无时间止损

core 层定位是"永久底仓"，本质上是**无限期持有**。但：
- **季度复核是强制的**（见 `portfolio-tracking.md` §5.2 分层状态卡的 `next_review`）
- 季度复核时必须重新做 analyze（个股/ETF/债券），检查基本面是否变化
- 如果基本面逻辑被破坏（如行业被颠覆、ETF 跟踪指数变更、债券信用降级），**可以触发 core 层的"策略终止"**——此时不受时间止损约束，但**需要额外的决策确认**（不同于 satellite 层到期自动清仓）

---

## 四、纪律包选择逻辑（由场景路由自动加载）

```yaml
# exit_discipline_loading（由 scene-router 的 loaded_disciplines.exit_discipline 决定）
discipline_selection:
  # 情况 1：单一策略（无 core-satellite 分层）
  account_structure = single:
    → 按 strategy_horizon 加载单一纪律包
    ultra_short / short → 短周期纪律包
    mid / long → 长期纪律包
  
  # 情况 2：多策略分层（有 core-satellite-reserve）
  account_structure = core_satellite:
    core 层 → 长期纪律包（-8%/-12%/-20% + 无时间止损 + 季度复核）
    satellite 层 → 短周期纪律包（-3%/-5%/-7% + 时间止损 + 目标落空处置树）
    reserve 层 → 无离场纪律（现金是"仓位"，不是"投资"，见 account-layering.md）
```

---

## 五、与其他模块的接口

| 模块 | 传递给 exit-discipline 的输入 | 从 exit-discipline 读取的输出 |
|---|---|---|
| scene-router（M0.1） | loaded_disciplines.exit_discipline、strategy_horizon、account_structure | — |
| account-layering | 三层划分、time_stop_deadline | 各层加载哪套纪律包 |
| portfolio-decision | — | 风险预算中的回撤阈值（按纪律包加载） |
| portfolio-tracking | 分层状态卡 | 分层回撤检查顺序（satellite 层优先） |
| deviation-band（动作分类） | — | 止损/止盈/清仓各归为哪一类动作 |
| realtime-microstructure | L1/L2/L3 信号 | —（信号用于"执行层复核"的结论，不直接触发离场） |
| 执行层（M8） | — | 离场指令（止损/止盈/时间止损/清仓） |

---

## 附录：离场纪律自检清单

### 短周期纪律包（satellite 层）

- [ ] 止损阈值用策略启动日而非滚动高点？
- [ ] 止损口径 = 原始收盘价严格比较？
- [ ] 止损属于"风险降档" → 不受 10pp 换手约束？
- [ ] 有明确的 time_stop_deadline（不是模糊的"短期"）？
- [ ] 目标落空处置树覆盖"时间不够"和"方向错了"两种情况？
- [ ] 到期清仓归为"策略终止"？

### 长期纪律包（core 层）

- [ ] 回撤阈值用滚动高点（-8%/-12%/-20%）？
- [ ] -8% 只复核不调仓？
- [ ] 降档后不得自动回补（需 20 日无新低 + 估值 < 80% + 季度评估）？
- [ ] core 层无时间止损，但季度复核强制？

### 通用规则

- [ ] 盘中触及止损只登记 L2，不触发卖出？
- [ ] 动作优先级是否为合规强制 > 止损/风险降档 > 策略终止 > 再平衡 > 其他常规动作？
- [ ] 清仓资金自动流入 reserve 层（operating_buffer 优先补足）？
