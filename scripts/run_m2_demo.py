"""M2 本地演示：把 M1 模拟数据解析、校验并写入 SQLite，同时生成审核双写记录。

运行命令（项目根目录）：
  python scripts/run_m2_demo.py

目的：让初学者看到“文件 → 解析 → 校验 → 数据库”的真实结果，而不是只跑单元测试。
本脚本不调用外部 API，不安装依赖，只使用 src/procurement 下的标准库代码。
"""

from __future__ import annotations

import json
import sys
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


def reset_demo_issues(conn) -> None:
    """清空校验问题表，保证演示脚本可重复运行且计数稳定。

    M6 修复：save_issues() 是纯 INSERT（无去重键），重复运行会从 15 累积到 20、25…
    而其它表靠 upsert 去重保持稳定。演示数据可随时从模拟文件重建，因此在脚本开头
    清空本演示产生的 validation_issues，使 README 的「可复现」名副其实。
    不改动 store.save_issues 公共函数，避免影响 M2 单元测试的语义。
    """
    conn.execute("DELETE FROM validation_issues")
    conn.commit()
from procurement.validate import build_requirement, validate_quote  # noqa: E402


def main() -> None:
    db_path = ROOT / "data" / "procurement.db"
    conn = connect(db_path)
    reset_demo_issues(conn)  # 先清空演示问题，保证重复运行结果一致

    # 1) 解析采购需求
    req_doc = parse_file(ROOT / "data" / "mock" / "采购需求_500无线蓝牙耳机.md")
    req_doc_id = save_document(conn, req_doc)
    requirement = build_requirement(req_doc)
    upsert_requirement(conn, requirement, req_doc_id)

    # 2) 解析并校验三家报价
    quote_paths = [
        ROOT / "data" / "mock" / "报价_深圳声达电子.md",
        ROOT / "data" / "mock" / "报价_东莞聆悦科技.md",
        ROOT / "data" / "mock" / "报价_宁波音科的.md",
    ]
    summary = []
    for path in quote_paths:
        doc = parse_file(path)
        doc_id = save_document(conn, doc)
        result = validate_quote(doc, requirement)
        upsert_quote(conn, result.quote, doc_id)
        save_issues(conn, result.issues)
        summary.append(result.quote.to_dict())

    # 3) 人工审核双写：JSON + SQLite
    review = Review(
        report_id="RPT-2027-001",
        reviewer="采购专员",
        decision="need_more_info",
        reason="仅深圳声达满足强制要求；另存在价格异常与单一来源风险，需补充报价后复核。",
        reviewed_at="2027-06-06T10:00:00+08:00",
        risk_ids=["R-02", "R-05", "R-09"],
    )
    saved = save_review(conn, review, ROOT / "runs" / "review.json")
    review_from_db = load_review_from_db(conn, review.report_id)

    output = {
        # M6 发布安全：用相对路径，避免把本机 D:\... 绝对路径写进产物。
        "database": "data/procurement.db",
        "counts": counts(conn),
        "quotes": summary,
        "review_written": saved,
        "review_from_db": review_from_db,
    }
    out_path = ROOT / "runs" / "m2_demo_output.json"
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")

    print("M2 demo finished.")
    print("counts:", output["counts"])
    print("review written:", saved)
    print("output:", out_path)

    conn.close()


if __name__ == "__main__":
    main()
