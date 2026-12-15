"""M4 主运行脚本：比价 → 评分 → 风险 → 状态 → 推荐排序 → JSON/SQLite 落盘。

本脚本不读取标准答案，不使用外部 API，不修改 ForgeFlow。
数据来源：M3 的 AI 抽取 JSON（runs/ai_json）与 Python 校验结果（runs/validation）。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from procurement.parse_files import parse_file  # noqa: E402
from procurement.scoring import (  # noqa: E402
    SEVERE_RISKS,
    build_comparison,
    build_final_scores,
    compute_scores,
    deterministic_risks,
    normalize_risks,
    parse_payment_raw,
    rebind_supplier_evidence,
)
from procurement.store import connect, load_m4_run, save_m4_run  # noqa: E402
from procurement.weights import load_weights  # noqa: E402


def main() -> None:
    out_dir = ROOT / "runs" / "m4"
    out_dir.mkdir(parents=True, exist_ok=True)

    requirement = json.loads((ROOT / "runs" / "validation" / "requirement.json").read_text(encoding="utf-8"))
    weights = load_weights(ROOT / "config" / "weights.json")

    quote_files = ["quote_shengda.json", "quote_lingyue.json", "quote_yingkedi.json"]
    quotes = []
    raw_texts: dict[str, str] = {}
    source_map = {
        "quote_shengda.json": "data/mock/报价_深圳声达电子.md",
        "quote_lingyue.json": "data/mock/报价_东莞聆悦科技.md",
        "quote_yingkedi.json": "data/mock/报价_宁波音科的.md",
    }
    for name in quote_files:
        validation = json.loads((ROOT / "runs" / "validation" / name).read_text(encoding="utf-8"))
        ai_quote = json.loads((ROOT / "runs" / "ai_json" / name).read_text(encoding="utf-8"))
        quote = validation["quote"]
        quote["来源文件"] = source_map[name]
        # M2 的 Quote 数据类不含原始证据，这里从 M3 AI 输出补回，避免 Dashboard 显示空对象。
        quote["原始证据"] = ai_quote.get("原始证据", {})
        raw_texts[quote["供应商"]] = parse_file(ROOT / source_map[name]).raw_text
        # M5：保留付款条件完整原文（含"余款发货前付清"），归一化值仍用于评分。
        quote["付款条件_原文"] = parse_payment_raw(raw_texts[quote["供应商"]])
        quotes.append(quote)

    comparison = build_comparison(requirement, quotes, raw_texts)
    scores = compute_scores(comparison, weights)
    py_risks = deterministic_risks(comparison, scores)

    # AI 的语义风险解释与 Python 确定性风险合并；确定性结果优先，避免重复。
    ai_risks = json.loads((ROOT / "runs" / "risks.json").read_text(encoding="utf-8"))["risks"]
    merged: list[dict] = []
    seen = set()
    for risk in py_risks + ai_risks:
        key = (risk.get("target"), risk.get("type"))
        if key in seen:
            continue
        seen.add(key)
        merged.append({**risk, "source": risk.get("source", "AI")})

    # 统一风险口径：按采购编号+供应商+类型去重，并合并证据与建议。
    merged = normalize_risks(requirement["采购编号"], merged)
    # M4.2：重新绑定 R-01/R-09 证据到各自供应商的真实字段，修正证据串用。
    merged = rebind_supplier_evidence(merged, comparison)
    final = build_final_scores(scores, comparison, merged)
    severe_risks = [r for r in merged if r["type"] in SEVERE_RISKS and r["needs_human_review"]]
    result = {
        "version": "v0.5",
        "notice": "所有金额、评分、风险等级与推荐状态均由 Python 确定性计算；AI 仅提供语义风险解释。",
        "requirement": requirement,
        "comparison": comparison,
        "base_scores": scores,
        "risks": merged,
        "risk_summary": {
            "风险条目数": len(merged),
            "严重风险条目数": len(severe_risks),
            "严重风险编号": sorted({r["type"] for r in severe_risks}),
            "统计口径": "按采购编号+供应商+风险类型去重；证据合并，同类只扣一次分",
        },
        "final_scores": final,
    }

    for name, data in [
        ("comparison.json", comparison),
        ("scores.json", scores),
        ("risks.json", merged),
        ("final.json", final),
        ("result.json", result),
    ]:
        (out_dir / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    conn = connect(ROOT / "data" / "procurement.db")
    save_m4_run(conn, "M4-2027-001", result)
    stored = load_m4_run(conn, "M4-2027-001")
    conn.close()

    print("cost baseline:", scores["成本基准单价"])
    print("recommendation:", final["推荐结论"])
    for row in final["rows"]:
        print(row["供应商"], row["基础总分"], row["风险扣分"], row["最终得分"], row["供应商状态"])
    print("sqlite stored:", stored is not None)


if __name__ == "__main__":
    main()
