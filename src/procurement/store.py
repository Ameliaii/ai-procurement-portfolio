"""M2 SQLite 存储模块：保存原始文档、结构化数据、校验问题和人工审核记录。

设计原因：
1. 用标准库 sqlite3，零安装依赖，适合初学者学习数据持久化。
2. documents 表保存来源路径、原始文本与哈希，满足“保留原始采购数据及来源信息”，并用于重复导入判定。
3. reviews 表与 runs/review.json 双写，保证人工审核记录既不丢文件也不丢数据库。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .models import ParsedDocument, Quote, Review, Requirement, ValidationIssue, now_iso


def connect(db_path: str | Path) -> sqlite3.Connection:
    """打开数据库并建表；路径由调用方给定，便于测试使用临时目录。"""
    p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    init_db(conn)
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """初始化 M2 阶段需要的表。字段用 JSON 文本保存，方便对应用例变化。"""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_path TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            file_format TEXT NOT NULL,
            doc_type TEXT NOT NULL,
            raw_text TEXT NOT NULL,
            fields_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(source_path, content_hash)
        );

        CREATE TABLE IF NOT EXISTS requirements (
            id TEXT PRIMARY KEY,
            doc_id INTEGER,
            data_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS quotes (
            id TEXT PRIMARY KEY,
            doc_id INTEGER,
            supplier TEXT NOT NULL,
            data_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS validation_issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier TEXT NOT NULL,
            issue_type TEXT NOT NULL,
            detail TEXT NOT NULL,
            evidence TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id TEXT NOT NULL,
            reviewer TEXT NOT NULL,
            decision TEXT NOT NULL,
            reason TEXT NOT NULL,
            reviewed_at TEXT NOT NULL,
            risk_ids_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(report_id, reviewed_at)
        );
        """
    )
    conn.commit()


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def find_document(conn: sqlite3.Connection, source_path: str, content_hash: str) -> sqlite3.Row | None:
    """按来源路径 + 内容哈希查重；同一文件改了内容视为新版本。"""
    return conn.execute(
        "SELECT * FROM documents WHERE source_path = ? AND content_hash = ?",
        (source_path, content_hash),
    ).fetchone()


def save_document(conn: sqlite3.Connection, doc: ParsedDocument) -> int | None:
    """保存原始文档；若已存在返回 None，重复导入不会报错也不会覆盖。"""
    if find_document(conn, doc.source_path, doc.content_hash):
        return None
    cur = conn.execute(
        """
        INSERT INTO documents
          (source_path, content_hash, file_format, doc_type, raw_text, fields_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            doc.source_path,
            doc.content_hash,
            doc.file_format,
            doc.doc_type,
            doc.raw_text,
            _json(doc.fields),
            now_iso(),
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def upsert_requirement(conn: sqlite3.Connection, req: Requirement, doc_id: int | None = None) -> None:
    conn.execute(
        """
        INSERT INTO requirements (id, doc_id, data_json, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json
        """,
        (req.id, doc_id, _json(req.to_dict()), now_iso()),
    )
    conn.commit()


def upsert_quote(conn: sqlite3.Connection, quote: Quote, doc_id: int | None = None) -> None:
    conn.execute(
        """
        INSERT INTO quotes (id, doc_id, supplier, data_json, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json
        """,
        (quote.id, doc_id, quote.供应商, _json(quote.to_dict()), now_iso()),
    )
    conn.commit()


def save_issues(conn: sqlite3.Connection, issues: list[ValidationIssue]) -> int:
    """保存校验问题；M2 只记录，不参与评分。"""
    count = 0
    for issue in issues:
        conn.execute(
            """
            INSERT INTO validation_issues (supplier, issue_type, detail, evidence, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (issue.supplier, issue.issue_type, issue.detail, issue.evidence, now_iso()),
        )
        count += 1
    conn.commit()
    return count


def save_review(conn: sqlite3.Connection, review: Review, json_path: str | Path) -> bool:
    """人工审核记录双写：先写 JSON，再写 SQLite。重复记录返回 False。"""
    path = Path(json_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = conn.execute(
        "SELECT 1 FROM reviews WHERE report_id = ? AND reviewed_at = ?",
        (review.report_id, review.reviewed_at),
    ).fetchone()
    if exists:
        return False

    path.write_text(_json(review.to_dict()), encoding="utf-8")
    conn.execute(
        """
        INSERT INTO reviews
          (report_id, reviewer, decision, reason, reviewed_at, risk_ids_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            review.report_id,
            review.reviewer,
            review.decision,
            review.reason,
            review.reviewed_at,
            _json(review.risk_ids),
            now_iso(),
        ),
    )
    conn.commit()
    return True


def load_review_from_db(conn: sqlite3.Connection, report_id: str) -> dict[str, Any] | None:
    """从 SQLite 读回审核记录，用于与 JSON 文件比对。"""
    row = conn.execute(
        "SELECT * FROM reviews WHERE report_id = ? ORDER BY reviewed_at DESC LIMIT 1",
        (report_id,),
    ).fetchone()
    if not row:
        return None
    return {
        "report_id": row["report_id"],
        "reviewer": row["reviewer"],
        "decision": row["decision"],
        "reason": row["reason"],
        "reviewed_at": row["reviewed_at"],
        "risk_ids": json.loads(row["risk_ids_json"]),
    }


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    """给测试与报告用的简单统计。"""
    result: dict[str, int] = {}
    for table in ("documents", "requirements", "quotes", "validation_issues", "reviews"):
        result[table] = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    return result


def save_m4_run(conn: sqlite3.Connection, run_id: str, data: dict[str, Any]) -> None:
    """保存一次 M4 计算结果，便于与 JSON、报告、Dashboard 做一致性核对。"""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS m4_runs (
            run_id TEXT PRIMARY KEY,
            data_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        INSERT INTO m4_runs (run_id, data_json, created_at) VALUES (?, ?, ?)
        ON CONFLICT(run_id) DO UPDATE SET data_json=excluded.data_json
        """,
        (run_id, _json(data), now_iso()),
    )
    conn.commit()


def load_m4_run(conn: sqlite3.Connection, run_id: str) -> dict[str, Any] | None:
    """读回 M4 结果，供一致性测试使用。"""
    row = conn.execute("SELECT data_json FROM m4_runs WHERE run_id = ?", (run_id,)).fetchone()
    return json.loads(row["data_json"]) if row else None
