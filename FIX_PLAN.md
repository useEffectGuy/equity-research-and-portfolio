# v2.0.0 架构升级修复计划

> **版本**：v2.0.0（预计 minor 升级）
> **制定日期**：2026-11-16
> **诊断来源**：22 版实盘计划实操反馈（2026-11-03 → 11-16）+《技能诊断报告》
> **修复定位**：架构性升级，不是局部补丁。核心修复 = 场景路由层 + 产品通道层 + 组合层补充

---

## 总览

### 修复背景

原 v1.2.0 框架存在三大结构性失配：

1. **标的类型失配**：analyze 通道只有个股六维评分卡，ETF/债券/商品无分析方法，ETF 45 分无输入
2. **期限—目标—波动失配**：无"目标—风险一致性检验"门禁，15 日 +5% 目标在低波动 ETF 上数学不可行
3. **决策粒度失配**：输出百分比区间，不给金额/股数，小资金整手约束下不可落地

根因：**M0 只有"模式路由"（analyze/recommend/portfolio），没有"场景路由"**。同一个 portfolio 通道既要服务 50 万大资金长期 SAA，又要服务 5000 元小资金 15 日短线——规则集在所有场景下共用同一套阈值，必然在不匹配的场景下失效。

### 修复分层（两层路由 + 共用层）

```
第一层：场景路由层（新增，所有产品共用的组合纪律）
  ├─ 期限路由 → 加载对应回撤阈值/止损规则/复盘频率
  ├─ 资金规模路由 → 加载成本模型/最小交易额/整手或比例模式
  ├─ 目标类型路由 → 加载目标压力检验/止盈规则
  ├─ 账户结构路由 → 是否需要 core-satellite-reserve 分层
  └─ 问卷完整度路由 → 是否降级（全缺→教学示例）

第二层：产品通道层（新增，每个标的独立选择分析方法）
  ├─ 个股 → analyze-个股（现有六维评分卡，保留）
  ├─ ETF → analyze-ETF（新增，六维换为 ETF 指标）
  ├─ 债券 → analyze-债券（新增，久期/票息/信用/流动性）
  └─ 商品/黄金 → analyze-商品（新增，跟踪指数/费率/相关性）

共用层：组合纪律（补充，按场景路由结果加载不同阈值）
  ├─ SAA/TAA/风险预算/再平衡（现有框架，补充权益二级拆分和分层加载）
  ├─ 动作分类四分法（新增）
  ├─ 日更最小集（新增）
```

### 影响范围统计

| 类别 | 文件 | 数量 |
|---|---|---|
| 新增文件 | references/scene-router.md、exit-discipline.md、analyze-etf-mode.md、analyze-bond-mode.md、analyze-commodity-mode.md、account-layering.md、clause-design.md、daily-minimum.md | 8 |
| 修改文件 | SKILL.md、portfolio-input.md、portfolio-decision.md、portfolio-execution.md、portfolio-tracking.md、realtime-microstructure.md、compliance.md、saa-matrix.md、deviation-band.md | 9 |
| 保留不动 | analyze-mode.md、recommend-mode.md、data-sources.md、portfolio-output.md、questionnaires/*、scripts/*、evals/*、tests/* | 11+ |
| **合计** | **新增 8 文件 + 修改 9 文件** | — |

### 优先级与依赖链

```
Phase 1（架构地基）：场景路由器 + 账户分层 → 所有后续修复的前提
  │
Phase 2（产品通道）：analyze-ETF → analyze-债券 → analyze-商品
  │                  （核心新增）    （补充）
  │
Phase 3（组合纪律）：离场纪律分套 → 执行模式分套 → 风险预算补充 → 动作分类
  │
Phase 4（体验优化）：M7+ 收敛 → 日更契约 → 条款设计规范 → 相对强弱统一
```

**依赖规则**：Phase 2、3 全部依赖 Phase 1 先完成（场景路由层决定加载哪套纪律/通道）。Phase 2 内部可并行（三个产品通道互不依赖）。Phase 3 内部离场纪律和执行模式可并行，但风险预算和动作分类依赖场景路由结果。

---

## Phase 1：场景路由器 + 账户分层（P0，最高优先级）

> **状态：Phase 1 已完成（2026-11-16）** ✅

### P0-1：分级场景路由器 + 目标压力预检 ✅

| 项 | 内容 |
|---|---|
| **优先级** | P0 |
| **状态** | 未开始 |
| **依赖** | 无（其他所有修复的前提） |
| **影响文件** | ① 新增 `references/scene-router.md` ② 修改 `SKILL.md`（M0 之后插入 M0.1 节） ③ 修改 `references/portfolio-input.md`（重写输入契约） ④ 修改 `references/compliance.md`（§2 新增问卷降级路由逻辑） |

#### 修改详情

**① 新增 `references/scene-router.md`**（200-250 行）

定义分级路由、完整场景的 6 个维度硬阈值和**目标压力预检**公式：

```yaml
# 6 个路由维度（全部硬阈值，禁止模糊）
scene_dimensions:
  # 维度 1：策略期限
  strategy_horizon:
    - "今天/明天/这周/盘中" → 日内（仅 M7+ 执行层，不进入 portfolio）
    - "< 1 个月" → 超短（加载短周期纪律包）
    - "1-3 个月" → 短期（加载短周期纪律包，可适当放宽）
    - "3-7 年" → 中期（加载中期纪律包）
    - "> 7 年/养老/长期持有" → 长期（加载长期纪律包）
    - 用户未说 → 强制追问，不得默认

  # 维度 2：资金规模
  capital_scale:
    - "< 50,000 元" → 小资金（整手模式 + max(5元, 成交额×万2.5) 成本模型）
    - "50,000 - 500,000 元" → 中等资金（比例模式 + 标准成本模型）
    - "> 500,000 元" → 大资金（精细计算 + 冲击成本建模）

  # 维度 3：目标类型
  goal_type:
    - "赚 X%" "目标收益 X%" → 绝对收益（加载目标压力检验 + 目标达成即清仓）
    - "跑赢 XX 基准" "相对 XX" → 相对收益（加载业绩比较基准）
    - "不要亏" "保本" "保住本金" → 资本保值（加载最大回撤硬门禁）
    - 用户未说 → 先追问；经追问仍拒绝提供时才按"相对收益（研究排序）"处理，并标注"目标类型未确认"

  # 维度 4：账户结构
  account_structure:
    - "永久底仓" "长期持有" "不打算卖" → 需要 core-satellite-reserve 分层
    - "这笔钱用完就撤" "短期进出" → 单一策略
    - 多个独立目标 → 多策略分层
    - 用户未说 → 先追问；经追问仍拒绝提供时才按单一策略处理，并标注"账户结构未确认"

  # 维度 5：问卷完整度
  questionnaire_status:
    - 12 题（风险能力 6 题 + 风险意愿 6 题）全部完成 → 完整（加载正式 SAA 配置）
    - 完成 5-11 题且 C/W 各至少 3 题 → 部分（加载约束版 SAA，标注"未确认"，不输出个性化执行清单）
    - 完成 < 5 题或 C/W 任意一侧 < 3 题 → 全缺（加载教学示例模式，不输出个性化权重）

  # 维度 6：标的类型（自上而下匹配，精确产品规则优先）
  target_type_per_holding:
    - 债券 ETF/债券基金（511010/511020 等）→ analyze-债券
    - 黄金/商品 ETF（518880/159937 等）→ analyze-商品
    - 排除上述品种后，ticker 前缀 510/511/512/513/515/516/518/159/16/18 → analyze-ETF
    - 用户指定指数名称 → 指数基金代理 → analyze-ETF
    - 非上述基金代码的 A 股/港股/美股个股代码 → analyze-个股

# 目标压力预检（生效定义以 references/scene-router.md §二为准）
goal_pressure_check:
  input: "capital、horizon_days、target_type、gross_target_period_pct、annual_volatility_pct、estimated_roundtrip_cost；相对目标使用主动收益年化波动率"
  formula: |
    horizon_volatility_pct = annual_volatility_pct × sqrt(horizon_days / 244)
    all_in_cost_pct = estimated_roundtrip_cost / capital × 100
    effective_target_period_pct = gross_target_period_pct - all_in_cost_pct
    target_pressure_ratio = effective_target_period_pct / horizon_volatility_pct
  guards:
    - 所有收益目标场景均扣成本，小资金计入最低佣金
    - effective_target_period_pct <= 0 → cost_infeasible
    - 关键输入缺失或无效 → data_insufficient
    - ratio < 1 → return_source_review；1 <= ratio < 1.5 → high_pressure；ratio >= 1.5 → extreme_pressure
    - 比率不是目标达成概率，不得叠加预期基准收益或通过提高波动率美化结论
```

**② 修改 `SKILL.md` — 在 M0 之后插入 M0.1 节**

位置：M0（第 76-94 行）之后，M1（第 95 行）之前。

新增 M0.1 节，内容：
- 场景路由器定位与调用顺序
- 引用 `references/scene-router.md` 作为详细定义
- 完整场景的收益目标执行目标压力预检；成本不可行或极高压力按门禁限制个性化执行，数据不足列出缺口
- 输出场景路由结果到 YAML，传递给后续所有模块

**③ 修改 `references/portfolio-input.md` — 重写输入契约**

当前 portfolio-input.md 的输入契约假设"单一策略、完整问卷"，需要改为：
- 新增 **场景输入层**（scene 字段块，包含 6 个路由维度的判定结果）
- 原有 profile/constraints/anchors 块保留，但增加"多策略时按层各自采集"的说明
- §8 输入校验与缺失处理：新增场景路由结果的校验规则（缺失场景维度时的追问逻辑）

**④ 修改 `references/compliance.md` — §2 新增问卷降级路由逻辑**

当前 compliance.md §2.4 是硬门禁（"未完成任一套 → 只解释框架，不输出权重"），需要改为：
- 问卷完整度 = 完整 → 正式 SAA 配置（现有行为保留）
- 问卷完整度 = 部分 → 约束版 SAA（标注"假设未经确认"，不输出个性化权重区间）
- 问卷完整度 = 全缺 → 教学示例模式（输出 R1/R3/R5 三档情景示例，标注"教学示例而非个人建议"）

---

### P0-2：账户分层框架（core-satellite-reserve）

| 项 | 内容 |
|---|---|
| **优先级** | P0 |
| **状态** | 未开始 |
| **依赖** | P0-1（场景路由器先完成，account_structure 维度由其判定） |
| **影响文件** | ① 新增 `references/account-layering.md` ② 修改 `references/portfolio-input.md` ③ 修改 `references/portfolio-tracking.md` |

#### 修改详情

**① 新增 `references/account-layering.md`**（120-150 行）

定义三层账户结构：

```yaml
# 三层账户定义
account_layers:
  # core 层：永久底仓
  core:
    definition: "用户明确表示"永久持有/长期持有/不打算卖"的仓位"
    loss_discipline: "使用长周期纪律包（8%/12%/20% 回撤降档），无时间止损"
    max_drawdown: "使用风险等级对应的长期回撤阈值"
    rebalance_frequency: "季度/半年，不做日常调整"
    execution_mode: "按中等/大资金模式执行（除非整体是小资金）"
    cost_model: "标准成本模型（core 层换手率低，可承受标准模型）"

  # satellite 层：短期策略
  satellite:
    definition: "有明确到期日/止盈条件/退出策略的仓位"
    loss_discipline: "使用短周期纪律包（-3% 复核 / -5% 降半仓 / -7% 退出）+ 时间止损"
    max_drawdown: "独立于 core 层计算，两层不合并"
    time_stop: "到期日未达目标 → 立即清仓，不看盈亏"
    exit_conditions: "时间到 / 目标达成 / 止损触发 → 任一触发即退出"
    execution_mode: "按小/中等资金模式执行（短周期换手率高，成本敏感）"
    cost_model: "使用小资金成本模型（max(5元, 成交额×万2.5)）"
    rebalance_exemption: "策略终止不适用换手约束（归为动作分类中的"策略终止"，不是"再平衡"）"

  # reserve 层：现金与策略性持币
  reserve:
    subcategories:
      operating_buffer: "运营缓冲（组合 2-5%，日常流动性）"
      strategic_cash: "策略性持币（观察期/等待事件，可到 100%）"
      idle_cash: "闲置待配（超过 5% 的现金，计入可投资金）"
    strategic_cash_rules:
      trigger: "必须写明触发条件（如"美联储降息观察至 12/9"、"IPO 冻结资金"）"
      duration: "必须写明期限，到期后自动转为 idle_cash"
      performance_attribution: "现金也是仓位，计入绩效归因"

# 分层后的汇总规则
aggregation:
  total_assets: "各层市值之和 = 组合总市值"
  total_drawdown: "各层独立计算回撤，不合并为一个回撤指标"
  total_risk_budget: "各层独立风险预算，reserve 层无风险预算"
  portfolio_output: "SKILL.md 的 portfolio 输出需分别展示各层状态 + 组合汇总"
```

**② 修改 `references/portfolio-input.md`**

新增 account_layers 字段到输入 YAML，当 account_structure = 多策略分层时，按层分别采集画像、约束、锚点。

**③ 修改 `references/portfolio-tracking.md`**

状态卡输出需包含各层独立状态 + 组合汇总。回撤触发时，先检查各 satellite 层的独立止损，再检查 core 层的长期回撤。

---

## Phase 2：产品通道层（P0/P1）

> **状态：Phase 2 已完成（2026-11-16）** ✅

### P0-3：analyze-ETF 独立通道

| 项 | 内容 |
|---|---|
| **优先级** | P0 |
| **状态** | 未开始 |
| **依赖** | P0-1（场景路由器先完成，target_type_per_holding 由其判定） |
| **影响文件** | ① 新增 `references/analyze-etf-mode.md` ② 修改 `SKILL.md`（新增 analyze-ETF 模式分支 + 新评分卡） ③ 修改 `references/data-sources.md`（补充 ETF 数据源映射） |

#### 修改详情

**① 新增 `references/analyze-etf-mode.md`**（150-180 行）

ETF 专用六维评分卡（总分 100，替换个股六维）：

| 维度 | 权重 | 内容 | 5 分锚点 | 3 分锚点 | 1 分锚点 |
|---|---:|---|---|---|---|
| 跟踪指数估值分位 | 25 | 自身 5 年 PE/PB/股息率分位，叠加同大类 ETF 相对位置 | < 20% 分位 | 20-70% | > 70% 分位 |
| 成分集中度 CR10 | 15 | 前 10 成分股权重之和；单一行业权重上限 | CR10 < 30% 且无单一行业超 20% | 30-50% / 行业 20-30% | CR10 > 50% / 行业超 30% |
| 费率 + 规模 + 流动性 | 20 | 年费率、总规模、日均成交额 | 费率 ≤0.15% 且规模 ≥10亿 且成交额 ≥5亿 | 费率 0.15-0.5% / 规模 2-10亿 | 费率 >0.5% / 规模 <2亿 |
| 跟踪误差 | 15 | 年化跟踪误差 vs 标的指数 | ≤ 1% | 1-2% | > 2% 或数据不可得 |
| 风格拥挤度分位 | 15 | 同风格 ETF 近 3 个月资金净流入分位 | < 30%（未拥挤） | 30-70% | > 70%（拥挤） |
| 份额变化 | 10 | 近 30 日净申购/净赎回方向 | 持续净申购 | 份额稳定 | 持续净赎回 |

ETF 专用否决项（4 条，任一触发 → 评 D）：
1. 流动性不足：日均成交额 < 1000 万 **且** 规模 < 2 亿
2. 费率过高：年费率 > 0.5%（宽基）/ > 1.0%（行业/主题）
3. 跟踪偏误：近 3 个月累计偏离跟踪指数 > 5%
4. 跨境 ETF 溢价 > 2%（或限购）

ETF 相对强弱：同行业/同风格 ETF 的相对强弱（路由到 ETF 通道时，基准自动选同指数 ETF），解决原 realtime-microstructure.md 第 37/123 行"数据不可用"的问题。

报告模板（与现有 analyze-mode.md 不同，7 节）：
1. 标的基本信息（代码、名称、跟踪指数、费率、规模）
2. 跟踪指数估值分位与历史对比
3. 成分结构分析（CR10、行业分布、前 10 持仓）
4. 流动性与跟踪质量（成交额、跟踪误差、份额变化）
5. 风格拥挤度与资金面
6. 风险清单（否决项 + 普通风险）
7. 评级与结论（A/B/C/D + 证伪条件 + 数据截止日）

**② 修改 `SKILL.md`**

- 模式路由表（M0）新增 analyze-ETF 分支："ETF 代码/指数基金 → analyze-ETF 通道"
- 评分卡节新增 ETF 专用评分卡表格（替换个股六维）
- M1 数据采集节新增 ETF 专用数据字段（成分股、跟踪指数、费率、份额等）
- M7+ 当日画像节：路由到 ETF 通道时，相对强弱基准自动切换为同指数 ETF 代理

**③ 修改 `references/data-sources.md`**

补充 ETF 数据源映射表：成分股、跟踪指数、费率、份额、溢价等字段的可得性与降级路径。

---

### P1-1：analyze-债券通道

| 项 | 内容 |
|---|---|
| **优先级** | P1 |
| **状态** | 未开始 |
| **依赖** | P0-1 |
| **影响文件** | ① 新增 `references/analyze-bond-mode.md` ② 修改 `SKILL.md`（新增 analyze-债券模式分支） |

#### 修改详情

**① 新增 `references/analyze-bond-mode.md`**（100-120 行）

债券/债券 ETF 专用六维：

| 维度 | 权重 | 内容 | 5 分锚点 | 3 分锚点 | 1 分锚点 |
|---|---:|---|---|---|---|
| 久期与利率方向 | 20 | 剩余期限、久期、利率环境匹配 | 久期 2-5 且利率下行期 | 久期 1-2 或 5-7 | 久期 > 7 或利率上行期仍拉长久期 |
| 收益率 / 票息 | 20 | YTM、票息率、信用利差 | YTM > 同期限国债 + 30bp | +0-30bp | < 国债收益率 |
| 信用等级 | 25 | 主体评级、违约历史 | AAA 且无负面展望 | AA+/AA | AA- 以下（默认排除） |
| 流动性 | 15 | 日均成交额、ETF 申赎效率 | ETF 日均 ≥ 10 亿 / 信用债剩余期限近 | ETF 日均 1-10 亿 | 流动性不足或不可得 |
| 波动与下行风险 | 10 | 年化波动、最大回撤历史 | 波动 < 3% / 回撤 < 5% | 波动 3-6% / 回撤 5-10% | 波动 > 6% |
| 与权益相关性 | 10 | 60 日与沪深300相关系数 | < -0.3（有效对冲） | -0.3 ~ 0.2 | > 0.2（分散效果差） |

债券 ETF 额外检查：跟踪指数（国债/政金债/信用债）、费率（≤0.3%）、久期匹配度。

否决项：信用评级 < AA（投资级以下默认排除）、流动性不足、久期错配严重。

**② 修改 `SKILL.md`**

模式路由表新增 analyze-债券分支。

---

### P1-2：analyze-商品通道

| 项 | 内容 |
|---|---|
| **优先级** | P1 |
| **状态** | 未开始 |
| **依赖** | P0-1 |
| **影响文件** | ① 新增 `references/analyze-commodity-mode.md` ② 修改 `SKILL.md` |

#### 修改详情

**① 新增 `references/analyze-commodity-mode.md`**（80-100 行）

黄金/大宗商品 ETF 专用五维：

| 维度 | 权重 | 内容 |
|---|---:|---|
| 跟踪指数与费率 | 30 | 黄金现货/商品指数、年费率 ≤ 0.6% |
| 流动性与规模 | 25 | 规模 ≥ 1 亿、日均成交额 ≥ 500 万 |
| 与权益相关性 | 20 | 60 日与沪深300相关系数 < 0.2 才是有效分散工具 |
| 通胀对冲属性 | 15 | CPI 上行周期内的历史表现 |
| 溢价与汇率（跨境） | 10 | 溢价 ≤ 1%、QDII 限购风险 |

否决项：流动性不足、费率过高、溢价超限、相关性 > 0.5（分散效果缺失）。

---

## Phase 3：组合纪律补充（P0/P1）

> **状态：Phase 3 已完成（2026-11-16）** ✅

### P0-4：离场纪律分套（短周期 vs 长期）

| 项 | 内容 |
|---|---|
| **优先级** | P0 |
| **状态** | 未开始 |
| **依赖** | P0-1（场景路由后按策略期限加载对应纪律包） |
| **影响文件** | ① 新增 `references/exit-discipline.md` ② 修改 `SKILL.md`（M8 节引用） |

#### 修改详情

**① 新增 `references/exit-discipline.md`**（150-180 行）

两套离场纪律包 + 通用规则：

```yaml
# 一、通用规则（所有场景共用）
universal_rules:
  # 止损口径定义（解决诊断报告 A3 的核心争议）
  stop_loss_definition:
    # 11/13 和 11/16 两次实证：盘中触及 0.98 后收盘收在 0.985-0.99，按盘中卖在低点 0.6-0.9%
    rule: "**原始收盘价严格小于止损阈值 → 止损有效。盘中触及只登记 L2 预警（附理由），不触发卖出指令。**"
    reason: "15 交易日内 2 次盘中假跌破被证伪：盘中 <0.98 后收盘反弹至 0.985+，按盘中卖在日内低点 0.6-0.9%。盘中信号噪声过大，止损必须用收盘确认。"
  
  # 止损与再平衡的优先级
  stop_loss_priority: "止损优先于再平衡。止损触发时，该笔卖出不计入"单次总换手 10pp"约束，归为"动作分类"中的风险降档。"
  
  # 目标落空的处置树（解决 A3 空白）
  goal_not_met_tree:
    step_1: "到期日检查是否达标"
    step_2: "若达标 → 止盈清仓（satellite 层）"
    step_3: "若未达标 → 分别审查展期条件与投资逻辑是否被证伪"
        - 展期：按新期限重算目标压力，有效目标为正、非 extreme_pressure、收益来源可核实且未被证伪才可申请；同时重新问卷（若问卷全缺则重新追问）
        - 逻辑证伪：原收益来源被证伪，或连续 3 日 L1 等纪律条件触发 → 按对应纪律清仓；不得用目标压力比判断方向
    step_4: "展期次数限制：satellite 层最多展期 1 次，core 层无限制但需季度复核"

# 二、短周期纪律包（strategy_horizon = 超短/短期 且 satellite 层）
short_term_discipline:
  drawdown_thresholds:
    "-3% → 执行层复核，不强制调仓"
    "-5% → satellite 层减半仓，转入 reserve 层"
    "-7% → satellite 层全部清仓，转入 reserve 层"
  time_stop: "satellite 层到期日未达目标 → 立即清仓，不看盈亏"
  take_profit: "目标收益达成 → 立即止盈清仓（satellite 层）"
  frequency: "止损阈值按当日收盘估值计算，不滚动高点（短周期波动以日计，滚动高点在 15 日内无意义）"

# 三、长期纪律包（strategy_horizon = 中期/长期 或 core 层）
long_term_discipline:
  drawdown_thresholds:
    "-8% → 复核，不强制调仓"
    "-12% → 权益 −10pp（转入债券/现金）"
    "-20% → 权益 −20pp，暂停新增建议"
  time_stop: "core 层无时间止损（长期持有本质是无限期，但季度复核）"
  take_profit: "core 层无止盈目标（长期持有），季度评估"
  frequency: "止损阈值按滚动高点计算，降档后不得自动回补（需连续 20 交易日无新低 + 估值分位 < 80%）"
```

**② 修改 `SKILL.md`**

M8 节引用 `references/exit-discipline.md`，按场景路由的 strategy_horizon 和 account_structure 加载对应纪律包。

---

### P0-5：执行模式分套（小资金 vs 大资金）

| 项 | 内容 |
|---|---|
| **优先级** | P0 |
| **状态** | 未开始 |
| **依赖** | P0-1 |
| **影响文件** | 修改 `references/portfolio-execution.md` |

#### 修改详情

重写 `portfolio-execution.md §6 成本估算`，按 capital_scale 分两套：

```yaml
# 小资金执行模式（capital_scale = 小资金 / <5万）
small_capital_execution:
  cost_model:
    # 最低佣金 5 元/笔，往返成本高
    commission: "max(5 元, 成交额 × 万 2.5)"
    stamp_tax: "ETF/基金免征；个股卖出 0.05%"
    spread: "0.05-0.1%（买卖价差，小资金冲击成本可忽略）"
    total_one_side: "max(5, amount × 0.00025) + amount × 0.0005 ~ 0.001"
  
  # 整手近似（境内股票/ETF 通常每手 100 股，以实际交易规则为准）
  lot_approximation:
    rule: "按整手取整并披露实际权重偏差，不得预设偏差必然可接受"
    example: "510880 价格 0.97 元时，1 手 100 股约 97 元；5000 元组合中约占 1.94%。若买 600 股则为 6 手、约 582 元"
  
  # 成本扣减与警示
  cost_profit_check:
    rule: "所有场景均扣减估算往返成本；成本占毛目标比例只作警示，不设 10% 扣减门槛；有效目标 <=0 → cost_infeasible"
    example: "1500 元、毛目标 150 元，若往返成本 11.5 元，则有效目标 138.5 元（约 9.23%）；成本占比约 7.7%，仅作披露"
    example2: "若扣减后有效目标 <=0，则不输出个性化执行方案；不得仅用成本占比 10% 判断是否扣减"

# 大资金执行模式（capital_scale = 中等/大资金 / ≥5万）
large_capital_execution:
  cost_model:
    commission: "成交额 × 万 2.5（双边）"
    stamp_tax: "ETF/基金免征；个股卖出 0.05%"
    spread: "0.02-0.05%"
    impact: "成交额 > 日均 10% → 0.1-0.3%"
  
  # 比例配置（整手残余偏差仍需披露）
  exact_proportion:
    rule: "按目标权重配置并披露整手残余偏差；50 万元组合中，0.97 元的 510880 每手 100 股约占 0.0194%"
    min_transaction: "维持原 deviation-band.md 的 1000 元 / 组合 1%（取大者）"
```

---

### P1-3：权益二级拆分 + 行业暴露上限 + 风险预算修正

| 项 | 内容 |
|---|---|
| **优先级** | P1 |
| **状态** | 未开始 |
| **依赖** | P0-3（ETF 通道先完成，成分行业数据可得） |
| **影响文件** | 修改 `references/portfolio-decision.md` §4 风险预算 |

#### 修改详情

**修改 `references/portfolio-decision.md` §4**，新增：

```yaml
# 权益内部二级拆分（解决 B1：saa-matrix 只有 4 类资产，权益无内部分拆）
equity_subcategorization:
  wide_based: "宽基指数（沪深300、中证500、中证1000等）"
  dividend: "红利/价值（红利低波、央视50等）"
  industry: "单一行业（券商、新能源、医疗等）"
  theme: "主题/风格（科创、军工等）"
  cross_border: "跨境（QDII、港股通等）"

# 行业暴露上限（解决 11/13-11/16 科技去杠杆时券商单行业 37.6% 的集中风险）
industry_exposure_cap:
  rule: "单一行业（申万一级）暴露 ≤ 25%（含个股和行业 ETF）"
  example: "512880（券商 ETF）占权益 37.6% → 超限 → 卫星层需降仓至 ≤25%"
  note: "core 层可适当放宽（≤30%），satellite 层严格执行（≤25%）"

# 相关性合并风险源（解决 B1：两两相关性 > 0.85 的标的合并计为一个风险源）
correlation_merging:
  rule: "60 日日相关性 > 0.85 的标的对，在风险预算计算中合并为一个风险源，RC_i 按合并权重归一化"
  reason: "两个高度相关的 ETF/个股，实际是一个风险暴露，分开计算 RC_i 会低估组合真实风险"
```

---

### P1-4：动作分类四分法 + 换手约束只约束"再平衡"

| 项 | 内容 |
|---|---|
| **优先级** | P1 |
| **状态** | 未开始 |
| **依赖** | P0-2（账户分层先完成，satellite 层的"策略终止"是该分类的核心场景） |
| **影响文件** | ① 修改 `assets/matrices/deviation-band.md` ② 修改 `references/portfolio-tracking.md` §4 |

#### 修改详情

**① 修改 `deviation-band.md` §1**，新增动作分类：

```yaml
# 动作分类四分法（解决 B4："策略终止清仓"既不属于再平衡也不属于风险降档）
action_classification:
  rebalance:
    definition: "被动权重偏离触发的再平衡（如权益 50% → 漂移到 57%）"
    constraints: "受 10pp 单次总换手、20 日冷却期、绝对/相对偏离带约束"
    
  risk_degrade:
    definition: "回撤触发的风险降档（如 12% 回撤 → 权益 −10pp）或止损触发的卖出"
    constraints: "只受回撤/止损阈值约束，不受 10pp 换手约束；执行记录需写明触发原因"
    
  strategy_termination:
    definition: "satellite 层到期清仓（时间止损/目标达成）或主动终止"
    constraints: "按执行清单一次性完成，仅受流动性与冲击成本约束；必须写明终止理由与再入场条件；**不受 10pp 换手和冷却期约束**"
    
  compliance_forced:
    definition: "合规强制（如禁投清单变更、ST/退市风险）"
    constraints: "立即执行，不受任何其他约束"
```

**② 修改 `portfolio-tracking.md` §4**，把"禁止看涨加仓/看跌清仓式全仓调整"改为"禁止用再平衡动作伪装策略终止，禁止用策略终止动作伪装再平衡"。

---

### P1-5：证据累积升级（禁止连续 3 期"维持"）

| 项 | 内容 |
|---|---|
| **优先级** | P1 |
| **状态** | 未开始 |
| **依赖** | 无（独立修复） |
| **影响文件** | 修改 `references/realtime-microstructure.md` §5 + §8 |

#### 修改详情

**修改 `realtime-microstructure.md`**：

```yaml
# 证据累积升级（解决 A4：11/12-11/13 连续两日 L1 触发 → 四连版"维持"的分析瘫痪）
evidence_accumulation_rules:
  trigger_condition: |
    同一方向（L1 过滤信号 或 三层滤网收敛方向）的信号：
    - 连续 ≥ 3 个交易日 同向，或
    - 5 个交易日内 ≥ 3 次 同向
  consequence: |
    → 触发一次**执行层复核**（不改评级）
    → 复核必须产出**二选一的可执行结论**："减至 X%" 或 "维持至 Y 条件"
    → **禁止连续 3 期只输出"维持"**
    → "维持"本身也是决策，必须写明："维持至 Y 条件（如价格回到 1.005 以上 或 目标达成）"
  example: |
    11/12 CLV 0.087 (L1) → 维持
    11/13 CLV 0.137 (L1, 三层滤网收敛"结构恶化") → 维持
    11/14 L1 信号 → 维持
    # 已连续 3 日同向 → 11/16 必须触发复核
    # 结论二选一："卫星层减至 50%" 或 "维持至 11/20 观察到期"（不是"维持"）

# §8 与评级的整合规则 新增
rating_integration_addition: |
  "连续 5 个交易日以上 L1/L2 信号未改善，且三层滤网持续收敛于同一方向 → 可触发**评级复核**（不是直接改评级，是触发一次完整的 analyze-ETF/analyze-个股 重跑）"
```

---

## Phase 4：体验优化（P2）

> **状态：Phase 4 已完成（2026-11-16）** ✅

### P2-1：M7+ 收敛为三档最小集

| 项 | 内容 |
|---|---|
| **优先级** | P2 |
| **状态** | 未开始 |
| **依赖** | P0-1 |
| **影响文件** | 修改 `references/realtime-microstructure.md` §四 |

修改内容：按 strategy_horizon 路由，短周期场景只用 3 个核心因子（收盘 CLV、尾盘 30min 成交额占比、全天成交额 vs 20 日均额），其余因子（站上均价时间占比、量价相关系数、均价偏离度等）改为触发式——只有当日振幅 > 2% 或量能 > 1.5 倍均量时才展开。

### P2-2：日更最小集 + 版本收敛

| 项 | 内容 |
|---|---|
| **优先级** | P2 |
| **状态** | 未开始 |
| **依赖** | P0-1 |
| **影响文件** | 新增 `references/daily-minimum.md` |

新增日更输出契约：9 个最小字段 + 重算触发清单 + 版本收敛规则（条件未翻转的日子只追加日志、不升版本）。

### P2-3：条款设计规范

| 项 | 内容 |
|---|---|
| **优先级** | P2 |
| **状态** | 未开始 |
| **依赖** | 无 |
| **影响文件** | 新增 `references/clause-design.md` |

解决 A5：多条件 AND 条款设计三条硬约束——① 同一 AND 内不得混入"未发生事件"（事件类条件单列"事件门"）；② 目标压力预检（历史波动分位不得当作理论最大值或达成概率，高压力条款进入重写/退役复核）；③ 条款必须写明失效日与替代条款。

### P2-4：相对强弱统一三级降级

| 项 | 内容 |
|---|---|
| **优先级** | P2 |
| **状态** | 未开始 |
| **依赖** | P0-3 |
| **影响文件** | 修改 `references/realtime-microstructure.md` §二 第 37 行 |

统一为：指数 → 基准 ETF 代理（标注"ETF 代理"）→ 都不可得才填"数据不可用"。

---

## 验证标准

### 每个 Phase 完成后的验证

| Phase | 验证标准 |
|---|---|
| Phase 1 | ✅ SKILL.md M0.1 分级路由正确，完整场景包含 6 个维度 ✅ 目标压力公式正确且不输出达成概率 ✅ 产品精确规则优先于普通 ETF 前缀 ✅ scene-router.md 和 account-layering.md 存在 ✅ 问卷三级降级逻辑正确 ✅ 账户分层 core-satellite-reserve 定义清晰 |
| Phase 2 | ✅ analyze-ETF 通道六维评分卡完整、否决项清晰、数据可得性明确 ✅ analyze-债券 和 analyze-商品 通道存在 ✅ ETF 评分卡六维没有"护城河/治理/扣非净利润"这类个股专用字段 ✅ SKILL.md 模式路由表能正确路由到三个新产品通道 |
| Phase 3 | ✅ 离场纪律分短周期/长期两套，止损口径定义为"原始收盘价严格比较" ✅ 执行模式分小资金/大资金两套 ✅ Saa-matrix 不变，但 portfolio-decision.md §4 有权益二级拆分 ✅ 动作分类四分法正确，"策略终止"不受换手约束 |
| Phase 4 | ✅ M7+ 短周期场景只用 3 个核心因子 ✅ 日更 9 字段最小集定义完整 ✅ 条款设计规范三条硬约束清晰 ✅ 相对强弱统一为三级降级 |

### 端到端验证（全 Phase 完成后）

用诊断报告实盘场景做回归测试：

**输入**：5000 元、15 交易日、+4-6% 目标、三只 ETF（510880 永久底仓 + 512880/510300 短线卫星）、目标类型 = 绝对收益

**期望流程**：
1. M0.1 场景路由器 → 路由为（超短、小资金、绝对收益、多策略分层、问卷全缺）
2. 目标压力预检 → 输出 target_pressure_ratio 和收益来源审查结论；成本不可行或极高压力按门禁处理，不输出达成概率
3. 产品通道路由 → 三只 ETF 都进入 analyze-ETF 通道
4. 账户分层 → 510880 = core 层（长期纪律），512880/510300 = satellite 层（短周期纪律）
5. 离场纪律 → satellite 层应用 -3%/-5%/-7% + 时间止损，core 层应用 8%/12%/20%
6. 执行模式 → 小资金整手模式 + max(5 元, 成交额×万 2.5)
7. 问卷全缺 → 输出 R1/R3/R5 教学示例，不输出个性化权重

**期望输出**：
- 核心结论直接：本场景问卷全缺，只给 R1/R3/R5 非个性化教学区间，不输出个性化金额、股数或执行清单
- satellite 层有明确的止损口径（原始收盘价）和到期清仓规则
- 所有场景的估算往返成本均被扣减，成本占比只作警示
- 不会出现"规则互相锁死需要技能外路径绕开"的情况

---

## FIX_PLAN.md 历史存档

### 2026-10-28：v1.0.0 → v1.1.0 修复计划（18 项已全部执行）

> 此段为历史存档，已全部完成，不再适用。完整内容见 2026-10-28 版本。

核心修复：移除 6 个不存在的 FTShare 子技能引用、重写 realtime-microstructure.md 为分钟级量价分析、FTShare 不可用降级方案、补全评级区间 0-49 分、ROE/ROC/ROIC 公式、评分量化锚点、同行可比公司选取规则、港股/美股数据覆盖说明等。

---

> 本修复计划为技能包 v2.0.0 架构升级的执行蓝图。每项修复完成后需同步更新 CHANGELOG.md 和本文件状态。涉及的所有新增文件和修改文件，最终版本统一发布时需重新运行 `tests/` 目录下的黄金用例。
