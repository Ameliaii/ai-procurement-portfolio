"""M4.2：对 AI 报告初稿做定点校正，使其与修复后的 result.json 一致。

只做两类修改，不编造任何数据：
1. 第 4 章风险清单表格：用 result.json 的最新 risks 重建（证据归属已修正）。
2. 第 3 章扣分说明：补充「R-待确认 不参与扣分」的统一口径。

数据来源：runs/m4/result.json（风险、证据、建议）。审核信息、金额、评分均保持原样。
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULT = ROOT / "runs" / "m4" / "result.json"
DRAFT = ROOT / "runs" / "m4" / "report_draft.json"


def join_list(value) -> str:
    """把证据/建议列表拼成报告单元格文本；<br> 由 HTML 渲染器处理。"""
    if isinstance(value, list):
        return "<br>".join(str(v) for v in value)
    return str(value or "")


def build_risk_table(risks: list[dict]) -> str:
    header = (
        "| 风险编号 | 风险对象 | 等级 | 证据 | 采购应对建议（risk.suggestion） | 是否需人工复核 |\n"
        "|---|---|---|---|---|---|"
    )
    lines = [header]
    for r in risks:
        review = "是" if r.get("needs_human_review") else "否"
        lines.append(
            f"| {r['type']} | {r['target']} | {r['level']} | "
            f"{join_list(r.get('evidence'))} | {join_list(r.get('suggestion'))} | {review} |"
        )
    return "\n".join(lines)


def main() -> None:
    result = json.loads(RESULT.read_text(encoding="utf-8"))
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    md: str = draft["markdown"]

    # 1) 重建风险清单表格（从"| 风险编号 |"表头到严重风险统计之前）。
    start = md.index("| 风险编号 |")
    end = md.index("\n\n严重风险统计：", start)
    md = md[:start] + build_risk_table(result["risks"]) + md[end:]

    # 2) 扣分口径统一：R-待确认 不参与扣分。
    old = (
        "风险扣分按「高=10、中=5、低=2，同类只扣一次，累计上限 30」单独计算，"
        "调整后得分 = max(0, 基础总分 − 风险扣分)。"
    )
    new = (
        "风险扣分按「高=10、中=5、低=2，同类只扣一次，累计上限 30」单独计算；"
        "R-待确认（如报价有效期未提供）属于信息缺口标记而非实质性风险，按统一口径不参与扣分（扣 0 分）。"
        "调整后得分 = max(0, 基础总分 − 风险扣分)。"
    )
    assert old in md, "扣分说明未被找到，终止以避免误改"
    md = md.replace(old, new, 1)

    draft["markdown"] = md
    draft["meta"]["prompt_version"] = "report_write-v0.5-m4.2"
    DRAFT.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
    print("report_draft.json updated; risk rows:", len(result["risks"]))


if __name__ == "__main__":
    main()
