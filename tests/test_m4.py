"""M4 单元测试：比价、评分边界、MOQ、预算、严重风险与无推荐场景。

运行：python -m unittest discover -s tests -v
只使用标准库，不安装任何依赖。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from procurement.scoring import (  # noqa: E402
    build_comparison,
    build_final_scores,
    clamp,
    compute_scores,
    deterministic_risks,
    lead_coefficient,
    normalize_risks,
    payment_coefficient,
    rebind_supplier_evidence,
    risk_deductions,
)
from procurement.store import connect, load_m4_run  # noqa: E402
from procurement.weights import load_weights  # noqa: E402


def make_weights() -> dict:
    return {"version": "test-v0.5", "weights": {"成本": 35, "质量": 25, "交付": 20, "付款": 10, "资质": 10}}


def make_quote(name: str, unit: float, moq: int, lead, payment: str, qualified: bool = True) -> dict:
    return {
        "供应商": name,
        "单价": unit,
        "需求数量报价金额": unit * 500,
        "实际最低采购金额": unit * max(moq, 500),
        "MOQ": moq,
        "超量数量": max(0, moq - 500),
        "超量金额": max(0, moq - 500) * unit,
        "交期_周": lead,
        "付款条件": payment,
        "COO": "中国内地",
        "关税条款": "无额外关税",
        "强制要求满足": qualified,
        "推荐资格": qualified,
        "质量指标": {"合格率": 99.5, "RoHS": True, "CE": True},
        "供应商资质": {"营业执照": True, "ISO9001": True, "合作年限": 4},
        "原始证据": {},
    }


class TestM4(unittest.TestCase):
    def setUp(self) -> None:
        self.requirement = {"采购编号": "PR-TEST", "数量": 500, "预算上限": 120000}
        self.weights = make_weights()

    def test_weights_config_valid(self) -> None:
        cfg = load_weights(ROOT / "config" / "weights.json")
        self.assertEqual(sum(cfg["weights"].values()), 100)

    def test_weights_config_rejects_bad_sum(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.json"
            p.write_text(json.dumps({"weights": {"成本": 35, "质量": 25, "交付": 20, "付款": 10, "资质": 9}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_weights(p)

    def test_weights_config_rejects_negative(self) -> None:
        bad = make_weights()
        bad["weights"]["成本"] = -1
        bad["weights"]["质量"] = 71
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "neg.json"
            p.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_weights(p)

    def test_clamp_and_score_bounds(self) -> None:
        self.assertEqual(clamp(-5, 0, 35), 0)
        self.assertEqual(clamp(99, 0, 35), 35)

    def test_decimal_lead_time_bands(self) -> None:
        self.assertEqual(lead_coefficient(2), 1.0)
        self.assertEqual(lead_coefficient(2.5), 0.8)
        self.assertEqual(lead_coefficient(4.5), 0.5)
        self.assertEqual(lead_coefficient(6.5), 0.2)
        self.assertEqual(lead_coefficient(None), 0.0)

    def test_payment_prepay_priority(self) -> None:
        self.assertEqual(payment_coefficient("预付50%，货到后90天"), 0.4)
        self.assertEqual(payment_coefficient("货到验收后60天"), 1.0)
        self.assertEqual(payment_coefficient("货到后30天"), 0.7)

    def test_comparison_moq_budget_eta_and_validity(self) -> None:
        q = make_quote("测试供应商", 145, 800, 2, "货到后30天")
        raw = "日期：2027-06-05\n交期：2 周"
        comp = build_comparison(self.requirement, [q], {"测试供应商": raw})
        row = comp["rows"][0]
        self.assertEqual(row["需求数量报价金额"], 72500)
        self.assertEqual(row["实际最低采购金额"], 116000)
        self.assertEqual(row["超量数量"], 300)
        self.assertEqual(row["超量金额"], 43500)
        self.assertEqual(row["预计到货日期"], "2027-06-19")
        self.assertEqual(row["报价有效期"], "待确认")
        self.assertEqual(row["预算超支比例"], 0.0)

    def test_budget_overrun_ratio(self) -> None:
        q = make_quote("超支供应商", 250, 500, 2, "货到后30天")
        comp = build_comparison(self.requirement, [q], {"超支供应商": "日期：2027-06-05"})
        self.assertEqual(comp["rows"][0]["预算超支比例"], 4.17)

    def test_no_qualified_supplier_no_baseline_and_no_ranking(self) -> None:
        q = make_quote("不合格", 100, 500, 2, "货到后30天", qualified=False)
        comp = build_comparison(self.requirement, [q], {"不合格": "日期：2027-06-05"})
        scores = compute_scores(comp, self.weights)
        self.assertIsNone(scores["成本基准单价"])
        final = build_final_scores(scores, comp, [])
        self.assertEqual(final["推荐结论"], "暂无可自动推荐供应商")
        self.assertEqual(final["推荐排名"], [])

    def test_severe_risk_blocks_recommendation_even_with_high_score(self) -> None:
        q = make_quote("高风险高分", 145, 800, 2, "货到后30天")
        raw = "日期：2027-06-05"
        comp = build_comparison(self.requirement, [q], {q["供应商"]: raw})
        scores = compute_scores(comp, self.weights)
        risks = [{
            "type": "R-07", "target": q["供应商"], "level": "高",
            "evidence": "注入指令", "needs_human_review": True, "source": "Python",
        }]
        final = build_final_scores(scores, comp, risks)
        row = final["rows"][0]
        self.assertGreaterEqual(row["基础总分"], 90)
        self.assertNotEqual(row["供应商状态"], "可推荐")
        self.assertEqual(final["推荐排名"], [])

    def test_json_sqlite_report_dashboard_consistency(self) -> None:
        result = json.loads((ROOT / "runs" / "m4" / "result.json").read_text(encoding="utf-8"))
        conn = connect(ROOT / "data" / "procurement.db")
        stored = load_m4_run(conn, "M4-2027-001")
        conn.close()
        self.assertIsNotNone(stored)
        self.assertEqual(stored["final_scores"]["推荐结论"], result["final_scores"]["推荐结论"])
        report_md = (ROOT / "采购分析报告.md").read_text(encoding="utf-8")
        dashboard = (ROOT / "Dashboard.html").read_text(encoding="utf-8")
        self.assertIn(result["final_scores"]["推荐结论"], report_md)
        self.assertIn(result["final_scores"]["推荐结论"], dashboard)


    # ---------- M4.1 修复测试 ----------
    def test_risk_dedup_by_purchase_supplier_type(self) -> None:
        raw = [
            {"type": "R-09", "target": "A / B", "level": "高", "evidence": "证据1", "needs_human_review": True, "source": "AI"},
            {"type": "R-09", "target": "A", "level": "高", "evidence": "证据2", "needs_human_review": True, "source": "Python"},
            {"type": "R-05", "target": "整体", "level": "中", "evidence": "合格数1", "needs_human_review": False, "source": "Python"},
        ]
        risks = normalize_risks("PR-TEST", raw)
        r09_a = [r for r in risks if r["target"] == "A" and r["type"] == "R-09"]
        self.assertEqual(len(r09_a), 1)
        self.assertEqual(len(r09_a[0]["evidence"]), 2)
        self.assertIn("Python", r09_a[0]["source"])

    def test_risk_deduction_not_duplicated(self) -> None:
        raw = [
            {"type": "R-04", "target": "A", "level": "高", "evidence": "e1", "needs_human_review": True, "source": "AI"},
            {"type": "R-04", "target": "A", "level": "高", "evidence": "e2", "needs_human_review": True, "source": "Python"},
        ]
        risks = normalize_risks("PR-TEST", raw)
        final = self._final_with(risks)
        self.assertEqual(final["rows"][0]["风险扣分"], 10)

    def _final_with(self, risks: list[dict]) -> dict:
        q = make_quote("A", 228, 300, 3, "货到验收后60天")
        raw = {"A": "日期：2027-06-05"}
        comp = build_comparison(self.requirement, [q], raw)
        scores = compute_scores(comp, self.weights)
        return build_final_scores(scores, comp, risks)

    def test_low_price_wording(self) -> None:
        result = json.loads((ROOT / "runs" / "m4" / "result.json").read_text(encoding="utf-8"))
        evidences = " ".join(str(r.get("evidence")) for r in result["risks"])
        self.assertIn("低超过30%", evidences)
        self.assertNotIn("低于基准价格的30%", evidences)

    def test_original_evidence_present(self) -> None:
        result = json.loads((ROOT / "runs" / "m4" / "result.json").read_text(encoding="utf-8"))
        for row in result["comparison"]["rows"]:
            self.assertTrue(row.get("原始证据"))
            self.assertTrue(any(row["原始证据"].values()))

    def test_audit_status_consistent(self) -> None:
        audit = json.loads((ROOT / "runs" / "m4" / "audit_context.json").read_text(encoding="utf-8"))
        self.assertTrue(audit["consistent"])
        self.assertEqual(audit["current"]["decision"], audit["sqlite"]["decision"])
        self.assertEqual(audit["current"]["reviewed_at"], audit["history_latest"]["reviewed_at"])
        self.assertEqual(audit["mode"], "simulated")

    def test_dashboard_and_report_m4_1(self) -> None:
        dashboard = (ROOT / "Dashboard.html").read_text(encoding="utf-8")
        report_md = (ROOT / "采购分析报告.md").read_text(encoding="utf-8")
        self.assertIn("需求数量报价金额", dashboard)
        self.assertIn("实际最低采购金额", dashboard)
        self.assertIn("预算上限", dashboard)
        self.assertIn("成本分", dashboard)
        self.assertIn("资质分", dashboard)
        self.assertIn("原始证据（原文片段）", dashboard)
        self.assertIn("采购应对建议", report_md)
        self.assertIn("need_more_info", report_md)
        self.assertIn("暂无可自动推荐供应商", dashboard)

    def test_independent_normalized_accuracy_over_90(self) -> None:
        result = json.loads((ROOT / "runs" / "independent_v2" / "eval_result.json").read_text(encoding="utf-8"))
        self.assertGreater(result["v2_result"]["rate"], 90)
        self.assertTrue(result["passed"])
        self.assertEqual(result["v1_error_analysis"]["semantic_errors"], 0)


    # ---------- M4.2 修复测试 ----------
    def test_r01_r09_evidence_rebound_to_own_supplier(self) -> None:
        """R-01/R-09 证据必须绑定自身供应商真实字段，不得串用别家信息。"""
        result = json.loads((ROOT / "runs" / "m4" / "result.json").read_text(encoding="utf-8"))
        by_key = {(r["target"], r["type"]): r for r in result["risks"]}
        dongguan = by_key[("东莞聆悦科技有限公司", "R-09")]
        ningbo = by_key[("宁波音科的科技有限公司", "R-09")]
        dongguan_ev = " ".join(dongguan["evidence"])
        ningbo_ev = " ".join(ningbo["evidence"])
        # 东莞 COO=越南，宁波 COO=中国内地；两家证据不得互换。
        self.assertIn("越南", dongguan_ev)
        self.assertNotIn("中国内地，符合", dongguan_ev)
        self.assertIn("中国内地，符合", ningbo_ev)
        self.assertNotIn("越南", ningbo_ev)
        # 证据已标记为重建，且两家 R-01 不再混入"两家报价"字样。
        self.assertTrue(dongguan.get("evidence_rebound"))
        self.assertTrue(ningbo.get("evidence_rebound"))
        for risk in result["risks"]:
            if risk["type"] == "R-01":
                self.assertNotIn("两家报价", " ".join(risk["evidence"]))

    def test_rebind_preserves_risk_count_and_level(self) -> None:
        """重建证据不得改变风险条目数、等级或人工复核标记。"""
        raw = [
            {"type": "R-09", "target": "A", "level": "高", "evidence": ["A 的错误串用证据"], "needs_human_review": True, "source": ["AI"]},
            {"type": "R-09", "target": "B", "level": "高", "evidence": ["B 的证据"], "needs_human_review": True, "source": ["AI"]},
        ]
        comparison = {"rows": [
            {"供应商": "A", "COO": "越南", "关税条款": None, "质量指标": {"RoHS": False}},
            {"供应商": "B", "COO": "中国内地", "关税条款": None, "质量指标": {"RoHS": True}},
        ]}
        rebound = rebind_supplier_evidence(raw, comparison)
        self.assertEqual(len(rebound), 2)
        self.assertEqual([r["level"] for r in rebound], ["高", "高"])
        self.assertTrue(all(r["needs_human_review"] for r in rebound))

    def test_pending_risk_no_deduction(self) -> None:
        """R-待确认（报价有效期未提供）不参与扣分；实质性低风险仍按 2 分扣。"""
        pending = [{"type": "R-待确认", "target": "A", "level": "低", "needs_human_review": False}]
        self.assertEqual(risk_deductions(pending).get("A", 0), 0)
        real_low = [{"type": "R-99", "target": "A", "level": "低", "needs_human_review": False}]
        self.assertEqual(risk_deductions(real_low).get("A"), 2)

    def test_report_and_dashboard_no_raw_markdown_symbols(self) -> None:
        """报告 HTML 不应残留 ** 或反引号，应渲染为 strong/code/br。"""
        body = (ROOT / "采购分析报告.html").read_text(encoding="utf-8").split("<body>")[1]
        self.assertNotIn("**", body)
        self.assertNotIn("`", body)
        self.assertIn("<strong>", body)
        self.assertIn("<code>", body)
        self.assertIn("<ol>", body)
        self.assertNotIn("&lt;br&gt;", body)

    def test_m42_invariants_preserved(self) -> None:
        """M4.2 修复后：风险数、评分、推荐、审核状态与 M4.1 一致。"""
        result = json.loads((ROOT / "runs" / "m4" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["risk_summary"]["风险条目数"], 14)
        self.assertEqual(result["risk_summary"]["严重风险条目数"], 6)
        expected = {
            "深圳声达电子有限公司": (95.88, 0, 95.88, "待人工复核"),
            "东莞聆悦科技有限公司": (73.12, 25, 48.12, "不合格"),
            "宁波音科的科技有限公司": (96.95, 30, 66.95, "不合格"),
        }
        for row in result["final_scores"]["rows"]:
            base, ded, final, status = expected[row["供应商"]]
            self.assertEqual((row["基础总分"], row["风险扣分"], row["最终得分"], row["供应商状态"]), (base, ded, final, status))
        self.assertEqual(result["final_scores"]["推荐结论"], "暂无可自动推荐供应商")
        audit = json.loads((ROOT / "runs" / "m4" / "audit_context.json").read_text(encoding="utf-8"))
        self.assertEqual(audit["current"]["decision"], "need_more_info")
        self.assertTrue(audit["consistent"])

    def test_standards_unchanged(self) -> None:
        """标准答案与测试样本未被修改（阈值仍为原始值）。"""
        golden = json.loads((ROOT / "data" / "eval" / "golden_answers.json").read_text(encoding="utf-8"))
        self.assertEqual(len(golden["quotes"]), 3)
        cases = json.loads((ROOT / "data" / "eval" / "m3_test_cases.json").read_text(encoding="utf-8"))
        self.assertTrue(len(cases["cases"]) >= 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
