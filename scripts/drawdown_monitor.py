#!/usr/bin/env python3
"""按场景与所属层监控回撤。用法：python drawdown_monitor.py <cases.json> [--case NAME]"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rebalance_check import load_case  # noqa: E402

HORIZON_ALIASES = {
    "超短": "ultra_short", "短期": "short", "中期": "mid", "长期": "long",
    "日内": "intraday", "长期投资": "long",
}


def _norm_horizon(value):
    """把中文/大小写混杂的期限枚举归一到英文短横线命名。"""
    key = str(value).strip()
    if key in HORIZON_ALIASES:
        return HORIZON_ALIASES[key]
    return key.lower()


def calculate_drawdowns(nav):
    values = [float(x) for x in nav]
    if not values:
        raise SystemExit("empty nav")
    peak, max_dd = values[0], 0.0
    for value in values:
        peak = max(peak, value)
        max_dd = min(max_dd, value / peak - 1)
    return {
        "max_drawdown_pct": max_dd * 100,
        "current_drawdown_pct": (values[-1] / peak - 1) * 100,
        "strategy_return_pct": (values[-1] / values[0] - 1) * 100,
    }


def discipline_of(case):
    account_structure = case.get("account_structure", "single")
    layer = case.get("assigned_layer")
    if account_structure == "core_satellite":
        if layer == "reserve":
            return "none"
        if layer == "satellite":
            return "short"
        if layer == "core":
            return "long"
    horizon = _norm_horizon(case.get("strategy_horizon", case.get("horizon", "mid")))
    return "short" if horizon in ("ultra_short", "short", "intraday") else "long"


def trigger_of(drawdown_pct, discipline="long"):
    # 阈值使用原始值比较，同时消除二进制浮点在整数边界上的微小误差。
    epsilon = 1e-9
    if discipline == "short":
        if drawdown_pct <= -7 + epsilon:
            return "liquidate_position"
        if drawdown_pct <= -5 + epsilon:
            return "halve_position"
        if drawdown_pct <= -3 + epsilon:
            return "review"
        return "none"
    if discipline == "none":
        return "none"
    if drawdown_pct <= -20 + epsilon:
        return "equity_minus_20pp_pause"
    if drawdown_pct <= -12 + epsilon:
        return "equity_minus_10pp"
    if drawdown_pct <= -8 + epsilon:
        return "review"
    return "none"


def monitor(name, case):
    drawdowns = calculate_drawdowns(case["nav"])
    discipline = discipline_of(case)
    basis = "strategy_start" if discipline == "short" else "rolling_peak"
    metric = drawdowns["strategy_return_pct"] if discipline == "short" else drawdowns["current_drawdown_pct"]
    trigger = trigger_of(metric, discipline)

    action_class = None
    if trigger in ("halve_position", "liquidate_position", "equity_minus_10pp", "equity_minus_20pp_pause"):
        action_class = "风险降档"

    # 时间止损只在短周期纪律中加载；实际风险降档优先于策略终止。
    time_stop_reached = bool(case.get("time_stop_reached"))
    deadline, as_of = case.get("time_stop_deadline"), case.get("as_of")
    if deadline and as_of:
        time_stop_reached = str(as_of) >= str(deadline)
    if (discipline == "short" and trigger in ("none", "review")
            and time_stop_reached and not case.get("extension_approved", False)):
        trigger = "time_stop_exit"
        action_class = "策略终止"

    # 单只标止损：短周期用启动日、长期用滚动高点，与组合层同口径。
    position_trigger = None
    if case.get("position_nav"):
        position_dd = calculate_drawdowns(case["position_nav"])
        position_metric = (
            position_dd["strategy_return_pct"] if discipline == "short"
            else position_dd["current_drawdown_pct"]
        )
        position_trigger = trigger_of(position_metric, discipline)

    recovery_conditions = {
        "trading_days_without_new_low_20": int(case.get("trading_days_without_new_low", 0)) >= 20,
        "equity_valuation_percentile_below_80": (
            case.get("equity_valuation_percentile") is not None
            and float(case["equity_valuation_percentile"]) < 80
        ),
        "quarterly_review_passed": case.get("quarterly_review_passed") is True,
    }
    recovery_review_allowed = (
        discipline == "long"
        and case.get("prior_degraded", False)
        and all(recovery_conditions.values())
    )

    if discipline == "short":
        notes = "短周期收益从策略启动日计算；止损使用原始收盘价，恢复条件不适用"
    elif discipline == "long":
        notes = "长期回撤从滚动高点计算；恢复条件全部满足也只允许讨论恢复，不自动回补"
    else:
        notes = "reserve 层不加载权益离场纪律"

    return {
        "case": name,
        "level": case.get("level"),
        "data_date": case.get("data_date"),
        "strategy_horizon": _norm_horizon(case.get("strategy_horizon", case.get("horizon", "mid"))),
        "account_structure": case.get("account_structure", "single"),
        "assigned_layer": case.get("assigned_layer"),
        "discipline": discipline,
        "measurement_basis": basis if discipline != "none" else "none",
        "max_drawdown_pct": round(drawdowns["max_drawdown_pct"], 2),
        "current_drawdown_pct": round(drawdowns["current_drawdown_pct"], 2),
        "strategy_return_pct": round(drawdowns["strategy_return_pct"], 2),
        "trigger": trigger,
        "position_trigger": position_trigger,
        "action_class": action_class,
        "recovery_review_allowed": recovery_review_allowed,
        "recovery_conditions": recovery_conditions,
        "notes": notes,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cases")
    p.add_argument("--case", default=None)
    args = p.parse_args()
    name, case = load_case(args.cases, args.case)
    print(json.dumps(monitor(name, case), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
