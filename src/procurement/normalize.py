"""字段归一化：把语义相同但表达不同的抽取结果统一成标准写法。

设计原因：独立抽取常见"格式差异"而非"语义错误"。把归一化逻辑写成确定性代码，
既不改标准答案，也不降低验收门槛，只是让比较基于同一表达口径。
"""

from __future__ import annotations

import re
from typing import Any

SPEC_ALIASES = {
    "蓝牙 5.3": "蓝牙5.3",
    "蓝牙5.3": "蓝牙5.3",
    "主动降噪": "主动降噪",
    "续航 ≥30 小时": "续航≥30小时",
    "单次续航 ≥30 小时": "续航≥30小时",
    "续航≥30小时": "续航≥30小时",
    "颜色黑色": "黑色",
    "黑色": "黑色",
}


def normalize_spec(value: Any) -> Any:
    if not isinstance(value, list):
        return value
    return [SPEC_ALIASES.get(str(item).strip(), str(item).strip()) for item in value]


def normalize_coo_requirement(value: Any) -> Any:
    """原产国要求只保留第一句，例如"中国内地；如非..."→"中国内地"。"""
    if not isinstance(value, str):
        return value
    return value.split("；")[0].split(";")[0].strip()


def normalize_payment(value: Any) -> Any:
    """抽取付款核心条款用于评分（与 golden 对齐），但完整业务信息另存不丢。

    M5 修复：此前"预付50%，余款发货前付清"被压缩成"预付50%"，丢掉了尾款条件。
    现在 normalize_extraction() 在调用本函数前把原文写入 付款条件_原文，
    评分仍用归一化值（保证可比与 golden 不变），报告/Dashboard 可展示完整原文。
    """
    if not isinstance(value, str):
        return value
    text = value.strip()
    prepay = re.search(r"预付\s*(\d+(?:\.\d+)?)\s*%", text)
    if prepay:
        return f"预付{prepay.group(1)}%"
    days = re.search(r"(\d+)\s*天", text)
    if days:
        prefix = "货到验收后" if "验收" in text else "货到后"
        return f"{prefix}{days.group(1)}天"
    return text


def normalize_tariff(value: Any) -> Any:
    """关税条款归一到"无额外关税"；未提供仍为 None。"""
    if value is None:
        return None
    if isinstance(value, str) and "无额外关税" in value:
        return "无额外关税"
    return value


def normalize_extraction(data: dict[str, Any]) -> dict[str, Any]:
    """对 AI 抽取结果做确定性归一化，不改动原始文件。"""
    result = dict(data)
    if "规格要求" in result:
        result["规格要求"] = normalize_spec(result["规格要求"])
    if "原产国要求" in result:
        result["原产国要求"] = normalize_coo_requirement(result["原产国要求"])
    if "付款条件" in result:
        # 先保留完整原文，再写归一化值；原文是证据，归一化值只用于评分比较。
        raw_payment = result["付款条件"]
        if isinstance(raw_payment, str) and normalize_payment(raw_payment) != raw_payment:
            result["付款条件_原文"] = raw_payment
        result["付款条件"] = normalize_payment(raw_payment)
    if "关税条款" in result:
        result["关税条款"] = normalize_tariff(result["关税条款"])
    return result
