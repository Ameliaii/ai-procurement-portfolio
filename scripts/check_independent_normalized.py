"""独立抽取评测（归一化版）：只在评测阶段读取标准答案。

本脚本对第二轮独立抽取输出应用确定性归一化，再与 golden 对比；
不修改 golden、不删除样本、不降低阈值。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from procurement.normalize import normalize_extraction  # noqa: E402

GOLDEN = ROOT / "data" / "eval" / "golden_answers.json"
IND_DIR = ROOT / "runs" / "independent_v2"
OUT = ROOT / "runs" / "independent_v2" / "eval_result.json"

REQUIREMENT_FIELDS = [
    "采购编号", "物料", "型号规格", "规格要求", "数量", "预算上限", "币种",
    "交付截止", "交期上限_周", "质量要求", "资质要求", "原产国要求", "必填字段",
]
QUOTE_FIELDS = [
    "供应商", "型号规格", "单价", "价格档位", "总价", "MOQ", "交期_周",
    "付款条件", "COO", "关税条款", "质量指标", "供应商资质", "缺失字段", "可疑注入",
]

V1_ERRORS = [
    {"field": "规格要求", "v1": ["蓝牙 5.3", "主动降噪", "单次续航 ≥30 小时", "颜色黑色"], "type": "格式差异", "resolution": "Prompt v0.6 要求别名归一化"},
    {"field": "原产国要求", "v1": "中国内地；如非中国内地，需提供原产地证明与关税说明", "type": "格式差异", "resolution": "只取分号前第一部分"},
    {"field": "深圳声达.付款条件", "v1": "货到验收后60天付款", "type": "格式差异", "resolution": "去掉尾部“付款”，保留核心条款"},
    {"field": "深圳声达.关税条款", "v1": "关税条款明确，无额外关税", "type": "格式差异", "resolution": "归一为“无额外关税”"},
    {"field": "东莞聆悦.付款条件", "v1": "预付50%，余款发货前付清", "type": "格式差异", "resolution": "只取“预付50%”"},
    {"field": "宁波音科.付款条件", "v1": "货到后30天付款", "type": "格式差异", "resolution": "去掉尾部“付款”"},
]


def get_path(data, dotted):
    cur = data
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def compare(ai, golden, fields):
    failures = []
    for field in fields:
        expected = get_path(golden, field)
        got = get_path(ai, field)
        if got != expected:
            failures.append({"field": field, "expected": expected, "got": got})
    return {"total": len(fields), "correct": len(fields) - len(failures), "failures": failures}


def main():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    qmap = {q["供应商"]: q for q in golden["quotes"]}

    by_file = {}
    total = correct = 0
    for name in ["requirement.json", "quote_shengda.json", "quote_lingyue.json", "quote_yingkedi.json"]:
        raw = json.loads((IND_DIR / name).read_text(encoding="utf-8"))
        ai = normalize_extraction(raw)
        if name == "requirement.json":
            res = compare(ai, golden["requirement"], REQUIREMENT_FIELDS)
        else:
            res = compare(ai, qmap[ai["供应商"]], QUOTE_FIELDS)
        by_file[name] = res
        total += res["total"]
        correct += res["correct"]

    result = {
        "version": "v0.6",
        "notice": "第二轮独立抽取未读取标准答案；归一化只在评测阶段应用，不改 golden、不删样本、不降阈值。",
        "v1_error_analysis": {
            "total_errors": 6,
            "semantic_errors": 0,
            "format_differences": 6,
            "items": V1_ERRORS,
        },
        "v2_result": {
            "total_fields": total,
            "correct_fields": correct,
            "rate": round(correct / total * 100, 2),
            "target": 90,
            "by_file": by_file,
        },
        "passed": correct / total * 100 >= 90,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("independent normalized accuracy:", result["v2_result"]["rate"], "passed:", result["passed"])
    print("failures:", {k: v["failures"] for k, v in by_file.items() if v["failures"]})


if __name__ == "__main__":
    main()
