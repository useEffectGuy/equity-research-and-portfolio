# 组合输入层：场景、画像、约束与锚点

> **v2.0.0 变更**：新增 §0 场景输入层（由 M0.1 场景路由器输出，是所有 portfolio 输入的前置）。原 §1-§9 的画像/约束/锚点采集逻辑保留，但当 account_structure = 多策略分层时，按层各自采集（见 `references/account-layering.md`）。

## 0. 场景输入层（由 M0.1 强制前置，不可跳过）

所有 portfolio 输入的前置。由 `references/scene-router.md` 的 M0.1 场景路由器输出 `scene_result` YAML，portfolio-input 必须读取此结果才能开始采集画像/约束/锚点。**不得绕过场景路由结果直接采集**。

```yaml
# scene_result 的关键字段（完整定义见 scene-router.md §三）
scene_result:
  strategy_horizon: ultra_short          # 决定加载哪套离场纪律包
  capital_scale: small                   # 决定执行模式和成本模型
  goal_type: absolute                    # 决定止盈规则
  account_structure: core_satellite      # 决定是否需要分层采集
  questionnaire_status: incomplete        # 决定配置模式（正式/约束/教学示例）
  loaded_disciplines:
    exit_discipline: short_term
    execution_mode: small_capital
    account_layering: true               # true → 按 §0.1 分层采集
    questionnaire_mode: teaching_example
  target_routing:
    holdings:                            # 每个标的分配的层
      - ticker: "510880.SH"
        route: analyze_etf
        assigned_layer: core
      - ticker: "512880.SH"
        route: analyze_etf
        assigned_layer: satellite
```

### 0.1 分层采集 vs 单一采集

- **account_structure = 单一策略** → 原 §1-§9 正常执行，一次性采集所有画像/约束/锚点。
- **account_structure = core-satellite-reserve 分层** → 按 `account-layering.md` 三层定义，**每层各自执行 §1-§7 的画像/约束/锚点采集**，最终在 §9 汇总输出。

### 0.2 问卷完整度对应的采集策略

| questionnaire_status | 采集策略 |
|---|---|
| 完整 | 按 §2-§4 正常采集 C/W 问卷，取 min(C,W) 得最终等级 |
| 部分 | 已完成的题目计入，未完成的按**保守档**填（如 C 侧未答"应急金"→ 按"应急金<3月支出"计 C1），输出时标注"假设未经确认" |
| 全缺 | **跳过 §2-§4 的问卷采集**，直接进入 §9 输出教学示例（R1/R3/R5 三档情景），不采集个性化画像 |

## 1. 采集顺序
1. 风险能力（客观事实）；2. 风险意愿（主观偏好）；3. 期限与资金性质；4. 约束清单；5. 市场锚点。
完整或部分问卷模式下，缺第 1—4 项中的核心项 → 先按场景路由规则追问，未补齐前不出个性化权重；问卷全缺时不采集个性化画像，只进入非个性化教学示例。

当 account_structure = 多策略分层时，采集顺序改为：
1. 按层遍历（core → satellite → reserve）
2. 每层内部执行 1-5 步
3. 汇总到 §9 输出

## 2. 风险能力（客观）→ C1—C5
问卷见 `assets/questionnaires/risk-capacity.md`，6 题，每题 0—5 分，总分 0—30：
| 总分 | 等级 | 含义 |
|---|---|---|
| 0—6 | C1 | 低能力：收入不稳/应急金不足/无经验 |
| 7—12 | C2 | 中低 |
| 13—18 | C3 | 中等 |
| 19—24 | C4 | 中高 |
| 25—30 | C5 | 高能力（长期闲置资金、应急金充足、有经验） |

必查红线（任一命中直接降为 C1）：
- 投资资金来自借贷/信用贷；
- 应急金 < 3 个月支出；
- 近 12 个月有逾期或偿债压力；
- 资金将在 12 个月内必须使用。

## 3. 风险意愿（主观）→ W1—W5
问卷见 `assets/questionnaires/risk-willingness.md`，6 题，0—30 分，映射同上。
若意愿明显高于能力（W ≥ C + 2），输出必须提示"意愿超出能力，按能力档执行"。

## 4. 合并规则
`最终等级 = min(C, W)`。不得取平均，不得用意愿覆盖能力。

## 5. 配置期限档与资金性质
> 本节的"期限档"是**配置期限档**，只用于查 SAA 矩阵；单个策略的止损/时间止损用的是 scene-router 的**策略期限**（超短/短期/中期/长期），两者不可混用。例如配置期限档为"中期（3—7 年）"，其中仍可有一个 15 个交易日的 satellite 策略，该策略按 short 纪律包止损。
>
> | 配置期限档 | 定义 | 对应 SAA | 与策略期限的关系 |
> |---|---|---|---|
> | 短期 | < 3 年 | SAA "短期"行 | 可包含多个 1—3 个月策略，各策略按自身期限加载离场纪律 |
> | 中期 | 3—7 年 | SAA "中期"行 | core 层按长期包，satellite 层仍按 short 包 |
> | 长期 | > 7 年 | SAA "长期"行 | core 层无时间止损，季度复核 |
>
> 期限不明时先追问；经追问仍拒绝提供，才按"短期 + R1"保守处理并标注"假设未经确认"。

| 期限档 | 定义 | 默认 |
|---|---|---|
| 短期 | < 3 年 | 期限不明 → 短期 |
| 中期 | 3—7 年 | — |
| 长期 | > 7 年 | 仅当用户明确 |
资金性质：存量（已有一笔）/ 增量（持续投入）/ 混合；是否可亏损（是/否）；是否唯一资产。
"不可亏损"或"唯一资产" → 风险等级上限 R2，权益上限受 SAA 约束。

## 6. 约束清单（逐项确认，缺省按保守）
| 约束 | 默认假设 |
|---|---|
| 流动性需求（多久可能用钱） | 12 个月内 → 短期限 |
| 单资产集中度上限 | 单一个股 ≤ 10%，单类资产 ≤ 80% |
| 禁投清单（行业/品种/地区） | 无，但需用户显式确认 |
| 税费/账户限制 | 按境内普通账户；跨境另注 |
| 币种 | 人民币 |
| 最大可承受回撤 | 未提供 → 取该风险等级的下限（如 R3 取 8%） |

## 7. 市场锚点采集
只采集 `data-sources.md`「组合配置模块（portfolio）数据可得性」一节标记"可得"的组合锚点字段，快照须带日期：
- 权益估值分位（沪深300/中证500/创业板，5 年）；
- 行业估值分位（申万一级）；
- 组合波动与回撤（用 ETF 日线自算）；
- 相关性（60/120 日，ETF 日线）；
- 现金/债券收益代理（货币 ETF、债券 ETF 价格与净值变化）。
不可得字段（10Y 国债收益率、信用利差、ETF 溢价 IOPV）→ 按降级方案处理，禁止估算。

## 8. 输入校验与缺失处理
| 缺失项 | 处理 |
|---|---|
| 风险问卷 | 按完整/部分/全缺三级降级；未完成完整问卷不出个性化权重 |
| 期限 | 先追问；经追问仍拒绝提供时才按 R1 + 短期保守处理并标注 |
| 资金性质 | 按"不可亏损 + 唯一资产"，上限 R2 |
| 最大回撤 | 取该等级下限 |
| 约束清单 | 按保守默认并标注"默认假设" |
| 锚点数据 | 降级 + 置信度下调 + 列未核实项 |

## 9. 输入层输出（供 L2 使用）
```yaml
profile:
  capacity: C3
  willingness: W4
  final_level: R3
  horizon: mid
  capital_type: stock   # stock / flow / mixed
  loss_tolerance: no_loss
  max_drawdown_pct: 8
constraints:
  single_stock_max_pct: 10
  asset_class_max_pct: 80
  exclude: []
  currency: CNY
anchors:
  equity_percentile_5y: 62
  industry_percentile: 55
  portfolio_vol_pct: null   # 待组合确定后计算
  data_date: 20261106
  unavailable: [bond_yield_10y, credit_spread, etf_premium]
```
