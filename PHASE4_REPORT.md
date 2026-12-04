# 第四阶段整改总结报告：脚本与黄金测试数据升级

**对象**：`股票研究与组合配置` 技能包
**范围**：`scripts/` 下四个 Python 辅助脚本、`tests/cases/` 与 `tests/expected/` 黄金数据
**结论**：第四阶段完成。脚本已从 v1 简化逻辑升级为与 `SKILL.md`、`references/`、`assets/matrices/` 一致的 v2 规则；23 项黄金用例全部实际执行通过。

---

## 一、整改目标

第三阶段之前的规则修订已经把文档口径统一到 v2，但辅助脚本仍停留在 v1：

| 规则维度 | 文档 v2 口径 | 脚本 v1 实际行为 |
|---|---|---|
| 最小交易额 | `max(1000 元, 组合 1%)` | 固定 1000 元 |
| 相对偏离带 | 目标 < 10% 时用 40% | 全部用 25% |
| 冷却期 | 同一资产 20 个交易日 | 不存在 |
| 现金缓冲 | 目标 3%、下限 2%、上限 5% | 默认 2%，仅做低于判断 |
| 现金流优先 | 先补现金、再补低配、最后卖出 | 不存在 |
| 换手分批 | 超 10pp 拆至少 2 批，间隔 ≥ 5 日 | 只输出一条警告 |
| 小资金整手 | 按 100 股取整并披露偏差 | 不存在 |
| 小资金佣金 | `max(5 元, 成交额 × 万 2.5)` | 不计算 |
| 动作分类 | 再平衡 / 风险降档 / 策略终止 / 合规强制 | 无分类 |
| 回撤纪律 | 短周期 -3/-5/-7，长期 -8/-12/-20 | 全部套用长期阈值 |
| 恢复条件 | 20 日无新低 + 估值分位 < 80% + 季度评估 | 永远 `False` |

本阶段只做一件事：让脚本输出、测试输入、黄金结果三者同时对齐文档，避免“文档改了、脚本没改、测试仍按旧值通过”的假一致。

---

## 二、脚本变更

### 2.1 `scripts/rebalance_check.py`

CLI 与公共函数签名保持不变：

```text
python rebalance_check.py <cases.json> [--case NAME]
```

`load_case(path, name)` 与 `check(name, case)` 继续对外可用，`state_summary.py` 的导入方式不受影响。

新增实现：

| 项目 | 实现 |
|---|---|
| 绝对偏离带 | 默认 5pp；`R1`/`R2` 默认收紧到 3pp，可被用例覆盖 |
| 相对偏离带 | 默认 25%；目标权重 < 10% 时用 40% |
| 最小交易额 | `max(1000, portfolio_value × 1%, min_trade_cny)`；小资金整手模式不套用该门槛 |
| 冷却期 | 读取 `trading_days_since_rebalance`，小于 20 个交易日则拦截该资产 |
| 现金缓冲 | 读取 `operating_buffer_cny`，按 3% / 2% / 5% 输出 `within`、`low`、`high` |
| 现金流优先 | 先补 operating_buffer 至 3%，再按偏离从大到小补低配资产；新增资金足以回到带内时递延全部卖出 |
| 分批执行 | 换手 > 10pp 时按 `max(2, ceil(换手 / 10))` 生成批次，间隔 5 个交易日，批次金额与总动作金额精确对账 |
| 小资金整手 | 需要 `price`，按 `lot_size`（默认 100）四舍五入取整，输出 `lots` 与 `post_trade_drift_pp` |
| 成本估算 | 佣金（小资金保底 5 元）、买卖价差、个股卖出印花税，单笔与合计都输出 |
| 动作分类 | 全部可执行动作标记为 `再平衡` |
| 状态 | `data_incomplete` / `rebalance` / `no_action` |

输出新增字段：`actions`、`execution_plan`、`cash_buffer`、`cash_flow`、`total_estimated_cost_cny`；每个资产新增 `band_triggered`、`relative_band_pct`、`action_class`、`lots`、`post_trade_drift_pp`。

两条关键纪律已落实到代码：

1. **数据不完整不清零暴露**：任一目标缺失时，其他资产也不输出个性化交易动作，状态统一为 `data_incomplete`。
2. **只有再平衡受门槛约束**：偏离带、最小交易额、冷却期、10pp 换手都只作用于 `再平衡` 动作，为后续风险降档/策略终止留出独立通道。

### 2.2 `scripts/drawdown_monitor.py`

`load_case` 改为复用 `rebalance_check.load_case`，删除重复实现；新增 `calculate_drawdowns(nav)` 统一回撤算法。

纪律选择：

```text
account_structure = core_satellite
  ├─ assigned_layer = reserve   → 不加载权益纪律
  ├─ assigned_layer = satellite → 短周期纪律
  └─ assigned_layer = core      → 长期纪律
其他情况按 strategy_horizon：ultra_short / short → 短周期，其余 → 长期
```

计算与阈值：

| 纪律 | 基准 | 阈值 |
|---|---|---|
| 短周期 | 从策略启动日算策略收益，不用滚动高点 | -3% 复核；-5% 减半；-7% 清仓 |
| 长期 | 从滚动高点算当前回撤 | -8% 复核；-12% 权益 -10pp；-20% 权益 -20pp |
| reserve | 不计算 | 不触发 |

其他行为：

- 时间止损仅在短周期加载，且**实际风险降档优先于策略终止**：已触发 -5%/-7% 时不会被“到期清仓”覆盖。
- 动作分类输出 `风险降档` 或 `策略终止`。
- 恢复条件三项独立计算；只有长期、此前已降档且三项全部满足时，`recovery_review_allowed` 才为 `True`，且语义仍是“允许讨论恢复”，不是自动回补。

### 2.3 `scripts/state_summary.py`

- 删除自带的滚动高点回撤实现，改为调用 `drawdown_monitor.monitor`。
- 状态映射：`风险降档`/`策略终止` → 调整；数据不完整、再平衡触发、-3%/-8% 复核 → 观察；其余 → 维持。
- 新增输出 `discipline`、`drawdown_trigger`、`action_class`、`recovery_review_allowed`，一页纸中可直接看到加载了哪套纪律。

### 2.4 `scripts/calc_erp.py`

本阶段无需修改。PE 无效与国债收益率缺失两条分支行为正确，继续作为回归项保留。

---

## 三、测试数据升级

### 3.1 输入：`tests/cases/portfolio_cases.json`

由 8 个用例扩展到 **19 个**，覆盖以下边界：

| 用例 | 验证点 |
|---|---|
| `conservative` / `balanced` / `aggressive` | 无偏离时不产生动作；R1 默认 3pp 带 |
| `rebalance_trigger` | 13% 换手拆 2 批，每批 6.5% |
| `data_missing` | 目标缺失时整体 `data_incomplete`，不输出动作 |
| `dynamic_min_trade` | 20 万组合最小交易额升为 2000 元，1200 元调整被拦截 |
| `small_target_band` | 目标 5%、偏离 30%，未达 40% 相对带，不触发 |
| `cooldown_block` | 10/20 个交易日，仍在冷却期 |
| `cash_flow_priority` | 新增 1 万元先补低配，卖出递延 |
| `small_lot_rounding` | 5000 元组合、0.97 元 ETF，4 手、保底佣金、残余偏离 |
| `drawdown_8` / `drawdown_12` / `drawdown_20` | 长期三档阈值 |
| `short_drawdown_3` / `_5` / `_7` | 短周期三档阈值，含 satellite 层 |
| `short_time_stop` | 到期未展期 → 策略终止 |
| `drawdown_recovery` | 三项恢复条件全部满足 |
| `reserve_layer` | reserve 层不加载权益纪律 |

### 3.2 黄金结果

- `tests/expected/rebalance_results.json`：10 个再平衡用例，包含动作、批次、现金缓冲、现金流、成本与告警。
- `tests/expected/risk_results.json`：9 个回撤用例、2 个状态摘要、2 个 ERP 用例。

黄金文件采用“关键字段子集比对”，不断言全部展示字段，避免无关格式变化导致误报。

---

## 四、验证结果

实际使用 Python 3.13.9 执行，不是静态推断：

```text
> python tests/run_tests.py
rebalance: 10/10 PASS
drawdown: 9/9 PASS
state: 2/2 PASS
erp: 2/2 PASS
invariants: 7/7 PASS

结果：30/30 全部通过
```

失败路径也已验证：人为篡改黄金值后，运行器输出 28/30 并返回退出码 1，能准确指出 `rebalance.rebalance_trigger.turnover_pct` 与 `drawdown.drawdown_20.trigger` 两处差异。

额外不变量：

| 检查 | 结果 |
|---|---|
| 批次卖出合计 = -7000 元、买入合计 = 6000 元 | 通过 |
| 每批换手 ≤ 10pp | 通过（6.5% / 6.5%） |
| 20 万组合最小交易额 = 2000 元 | 通过 |
| 小资金 4 手 × 100 股 × 0.97 = 388 元，佣金 5 元 | 通过 |
| 整手后偏离 +0.76pp 已披露 | 通过 |
| -20% 触发 `equity_minus_20pp_pause` | 通过 |
| 短周期 -5% 触发 `halve_position` | 通过 |
| -7% 与到期同时存在时，动作分类仍为 `风险降档` | 通过 |
| 估值分位 = 80% 时恢复门禁不通过 | 通过 |
| 默认现金缓冲 3% / 2% / 5% | 通过 |

执行过程中发现并修复的缺陷：`+5pp`、`-7%`、`-20%` 三个整数边界受二进制浮点误差影响会漏触发，已在比较中加入 `1e-9` 容差，并用边界用例锁定。

旧逻辑残留复扫：`cash_buffer_pct`、`recovery_allowed`、`dd <= -12`、固定“split into 2 batches”文案等关键字在 `scripts/` 中已无匹配。

---

## 五、与文档的对应关系

| 文档 | 脚本落点 |
|---|---|
| `assets/matrices/deviation-band.md` §1、§1.1、§3 | 偏离带、最小交易额、冷却期、现金流、动作分类 |
| `references/portfolio-execution.md` §4、§6 | 分批、整手、最低佣金、价差与印花税 |
| `references/portfolio-tracking.md` §2、§3、§3.5 | 现金缓冲、现金流优先、分层回撤顺序 |
| `references/exit-discipline.md` §二、§三、§1.4 | 短周期/长期阈值、时间止损、恢复条件、动作归类 |

---

## 六、已知边界

1. 已固化测试入口 `tests/run_tests.py`（仅标准库），执行 `python tests/run_tests.py` 即可跑完 23 项黄金比对与 7 项不变量检查，失败退出码为 1；仓库内仍没有 CI 配置。
2. 成本按单边估算，仅用于执行清单披露；收益目标场景的往返成本扣减仍由 M0.1 的目标压力预检负责，脚本不重复计算压力比。
3. 整手规则默认 100 股，实际交易规则不同的品种需在用例中用 `lot_size` 覆盖。
4. `state_summary.py` 在缺少 `nav` 时不加载回撤纪律，输出 `discipline = none`，属预期行为。
5. 第三阶段（按数据可得性裁剪评分卡）与第五阶段（模板收敛、结论前置）尚未执行，不在本报告范围。
