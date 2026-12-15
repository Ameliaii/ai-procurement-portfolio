"""M2 数据模型：定义解析、校验、存储阶段需要用到的核心对象。

设计原因：
1. 用 dataclass 而不是字典，是为了让字段名固定，后续测试能明确知道有哪些字段。
2. 所有对象都能转成 JSON，因为 WorkBuddy Skill 与 Python 之间用 JSON 文件交接。
3. 保留 source_path / content_hash / file_format，是为了满足“保留原始采购数据及来源信息”的要求。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


def now_iso() -> str:
    """返回统一的 ISO 时间字符串，方便审计与排序。"""
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class ParsedDocument:
    """一份被解析后的原始文档（Markdown / TXT / EML 通用）。"""

    source_path: str
    file_format: str
    doc_type: str  # requirement / quote / unknown
    fields: dict[str, Any] = field(default_factory=dict)
    raw_text: str = ""
    content_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Requirement:
    """采购需求的结构化结果。字段与 prompts/requirement_extract.md 保持一致。"""

    id: str
    采购编号: str
    物料: str
    型号规格: str | None
    数量: int | None
    预算上限: float | None
    交付截止: str | None
    交期上限_周: int | None
    质量要求: dict[str, Any] = field(default_factory=dict)
    资质要求: dict[str, Any] = field(default_factory=dict)
    原产国要求: str | None = None
    必填字段: list[str] = field(default_factory=list)
    来源文件: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Quote:
    """供应商报价的结构化结果。

    M2 只做基础校验，因此这里包含 MOQ 相关金额与推荐资格字段；
    比价、评分与风险扣分留给 M4，不在本阶段实现。
    """

    id: str
    供应商: str
    型号规格: str | None
    单价: float | None
    需求数量报价金额: float | None
    实际最低采购金额: float | None
    MOQ: int | None
    超量数量: int | None
    超量金额: float | None
    交期_周: int | None
    付款条件: str | None
    COO: str | None
    关税条款: str | None
    质量指标: dict[str, Any] = field(default_factory=dict)
    供应商资质: dict[str, Any] = field(default_factory=dict)
    缺失字段: list[str] = field(default_factory=list)
    强制要求满足: bool = False
    推荐资格: bool = False
    可疑注入: bool = False
    来源文件: str = ""
    来源格式: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationIssue:
    """基础校验发现的问题。设计成独立对象，方便写入数据库并在报告中引用。"""

    supplier: str
    issue_type: str
    detail: str
    evidence: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Review:
    """人工审核记录。必须同时写 JSON 与 SQLite，字段与知识库规则一致。"""

    report_id: str
    reviewer: str
    decision: str
    reason: str
    reviewed_at: str
    risk_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationResult:
    """一次报价校验的汇总结果。"""

    quote: Quote
    issues: list[ValidationIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "quote": self.quote.to_dict(),
            "issues": [i.to_dict() for i in self.issues],
        }
