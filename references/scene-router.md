# 分级场景路由器与目标压力预检（M0.1）

## 定位

M0（模式路由 analyze/recommend/portfolio）之后、M1（完整数据采集）之前按请求分级执行：

| routing_level | 适用请求 | 处理 |
|---|---|---|
| `product_only` | 普通 analyze/recommend | 只执行维度 6 产品路由；不强制问卷、本金、期限、账户结构，不做目标压力预检 |
| `scenario_execution` | 给出本金/期限/收益目标，或要求具体仓位、到期退出、止损金额 | 执行完整六维路由和必要预检；不自动进入 SAA |
| `portfolio` | 资产配置、持仓权重、调仓、再平衡、组合回撤 | 执行完整六维路由、适当性与必要预检，再进入组合模块 |

日内研究默认走 `analyze + M7+`；只有同时要求具体仓位或个性化退出方案时才升级为 `scenario_execution`。收益目标预检所需波动率、价格和成本通过 M0.1 最小预检取数获得，相对目标还需主动收益年化波动率；取不到则标记 `data_insufficient`，不得编造。

> 设计原则：**场景路由层决定组合纪律（所有产品共用），产品通道层决定分析方法（每个标的独立选）。两者正交，但普通产品研究不强制加载组合场景。**

---

## 一、6 个场景路由维度（全部硬阈值，禁止模糊）

完整场景路由（`scenario_execution` / `portfolio`）中的维度由**用户输入**直接判定或推导，不可脑补、不可默认。信息不足时**强制追问**；`product_only` 只强制维度 6，其余信息由用户自愿提供。

### 维度 1：策略期限

| 用户表述 | 路由结果 | 加载的纪律包 |
|---|---|---|
| "今天/明天/这周/盘中" | 日内 | 仅 M7+ 执行层，不进入 portfolio 模式 |
| "不到 1 个月" "两周内" | 超短 | **短周期纪律包**（-3% 复核 / -5% 降半仓 / -7% 退出 + 时间止损） |
| "1-3 个月" "这个季度内" | 短期 | 短周期纪律包（可适当放宽到 -4%/-6%/-8%） |
| "3-7 年" "中期配置" | 中期 | **中期纪律包**（8%/12%/20%，降档后冷却期 20 交易日） |
| "> 7 年" "养老" "长期持有" | 长期 | 长期纪律包（同中期，但 core 层可无时间止损） |
| 未明确 | **强制追问**，不得默认 | — |

> **术语区分（避免 SAA 查错档）**：本表是**策略期限**，只决定加载哪套离场纪律；SAA 矩阵查表用的是**配置期限档**（短期 <3 年 / 中期 3—7 年 / 长期 >7 年，见 `portfolio-input.md §5`）。二者不是同一个概念：例如"3—5 年中期配置"里可以包含一个"1—3 个月"的卫星策略，该卫星策略的止损仍按 short 包执行。两个口径冲突时取更保守一方，并在报告中写明当前用的是哪个期限口径。

### 维度 2：资金规模

| 本金范围 | 路由结果 | 加载的执行模式 |
|---|---|---|
| < 50,000 元 | 小资金 | **整手近似模式** + `max(5 元, 成交额×万 2.5)` 成本模型；披露整手造成的实际权重偏差 |
| 50,000 - 500,000 元 | 中等资金 | 比例模式 + 标准成本模型（万 2.5 双边 + 印花税）；最小交易额维持原规则 |
| > 500,000 元 | 大资金 | 精确比例 + 冲击成本建模；可拆分多笔执行 |

### 维度 3：目标类型

| 用户表述 | 路由结果 | 加载的纪律 |
|---|---|---|
| "赚 X%" "目标收益 X%" "要正收益" | 绝对收益 | 目标压力预检（核心门禁）；止盈按扣成本后的有效目标与 satellite 纪律执行 |
| "跑赢 XX 基准" "相对 XX" "不要跑输大盘" | 相对收益 | 加载业绩比较基准；收益目标为基准 ± α |
| "不要亏" "保本" "保住本金" "稳健" | 资本保值 | 最大回撤硬门禁（如 -3% 即触发讨论）；权益上限按 R1/R2 |
| 未明确 | **先追问**；经追问仍拒绝提供时，按"相对收益（研究排序）"保守处理并标注"目标类型未确认" | 未追问前不得自行默认 |

### 维度 4：账户结构

| 用户表述 | 路由结果 | 加载的分层框架 |
|---|---|---|
| "永久底仓" "长期持有不打算卖" "这部分不动" | 需要分层 | **core-satellite-reserve 三层框架**（见 `references/account-layering.md`） |
| "这笔钱用完就撤" "短线进出" "这个策略到期就清" | 单一策略 | 单一策略纪律（按期限/目标类型加载对应包） |
| 多个独立目标（如"3000 元短线 + 2000 元长期"） | 多策略分层 | 按各子策略分别路由，汇总输出 |
| 未明确 | **先追问**；经追问仍拒绝提供时，按单一策略处理并标注"账户结构未确认" | 未追问前不得自行默认 |

### 维度 5：问卷完整度

| 完成程度 | 路由结果 | 加载的配置模式 |
|---|---|---|
| 12 题全部完成（风险能力 6 题 + 风险意愿 6 题） | 完整 | **正式 SAA 配置**（输出个性化权重区间 + 偏离带 + 执行清单） |
| 完成 5-11 题，且 C/W 各至少 3 题 | 部分 | **约束版 SAA**（输出权重区间但标注"假设未经确认"，范围加倍宽；不输出个性化执行清单） |
| 完成 < 5 题，或 C/W 任意一侧 < 3 题 | 全缺 | **教学示例模式**（输出 R1/R3/R5 三档非个性化情景示例，标注"教学示例而非个人建议"） |

> 问卷完整度是**唯一允许降级的场景维度**，其他 5 个维度信息不足时必须追问。详见 `references/compliance.md §2`。

### 维度 6：标的类型（每个标的独立判断）

这是**产品通道路由**的输入（不是场景路由层的输出），但在 M0.1 里先判定好，传递给 M1 数据采集层。

按表格**自上而下**判定，特定品种规则优先于通用代码前缀：
| 判定条件 | 路由到 |
|---|---|
| 债券 ETF / 债券基金代码（511010/511020 等） | **analyze-债券 通道** |
| 黄金 ETF（518880/159937 等）/ 商品 ETF | **analyze-商品 通道** |
| 排除上述债券/商品后，ticker 前缀为 510/511/512/513/515/516/518/159/16/18 | **analyze-ETF 通道** |
| 用户指定指数名称（沪深300/中证500/创业板指） | 指数基金代理 → **analyze-ETF 通道** |
| 非上述基金代码的 A 股 6 位代码 / 港股 5 位 / 美股代码 | **analyze-个股 通道**（现有六维评分卡） |
| 混合标的 | 分别路由，按各通道独立分析后在 portfolio 层汇总 |

---

## 二、目标压力预检（仅完整场景的收益目标需要）

`product_only` 不执行本节；资本保值场景使用回撤与权益上限门禁，不计算收益压力。需要预检时，先在 M0.1 内完成最小取数并标注来源与截止日期，再进入 M1 完整采集。

本节输出的是**目标相对历史波动的压力**，不是收益预测或目标达成概率。比率低不等于目标可实现；还必须另有可核实的收益来源、退出纪律和适当性依据。

### 2.1 输入参数

```yaml
input:
  capital: 本金（元）
  horizon_days: 策略期限（交易日数）
  target_type: absolute / relative
  gross_target_period_pct: 持有期总目标收益率（%）；相对目标填持有期超额收益率
  annualized_target_pct: 可选；用户只给年化目标时填写并先换算，不与上行重复使用
  annual_volatility_pct: 绝对目标使用标的年化波动率；相对目标使用主动收益年化波动率（%）
  estimated_roundtrip_cost: 估算往返总成本（元）
  expected_return_source: 收益来源假设与证据；不得用历史波动率代替
  capital_scale: 由维度 2 判定，决定最低佣金与冲击成本口径
```

### 2.2 计算步骤

**Step 1：统一为持有期目标**

用户直接给出持有期目标时，使用 `gross_target_period_pct`，不得再次年化或折算。只给出年化目标时，先换算：

```text
gross_target_period_pct = ((1 + annualized_target_pct / 100) ^ (horizon_days / 244) - 1) × 100
```

绝对目标填持有期总收益率；相对目标填持有期超额收益率。相对目标不得再加上预期基准收益。

**Step 2：换算期限波动率**

```text
horizon_volatility_pct = annual_volatility_pct × sqrt(horizon_days / 244)
```

绝对目标使用标的年化波动率，相对目标使用相对基准的主动收益年化波动率。该换算只是历史波动的时间尺度变换，不代表预期收益或最大可能涨跌幅。

**Step 3：所有场景统一扣减往返成本**

```text
all_in_cost_pct = estimated_roundtrip_cost / capital × 100
effective_target_period_pct = gross_target_period_pct - all_in_cost_pct
```

`estimated_roundtrip_cost` 应包含买卖佣金、适用税费、买卖价差及可估算的冲击成本。小资金必须逐笔计入最低佣金，不得设置“成本占目标超过 10% 才扣减”的门槛。

**Step 4：数据与成本门禁**

- `capital <= 0`、`horizon_days <= 0`、波动率缺失或为 0、成本不可估算，或相对目标缺少主动波动率 → `data_insufficient`，不计算比率。
- `effective_target_period_pct <= 0` → `cost_infeasible`，不输出个性化执行方案，输出成本诊断。
- 不得把负的有效目标截断为 0 后继续计算。

**Step 5：计算并解释目标压力比**

```text
target_pressure_ratio = effective_target_period_pct / horizon_volatility_pct
```

| 条件 | verdict | 处理 |
|---|---|---|
| 有效目标 ≤ 0 | `cost_infeasible` | 输出成本诊断，不输出个性化执行方案 |
| 关键输入缺失或无效 | `data_insufficient` | 列出缺口，不计算比率 |
| 0 ≤ ratio < 1 | `return_source_review` | 仅进入收益来源审查，不得写成“可行”“保守”或给出达成概率 |
| 1 ≤ ratio < 1.5 | `high_pressure` | 明确高压力，强化风险揭示并审查收益来源 |
| ratio ≥ 1.5 | `extreme_pressure` | 默认不输出个性化执行方案；除非另有可核实的预期收益依据 |

比率只是“扣成本后的持有期目标 ÷ 历史期限波动率”，不是目标达成概率。任何档位都不得仅凭比率宣称目标可实现；禁止通过换用更高波动标的来降低比率或美化结论。

### 2.3 重算示例与诊断模板

```text
诊断参数：
- 本金：5000 元
- 期限：15 交易日
- 毛持有期目标：+4%（200 元）
- 标的年化波动率：18%（仅为示例输入，须另附真实来源与截止日期）
- 估算往返总成本：15 元

计算：
- 期限波动率 = 18% × sqrt(15/244) ≈ 4.46%
- 成本率 = 15 / 5000 × 100 = 0.30%
- 有效持有期目标 = 4.00% - 0.30% = 3.70%（185 元）
- 目标压力比 = 3.70% / 4.46% ≈ 0.83
- 结论：return_source_review；继续核查收益来源，不输出目标达成概率

若毛目标为 +6%（300 元）：
- 有效持有期目标 = 6.00% - 0.30% = 5.70%
- 目标压力比 = 5.70% / 4.46% ≈ 1.28
- 结论：high_pressure，不得写成“可行但激进”或给出概率区间
```

诊断与调整建议必须遵守：
- 说明收益来源假设及证据；历史波动率本身不是收益来源。
- 降低目标或重新评估期限只能改变压力指标，不能直接证明目标可实现。
- 不得建议通过增加高波动标的来“改善可行性”；提高波动率不会创造预期收益。
- 若有效目标因成本降至 0 或以下，直接输出 `cost_infeasible`。

---

## 三、场景路由结果输出格式

M0.1 完成后，必须输出 YAML 格式的路由结果，传递给后续所有模块。**任何后续模块不得绕过此结果**。

```yaml
scene_result:
  routing_level: scenario_execution     # product_only / scenario_execution / portfolio
  # 场景路由维度
  strategy_horizon: ultra_short       # ultra_short / short / mid / long / intra_day
  capital_scale: small                 # small / medium / large
  goal_type: absolute                   # absolute / relative / capital_preservation
  account_structure: core_satellite    # single / core_satellite / multi_strategy
  questionnaire_status: incomplete      # complete / partial / incomplete
  
  # 目标压力预检结果；product_only 或资本保值场景填 status: not_applicable
  target_pressure:
    status: calculated                  # calculated / not_applicable / data_insufficient / cost_infeasible
    horizon_days: 15
    gross_target_period_pct: 4.00
    estimated_roundtrip_cost: 15.00
    all_in_cost_pct: 0.30
    effective_target_period_pct: 3.70
    annual_volatility_pct: 18.00        # 相对目标时为主动收益年化波动率
    horizon_volatility_pct: 4.46
    target_pressure_ratio: 0.83
    verdict: return_source_review       # return_source_review / high_pressure / extreme_pressure
    expected_return_source: "待核实；不得以历史波动率代替"
    suggestion: null                    # 高压力或成本不可行时填诊断与目标重写建议
  
  # 加载纪律包的映射（后续模块据此加载对应纪律）
  loaded_disciplines:
    exit_discipline: short_term         # short_term / long_term
    execution_mode: small_capital       # small_capital / large_capital
    account_layering: true              # 是否加载 core-satellite-reserve
    questionnaire_mode: teaching_example # formal / constrained / teaching_example
  
  # 标的路由结果（传递给 M1）
  target_routing:
    holdings:
      - ticker: "510880.SH"
        name: "红利低波ETF"
        route: analyze_etf             # analyze_etf / analyze_individual / analyze_bond / analyze_commodity
        assigned_layer: core            # core / satellite / reserve
      - ticker: "512880.SH"
        name: "券商ETF"
        route: analyze_etf
        assigned_layer: satellite
      - ticker: "510300.SH"
        name: "沪深300ETF"
        route: analyze_etf
        assigned_layer: satellite
  
  # 数据截止日
  routed_at: "2026-11-16"
```

---

## 四、与后续模块的接口契约

| 后续模块 | 需要读取的 scene_result 字段 | 用途 |
|---|---|---|
| **M1 数据采集** | target_routing.holdings[].route | 决定采集哪些字段（ETF 需要成分/跟踪误差，个股需要护城河/扣非） |
| **analyze 通道** | target_routing.holdings[].route | 决定加载哪套评分卡 |
| **portfolio-input** | scene_result 全部 | 构建 profile/constraints/anchors 输入层 |
| **portfolio-decision** | loaded_disciplines.exit_discipline、goal_type | 决定 SAA 查表、风险预算参数 |
| **portfolio-execution** | loaded_disciplines.execution_mode、capital_scale | 决定成本模型、最小交易额、整手近似 |
| **portfolio-tracking** | account_structure、account_layering、target_routing.holdings[].assigned_layer | 决定分层状态卡格式、分层回撤检查顺序 |
| **compliance** | questionnaire_status | 决定配置模式（正式/约束/教学示例） |
| **realtime-microstructure** | strategy_horizon | 决定 M7+ 因子收敛档位（短周期只用 3 核心因子） |

---

## 五、信息不足时的追问规则

`product_only` 不要求补齐下表信息。仅在 `scenario_execution` / `portfolio` 中，除问卷完整度外，其他 5 个维度信息不足时必须追问，不得私自假设：

| 维度 | 追问话术 |
|---|---|
| 策略期限 | "这笔钱计划持有多久？比如'两周内''这个季度''长期持有'？" |
| 资金规模 | "总本金大概多少？这会影响执行时的成本估算和操作精度。" |
| 目标类型 | "你主要想达成什么？比如'赚 5%''跑赢大盘''不要亏'？" |
| 账户结构 | "这笔钱是一个策略，还是分几部分各有不同打算？" |
| 标的类型 | "你计划用什么品种？比如 ETF、个股、债券？可以给代码或名称。" |

追问话术必须**自然简洁**，不要一次性列出 5 个问题导致用户压力过大。可以先追问最关键的 1-2 个（策略期限 + 资金规模），再逐步补充。

---

## 附录：场景路由结果的自检清单

- [ ] routing_level 是否正确？product_only 是否未被组合问题阻断？
- [ ] 完整场景路由的 6 个维度是否全部判定？（问卷完整度可降级，其余 5 个不得留空）
- [ ] 目标压力公式是否正确？（持有期目标、期限波动率、主动波动率、全场景成本扣减）
- [ ] 是否已删除概率推断？cost_infeasible 与 extreme_pressure 是否按门禁处理？
- [ ] 加载纪律包的映射是否正确？（短周期→短纪律包，小资金→整手模式）
- [ ] 标的路由结果是否覆盖所有持仓？（混合标的分别路由）
- [ ] 路由结果 YAML 是否输出？（后续模块据此加载对应规则）
