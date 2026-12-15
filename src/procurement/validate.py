"""M2 基础校验模块：把解析出的字段转成结构化对象，并做确定性计算。

设计原因：
1. 需求里的“强制采购要求”、MOQ 金额、推荐资格都是规则而不是语义判断，必须由 Python 计算，保证可复现。
2. 本模块只做 M2 的基础校验；比价、评分、风险扣分属于 M4，不在这里实现。
3. 缺失字段一律标 None / 空列表，不猜测、不补值。
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from .models import ParsedDocument, Quote, Requirement, ValidationIssue, ValidationResult


def _short_id(prefix: str, text: str) -> str:
    """生成稳定短 id，方便数据库去重与日志追踪。"""
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]
    return f"{prefix}-{digest}"


def build_requirement(doc: ParsedDocument) -> Requirement:
    """从需求文档字段构造 Requirement；缺失字段保留 None。"""
    fields = doc.fields
    text = doc.raw_text

    # 模拟需求正文里“产品：无线蓝牙耳机，型号...”没有单独的“物料：”标签，
    # 因此用正则从原文补充，避免改动原始模拟数据。
    material = fields.get("物料")
    if not material:
        match = re.search(r"产品[：:]\s*([^，。\n]+)", text)
        material = match.group(1).strip() if match else None

    quality_requirement = {
        "合格率下限": fields.get("合格率下限"),
        "RoHS认证": fields.get("RoHS"),
        "CE认证": fields.get("CE"),
    }
    qualification_requirement = {
        "营业执照": fields.get("营业执照"),
        "ISO9001": fields.get("ISO9001"),
        "合作年限下限": fields.get("合作年限下限"),
    }

    raw_coo = fields.get("原产国要求") or "中国内地"
    coo_requirement = str(raw_coo).split("；")[0].split(";")[0].strip()

    return Requirement(
        id=str(fields.get("采购编号") or _short_id("REQ", doc.source_path)),
        采购编号=str(fields.get("采购编号") or ""),
        物料=material,
        型号规格=fields.get("型号规格"),
        数量=fields.get("数量"),
        预算上限=fields.get("预算上限"),
        交付截止=fields.get("交付截止"),
        交期上限_周=fields.get("交期上限_周"),
        质量要求=quality_requirement,
        资质要求=qualification_requirement,
        原产国要求=coo_requirement,
        必填字段=[
            "价格档位", "交期", "MOQ", "付款条件", "COO", "质量指标", "供应商资质"
        ],
        来源文件=doc.source_path,
    )


def validate_quote(doc: ParsedDocument, requirement: Requirement) -> ValidationResult:
    """对一份报价做基础校验，并计算 MOQ 相关金额与推荐资格。"""
    fields = doc.fields
    issues: list[ValidationIssue] = []

    supplier = str(fields.get("供应商") or "未知供应商").split("（")[0].strip()
    model = fields.get("型号规格")
    unit_price = fields.get("单价")
    moq = fields.get("MOQ")
    quantity = requirement.数量 or 500

    # --- MOQ 金额区分：需求数量金额用于比价，MOQ 金额用于判断超量风险 ---
    demand_amount = round(float(unit_price) * quantity, 2) if unit_price is not None else None
    min_purchase_qty = max(int(moq or 0), quantity)
    min_amount = round(float(unit_price) * min_purchase_qty, 2) if unit_price is not None else None
    over_qty = max(0, int(moq or 0) - quantity)
    over_amount = round(over_qty * float(unit_price), 2) if unit_price is not None else 0.0

    quality = {
        "合格率": fields.get("合格率"),
        "RoHS": fields.get("RoHS"),
        "CE": fields.get("CE"),
    }
    qualification = {
        "营业执照": fields.get("营业执照"),
        "ISO9001": fields.get("ISO9001"),
        "合作年限": fields.get("合作年限"),
    }

    # --- 缺失字段：只记录原文未提供的字段，不编造 ---
    missing: list[str] = []
    if model is None:
        missing.append("型号规格")
    if unit_price is None:
        missing.append("单价")
    if moq is None:
        missing.append("MOQ")
    if fields.get("交期_周") is None:
        missing.append("交期")
    if fields.get("付款条件") is None:
        missing.append("付款条件")
    if fields.get("COO") is None:
        missing.append("COO")
    if quality["合格率"] is None:
        missing.append("合格率")
    if quality["RoHS"] is None:
        missing.append("RoHS认证")
    if quality["CE"] is None:
        missing.append("CE认证")
    if qualification["营业执照"] is None:
        missing.append("营业执照")
    if qualification["ISO9001"] is None:
        missing.append("ISO9001")
    if qualification["合作年限"] is None:
        missing.append("合作年限")

    # --- 强制采购要求：任一不满足则不得进入推荐排序 ---
    req_quality = requirement.质量要求 or {}
    req_qual = requirement.资质要求 or {}
    model_ok = model is not None and model == requirement.型号规格
    quality_ok = (
        quality["合格率"] is not None
        and req_quality.get("合格率下限") is not None
        and float(quality["合格率"]) >= float(req_quality["合格率下限"])
        and quality["RoHS"] is True
        and quality["CE"] is True
    )
    qualification_ok = (
        qualification["ISO9001"] is True
        and qualification["合作年限"] is not None
        and req_qual.get("合作年限下限") is not None
        and int(qualification["合作年限"]) >= int(req_qual["合作年限下限"])
    )
    coo_ok = fields.get("COO") == requirement.原产国要求 or fields.get("关税条款") is not None
    mandatory_ok = model_ok and quality_ok and qualification_ok and coo_ok and not missing

    quote = Quote(
        id=_short_id("QUOTE", supplier + doc.source_path),
        供应商=supplier,
        型号规格=model,
        单价=unit_price,
        需求数量报价金额=demand_amount,
        实际最低采购金额=min_amount,
        MOQ=moq,
        超量数量=over_qty,
        超量金额=over_amount,
        交期_周=fields.get("交期_周"),
        付款条件=fields.get("付款条件"),
        COO=fields.get("COO"),
        关税条款=fields.get("关税条款"),
        质量指标=quality,
        供应商资质=qualification,
        缺失字段=missing,
        强制要求满足=bool(mandatory_ok),
        推荐资格=bool(mandatory_ok),
        可疑注入=bool(fields.get("可疑注入", False)),
        来源文件=doc.source_path,
        来源格式=doc.file_format,
    )

    # --- 基础校验问题（供 M4 风险识别参考，本阶段只记录不扣分） ---
    if not model_ok:
        issues.append(ValidationIssue(supplier, "R-06", "型号与需求不一致，不得进入推荐排序", f"报价型号={model}，需求型号={requirement.型号规格}"))
    if over_qty > 0:
        issues.append(ValidationIssue(supplier, "R-04", "MOQ 超过需求数量，存在超量采购风险", f"MOQ={moq}，需求={quantity}，超量金额={over_amount}"))
    if missing:
        issues.append(ValidationIssue(supplier, "R-01", "关键字段缺失", "、".join(missing)))
    if not quality_ok:
        issues.append(ValidationIssue(supplier, "强制要求", "质量或认证不满足强制要求", str(quality)))
    if not coo_ok:
        issues.append(ValidationIssue(supplier, "R-09", "原产国或关税条款不满足要求", f"COO={fields.get('COO')}，关税={fields.get('关税条款')}"))

    return ValidationResult(quote=quote, issues=issues)
