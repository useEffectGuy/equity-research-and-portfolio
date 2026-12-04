#!/usr/bin/env python3
"""权重偏离与再平衡检查。用法：python rebalance_check.py <cases.json> [--case NAME]

portfolio_value 包含 new_cash_cny；assets 的 value 不含尚未分配的新增资金。
operating_buffer_cny 也不含尚未分配的新增资金。成本为单边估算，不代替 M0.1 的往返成本扣减。

资金闭合约束（v2.1）：
    Σ买入 <= Σ卖出 + (new_cash_cny - topup)
新增资金先补现金缓冲，剩余部分才可用于买入。若某笔卖出被冷却期或最小交易额拦截，
对应买入会按可用资金收缩，绝不会出现"没有资金来源的买入"。当新增资金足以把低配资产
拉回偏离带内时，才递延卖出（现金流优先）；低配列表为空时不再误判递延。
"""
import argparse
import json
import math

SMALL_ALIASES = {"small", "s", "小资金", "小"}
REGULAR_ALIASES = {"regular", "medium", "large", "m", "l", "中等", "大资金", "常规"}


def load_case(path, name):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    cases = data.get("cases", data)
    if name:
        if name not in cases:
            raise SystemExit(f"case not found: {name}")
        return name, cases[name]
    return next(iter(cases.items()))


def _is_small(case, pv):
    """资本规模判定：接受中英文枚举；缺失时按组合市值 < 5 万判定。"""
    value = case.get("capital_scale")
    if value is not None:
        key = str(value).strip().lower()
        if key in SMALL_ALIASES:
            return True
        if key in REGULAR_ALIASES:
            return False
    return pv < 50000


def _cost_components(trade, asset, case, small_capital):
    amount = abs(trade)
    commission = amount * 0.00025
    if small_capital:
        commission = max(5.0, commission)
    spread_pct = float(case.get("spread_pct", 0.1 if small_capital else 0.05))
    spread = amount * spread_pct / 100
    stamp_tax = amount * 0.0005 if trade < 0 and asset.get("instrument_type") == "stock" else 0.0
    return {
        "commission_cny": commission,
        "spread_cost_cny": spread,
        "stamp_tax_cny": stamp_tax,
        "estimated_cost_cny": commission + spread + stamp_tax,
    }


def _required_to_band(row, pv, band_abs):
    """低配资产回到带内所需的最少资金；边界仍按 >= 触发，故仅作资金门禁。"""
    target = row["_target"]
    relative_band = row["relative_band_pct"]
    lower_weight = target - band_abs
    if target > 0:
        lower_weight = max(lower_weight, target * (1 - relative_band / 100))
    required = max(0.0, lower_weight / 100 * pv - row["_value"])
    return required + 0.01 if required > 0 else 0.0


def _validate(case, pv, new_cash, warnings):
    """输入一致性校验：目标权重合计与资产市值口径。仅告警，不中断。"""
    assets = case.get("assets", [])
    targets = [a.get("target") for a in assets]
    if targets and all(t is not None for t in targets):
        total = sum(float(t) for t in targets) * 100
        if abs(total - 100.0) > 0.5:
            warnings.append(f"target_sum_invalid: {round(total, 2)}% != 100%")
    asset_sum = sum(float(a.get("value", 0)) for a in assets)
    expected = pv - new_cash
    tolerance = max(1.0, pv * 1e-4)
    if abs(asset_sum - expected) > tolerance:
        warnings.append(
            f"valuation_mismatch: assets {round(asset_sum, 2)} != pv-new_cash {round(expected, 2)}"
        )


def _calc_lots(desired, price, lot_size):
    lot_value = float(price) * int(lot_size)
    if lot_value <= 0:
        return 0, 0.0
    raw = desired / lot_value
    lots = int(raw + 0.5) if raw > 0 else int(raw - 0.5)
    return lots, lot_value


def check(name, case):
    pv = float(case["portfolio_value"])
    if pv <= 0:
        raise SystemExit("portfolio_value must be positive")

    level = case.get("level", "R3")
    small_capital = _is_small(case, pv)
    band_abs = float(case.get("band_abs_pp", 3.0 if level in ("R1", "R2") else 5.0))
    band_rel = float(case.get("band_rel_pct", 25.0))
    small_target_band_rel = float(case.get("small_target_band_rel_pct", 40.0))
    min_trade = max(1000.0, pv * 0.01, float(case.get("min_trade_cny", 0.0)))
    cooldown_days = int(case.get("rebalance_cooldown_trading_days", 20))
    turnover_limit = float(case.get("turnover_limit_pp", 10.0))
    batch_interval = int(case.get("batch_interval_trading_days", 5))

    buffer_target = float(case.get("cash_buffer_target_pct", 3.0))
    buffer_min = float(case.get("cash_buffer_min_pct", 2.0))
    buffer_max = float(case.get("cash_buffer_max_pct", 5.0))
    new_cash = float(case.get("new_cash_cny", 0.0))
    physical_cap = float(case.get("physical_gold_max_pct", 3.0))
    case_layer = case.get("assigned_layer")

    warnings = []
    _validate(case, pv, new_cash, warnings)

    rows, asset_by_code = [], {}
    incomplete = False

    for asset in case.get("assets", []):
        code = asset["code"]
        asset_by_code[code] = asset
        value = float(asset.get("value", 0))
        current = value / pv * 100
        target_value = asset.get("target")
        row = {
            "code": code,
            "name": asset.get("name"),
            "class": asset.get("class"),
            "target_pct": None,
            "current_pct": round(current, 2),
            "drift_pp": None,
            "relative_drift_pct": None,
            "relative_band_pct": None,
            "band_triggered": False,
            "triggered": False,
            "direction": "OBSERVE",
            "action_class": None,
            "target_trade_cny": None,
            "trade_cny": 0.0,
            "trading_days_since_rebalance": asset.get("trading_days_since_rebalance"),
            "lots": None,
            "post_trade_drift_pp": None,
            "_value": value,
            "_target": None,
            "_drift": None,
            "_raw_trade": 0.0,
            "_desired": 0.0,
            "_lot_value": None,
            "_lots": None,
            "_eligible": False,
        }
        if target_value is None:
            incomplete = True
            warnings.append(f"{code}: target_missing, skipped")
            rows.append(row)
            continue

        target = float(target_value) * 100
        drift = current - target
        # 实物黄金属高摩擦资产，不参与自动再平衡，只做额度提示。
        if asset.get("instrument_type") == "physical_gold":
            warnings.append(f"{code}: physical_gold_manual_review, excluded from automated rebalance")
            if current > physical_cap + 1e-9:
                warnings.append(
                    f"{code}: physical_gold_over_subcap, {round(current, 2)}% > {physical_cap}%"
                )
            row.update({
                "target_pct": round(target, 2),
                "drift_pp": round(drift, 2),
                "direction": "HOLD",
                "_target": target,
                "_drift": drift,
            })
            rows.append(row)
            continue

        raw_trade = target / 100 * pv - value
        relative_drift = abs(drift) / target * 100 if target > 0 else None
        relative_band = small_target_band_rel if target < 10 else band_rel
        band_triggered = abs(drift) + 1e-9 >= band_abs or (
            relative_drift is not None and relative_drift + 1e-9 >= relative_band
        )
        row.update({
            "target_pct": round(target, 2),
            "drift_pp": round(drift, 2),
            "relative_drift_pct": round(relative_drift, 2) if relative_drift is not None else None,
            "relative_band_pct": relative_band,
            "band_triggered": band_triggered,
            "direction": "HOLD",
            "target_trade_cny": round(raw_trade, 2),
            "_target": target,
            "_drift": drift,
            "_raw_trade": raw_trade,
        })
        rows.append(row)

    # 实物黄金额度：商品桶 <= 5%，实物 <= min(3%, 商品桶 x 60%)
    commodity_weight = sum(r["current_pct"] for r in rows if r["class"] == "commodity")
    gold_weight = sum(
        r["current_pct"] for r in rows
        if r["class"] == "commodity" and asset_by_code[r["code"]].get("instrument_type") == "physical_gold"
    )
    if gold_weight > 0:
        bucket_cap = min(physical_cap, commodity_weight * 0.6)
        if gold_weight > bucket_cap + 1e-9 and gold_weight <= physical_cap + 1e-9:
            warnings.append(
                f"physical_gold_over_bucket_share: {round(gold_weight, 2)}% > "
                f"{round(bucket_cap, 2)}% (min(3%, 商品桶 x 60%))"
            )

    # 现金缓冲：以补足后的预计值判定状态，避免"已补仍报低"的矛盾
    cash_value = sum(r["_value"] for r in rows if r["class"] == "cash")
    operating_buffer = float(case.get("operating_buffer_cny", cash_value))
    buffer_pct = operating_buffer / pv * 100
    topup = 0.0
    if not incomplete and new_cash > 0:
        topup = min(new_cash, max(0.0, buffer_target / 100 * pv - operating_buffer))
    projected_buffer_pct = (operating_buffer + topup) / pv * 100
    buffer_status = "within"
    if projected_buffer_pct < buffer_min - 1e-9:
        buffer_status = "low"
        warnings.append(
            f"cash_buffer_low: {round(projected_buffer_pct, 2)}% < {buffer_min}% (target {buffer_target}%)"
        )
    elif projected_buffer_pct > buffer_max + 1e-9:
        buffer_status = "high"
        warnings.append(
            f"cash_buffer_high: {round(projected_buffer_pct, 2)}% > {buffer_max}% (target {buffer_target}%)"
        )
    investable = max(0.0, new_cash - topup)

    # 候选动作：先过层级 / 冷却期 / 最小交易额 / 整手所需价格
    if not incomplete:
        for row in rows:
            if row["target_pct"] is None or not row["band_triggered"]:
                continue
            layer = asset_by_code[row["code"]].get("assigned_layer", case_layer)
            if layer == "satellite":
                warnings.append(f"{row['code']}: satellite_no_weight_rebalance")
                continue
            days_since = row["trading_days_since_rebalance"]
            if days_since is not None and int(days_since) < cooldown_days:
                warnings.append(
                    f"{row['code']}: cooldown_active, {int(days_since)}/{cooldown_days} trading days"
                )
                continue
            if not small_capital and abs(row["_raw_trade"]) + 1e-9 < min_trade:
                warnings.append(
                    f"{row['code']}: below_min_trade, "
                    f"{round(abs(row['_raw_trade']), 2)} < {round(min_trade, 2)}"
                )
                continue
            if small_capital:
                price = asset_by_code[row["code"]].get("price")
                if price is None or float(price) <= 0:
                    incomplete = True
                    warnings.append(f"{row['code']}: price_missing_for_lot_sizing")
                    continue
            row["_eligible"] = True

    sells_deferred = False
    unallocated = 0.0
    buy_exec = sell_exec = 0.0

    if not incomplete:
        sells = [r for r in rows if r["_eligible"] and r["_raw_trade"] < 0]
        buys = [r for r in rows if r["_eligible"] and r["_raw_trade"] > 0]

        # 现金流优先：仅当确有低配买盘、且新增资金够拉回带内时，才递延卖出
        if new_cash > 0 and buys:
            need_to_band = sum(_required_to_band(r, pv, band_abs) for r in buys)
            sells_deferred = investable + 1e-9 >= need_to_band
        if sells_deferred:
            for r in sells:
                warnings.append(f"{r['code']}: cash_flow_sells_deferred")
                r["_desired"] = 0.0
        else:
            for r in sells:
                r["_desired"] = r["_raw_trade"]
        for r in buys:
            r["_desired"] = r["_raw_trade"]

        if small_capital:
            for r in sells + buys:
                asset = asset_by_code[r["code"]]
                lots, lot_value = _calc_lots(
                    r["_desired"], asset["price"], asset.get("lot_size", 100)
                )
                r["_lots"] = lots
                r["_lot_value"] = lot_value
                r["_desired"] = lots * lot_value
            funding = investable + sum(abs(r["_desired"]) for r in sells)
            total_buy = sum(max(0.0, r["_desired"]) for r in buys)
            while total_buy > funding + 1e-9:
                candidates = [r for r in buys if r["_lots"] > 0]
                if not candidates:
                    break
                trim = max(candidates, key=lambda r: abs(r["_lots"]))
                trim["_lots"] -= 1
                trim["_desired"] = trim["_lots"] * trim["_lot_value"]
                total_buy = sum(max(0.0, r["_desired"]) for r in buys)
            for r in sells + buys:
                if r["_lots"] == 0 and abs(r["_raw_trade"]) > 1e-9:
                    warnings.append(f"{r['code']}: below_one_lot, no action")
        else:
            funding = investable + sum(abs(r["_desired"]) for r in sells)
            buy_total = sum(r["_desired"] for r in buys)
            if buy_total > funding + 1e-9:
                scale = funding / buy_total if buy_total > 0 else 0.0
                for r in buys:
                    r["_desired"] = r["_raw_trade"] * scale
                warnings.append(
                    f"funding_constrained: buys {round(buy_total, 2)} > funding {round(funding, 2)}"
                )

        for r in sells + buys:
            if abs(r["_desired"]) < 1e-9:
                continue
            if r["_lots"] is not None and r["_lots"] == 0:
                continue
            r["triggered"] = True
            r["direction"] = "BUY" if r["_desired"] > 0 else "SELL"
            r["action_class"] = "再平衡"
            r["trade_cny"] = round(r["_desired"], 2)
            if r["_lots"] is not None:
                r["lots"] = r["_lots"]
                r["post_trade_drift_pp"] = round(
                    (r["_value"] + r["_desired"]) / pv * 100 - r["_target"], 2
                )
                if abs(r["post_trade_drift_pp"]) >= 0.01:
                    warnings.append(
                        f"{r['code']}: lot_rounding_residual_pp {r['post_trade_drift_pp']:+.2f}"
                    )

        buy_exec = sum(max(0.0, r["_desired"]) for r in buys)
        sell_exec = sum(max(0.0, -r["_desired"]) for r in sells)
        unallocated = max(0.0, investable + sell_exec - buy_exec)

    # 任一执行输入缺失时，不保留其他个性化交易动作。
    if incomplete:
        for row in rows:
            row["triggered"] = False
            row["direction"] = "OBSERVE" if row["target_pct"] is None else "HOLD"
            row["action_class"] = None
            row["trade_cny"] = 0.0
            row["lots"] = None
            row["post_trade_drift_pp"] = None
            row["_desired"] = 0.0
            row["_eligible"] = False
        buy_exec = sell_exec = unallocated = 0.0

    actionable = [r for r in rows if r["triggered"]]
    turnover = sum(abs(r["_desired"]) for r in actionable) / pv * 100
    batch_count = 0
    if actionable:
        batch_count = max(2, math.ceil(turnover / turnover_limit)) if turnover > turnover_limit + 1e-9 else 1
    if small_capital and batch_count > 1:
        max_batches = min(abs(r["lots"]) for r in actionable if r["lots"])
        if max_batches < batch_count:
            batch_count = max(1, max_batches)
    if turnover > turnover_limit + 1e-9:
        if batch_count >= 2:
            warnings.append(
                f"turnover_exceeds_{turnover_limit:g}pp: {round(turnover, 2)}%, "
                f"split into {batch_count} batches, interval >= {batch_interval} trading days"
            )
        else:
            warnings.append(
                f"turnover_exceeds_{turnover_limit:g}pp: {round(turnover, 2)}%, "
                "lot_constraint_prevents_split"
            )

    batches = [{"batch": i + 1, "after_trading_days": i * batch_interval, "actions": []}
               for i in range(batch_count)]
    actions = []
    for row in actionable:
        action = {
            "code": row["code"],
            "direction": row["direction"],
            "action_class": "再平衡",
            "trade_cny": row["trade_cny"],
        }
        if row["lots"] is not None:
            action["lots"] = row["lots"]
        total_costs = {"commission_cny": 0.0, "spread_cost_cny": 0.0,
                       "stamp_tax_cny": 0.0, "estimated_cost_cny": 0.0}
        allocated = 0.0
        asset = asset_by_code[row["code"]]

        for i, batch in enumerate(batches):
            if small_capital:
                base_lots, extra = divmod(abs(row["lots"]), batch_count)
                lots = base_lots + (1 if i < extra else 0)
                lots *= 1 if row["lots"] > 0 else -1
                if lots == 0:
                    continue
                part_trade = lots * row["_lot_value"]
            else:
                if i < batch_count - 1:
                    part_trade = round(row["_desired"] / batch_count, 2)
                    allocated += part_trade
                else:
                    part_trade = round(row["_desired"] - allocated, 2)
                lots = None
            if abs(part_trade) < 1e-9:
                continue

            costs = _cost_components(part_trade, asset, case, small_capital)
            for key in total_costs:
                total_costs[key] += costs[key]
            part = {
                "code": row["code"],
                "direction": row["direction"],
                "action_class": "再平衡",
                "trade_cny": round(part_trade, 2),
            }
            if lots is not None:
                part["lots"] = lots
            batch["actions"].append(part)

        action.update({key: round(value, 2) for key, value in total_costs.items()})
        actions.append(action)

    for batch in batches:
        batch["turnover_pct"] = round(
            sum(abs(a["trade_cny"]) for a in batch["actions"]) / pv * 100, 2
        )

    # 新增资金的去向：优先按偏离从大到小分配给买入
    allocations = []
    pool = investable
    if new_cash > 0:
        for r in sorted((r for r in actionable if r["_desired"] > 0), key=lambda r: r["_drift"]):
            amount = min(r["_desired"], pool)
            if amount > 1e-9:
                allocations.append({"code": r["code"], "amount_cny": round(amount, 2)})
                pool -= amount
    remaining_cash = round(pool, 2)

    status = "data_incomplete" if incomplete else ("rebalance" if actions else "no_action")
    public_rows = [{key: value for key, value in row.items() if not key.startswith("_")}
                   for row in rows]
    return {
        "case": name,
        "data_date": case.get("data_date"),
        "portfolio_value": pv,
        "capital_scale": "small" if small_capital else "regular",
        "status": status,
        "min_trade_cny": round(min_trade, 2),
        "assets": public_rows,
        "actions": actions,
        "turnover_pct": round(turnover, 2),
        "investable_cash_cny": round(investable, 2),
        "net_trade_cny": round(buy_exec - sell_exec, 2),
        "unallocated_cash_cny": round(unallocated, 2),
        "funding_ok": buy_exec <= investable + sell_exec + 1e-6,
        "sells_deferred": sells_deferred,
        "execution_plan": {
            "batch_count": len(batches),
            "interval_trading_days": batch_interval if batches else None,
            "batches": batches,
        },
        "cash_buffer": {
            "current_pct": round(buffer_pct, 2),
            "projected_pct": round(projected_buffer_pct, 2),
            "target_pct": buffer_target,
            "min_pct": buffer_min,
            "max_pct": buffer_max,
            "status": buffer_status,
        },
        "cash_flow": {
            "new_cash_cny": round(new_cash, 2),
            "operating_buffer_topup_cny": round(topup, 2),
            "investable_cash_cny": round(investable, 2),
            "asset_allocations": allocations,
            "remaining_cash_cny": remaining_cash,
            "sells_deferred": sells_deferred,
        },
        "total_estimated_cost_cny": round(sum(a["estimated_cost_cny"] for a in actions), 2),
        "warnings": warnings,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cases")
    p.add_argument("--case", default=None)
    args = p.parse_args()
    name, case = load_case(args.cases, args.case)
    print(json.dumps(check(name, case), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
