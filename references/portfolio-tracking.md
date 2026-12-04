# 组合跟踪与再平衡

## 1. 三重触发
| 触发 | 口径 | 动作 |
|---|---|---|
| 阈值 | 任一资产偏离目标 ≥ **5 个百分点**，或相对偏离 ≥ **25%**（两者取先到） | 进入复核；满足最小交易额才生成动作 |
| 日历 | 月度检查（第一个交易日）；季度复核（季初） | 复核状态、权重、风险预算 |
| 信号 | 按场景路由和所属层加载短周期或长期回撤纪律包；趋势/流动性异常 | 按 `portfolio-decision.md` 第 4 节与 `exit-discipline.md` 处理 |

三个触发互不替代：阈值触发不豁免季度复核，回撤触发优先于其他信号。

## 2. 偏离带与交易门槛
本节偏离带、最小交易额和冷却期仅约束"再平衡"；风险降档、策略终止和合规强制按各自纪律执行。
- 绝对带：±5pp（默认）；R1/R2 可收紧至 ±3pp。
- 相对带：`|当前权重 − 目标权重| / 目标权重 ≥ 25%`。
- 最小交易额：常规资金模式为 1000 元或组合 1%（取大者）；小资金整手模式按 `portfolio-execution.md` 执行，不套用该固定门槛。
- 现金缓冲：目标 3%（下限 2%，上限 5%）；低于 2% 先补现金，高于 5% 计入可投资金。
- 冷却期：同一资产再平衡后 20 个交易日内，不因同一信号再次再平衡。
- 实物黄金例外：不适用上述偏离带、最小交易额与 20 日冷却期；不参与常规再平衡，按 `references/gold-physical.md` 季度复核，仅在商品桶合计超过 5% 上限 2pp 时复核。

## 3. 现金流优先再平衡
有新增资金（定投/分红）时：
1. 先补低配资产，按偏离从大到小；
2. 新增资金足以回到带内 → 不卖出；
3. 新增资金不足或已高配 → 再考虑卖出。
目的：减少卖出摩擦与税费。
实物黄金不作为新增资金的现金来源，也不计入现金缓冲；需要流动性时优先动用货币 ETF 与债券 ETF。

## 4. 再平衡纪律（反人性约束）
- 常规再平衡触发后设 1 个交易日冷静期再执行；风险降档、策略终止和合规强制按各自纪律，不适用该冷静期。
- 仅再平衡受单次总换手 ≤ 10pp 约束；超出则分 2 次，间隔 ≥ 5 交易日。
- 禁止把情绪化"看涨加仓/看跌清仓"伪装成再平衡；任何动作先按四分法归类，策略终止/风险降档确需退出时按对应纪律执行。
- 禁止用杠杆或融资补仓。
- 记录每次"维持不变"的结论（默认状态也是决策）。

## 3.5 分层回撤检查顺序（v2.0.0 新增）

> 当 account_structure = core_satellite-reserve 分层时，**各层独立检查回撤，不合并为一个回撤指标**。

检查顺序（satellite 层优先，因为其纪律更严）：
1. **satellite 层独立回撤检查**：按 satellite 层加载的离场纪律包（短周期：-3%/-5%/-7% + 时间止损），先检查每只 satellite 标的的止损口径。satellite 层可触发"策略终止清仓"（不受换手约束，归为动作分类中的"策略终止"，不是"再平衡"）。
2. **core 层独立回撤检查**：按 core 层加载长期纪律包（-8%/-12%/-20%）检查 core 层整体回撤；恢复条件见 `exit-discipline.md`。
3. **reserve 层**：无回撤检查（reserve 是现金/货币/债券缓冲，本身无权益波动风险）。
4. **组合汇总加权回撤**：展示所有层的加权回撤（仅作为展示参考，**不触发任何纪律**）。

satellite 层止损清仓后的资金自动流入 reserve 层（operating_buffer 优先补到 3%，剩余进入 strategic_cash 或 idle_cash，见 `references/account-layering.md`）。

## 5. 状态卡（一页纸）

### 5.1 单一策略状态卡（account_structure = 单一策略）

字段：组合名、数据截止日、当前状态（维持/观察/调整）、各资产当前 vs 目标区间、偏离、风险预算使用率、最近触发、未核实项、下一次复核日。
模板见 `assets/templates/one-page-status.md`。

### 5.2 分层状态卡（account_structure = core-satellite-reserve 分层）

**v2.0.0 新增**：分层状态卡分三层展示 + 组合汇总。

```yaml
# 分层状态卡示例（scene-router 输出后的 portfolio 输出）
layered_status_card:
  # ===== core 层 =====
  core:
    holdings:
      - ticker: "510880.SH"
        current_weight: 40.98
        target_weight: 40.00
        target_range: [35, 45]
        deviation: +0.98pp（相对目标基准，在带内）
        current_value: 2047.20
        drawdown_from_peak: -2.0%
        discipline_loaded: long_term   # 8%/12%/20%
        next_review: "2026-12-01"      # 季度复核
        notes: "永久底仓，无时间止损；仍执行长期价格纪律，权重接受 ±5pp 漂移"

  # ===== satellite 层 =====
  satellite:
    holdings:
      - ticker: "512880.SH"
        current_weight: 29.54
        target_weight: 30.00
        target_range: [0, 30]
        deviation: -0.46pp（相对目标基准，在带内）
        current_value: 1476.50
        drawdown_from_peak: -1.2%
        discipline_loaded: short_term  # -3%/-5%/-7% + 时间止损
        time_stop_deadline: "2026-11-23"
        exit_conditions: "-3% 复核 / -5% 减半 / -7% 清仓 / 11/23 到期清"
        next_review: "2026-11-17"      # 每日跟踪
        notes: "合规强制优先；价格止损优先于策略终止/再平衡；到期进入时间止损流程"
      - ticker: "510300.SH"
        current_weight: 8.11
        target_weight: 15.00
        target_range: [0, 15]
        deviation: -6.89pp（当前位于目标区间，但相对目标基准偏离达到 5pp，触发复核）
        current_value: 405.40
        drawdown_from_peak: -0.8%
        discipline_loaded: short_term
        time_stop_deadline: "2026-11-23"
        exit_conditions: "-3% 复核 / -5% 减半 / -7% 清仓 / 11/23 到期清"
        next_review: "2026-11-17"
        notes: "卫星层清仓不受换手约束"

  # ===== reserve 层 =====
  reserve:
    operating_buffer: 100.00     # 目标 3% = 150 元，偏低
    strategic_cash: 950.00       # "到期后观察至 12/9"；三项现金合计 1067.40
    idle_cash: 17.40
    total_cash: 1067.40
    notes: "operating_buffer 偏低，建议从 satellite 退出资金优先补足"

  # ===== 组合汇总 =====
  portfolio_summary:
    total_value: 4996.50
    weighted_drawdown: -1.24%   # 40.98%×(-2%)+29.54%×(-1.2%)+8.11%×(-0.8%)，reserve 按 0；仅展示参考
    total_equity_weight: 78.63  # core 40.98 + satellite 29.54 + 8.11
    questionnaire_mode: formal
    scene_confidence: medium
```

分层状态卡的核心变化：
- 每层展示各自的 `discipline_loaded`（加载的纪律包）和对应的阈值
- satellite 层必须展示 `time_stop_deadline`（到期日）和 `exit_conditions`（退出条件列表）
- reserve 层展示三个子分类金额
- 组合汇总展示**仅作为参考的加权回撤**（不触发纪律）

## 6. 绩效归因（简化）
数据受限时按三层归因，标注"简化归因"：
1. 配置效应：各资产实际权重 vs 目标权重 × 该资产收益；
2. 选择效应：工具实际收益 vs 对应基准 ETF 收益；
3. 摩擦：成本、溢价、汇率。
禁止在缺少基准数据时编造 Brinson 归因。

## 7. 审计日志
每次输出记录：日期、输入等级/期限、数据截止日、目标权重、当前权重、触发类型、动作或"维持"、版本号。
归档路径：`投资顾问归档/<组合名>_<YYYYMMDD>.md`。
二次复核必须对比上次：权重变化、风险等级是否变化、上次触发条件是否兑现。

## 8. 复核清单
- [ ] 数据截止日与过期检查（日频 > 5 交易日、季频 > 120 天 → 暂停建议）
- [ ] 权重偏离与带宽校验
- [ ] 回撤与风险预算使用率
- [ ] 现金缓冲
- [ ] 触发事项与冷却期
- [ ] 与上次结论的差异及原因
