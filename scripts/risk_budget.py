#!/usr/bin/env python3
"""风险预算：组合波动、风险贡献、行业暴露与相关性合并。用法：

    python risk_budget.py --file portfolio_risk.json

输入 JSON：{"weights":[...], "cov":[[...]], "level":"R3", "holdings":[{"weight":..,"industry":".."}], "layer":"core"}
输出波动率、各资产风险贡献占比、超限项。协方差缺失时不编造。
"""
import argparse
import json
import math

RC_CAP = {"R1": 25.0, "R2": 25.0, "R3": 30.0, "R4": 30.0, "R5": 35.0}
INDUSTRY_CAP = {"satellite": 25.0, "core": 30.0}


def portfolio_vol(weights, cov):
    n = len(weights)
    if len(cov) != n or any(len(row) != n for row in cov):
        raise ValueError("cov 维度与 weights 不一致")
    variance = sum(weights[i] * weights[j] * cov[i][j] for i in range(n) for j in range(n))
    return math.sqrt(max(0.0, variance))


def risk_contributions(weights, cov):
    """返回各资产风险贡献占比（合计 100%）。"""
    sigma = portfolio_vol(weights, cov)
    if sigma <= 0:
        return [None] * len(weights), 0.0
    marginal = [sum(cov[i][j] * weights[j] for j in range(len(weights))) for i in range(len(weights))]
    raw = [weights[i] * marginal[i] for i in range(len(weights))]
    total = sum(raw)
    if total <= 0:
        return [None] * len(weights), sigma
    return [value / total * 100 for value in raw], sigma


def risk_budget_check(weights, cov, level):
    contributions, sigma = risk_contributions(weights, cov)
    cap = RC_CAP.get(str(level).upper(), 30.0)
    violations = []
    for index, pct in enumerate(contributions):
        if pct is not None and pct > cap + 1e-9:
            violations.append({
                "index": index,
                "risk_contribution_pct": round(pct, 2),
                "cap_pct": cap,
            })
    return {
        "portfolio_vol_pct": round(sigma * 100, 2),
        "risk_contribution_pct": [None if c is None else round(c, 2) for c in contributions],
        "cap_pct": cap,
        "violations": violations,
    }


def industry_exposure(holdings, layer="core"):
    cap = INDUSTRY_CAP.get(layer, INDUSTRY_CAP["core"])
    exposure = {}
    for item in holdings:
        industry = item.get("industry") or "未分类"
        exposure[industry] = exposure.get(industry, 0.0) + float(item.get("weight", 0))
    violations = [
        {"industry": name, "weight_pct": round(weight, 2), "cap_pct": cap}
        for name, weight in exposure.items() if weight > cap + 1e-9
    ]
    return {"cap_pct": cap, "exposure": {k: round(v, 2) for k, v in exposure.items()},
            "violations": violations}


def merge_correlated(weights, corr, threshold=0.85):
    """两两相关性 > 阈值合并为一个风险源（并查集），返回分组与合并权重。"""
    n = len(weights)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        root_a, root_b = find(a), find(b)
        if root_a != root_b:
            parent[root_b] = root_a

    for i in range(n):
        for j in range(i + 1, n):
            if corr[i][j] > threshold:
                union(i, j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    merged = []
    for members in groups.values():
        merged.append({
            "members": members,
            "merged_weight": round(sum(weights[i] for i in members), 4),
        })
    return merged


def evaluate(payload):
    weights = [float(w) for w in payload["weights"]]
    cov = [[float(x) for x in row] for row in payload["cov"]]
    result = risk_budget_check(weights, cov, payload.get("level", "R3"))
    if payload.get("holdings"):
        result["industry"] = industry_exposure(payload["holdings"], payload.get("layer", "core"))
    if payload.get("corr"):
        result["correlation_groups"] = merge_correlated(weights, payload["corr"])
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--file", required=True)
    args = p.parse_args()
    with open(args.file, "r", encoding="utf-8") as f:
        payload = json.load(f)
    print(json.dumps(evaluate(payload), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
