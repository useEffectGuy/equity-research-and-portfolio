#!/usr/bin/env python3
"""黄金测试入口。用法：python tests/run_tests.py

只依赖 Python 标准库，直接运行即可；全部通过退出码为 0，否则为 1。
"""
import copy
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from calc_erp import calc  # noqa: E402
from drawdown_monitor import monitor  # noqa: E402
from rebalance_check import check  # noqa: E402
from state_summary import summarize  # noqa: E402
from target_pressure import compute as target_pressure  # noqa: E402
from saa_taa import build as saa_build, lookup as saa_lookup  # noqa: E402
from risk_budget import risk_budget_check, industry_exposure, merge_correlated  # noqa: E402

CASES_PATH = ROOT / "tests" / "cases" / "portfolio_cases.json"
REBALANCE_EXPECTED = ROOT / "tests" / "expected" / "rebalance_results.json"
RISK_EXPECTED = ROOT / "tests" / "expected" / "risk_results.json"

FAILURES = []


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def compare(expected, actual, path):
    """只比对期望中出现的字段，额外输出字段不视为失败。"""
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            FAILURES.append(f"{path}: 期望对象，实际 {type(actual).__name__}")
            return
        for key, value in expected.items():
            if key not in actual:
                FAILURES.append(f"{path}.{key}: 缺少字段")
                continue
            compare(value, actual[key], f"{path}.{key}")
        return
    if isinstance(expected, list):
        if not isinstance(actual, list):
            FAILURES.append(f"{path}: 期望列表，实际 {type(actual).__name__}")
            return
        if len(expected) != len(actual):
            FAILURES.append(f"{path}: 期望 {len(expected)} 项，实际 {len(actual)} 项")
        for index in range(min(len(expected), len(actual))):
            compare(expected[index], actual[index], f"{path}[{index}]")
        return
    if expected != actual:
        FAILURES.append(f"{path}: 期望 {expected!r}，实际 {actual!r}")


def run_rebalance(cases, expected):
    total = failed = 0
    for name, exp in expected.items():
        total += 1
        before = len(FAILURES)
        if name not in cases:
            FAILURES.append(f"rebalance.{name}: 缺失输入用例")
            failed += 1
            continue
        actual = check(name, cases[name])
        exp = copy.deepcopy(exp)
        asset_rules = exp.pop("asset_rules", [])
        compare(exp, actual, f"rebalance.{name}")
        for rule in asset_rules:
            code = rule["code"]
            row = next((a for a in actual["assets"] if a["code"] == code), None)
            if row is None:
                FAILURES.append(f"rebalance.{name}.{code}: 输出中缺少该资产")
                continue
            compare({k: v for k, v in rule.items() if k != "code"},
                   row, f"rebalance.{name}.{code}")
        if len(FAILURES) > before:
            failed += 1
    return total, failed


def run_drawdown(cases, expected):
    total = failed = 0
    for name, exp in expected.items():
        total += 1
        before = len(FAILURES)
        if name not in cases:
            FAILURES.append(f"drawdown.{name}: 缺失输入用例")
            failed += 1
            continue
        compare(exp, monitor(name, cases[name]), f"drawdown.{name}")
        if len(FAILURES) > before:
            failed += 1
    return total, failed


def run_state(cases, expected):
    total = failed = 0
    for name, exp in expected.items():
        total += 1
        before = len(FAILURES)
        if name not in cases:
            FAILURES.append(f"state.{name}: 缺失输入用例")
            failed += 1
            continue
        compare(exp, summarize(name, cases[name]), f"state.{name}")
        if len(FAILURES) > before:
            failed += 1
    return total, failed


def run_erp(expected):
    total = failed = 0
    inputs = {"without_bond_yield": (12, None), "with_bond_yield_2_5": (12, 2.5)}
    for name, exp in expected.items():
        total += 1
        before = len(FAILURES)
        if name not in inputs:
            FAILURES.append(f"erp.{name}: 缺少对应输入")
            failed += 1
            continue
        compare(exp, calc(*inputs[name]), f"erp.{name}")
        if len(FAILURES) > before:
            failed += 1
    return total, failed


def run_invariants(cases):
    """黄金值之外的规则不变量，防止只改期望值就能让测试变绿。"""
    total = failed = 0

    def invariant(name, func):
        nonlocal total, failed
        total += 1
        before = len(FAILURES)
        try:
            func()
        except Exception:
            FAILURES.append(f"invariant.{name}: 执行异常\n{traceback.format_exc()}")
        if len(FAILURES) > before:
            failed += 1

    def expect(condition, message):
        if not condition:
            FAILURES.append(message)

    def batch_reconciliation():
        result = check("rebalance_trigger", cases["rebalance_trigger"])
        for code, amount in (("510300.SH", -7000.0), ("511010.SH", 6000.0)):
            batch_total = sum(
                action["trade_cny"]
                for batch in result["execution_plan"]["batches"]
                for action in batch["actions"]
                if action["code"] == code
            )
            expect(batch_total == amount, f"批次金额未对账: {code} {batch_total} != {amount}")
        expect(all(b["turnover_pct"] <= 10 for b in result["execution_plan"]["batches"]),
               "存在超过 10pp 的批次")

    def dynamic_min_trade():
        result = check("dynamic_min_trade", cases["dynamic_min_trade"])
        expect(result["min_trade_cny"] == 2000.0,
               f"20 万组合最小交易额应为 2000，实际 {result['min_trade_cny']}")

    def small_lot_math():
        result = check("small_lot_rounding", cases["small_lot_rounding"])
        action = result["actions"][0]
        expect(action["trade_cny"] == 388.0, "整手金额不等于 4×100×0.97")
        expect(action["lots"] == 4, "整手数量不等于 4 手")
        expect(action["commission_cny"] == 5.0, "小资金佣金未按 5 元保底")
        expect(result["assets"][0]["post_trade_drift_pp"] == -0.41,
               "整手残余偏离未按 -0.41pp 披露")

    def threshold_boundaries():
        expect(monitor("drawdown_20", cases["drawdown_20"])["trigger"] == "equity_minus_20pp_pause",
               "-20% 未触发 equity_minus_20pp_pause")
        expect(monitor("short_drawdown_5", cases["short_drawdown_5"])["trigger"] == "halve_position",
               "短周期 -5% 未触发 halve_position")
        expect(monitor("short_drawdown_7", cases["short_drawdown_7"])["trigger"] == "liquidate_position",
               "短周期 -7% 未触发 liquidate_position")
        expect(check("small_target_band", cases["small_target_band"])["assets"][0]["relative_band_pct"] == 40.0,
               "目标权重低于 10% 时未使用 40% 相对带")

    def action_priority():
        case = dict(cases["short_drawdown_7"], time_stop_reached=True, extension_approved=False)
        expect(monitor("short_drawdown_7", case)["action_class"] == "风险降档",
               "风险降档未优先于策略终止")

    def recovery_gate():
        blocked = dict(cases["drawdown_recovery"], equity_valuation_percentile=80)
        expect(monitor("drawdown_recovery", blocked)["recovery_review_allowed"] is False,
               "估值分位 80% 时恢复门禁应关闭")
        expect(monitor("drawdown_recovery", cases["drawdown_recovery"])["recovery_review_allowed"] is True,
               "三项条件满足时应允许讨论恢复")

    def cash_buffer_defaults():
        buffer = check("conservative", cases["conservative"])["cash_buffer"]
        expect(buffer["current_pct"] == 3.0 and buffer["projected_pct"] == 3.0,
               "现金缓冲当前/预计值不是 3%")
        expect(buffer["target_pct"] == 3.0 and buffer["min_pct"] == 2.0
               and buffer["max_pct"] == 5.0 and buffer["status"] == "within",
               "现金缓冲默认值不是 3%/2%/5%")

    def funding_closed():
        for name, case in cases.items():
            if "assets" not in case:
                continue
            result = check(name, case)
            if result["status"] == "data_incomplete":
                continue
            buy = sum(a["trade_cny"] for a in result["actions"] if a["trade_cny"] > 0)
            sell = -sum(a["trade_cny"] for a in result["actions"] if a["trade_cny"] < 0)
            expect(buy <= sell + result["investable_cash_cny"] + 1e-6,
                   f"{name}: 资金不闭合 buy={buy} sell={sell} "
                   f"investable={result['investable_cash_cny']}")
            expect(result["cash_flow"]["operating_buffer_topup_cny"]
                   <= result["cash_flow"]["new_cash_cny"] + 1e-9,
                   f"{name}: 现金缓冲补足超过新增资金")

    def target_sum_valid():
        for name, case in cases.items():
            targets = [a.get("target") for a in case.get("assets", [])]
            if targets and all(t is not None for t in targets):
                total = sum(float(t) for t in targets) * 100
                expect(abs(total - 100) < 0.5, f"{name}: 目标权重合计 {total}% != 100%")

    def satellite_excluded():
        result = check("satellite_skip", cases["satellite_skip"])
        expect(result["actions"] == [], "satellite 层不应生成权重再平衡动作")
        expect(any("satellite_no_weight_rebalance" in w for w in result["warnings"]),
               "缺少 satellite 层跳过再平衡提示")

    def physical_gold_guard():
        result = check("physical_gold_subcap", cases["physical_gold_subcap"])
        expect(result["actions"] == [], "实物黄金不应生成自动再平衡动作")
        expect(any("physical_gold_manual_review" in w for w in result["warnings"]),
               "缺少实物黄金人工复核提示")
        expect(any("physical_gold_over_subcap" in w for w in result["warnings"]),
               "实物黄金超过 3% 子额度时未提示")

    invariants = [
        ("batch_reconciliation", batch_reconciliation),
        ("dynamic_min_trade", dynamic_min_trade),
        ("small_lot_math", small_lot_math),
        ("threshold_boundaries", threshold_boundaries),
        ("action_priority", action_priority),
        ("recovery_gate", recovery_gate),
        ("cash_buffer_defaults", cash_buffer_defaults),
        ("funding_closed", funding_closed),
        ("target_sum_valid", target_sum_valid),
        ("satellite_excluded", satellite_excluded),
        ("physical_gold_guard", physical_gold_guard),
    ]
    for name, func in invariants:
        invariant(name, func)
    return total, failed


def run_decision():
    """决策脚本（目标压力 / SAA-TAA / 风险预算）的关键数值断言。"""
    total = failed = 0

    def case(name, func):
        nonlocal total, failed
        total += 1
        before = len(FAILURES)
        try:
            func()
        except Exception:
            FAILURES.append(f"decision.{name}: 执行异常\n{traceback.format_exc()}")
        if len(FAILURES) > before:
            failed += 1

    def expect(condition, message):
        if not condition:
            FAILURES.append(message)

    def target_pressure_absolute():
        r = target_pressure(period_target_pct=4, horizon_days=15, capital=5000,
                            roundtrip_cost=15, annual_vol_pct=18)
        expect(r["all_in_cost_pct"] == 0.3, "成本率应为 0.30%")
        expect(r["effective_target_period_pct"] == 3.7, "有效持有期目标应为 3.70%")
        expect(r["horizon_volatility_pct"] == 4.46, "期限波动率应为 4.46%")
        expect(r["target_pressure_ratio"] == 0.83, "目标压力比应为 0.83")
        expect(r["verdict"] == "return_source_review", "verdict 应为 return_source_review")

    def target_pressure_relative():
        r = target_pressure(period_target_pct=2, horizon_days=20, capital=100000,
                            roundtrip_cost=100, active_vol_pct=10, goal_type="relative")
        expect(r["all_in_cost_pct"] == 0.1, "成本率应为 0.10%")
        expect(r["effective_target_period_pct"] == 1.9, "有效目标应为 1.90%")
        expect(r["horizon_volatility_pct"] == 2.86, "期限主动波动率应为 2.86%")
        expect(r["target_pressure_ratio"] == 0.66, "目标压力比应为 0.66")

    def target_pressure_cost_infeasible():
        r = target_pressure(period_target_pct=0.1, horizon_days=5, capital=1000,
                            roundtrip_cost=20, annual_vol_pct=10)
        expect(r["verdict"] == "cost_infeasible", "成本吃满目标时应判 cost_infeasible")

    def saa_lookup_cn():
        base = saa_lookup("R3", "长期")
        expect(base == {"equity": 60.0, "bond": 35.0, "commodity": 3.0, "cash": 2.0},
               f"R3 长期 SAA 查询错误: {base}")

    def saa_valuation_low():
        r = saa_build("R3", "中期", percentile=15)
        expect(r["target"]["equity"]["max"] == 57.0, "估值低位权益上限应为 57%")

    def saa_valuation_high():
        r = saa_build("R3", "中期", percentile=95)
        equity = r["target"]["equity"]
        expect(equity["max"] == 47.0, f"估值高位权益上限应为 47%，实际 {equity['max']}")
        expect(equity["base"] <= equity["max"], "估值高位基准不应高于上限")
        expect(abs(sum(v["base"] for v in r["target"].values()) - 100) < 1e-6,
               "估值约束后目标基准合计应为 100%")
        expect(r["taa_effective"] == {}, "未请求 TAA 时 taa_effective 应为空，不能混入估值调整")

    def taa_target_reflected():
        r = saa_build("R3", "中期", taa={"equity": 9})
        expect(r["target"]["equity"]["base"] == 55.0, "TAA 后权益目标基准应为 55%")
        expect(r["taa_effective"].get("equity") == 5.0, "TAA 有效偏离应为 5pp")

    def taa_clamp():
        r = saa_build("R3", "中期", taa={"equity": 9})
        expect(r["taa_applied"]["equity"] == 5.0, "TAA 单类偏离应被截断到 5pp")
        expect(abs(sum(r["taa_base"].values()) - 100) < 1e-6, "TAA 后权重合计应为 100%")

    def taa_funding_closed():
        r = saa_build("R3", "中期", taa={"equity": 5, "bond": 5, "commodity": 5})
        expect(abs(sum(r["taa_base"].values()) - 100) < 1e-6,
               f"多项 TAA 后权重合计应为 100%，实际 {sum(r['taa_base'].values())}")
        expect(r["taa_applied"]["equity"] == 2.5,
               f"现金只够 5pp 时两项加仓应各缩放为 2.5pp，实际 {r['taa_applied']}")

    def risk_budget_math():
        weights, cov = [0.5, 0.5], [[0.04, 0.0], [0.0, 0.09]]
        r = risk_budget_check(weights, cov, "R3")
        expect(r["portfolio_vol_pct"] == 18.03, "组合波动应为 18.03%")
        expect(r["risk_contribution_pct"][0] == 30.77, "资产 0 风险贡献应为 30.77%")
        expect(any(v["index"] == 1 for v in r["violations"]),
               "R3 单资产风险贡献上限 30% 应检出资产 1 超限")

    def industry_cap():
        r = industry_exposure([{"weight": 30, "industry": "券商"},
                               {"weight": 20, "industry": "银行"}], "satellite")
        expect(len(r["violations"]) == 1 and r["violations"][0]["industry"] == "券商",
               "satellite 层单一行业 30% 应超 25% 上限")

    def correlation_merge():
        groups = merge_correlated(
            [0.4, 0.3, 0.3],
            [[1.0, 0.92, 0.1], [0.92, 1.0, 0.1], [0.1, 0.1, 1.0]],
        )
        expect(any(g["members"] == [0, 1] for g in groups), "相关性 > 0.85 的标的应合并")

    for name, func in [
        ("target_pressure_absolute", target_pressure_absolute),
        ("target_pressure_relative", target_pressure_relative),
        ("target_pressure_cost_infeasible", target_pressure_cost_infeasible),
        ("saa_lookup_cn", saa_lookup_cn),
        ("saa_valuation_low", saa_valuation_low),
        ("saa_valuation_high", saa_valuation_high),
        ("taa_target_reflected", taa_target_reflected),
        ("taa_clamp", taa_clamp),
        ("taa_funding_closed", taa_funding_closed),
        ("risk_budget_math", risk_budget_math),
        ("industry_cap", industry_cap),
        ("correlation_merge", correlation_merge),
    ]:
        case(name, func)
    return total, failed


def main():
    cases = load_json(CASES_PATH)["cases"]
    rb_expected = load_json(REBALANCE_EXPECTED)
    risk_expected = load_json(RISK_EXPECTED)

    sections = [
        ("rebalance", run_rebalance(cases, rb_expected)),
        ("drawdown", run_drawdown(cases, risk_expected["drawdown"])),
        ("state", run_state(cases, risk_expected["state"])),
        ("erp", run_erp(risk_expected["erp"])),
        ("decision", run_decision()),
        ("invariants", run_invariants(cases)),
    ]

    total = failed = 0
    for name, (count, bad) in sections:
        total += count
        failed += bad
        print(f"{name}: {count - bad}/{count} {'PASS' if bad == 0 else 'FAIL'}")

    if FAILURES:
        print("\n失败明细：")
        for message in FAILURES:
            print(f"- {message}")
        print(f"\n结果：{total - failed}/{total} 通过，{failed} 项失败")
        return 1
    print(f"\n结果：{total}/{total} 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
