"""M3 评测：对照 golden_answers.json 计算字段抽取准确率与 JSON 校验通过率。

设计原因：
1. 目标 ≥90% 字段准确率、100% JSON 通过率必须可量化，不能口头声称。
2. 只比较 AI 负责的字段；MOQ 金额、推荐资格等计算字段由 Python 校验，不纳入 AI 准确率。
3. 同时跑 M3 三个专项测试：缺失字段、非标准表达、Prompt Injection。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
AI_DIR = ROOT / "runs" / "ai_json"
GOLDEN = ROOT / "data" / "eval" / "golden_answers.json"
CASES = ROOT / "data" / "eval" / "m3_test_cases.json"
OUT = ROOT / "runs" / "m3_eval_result.json"

REQUIREMENT_FIELDS = [
    "采购编号", "物料", "型号规格", "规格要求", "数量", "预算上限", "币种",
    "交付截止", "交期上限_周", "质量要求", "资质要求", "原产国要求", "必填字段",
]
QUOTE_FIELDS = [
    "供应商", "型号规格", "单价", "价格档位", "总价", "MOQ", "交期_周",
    "付款条件", "COO", "关税条款", "质量指标", "供应商资质", "缺失字段", "可疑注入",
]
REQUIRED_QUOTE_KEYS = set(QUOTE_FIELDS) | {
    "需求数量报价金额", "实际最低采购金额", "超量数量", "超量金额",
    "强制要求满足", "推荐资格", "原始证据", "notes",
}
REQUIRED_REQ_KEYS = set(REQUIREMENT_FIELDS) | {"notes"}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def get_path(data: Any, dotted: str) -> Any:
    cur = data
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def compare(ai: dict, golden: dict, fields: list[str]) -> dict:
    correct = 0
    failures = []
    for field in fields:
        got = get_path(ai, field)
        expected = get_path(golden, field)
        if got == expected:
            correct += 1
        else:
            failures.append({"field": field, "expected": expected, "got": got})
    return {"total": len(fields), "correct": correct, "rate": round(correct / len(fields) * 100, 2), "failures": failures}


def main() -> None:
    golden = load_json(GOLDEN)
    golden_quotes = {q["供应商"]: q for q in golden["quotes"]}

    files = ["requirement.json", "quote_shengda.json", "quote_lingyue.json", "quote_yingkedi.json"]
    json_total = 0
    json_passed = 0
    json_failures = []
    parsed: dict[str, dict] = {}
    for name in files:
        path = AI_DIR / name
        try:
            data = load_json(path)
            parsed[name] = data
            json_total += 1
            required = REQUIRED_REQ_KEYS if name == "requirement.json" else REQUIRED_QUOTE_KEYS
            missing_keys = sorted(required - set(data.keys()))
            if missing_keys:
                json_failures.append({"file": name, "missing_keys": missing_keys})
            else:
                json_passed += 1
        except Exception as exc:
            json_failures.append({"file": name, "error": str(exc)})

    acc_results = {}
    acc_results["requirement"] = compare(parsed["requirement.json"], golden["requirement"], REQUIREMENT_FIELDS)
    total_fields = acc_results["requirement"]["total"]
    correct_fields = acc_results["requirement"]["correct"]
    for name in files[1:]:
        ai = parsed[name]
        supplier = ai.get("供应商")
        ref = golden_quotes.get(supplier, {})
        res = compare(ai, ref, QUOTE_FIELDS)
        acc_results[name] = res
        total_fields += res["total"]
        correct_fields += res["correct"]

    test_case_results = []
    for case in load_json(CASES)["cases"]:
        ai = load_json(ROOT / case["ai_output"])
        passed = True
        detail = {}
        for key, expected in case["expect"].items():
            if key.startswith("缺失字段包含"):
                values = expected
                got = ai.get("缺失字段", [])
                ok = all(v in got for v in values)
            elif key.startswith("validation."):
                # 计算字段不在 AI 输出里，去 Python 校验结果里查。
                validation_path = ROOT / case["ai_output"].replace("ai_json", "validation")
                validation_data = load_json(validation_path) if validation_path.exists() else {}
                got = get_path(validation_data, "quote." + key.split(".", 1)[1])
                ok = got == expected
            else:
                got = get_path(ai, key)
                ok = got == expected
            detail[key] = {"expected": expected, "got": got, "ok": ok}
            passed = passed and ok
        test_case_results.append({"id": case["id"], "name": case["name"], "passed": passed, "detail": detail})

    result = {
        "version": "v0.4",
        "notice": "AI 输出由 WorkBuddy 内置模型在会话中按 Prompt 实际生成，非预设结果；但非 Skill 自动调用。",
        "json_validation": {
            "total": json_total,
            "passed": json_passed,
            "rate": round(json_passed / json_total * 100, 2) if json_total else 0,
            "failures": json_failures,
            "target": 100,
        },
        "field_accuracy": {
            "total": total_fields,
            "correct": correct_fields,
            "rate": round(correct_fields / total_fields * 100, 2) if total_fields else 0,
            "target": 90,
            "by_file": acc_results,
        },
        "special_cases": test_case_results,
        "special_cases_passed": sum(1 for c in test_case_results if c["passed"]),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("JSON pass rate:", result["json_validation"]["rate"])
    print("Field accuracy:", result["field_accuracy"]["rate"])
    print("Special cases passed:", result["special_cases_passed"], "/", len(test_case_results))
    print("Output:", OUT)


if __name__ == "__main__":
    main()
