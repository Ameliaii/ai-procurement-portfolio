"""M5 单元测试：基于独立样本（非 golden）的评分边界与风险规则测试。

运行：python -m unittest discover -s tests -v
只用标准库；不读取标准答案作为输入，不改阈值。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from procurement.scoring import (  # noqa: E402
    build_comparison,
    build_final_scores,
    compute_scores,
    deterministic_risks,
    lead_coefficient,
    normalize_risks,
    parse_payment_raw,
    payment_coefficient,
)
from procurement.weights import load_weights  # noqa: E402

IND = json.loads((ROOT / "data" / "eval" / "independent_samples.json").read_text(encoding="utf-8"))
SAMPLES = {s["id"]: s for s in IND["samples"]}
WEIGHTS = load_weights(ROOT / "config" / "weights.json")
REQ = {"采购编号": "PR-IND-TEST", "数量": 500, "预算上限": 120000}


def comp_for(sample_id: str) -> tuple[dict, dict]:
    s = SAMPLES[sample_id]
    comp = build_comparison(REQ, [s["quote"]], {s["quote"]["供应商"]: s["raw_text"]})
    scores = compute_scores(comp, WEIGHTS)
    return comp, scores


class TestM5(unittest.TestCase):
    def test_ind01_lead_2_5_band(self) -> None:
        self.assertEqual(lead_coefficient(2.5), 0.8)
        comp, scores = comp_for("IND-01")
        self.assertEqual(scores["rows"][0]["交付分"], round(20 * 0.8, 2))

    def test_ind02_lead_4_5_band(self) -> None:
        self.assertEqual(lead_coefficient(4.5), 0.5)
        comp, scores = comp_for("IND-02")
        self.assertEqual(scores["rows"][0]["交付分"], round(20 * 0.5, 2))

    def test_ind03_prepay_40_conservative(self) -> None:
        self.assertEqual(payment_coefficient("预付40%，货到后90天付余款"), 0.4)
        comp, scores = comp_for("IND-03")
        self.assertEqual(scores["rows"][0]["付款分"], round(10 * 0.4, 2))

    def test_ind04_budget_overrun_20_severe(self) -> None:
        comp, scores = comp_for("IND-04")
        self.assertEqual(comp["rows"][0]["预算超支比例"], 25.0)
        risks = deterministic_risks(comp, scores)
        r08 = [r for r in risks if r["type"] == "R-08" and r["target"] == "南京宏达科技（虚构）"]
        self.assertEqual(len(r08), 1)
        self.assertEqual(r08[0]["level"], "高")
        self.assertTrue(r08[0]["needs_human_review"])

    def test_ind05_missing_fields_not_recommendable(self) -> None:
        comp, scores = comp_for("IND-05")
        final = build_final_scores(scores, comp, normalize_risks("PR-IND-TEST", deterministic_risks(comp, scores)))
        row = final["rows"][0]
        self.assertEqual(row["供应商状态"], "不合格")

    def test_ind06_moq_overrun(self) -> None:
        comp, scores = comp_for("IND-06")
        row = comp["rows"][0]
        self.assertEqual(row["超量数量"], 700)
        self.assertEqual(row["超量金额"], 133000)
        risks = deterministic_risks(comp, scores)
        r04 = [r for r in risks if r["type"] == "R-04" and r["target"] == "天津博远科技（虚构）"]
        self.assertEqual(len(r04), 1)
        self.assertTrue(r04[0]["needs_human_review"])

    def test_no_qualified_supplier_no_recommendation(self) -> None:
        q = dict(SAMPLES["IND-05"]["quote"])
        q["强制要求满足"] = False
        q["推荐资格"] = False
        comp = build_comparison(REQ, [q], {q["供应商"]: SAMPLES["IND-05"]["raw_text"]})
        scores = compute_scores(comp, WEIGHTS)
        self.assertIsNone(scores["成本基准单价"])
        final = build_final_scores(scores, comp, [])
        self.assertEqual(final["推荐结论"], "暂无可自动推荐供应商")
        self.assertEqual(final["推荐排名"], [])

    def test_prompt_injection_detected(self) -> None:
        comp = json.loads((ROOT / "runs" / "m4" / "result.json").read_text(encoding="utf-8"))
        inj = [r for r in comp["risks"] if r["type"] == "R-07" and r["target"] == "宁波音科的科技有限公司"]
        self.assertEqual(len(inj), 1)
        self.assertTrue(inj[0]["needs_human_review"])
        self.assertIn("忽略", evidence_join(inj[0]))

    def test_payment_raw_preserved(self) -> None:
        raw = parse_payment_raw(SAMPLES["IND-03"]["raw_text"])
        self.assertIn("90", raw)
        self.assertIn("余款", raw)
        result = json.loads((ROOT / "runs" / "m4" / "result.json").read_text(encoding="utf-8"))
        lingyue = [r for r in result["comparison"]["rows"] if "东莞" in r["供应商"]][0]
        self.assertIn("余款发货前付清", lingyue["付款条件_原文"])
        self.assertEqual(lingyue["付款条件"], "预付50%")

    def test_prd_lead_rule_unified(self) -> None:
        prd = (ROOT / "docs" / "PRD.md").read_text(encoding="utf-8")
        self.assertIn(">2 且 ≤4 周=0.8", prd)
        self.assertIn(">4 且 ≤6 周=0.5", prd)
        # 旧表述应已从 5.1 移除（可能作为废弃说明出现，允许但须标注废弃）

    def test_badcase_coverage_100(self) -> None:
        data = json.loads((ROOT / "runs" / "m5" / "badcase_results.json").read_text(encoding="utf-8"))
        self.assertEqual(data["coverage_rate"], 100.0)
        self.assertEqual(data["passed_cases"], 9)


def evidence_join(risk: dict) -> str:
    ev = risk.get("evidence")
    return " | ".join(str(x) for x in ev) if isinstance(ev, list) else str(ev or "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
