"""M3 Python 校验：读取 AI 输出的 JSON，用 M2 的确定性规则补齐计算字段。

设计原因：
AI 只负责语义抽取，输出中把需求数量报价金额、MOQ 金额、推荐资格留空；
这些字段必须由 Python 按规则计算，保证可复现。本脚本把结果写入 runs/validation/。
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from procurement.models import ParsedDocument  # noqa: E402
from procurement.validate import build_requirement, validate_quote  # noqa: E402


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def flatten_ai_requirement(data: dict) -> dict:
    """把 AI 需求的嵌套质量/资质要求摊平，供 M2 build_requirement 使用。"""
    flat = dict(data)
    quality = data.get("质量要求") or {}
    qualification = data.get("资质要求") or {}
    flat["合格率下限"] = quality.get("合格率下限")
    flat["RoHS"] = quality.get("RoHS认证")
    flat["CE"] = quality.get("CE认证")
    flat["营业执照"] = qualification.get("营业执照")
    flat["ISO9001"] = qualification.get("ISO9001")
    flat["合作年限下限"] = qualification.get("合作年限下限")
    return flat


def flatten_ai_quote(data: dict) -> dict:
    """把 AI 的嵌套质量/资质对象摊平成 M2 validate.py 期望的字段。"""
    flat = dict(data)
    # AI 输出把单价放在价格档位里；M2 校验期望顶层单价，这里做一次派生。
    tiers = data.get("价格档位") or []
    if flat.get("单价") is None and tiers:
        flat["单价"] = tiers[0].get("单价")
    quality = data.get("质量指标") or {}
    qualification = data.get("供应商资质") or {}
    flat["合格率"] = quality.get("合格率")
    flat["RoHS"] = quality.get("RoHS")
    flat["CE"] = quality.get("CE")
    flat["营业执照"] = qualification.get("营业执照")
    flat["ISO9001"] = qualification.get("ISO9001")
    flat["合作年限"] = qualification.get("合作年限")
    return flat


def make_doc(fields: dict, source: Path, doc_type: str) -> ParsedDocument:
    raw = source.read_bytes()
    return ParsedDocument(
        source_path=str(source),
        file_format="markdown",
        doc_type=doc_type,
        fields=fields,
        raw_text=raw.decode("utf-8", errors="replace"),
        content_hash=hashlib.sha256(raw).hexdigest(),
    )


def main() -> None:
    ai_dir = ROOT / "runs" / "ai_json"
    out_dir = ROOT / "runs" / "validation"
    out_dir.mkdir(parents=True, exist_ok=True)

    req_fields = load_json(ai_dir / "requirement.json")
    req_source = ROOT / "data" / "mock" / "采购需求_500无线蓝牙耳机.md"
    requirement = build_requirement(make_doc(flatten_ai_requirement(req_fields), req_source, "requirement"))
    (out_dir / "requirement.json").write_text(
        json.dumps(requirement.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )

    quote_sources = {
        "quote_shengda.json": ROOT / "data" / "mock" / "报价_深圳声达电子.md",
        "quote_lingyue.json": ROOT / "data" / "mock" / "报价_东莞聆悦科技.md",
        "quote_yingkedi.json": ROOT / "data" / "mock" / "报价_宁波音科的.md",
    }
    for name, source in quote_sources.items():
        fields = flatten_ai_quote(load_json(ai_dir / name))
        result = validate_quote(make_doc(fields, source, "quote"), requirement)
        out = {
            "source_ai_json": f"runs/ai_json/{name}",
            "quote": result.quote.to_dict(),
            "issues": [issue.to_dict() for issue in result.issues],
            "note": "AI 输出中的计算字段为 null；本文件由 Python 确定性规则填充。",
        }
        (out_dir / name).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"validated {name}: eligible={result.quote.推荐资格}, over_amount={result.quote.超量金额}")


if __name__ == "__main__":
    main()
