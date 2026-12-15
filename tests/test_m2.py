"""M2 本地测试：覆盖正常数据、缺失字段、异常格式、数据库读写与重复导入。

运行方式（在项目根目录）：
  python -m unittest discover -s tests -v

测试只使用 Python 标准库 unittest，不安装任何第三方依赖。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from procurement.models import Review  # noqa: E402
from procurement.parse_files import parse_file  # noqa: E402
from procurement.store import (  # noqa: E402
    connect,
    counts,
    load_review_from_db,
    save_document,
    save_issues,
    save_review,
    upsert_quote,
    upsert_requirement,
)
from procurement.validate import build_requirement, validate_quote  # noqa: E402


class TestM2(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.db_path = self.tmp_path / "test.db"
        self.conn = connect(self.db_path)

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def _parse(self, rel: str):
        return parse_file(ROOT / rel)

    # ---------- 1. 文件解析 ----------
    def test_parse_requirement_markdown(self) -> None:
        doc = self._parse("data/mock/采购需求_500无线蓝牙耳机.md")
        self.assertEqual(doc.doc_type, "requirement")
        self.assertEqual(doc.file_format, "markdown")
        self.assertEqual(doc.fields["采购编号"], "PR-2027-001")
        self.assertEqual(doc.fields["数量"], 500)
        self.assertEqual(doc.fields["预算上限"], 120000.0)
        self.assertEqual(doc.fields["交付截止"], "2027-09-30")
        self.assertEqual(doc.fields["型号规格"], "BT-553")
        self.assertTrue(doc.content_hash)

    def test_parse_quote_txt_with_missing_fields(self) -> None:
        doc = self._parse("data/eval/formats/quote_lingyue.txt")
        self.assertEqual(doc.doc_type, "quote")
        self.assertEqual(doc.file_format, "txt")
        self.assertEqual(doc.fields["供应商"], "东莞聆悦科技有限公司")
        self.assertEqual(doc.fields["单价"], 245.0)
        self.assertEqual(doc.fields["MOQ"], 500)
        self.assertFalse(doc.fields["RoHS"])
        self.assertFalse(doc.fields["ISO9001"])

    def test_parse_quote_eml(self) -> None:
        doc = self._parse("data/eval/formats/quote_shengda.eml")
        self.assertEqual(doc.file_format, "eml")
        self.assertEqual(doc.fields["供应商"], "深圳声达电子有限公司")
        self.assertEqual(doc.fields["单价"], 228.0)
        self.assertEqual(doc.fields["COO"], "中国内地")
        self.assertEqual(doc.fields["关税条款"], "无额外关税")

    def test_unsupported_format_raises(self) -> None:
        bad = self.tmp_path / "quote.csv"
        bad.write_text("供应商,单价\nA,1", encoding="utf-8")
        with self.assertRaises(ValueError):
            parse_file(bad)

    # ---------- 2. 基础校验与 MOQ 金额 ----------
    def test_validate_quotes_moq_and_eligibility(self) -> None:
        req_doc = self._parse("data/mock/采购需求_500无线蓝牙耳机.md")
        requirement = build_requirement(req_doc)
        self.assertEqual(requirement.物料, "无线蓝牙耳机")
        self.assertEqual(requirement.原产国要求, "中国内地")

        results = []
        for rel in [
            "data/mock/报价_深圳声达电子.md",
            "data/mock/报价_东莞聆悦科技.md",
            "data/mock/报价_宁波音科的.md",
        ]:
            results.append(validate_quote(self._parse(rel), requirement))

        shengda, lingyue, yingkedi = [r.quote for r in results]

        # 需求数量报价金额 = 单价 × 500
        self.assertEqual(shengda.需求数量报价金额, 114000.0)
        self.assertEqual(lingyue.需求数量报价金额, 122500.0)
        self.assertEqual(yingkedi.需求数量报价金额, 72500.0)

        # MOQ 超过需求时，实际最低采购金额与超量金额必须单独计算
        self.assertEqual(yingkedi.实际最低采购金额, 116000.0)
        self.assertEqual(yingkedi.超量数量, 300)
        self.assertEqual(yingkedi.超量金额, 43500.0)

        # 强制要求：只有深圳声达满足；替代料/资质不全者不得进入推荐排序
        self.assertTrue(shengda.推荐资格)
        self.assertFalse(lingyue.推荐资格)
        self.assertFalse(yingkedi.推荐资格)
        self.assertTrue(any(i.issue_type == "R-06" for i in results[2].issues))

    # ---------- 3. 数据库读写与重复导入 ----------
    def test_store_read_write_and_duplicate_import(self) -> None:
        doc = self._parse("data/mock/报价_深圳声达电子.md")
        first = save_document(self.conn, doc)
        second = save_document(self.conn, doc)
        self.assertIsNotNone(first)
        self.assertIsNone(second, "同一路径+同一哈希的文档应被识别为重复导入")

        req_doc = self._parse("data/mock/采购需求_500无线蓝牙耳机.md")
        req_doc_id = save_document(self.conn, req_doc)
        self.assertIsNotNone(req_doc_id)
        req = build_requirement(req_doc)
        upsert_requirement(self.conn, req, req_doc_id)

        result = validate_quote(doc, req)
        upsert_quote(self.conn, result.quote, first)
        save_issues(self.conn, result.issues)

        self.assertEqual(counts(self.conn)["documents"], 2)
        self.assertEqual(counts(self.conn)["requirements"], 1)
        self.assertEqual(counts(self.conn)["quotes"], 1)

        row = self.conn.execute("SELECT data_json FROM quotes WHERE id = ?", (result.quote.id,)).fetchone()
        self.assertEqual(json.loads(row["data_json"])["供应商"], "深圳声达电子有限公司")

    # ---------- 4. 人工审核双写 ----------
    def test_review_dual_write_json_and_sqlite(self) -> None:
        review = Review(
            report_id="RPT-2027-001",
            reviewer="采购专员",
            decision="approved",
            reason="仅深圳声达满足强制要求，建议进入人工谈判",
            reviewed_at="2027-06-06T10:00:00+08:00",
            risk_ids=["R-05", "R-09"],
        )
        json_path = self.tmp_path / "review.json"
        self.assertTrue(save_review(self.conn, review, json_path))

        json_data = json.loads(json_path.read_text(encoding="utf-8"))
        db_data = load_review_from_db(self.conn, "RPT-2027-001")
        self.assertEqual(json_data, db_data)
        self.assertEqual(db_data["reviewer"], "采购专员")
        self.assertEqual(counts(self.conn)["reviews"], 1)

        # 重复审核不应产生第二条记录
        self.assertFalse(save_review(self.conn, review, json_path))
        self.assertEqual(counts(self.conn)["reviews"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
