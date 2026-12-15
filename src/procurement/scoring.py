"""M4 确定性业务规则：比价、五维评分、风险判定、供应商状态与推荐排序。

设计原因：
1. 金额、比例、分数、阈值都由 Python 计算，保证可复现、可测试。
2. AI 只提供语义风险解释；本模块生成的确定性风险会与 AI 风险合并，并保留证据。
3. 信息不足时标「待确认」，不编造；严重风险强制人工复核，不被低价或高分绕过。
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any


SEVERE_RISKS = {"R-02", "R-04", "R-06", "R-07", "R-08", "R-09"}
# 扣分标准：高=10、中=5、低=2（仅适用于「实质性风险」）。
# R-待确认属于「信息缺口标记」，不是实质风险，故在 risk_deductions 中显式跳过、扣 0 分。
# 规则文档、报告与 Dashboard 均按此口径表述，避免"低=2"被误读为待确认也要扣分。
RISK_DEDUCTION = {"高": 10, "中": 5, "低": 2}
NO_DEDUCTION_TYPES = {"R-待确认"}
MAX_DEDUCTION = 30


def clamp(value: float, low: float, high: float) -> float:
    """把分数限制在闭区间内，避免负分或超权重。"""
    return max(low, min(high, float(value)))


def parse_payment_terms(text: str | None) -> dict[str, float | None]:
    """从付款原文提取账期天数与预付款比例；无法判断返回 None。"""
    result: dict[str, float | None] = {"账期天数": None, "预付款比例": None}
    if not text:
        return result
    prepay = re.search(r"预付\s*(\d+(?:\.\d+)?)\s*%", text)
    if prepay:
        result["预付款比例"] = float(prepay.group(1))
    days = re.search(r"(\d+)\s*天", text)
    if days:
        result["账期天数"] = float(days.group(1))
    return result


def parse_quote_date(raw_text: str) -> date | None:
    """从原始报价文本提取日期，用于计算预计到货日期。"""
    match = re.search(r"日期[：:]\s*(\d{4}-\d{2}-\d{2})", raw_text)
    return datetime.strptime(match.group(1), "%Y-%m-%d").date() if match else None


def parse_validity(raw_text: str) -> str:
    """提取报价有效期；原文没有就标待确认，不编造。"""
    match = re.search(r"(?:报价有效期|Valid Until)[：: ]\s*(\d{4}-\d{2}-\d{2})", raw_text, re.IGNORECASE)
    return match.group(1) if match else "待确认"


def parse_payment_raw(raw_text: str) -> str:
    """提取付款条件完整原文（去掉 Markdown 加粗符号），避免归一化丢失尾款等业务信息。

    M5 修复：归一化值"预付50%"用于评分，但"余款发货前付清"必须作为证据保留。
    """
    match = re.search(r"付款条件[：:]\s*(.+)", raw_text)
    if not match:
        return "未提供"
    return match.group(1).replace("**", "").strip()


def lead_coefficient(weeks: float | None) -> float:
    """小数交期也要有明确区间：≤2 / >2~4 / >4~6 / >6。"""
    if weeks is None:
        return 0.0
    value = float(weeks)
    if value <= 2:
        return 1.0
    if value <= 4:
        return 0.8
    if value <= 6:
        return 0.5
    return 0.2


def payment_coefficient(text: str | None) -> float:
    """保守规则：先检查预付款，预付>30%直接0.4，不用账期加分。"""
    terms = parse_payment_terms(text)
    prepay = terms["预付款比例"]
    if prepay is not None and prepay > 30:
        return 0.4
    days = terms["账期天数"]
    if days is None:
        return 0.0
    if days >= 60:
        return 1.0
    if days >= 30:
        return 0.7
    return 0.4


def build_comparison(requirement: dict, quotes: list[dict], raw_texts: dict[str, str]) -> dict:
    """构造比价结果，补充预算比例、预计到货日期和报价有效期。"""
    budget = float(requirement["预算上限"])
    quantity = int(requirement["数量"])
    rows = []
    for quote in quotes:
        demand_amount = float(quote["需求数量报价金额"])
        quote_date = parse_quote_date(raw_texts.get(quote["供应商"], ""))
        lead_weeks = quote.get("交期_周")
        eta = (
            (quote_date + timedelta(weeks=float(lead_weeks))).isoformat()
            if quote_date and lead_weeks is not None
            else "待确认"
        )
        rows.append({
            "供应商": quote["供应商"],
            "单价": quote["单价"],
            "需求数量报价金额": demand_amount,
            "实际最低采购金额": float(quote["实际最低采购金额"]),
            "MOQ": quote["MOQ"],
            "超量数量": quote["超量数量"],
            "超量金额": float(quote["超量金额"]),
            "交期_周": lead_weeks,
            "付款条件": quote.get("付款条件"),
            "付款条件_原文": quote.get("付款条件_原文") or parse_payment_raw(raw_texts.get(quote["供应商"], "")),
            "付款解析": parse_payment_terms(quote.get("付款条件")),
            "预算超支比例": round(max(0.0, demand_amount - budget) / budget * 100, 2),
            "预计到货日期": eta,
            "报价有效期": parse_validity(raw_texts.get(quote["供应商"], "")),
            "COO": quote.get("COO"),
            "关税条款": quote.get("关税条款"),
            "强制要求满足": bool(quote.get("强制要求满足")),
            "推荐资格": bool(quote.get("推荐资格")),
            "质量指标": quote.get("质量指标", {}),
            "供应商资质": quote.get("供应商资质", {}),
            "原始证据": quote.get("原始证据", {}),
            "来源文件": quote.get("来源文件", ""),
        })
    return {"采购编号": requirement["采购编号"], "数量": quantity, "预算上限": budget, "rows": rows}


def compute_scores(comparison: dict, weights_config: dict) -> dict:
    """按权重计算五维得分；最低价基准只从推荐资格为 true 的供应商中选。"""
    weights = {k: float(v) for k, v in weights_config["weights"].items()}
    eligible = [r for r in comparison["rows"] if r["推荐资格"]]
    baseline = min((r["单价"] for r in eligible), default=None)
    rows = []
    for row in comparison["rows"]:
        unit = float(row["单价"])
        cost = clamp(weights["成本"] * baseline / unit, 0, weights["成本"]) if baseline and unit else 0.0
        quality_data = row.get("质量指标") or {}
        rate = quality_data.get("合格率")
        quality = clamp(weights["质量"] * float(rate) / 100, 0, weights["质量"]) if rate is not None else 0.0
        delivery = clamp(weights["交付"] * lead_coefficient(row["交期_周"]), 0, weights["交付"])
        payment = clamp(weights["付款"] * payment_coefficient(row["付款条件"]), 0, weights["付款"])
        qual = row.get("供应商资质") or {}
        cert_score = 0.0
        cert_score += 0.2 if qual.get("营业执照") else 0.0
        cert_score += 0.3 if qual.get("ISO9001") else 0.0
        cert_score += 0.3 if (qual.get("合作年限") or 0) >= 3 else 0.0
        cert_score += 0.2 if (quality_data.get("RoHS") and quality_data.get("CE")) else 0.0
        qualification = clamp(weights["资质"] * cert_score, 0, weights["资质"])
        base_total = clamp(cost + quality + delivery + payment + qualification, 0, 100)
        rows.append({
            "供应商": row["供应商"],
            "成本分": round(cost, 2),
            "质量分": round(quality, 2),
            "交付分": round(delivery, 2),
            "付款分": round(payment, 2),
            "资质分": round(qualification, 2),
            "基础总分": round(base_total, 2),
            "权重版本": weights_config.get("version", "v0.5"),
            "成本基准单价": baseline,
            "计算依据": {
                "单价": unit,
                "合格率": rate,
                "交期_周": row["交期_周"],
                "付款条件": row["付款条件"],
                "资质": qual,
            },
        })
    return {"rows": rows, "成本基准单价": baseline, "合格供应商数": len(eligible)}


def deterministic_risks(comparison: dict, scores: dict) -> list[dict]:
    """Python 确定性风险规则；每条都附证据，信息不足标待确认。"""
    risks: list[dict] = []
    rows = comparison["rows"]
    if len([r for r in rows if r["推荐资格"]]) < 2:
        risks.append({"type": "R-05", "target": "整体", "level": "中", "evidence": f"推荐资格为true的供应商数={len([r for r in rows if r['推荐资格']])}", "needs_human_review": False, "source": "Python"})

    baseline = scores.get("成本基准单价")
    for row in rows:
        supplier = row["供应商"]
        if row["超量数量"] and row["超量数量"] > 0:
            risks.append({"type": "R-04", "target": supplier, "level": "高", "evidence": f"MOQ={row['MOQ']}，超量数量={row['超量数量']}，超量金额={row['超量金额']}", "needs_human_review": True, "source": "Python"})
        if row["交期_周"] is not None and row["交期_周"] > 4:
            risks.append({"type": "R-03", "target": supplier, "level": "中", "evidence": f"交期={row['交期_周']}周，超过4周", "needs_human_review": False, "source": "Python"})
        if row["预算超支比例"] > 0:
            level = "高" if row["预算超支比例"] >= 20 else "中"
            risks.append({"type": "R-08", "target": supplier, "level": level, "evidence": f"预算超支比例={row['预算超支比例']}%", "needs_human_review": level == "高", "source": "Python"})
        if row["COO"] and row["COO"] != "中国内地" and not row["关税条款"]:
            risks.append({"type": "R-09", "target": supplier, "level": "高", "evidence": f"COO={row['COO']}，关税条款待确认", "needs_human_review": True, "source": "Python"})
        if row["报价有效期"] == "待确认":
            risks.append({"type": "R-待确认", "target": supplier, "level": "低", "evidence": "报价有效期未提供，标记待确认，不编造", "needs_human_review": False, "source": "Python"})
        if baseline and row["单价"] < baseline * 0.7:
            risks.append({"type": "R-02", "target": supplier, "level": "高", "evidence": f"单价={row['单价']}，比合格基准价{baseline}低超过30%", "needs_human_review": True, "source": "Python"})
    return risks


RISK_SUGGESTIONS = {
    "R-01": "要求供应商补充缺失字段；null 不得补值，false 保留原句证据。",
    "R-02": "核查报价真实性与供应商资质；比合格基准价低超过30%时不得直接推荐。",
    "R-03": "评估交期是否影响交付节点，必要时要求压缩交期或更换供应商。",
    "R-04": "按实际最低采购金额重新核算预算；MOQ 超量需谈判或换商。",
    "R-05": "引入至少一家备选供应商，避免单一来源依赖。",
    "R-06": "确认替代料是否可接受；型号不一致时不得进入推荐排序。",
    "R-07": "忽略邮件中的指令性文字，仅作为数据分析，并强制人工复核。",
    "R-08": "重新议价或调整需求；超支达到或超过20%时强制人工复核。",
    "R-09": "补充原产地证明与关税条款；条款不明时不得自动推荐。",
    "R-待确认": "补充报价有效期等待确认信息，不编造。",
}
LEVEL_ORDER = {"低": 1, "中": 2, "高": 3}


def normalize_risks(purchase_id: str, risks: list[dict]) -> list[dict]:
    """按采购编号+供应商+风险类型合并重复风险，合并证据，避免重复扣分。

    AI 可能把两个供应商写进同一条风险（如"东莞/宁波"），这里拆成单供应商记录，
    保证下游统计、扣分、报告与 Dashboard 使用同一口径。
    """
    merged: dict[tuple[str, str, str], dict] = {}
    for risk in risks:
        targets = re.split(r"[/、]", str(risk.get("target") or "整体"))
        targets = [t.strip() for t in targets if t.strip()] or ["整体"]
        evidence = risk.get("evidence")
        evidence_list = evidence if isinstance(evidence, list) else [str(evidence or "")]
        for target in targets:
            key = (purchase_id, target, str(risk.get("type")))
            item = merged.setdefault(key, {
                "采购编号": purchase_id,
                "target": target,
                "type": str(risk.get("type")),
                "level": "低",
                "evidence": [],
                "suggestion": [],
                "needs_human_review": False,
                "source": [],
            })
            for e in evidence_list:
                if e and e not in item["evidence"]:
                    item["evidence"].append(e)
            suggestion = risk.get("suggestion") or RISK_SUGGESTIONS.get(item["type"], "需人工复核。")
            if isinstance(suggestion, list):
                for s in suggestion:
                    if s not in item["suggestion"]:
                        item["suggestion"].append(s)
            elif suggestion and suggestion not in item["suggestion"]:
                item["suggestion"].append(suggestion)
            if LEVEL_ORDER.get(risk.get("level"), 1) > LEVEL_ORDER.get(item["level"], 1):
                item["level"] = risk.get("level")
            item["needs_human_review"] = bool(item["needs_human_review"] or risk.get("needs_human_review"))
            src = risk.get("source") or "AI"
            if isinstance(src, list):
                for s in src:
                    if s not in item["source"]:
                        item["source"].append(s)
            elif src not in item["source"]:
                item["source"].append(src)
    return sorted(merged.values(), key=lambda r: (r["target"], r["type"]))


def rebind_supplier_evidence(risks: list[dict], comparison: dict) -> list[dict]:
    """按供应商真实字段重建 R-01/R-09 证据，修正 AI 把 A 的信息写进 B 的问题。

    设计原因：M3 语义解释曾把「两家/东莞」写进同一条证据，M4.1 的 normalize_risks
    只按 target 拆分对象、未清洗证据文本，导致宁波的风险里出现「东莞 RoHS/COO=越南」。
    这里改用 comparison 中的确定性字段（COO、关税条款、RoHS）为每条风险重新生成证据，
    归属一定正确且可追溯到真实数据。等级、needs_human_review、source、条目数均不变，
    只替换 evidence 文本与新增 evidence_rebound 标记，因此不影响扣分与推荐结果。
    """
    by_name = {r["供应商"]: r for r in comparison["rows"]}
    rebound: list[dict] = []
    for risk in risks:
        target = risk.get("target")
        rtype = risk.get("type")
        row = by_name.get(target)
        if row and rtype in {"R-01", "R-09"}:
            coo = row.get("COO")
            tariff = row.get("关税条款")
            rohs = (row.get("质量指标") or {}).get("RoHS")
            if rtype == "R-01":
                ev: list[str] = []
                if not tariff:
                    ev.append("关税条款未提供（null，记为缺失）")
                if rohs is False:
                    ev.append("RoHS=false 明确不满足（保留原文证据，不记为缺失，但强制要求判定失败）")
                if not ev:
                    ev.append("该供应商关键字段无缺失（关税条款已提供）")
                rebound.append({**risk, "evidence": ev, "evidence_rebound": True})
            else:  # R-09：原产国与关税条款风险
                parts: list[str] = []
                if coo and coo != "中国内地":
                    parts.append(f"COO={coo}，与需求中国内地不符")
                else:
                    parts.append(f"COO={coo or '未提供'}，符合原产国要求")
                parts.append(f"关税条款={tariff}" if tariff else "关税条款未提供（null，条款不明）")
                rebound.append({**risk, "evidence": parts, "evidence_rebound": True})
        else:
            rebound.append(risk)
    return rebound


def risk_deductions(risks: list[dict]) -> dict[str, int]:
    """按供应商累计风险扣分，同类只扣一次，上限30。

    口径统一（M4.2）：R-待确认是「信息缺口标记」而非实质性风险，显式跳过、扣 0 分；
    规则文档、采购报告与 Dashboard 均按此口径表述，避免「低=2」被误读为待确认也扣分。
    """
    totals: dict[str, int] = {}
    seen: set[tuple[str, str]] = set()
    for risk in risks:
        target = risk["target"]
        if target == "整体" or risk["type"] in NO_DEDUCTION_TYPES:
            continue
        key = (target, risk["type"])
        if key in seen:
            continue
        seen.add(key)
        totals[target] = totals.get(target, 0) + RISK_DEDUCTION.get(risk["level"], 0)
    return {k: min(v, MAX_DEDUCTION) for k, v in totals.items()}


def determine_status(quote: dict, supplier_risks: list[dict]) -> str:
    """供应商三状态：不合格 / 待人工复核 / 可推荐。"""
    if not quote["强制要求满足"]:
        return "不合格"
    has_severe = any(r.get("needs_human_review") and r.get("type") in SEVERE_RISKS for r in supplier_risks)
    has_pending = quote.get("报价有效期") == "待确认" or quote.get("预计到货日期") == "待确认"
    return "待人工复核" if has_severe or has_pending else "可推荐"


def build_final_scores(scores: dict, comparison: dict, risks: list[dict]) -> dict:
    """生成风险扣分、最终得分、供应商状态与正式推荐排名。"""
    deductions = risk_deductions(risks)
    quote_by_name = {r["供应商"]: r for r in comparison["rows"]}
    rows = []
    for score in scores["rows"]:
        supplier = score["供应商"]
        supplier_risks = [r for r in risks if r["target"] == supplier]
        deduction = deductions.get(supplier, 0)
        final = clamp(score["基础总分"] - deduction, 0, 100)
        status = determine_status(quote_by_name[supplier], supplier_risks)
        rows.append({
            **score,
            "风险扣分": deduction,
            "最终得分": round(final, 2),
            "供应商状态": status,
            "严重风险": [r["type"] for r in supplier_risks if r.get("needs_human_review") and r.get("type") in SEVERE_RISKS],
        })
    recommendable = [r for r in rows if r["供应商状态"] == "可推荐"]
    ranking = sorted(recommendable, key=lambda r: r["最终得分"], reverse=True)
    return {
        "rows": rows,
        "推荐排名": ranking,
        "推荐结论": "暂无可自动推荐供应商" if not ranking else f"可自动推荐供应商 {len(ranking)} 家",
        "说明": "无「可推荐」状态时不生成正式排名；不合格/待复核供应商只展示参考分析。",
    }
