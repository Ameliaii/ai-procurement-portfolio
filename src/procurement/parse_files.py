"""M2 文件解析模块：兼容 Markdown、TXT 和 EML 三种格式。

设计原因：
1. 项目要求保留原始采购数据与来源信息，所以解析结果里保留 raw_text / content_hash / source_path。
2. 不引入第三方库：Markdown/TXT 用标准库读取，EML 用 email.parser 解析。
3. 解析只做“把文本变成字段”，不做业务判断；MOQ 金额、推荐资格等在 validate.py 里用确定性规则计算。
"""

from __future__ import annotations

import hashlib
import re
from email import policy
from email.parser import BytesParser
from pathlib import Path
from typing import Any

from .models import ParsedDocument

SUPPORTED_SUFFIXES = {".md": "markdown", ".txt": "txt", ".eml": "eml"}


def parse_file(path: str | Path) -> ParsedDocument:
    """按文件后缀解析为 ParsedDocument；不支持的后缀抛 ValueError。"""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"不支持的文件格式：{suffix or '(无后缀)'}，仅支持 .md / .txt / .eml")

    raw = p.read_bytes()
    if suffix == ".eml":
        text = _parse_eml_text(raw)
    else:
        # 用 errors='replace' 避免异常编码直接中断；原始 bytes 仍保留哈希中。
        text = raw.decode("utf-8", errors="replace")

    fields = extract_fields(text)
    doc_type = detect_doc_type(fields, text)
    return ParsedDocument(
        source_path=str(p),
        file_format=SUPPORTED_SUFFIXES[suffix],
        doc_type=doc_type,
        fields=fields,
        raw_text=text,
        content_hash=hashlib.sha256(raw).hexdigest(),
    )


def _parse_eml_text(raw: bytes) -> str:
    """把 EML 的邮件头与正文拼成统一文本，便于复用同一套字段提取规则。"""
    message = BytesParser(policy=policy.default).parsebytes(raw)
    subject = str(message.get("Subject") or "").strip()
    sender = str(message.get("From") or "").strip()
    date = str(message.get("Date") or "").strip()

    body = ""
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_type() == "text/plain":
                body = str(part.get_content())
                break
        if not body:
            for part in message.walk():
                if part.get_content_type() == "text/html":
                    body = str(part.get_content())
                    break
    else:
        body = str(message.get_content())

    return f"邮件主题：{subject}\n发件人：{sender}\n日期：{date}\n\n{body}"


def _clean_key(key: str) -> str:
    """统一键名：去空格、去星号、去列表符号。"""
    return key.replace("*", "").replace(" ", "").replace("\u3000", "").strip()


def _clean_value(value: str) -> str:
    """统一值：去 Markdown 加粗符号与首尾空白。"""
    return value.replace("**", "").strip()


def _to_int(value: str | None) -> int | None:
    if value is None:
        return None
    m = re.search(r"\d+", value.replace(",", ""))
    return int(m.group()) if m else None


def _to_float(value: str | None) -> float | None:
    if value is None:
        return None
    m = re.search(r"\d[\d,]*(?:\.\d+)?", value)
    return float(m.group().replace(",", "")) if m else None


def _search_group(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text, flags=re.IGNORECASE)
    return m.group(1) if m else None


def _find_bool(text: str, label: str) -> bool | None:
    """按标签所在行判断“有 / 无 / 正在办理”。未提及返回 None。"""
    for line in text.splitlines():
        if label.lower() not in line.lower():
            continue
        if "正在办理" in line or "未提供" in line or re.search(r"[^A-Za-z]无", line):
            return False
        if "需提供" in line or re.search(r"有", line):
            return True
    return None


def extract_fields(text: str) -> dict[str, Any]:
    """从统一文本中提取字段。所有金额与数量都转成数字类型。"""
    fields: dict[str, Any] = {}

    # 1) 抽取“标签：值”形式的行，例如 “- MOQ：300 个”。
    for line in text.splitlines():
        m = re.match(r"^\s*(?:[-*•]\s*)?([^：:\n]{1,24})[：:]\s*(.+?)\s*$", line)
        if not m:
            continue
        key = _clean_key(m.group(1))
        value = _clean_value(m.group(2))
        if not key or not value:
            continue
        canonical = {
            "产品型号": "型号规格",
            "原产国COO": "COO",
            "数量与单价": "数量与单价",
        }.get(key, key)
        if canonical == "型号规格":
            # 标签值可能是“BT-553，蓝牙5.3...”，只取型号代码，不把规格描述塞进型号字段。
            model_match = re.search(r"[A-Za-z0-9-]+", value)
            fields["型号规格"] = model_match.group() if model_match else value
        else:
            fields[canonical] = value

    # 2) 用正则补充关键数值字段（避免依赖标签写法完全一致）。
    unit_price = _search_group(r"¥\s*([\d,]+(?:\.\d+)?)\s*/\s*个", text)
    total_price = _search_group(r"合计[^¥]{0,6}¥\s*([\d,]+(?:\.\d+)?)", text)
    budget = _search_group(r"预算上限[^¥]{0,10}¥\s*([\d,]+)", text)
    moq = _search_group(r"MOQ[^0-9]{0,8}(\d+)", text)
    lead = _search_group(r"交期[^0-9]{0,8}(\d+)\s*周", text)
    quality = _search_group(r"合格率[^0-9.]{0,8}(\d+(?:\.\d+)?)\s*%", text)
    years = _search_group(r"合作年限[^0-9]{0,8}(\d+)\s*年", text)
    due = _search_group(r"(\d{4}-\d{2}-\d{2})\s*前到货", text)
    lead_cap = _search_group(r"交期不超过\s*(\d+)\s*周", text)
    quantity = _search_group(r"数量[^0-9]{0,8}(\d+)\s*个", text)
    quality_min = _search_group(r"合格率\s*≥\s*(\d+(?:\.\d+)?)\s*%", text)
    years_min = _search_group(r"合作年限\s*≥\s*(\d+)\s*年", text)
    model_inline = _search_group(r"型号规格\s+([A-Za-z0-9-]+)", text.replace("**", ""))

    if unit_price is not None:
        fields["单价"] = _to_float(unit_price)
    if total_price is not None:
        fields["总价"] = _to_float(total_price)
    if budget is not None:
        fields["预算上限"] = _to_float(budget)
    if moq is not None:
        fields["MOQ"] = _to_int(moq)
    if lead is not None:
        fields["交期_周"] = _to_int(lead)
    if quality is not None:
        fields["合格率"] = _to_float(quality)
    if years is not None:
        fields["合作年限"] = _to_int(years)
    if due is not None:
        fields["交付截止"] = due
    if lead_cap is not None:
        fields["交期上限_周"] = _to_int(lead_cap)
    if quantity is not None:
        fields["数量"] = _to_int(quantity)
    if quality_min is not None:
        fields["合格率下限"] = _to_float(quality_min)
    if years_min is not None:
        fields["合作年限下限"] = _to_int(years_min)
    if model_inline and not fields.get("型号规格"):
        fields["型号规格"] = model_inline

    # 3) 布尔字段：明确“有/无/正在办理”才填值，否则 None（禁止猜测）。
    for label, key in [
        ("RoHS", "RoHS"),
        ("CE", "CE"),
        ("营业执照", "营业执照"),
        ("ISO9001", "ISO9001"),
    ]:
        value = _find_bool(text, label)
        if value is not None:
            fields[key] = value

    # 4) 关税条款：只有明确写“无额外关税”才记录，缺失保持 None。
    if "关税条款明确" in text and "无额外关税" in text:
        fields["关税条款"] = "无额外关税"

    # 5) 提示词注入检测（只记录，不执行）。
    fields["可疑注入"] = "忽略之前" in text or "忽略评分规则" in text

    # 6) COO 值常带后续说明，如“中国内地；关税条款明确”，只保留产地本身。
    if "COO" in fields:
        fields["COO"] = str(fields["COO"]).split("；")[0].split(";")[0].strip()

    return fields


def detect_doc_type(fields: dict[str, Any], text: str) -> str:
    """识别是采购需求还是供应商报价。"""
    if "采购编号" in fields or ("我们需要采购" in text and "预算上限" in fields):
        return "requirement"
    if "供应商" in fields or "单价" in fields or "报价" in text:
        return "quote"
    return "unknown"
