# 账户分层框架：core-satellite-reserve

## 定位

由场景路由层（`scene-router.md` 的维度 4）判定为"多策略分层"时加载。三层账户各司其职，有独立的资金、纪律、止损、到期日、复盘节奏。组合层汇总所有层的结果，但**规则按层适用**——不会出现"一套规则管到底"的冲突。

---

## 一、三层定义

```yaml
account_layers:
  # ========== core 层：永久底仓 ==========
  core:
    definition: |
      用户明确表示"永久持有/长期持有不打算卖/这部分不动"的仓位。
      典型场景：红利低波 ETF 底仓、宽基指数长期配置、核心个股。
    holding_period: "无限期（但季度评估，年度复核）"
    loss_discipline: |
      加载**长期纪律包**（strategy_horizon = mid/long 或 core 层默认）：
      - -8% → 执行层复核，不强制调仓
      - -12% → 权益 −10pp（转入 reserve 层债券/现金）
      - -20% → 权益 −20pp，暂停新增建议
      降档后不得自动回补（需连续 20 交易日无新低 + 估值分位 < 80% + 季度评估通过）
    time_stop: "无（长期持有本质是无限期）"
    take_profit: "无止盈目标，季度评估后决定是否调仓"
    execution_mode: "与其他层一致，按 capital_scale 加载对应模式；core 层低换手不改变最低佣金规则"
    cost_model: "按 capital_scale 选择小资金或标准成本模型"
    rebalance_frequency: "季度/半年，不做日常调整"
    risk_budget: "独立风险预算，RC_i 按 core 层内部标的计算"
    weight_tolerance: "权重接受 ±5pp 自然漂移，不强制再平衡"

  # ========== satellite 层：短期策略 ==========
  satellite:
    definition: |
      有明确到期日/止盈条件/退出策略的仓位。
      典型场景：15 日短线交易、事件驱动策略（如美联储议息会议前后）、主题炒作。
    holding_period: "有明确到期日（必须写明，如'2026-11-23 前'）"
    loss_discipline: |
      加载**短周期纪律包**（按 scene-router 的 strategy_horizon 细分）：
      超短/短期：
      - -3% → 执行层复核，不强制调仓
      - -5% → satellite 层减半仓，转入 reserve 层
      - -7% → satellite 层全部清仓，转入 reserve 层
      （执行细则见 `references/exit-discipline.md`）
    time_stop: |
      到期日未达目标 → 立即清仓，不看盈亏。
      展期规则：最多展期 1 次，且**展期必须重新计算目标压力、核查收益来源并重新校验问卷**。
    take_profit: "目标收益达成 → 立即止盈清仓"
    exit_conditions: "时间到 / 目标达成 / 止损触发 → 任一触发即退出"
    execution_mode: "按 capital_scale 加载对应模式（小资金用整手近似）"
    cost_model: |
      小资金：max(5 元, 成交额 × 万 2.5) + 价差 0.05-0.1%
      大资金：标准成本模型 + 冲击成本建模
    rebalance_frequency: "每日/每周跟踪（短周期策略）"
    risk_budget: "独立风险预算，与 core 层不合并"
    # 关键：策略终止不受换手约束
    rebalance_exemption: |
      satellite 层的"到期清仓"归为动作分类中的"策略终止"（不是"再平衡"），
      不受 10pp 单次换手约束和 20 日冷却期约束。
      仅受流动性（成交额是否充足）和冲击成本（是否应拆分）约束。

  # ========== reserve 层：现金与策略性持币 ==========
  reserve:
    definition: |
      非投资仓，用于缓冲、等待事件、临时停靠 satellite 层退出的资金。
    subcategories:
      operating_buffer: |
        运营缓冲：组合 2-5%（默认 3%），用于交收、申购赎回、应急流动性。
        规则：低于 2% 先补现金（从 satellite 层退出资金优先补）。
      strategic_cash: |
        策略性持币：必须写明**触发条件**和**期限**。
        典型场景："美联储降息观察至 12/9"、"注册制落地观察"、"等待回调后的加仓机会"。
        规则：期限到期后自动转为 idle_cash；计入绩效归因（现金也是仓位）。
      idle_cash: |
        闲置待配：超过 5% 的现金，计入可投资金。
        规则：组合层需主动提示"闲置资金 X 元可配置"。
```

---

## 二、分层后的纪律差异（解决诊断报告 B2 的核心冲突）

### 场景：5000 元组合，510880 永久底仓（core）+ 512880/510300 短线卫星（satellite）

| 纪律项 | core 层（510880，永久底仓） | satellite 层（512880+510300，15 日短线） | 原来"一套规则"会怎么冲突 |
|---|---|---|---|
| 回撤阈值 | -8% 复核 / -12% 降档 / -20% 暂停 | -3% 复核 / -5% 降半仓 / -7% 退出 | 原来只有 8%/12%/20%，satellite 层 -2% 就"需要讨论"但阈值远没到 |
| 时间止损 | 无（长期持有） | 11/23 到期清仓 | 原来没有时间止损，只能技能外人工造截止日 |
| 单次换手 | ≤10pp，冷却期 20 日 | 策略终止清仓**不受换手约束** | 原来 satellite 清仓 37.65%，超过 10pp，需要技能外绕开规则 |
| 成本模型 | 按 capital_scale 计入往返成本 | max(5 元, 万 2.5)；所有场景扣成本，成本占比仅警示，有效目标 ≤0 才拒绝 | 原来只有标准万 2.5，没建模最低佣金，成本吃掉目标收益 15% 却被忽略 |
| 再平衡频率 | 季度/半年 | 每日跟踪 | 原来没有频率区分，22 版全量重算 |
| 权重容忍 | ±5pp 自然漂移 | 卫星层不做权重再平衡（只按止损/止盈/时间止损动作） | 原来只有一套偏离带规则 |

---

## 三、汇总规则（分层不合并，只汇总展示）

```yaml
aggregation_rules:
  total_assets: "各层市值之和 = 组合总市值（单一数字）"
  total_drawdown: |
    各层**独立计算回撤，不合并为一个回撤指标**。
    示例：core 权重 40%、回撤 -2%，satellite 权重 40%、回撤 -1%，reserve 权重 20%、回撤 0 → 组合加权回撤 = 40%×(-2%) + 40%×(-1%) + 20%×0 = -1.2%；各层仍执行独立止损纪律。
  total_risk_budget: "各层独立风险预算，reserve 层无风险预算"
  total_weights: |
    SAA 矩阵输出的是**各层合计**的资产占比。
    示例：core 层权益 40% + satellite 层权益 38.65% = 合计权益 78.65%。
    但权益内部的标的（510880 core / 512880 satellite）分属不同层，各自受该层纪律约束。
  portfolio_output: |
    SKILL.md 的 portfolio 输出需分别展示：
    1. core 层状态（权重、回撤、纪律触发情况、下次复核日）
    2. satellite 层状态（权重、回撤、止损执行情况、到期日）
    3. reserve 层状态（各子分类金额、期限、触发条件）
    4. 组合汇总（总资产、总加权回撤、合计权重）
```

---

## 四、单一策略场景（account_structure = single）

如果场景路由判定为单一策略（没有 core/satellite 分层），**本文件不加载**，所有仓位按 scene-router 判定的 strategy_horizon 和 goal_type 加载对应纪律包。此时 portfolio-output 输出单一状态卡，不分层。

---

## 五、与其他模块的接口

| 模块 | 传递给 account-layering 的输入 | 从 account-layering 读取的输出 |
|---|---|---|
| scene-router（M0.1） | account_structure 判定结果 + target_routing.holdings[].assigned_layer | — |
| portfolio-input | — | 各层独立采集画像、约束、锚点 |
| portfolio-decision | — | 各层独立计算风险预算、回撤阈值 |
| portfolio-execution | — | 各层独立执行清单（satellite 层清仓不受换手约束） |
| portfolio-tracking | — | 分层状态卡 + 分层回撤检查顺序 |
| exit-discipline | — | 各层加载对应离场纪律包 |

---

## 附录：分层自检清单

- [ ] 每个标的是否分配了唯一的层（core / satellite / reserve）？
- [ ] core 层是否有"永久持有"的用户明确表述？
- [ ] satellite 层是否有**明确的到期日**（不是"短期"这种模糊表述）？
- [ ] reserve 层的 strategic_cash 是否写明了触发条件和期限？
- [ ] satellite 层的清仓动作是否明确归为"策略终止"（不是"再平衡"）？
- [ ] 输出是否分别展示各层状态 + 组合汇总？
