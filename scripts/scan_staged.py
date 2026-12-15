"""M7：对 Git 暂存区（index）里的实际文件内容做安全扫描。

与 security_scan.py 的区别：这里用 `git show :<path>` 读取暂存区 blob，
而不是工作区文件——确保扫描的是「真正要 commit 的内容」。

只读操作，不修改 index，不 commit，不 push。
输出：runs/m6/staged_scan_result.json
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from security_scan import PATTERNS  # noqa: E402 复用同一套检测规则

# 允许出现内部关键词的「规则声明类」文件（排除规则本身，不是泄露）
RULE_FILES = {
    ".gitignore", "docs/GitHub_发布文件清单.md", "scripts/security_scan.py",
    "runs/m6/security_scan_result.json", "docs/M6_最终发布安全检查结果.html",
    "docs/M6_最终验收报告.html", "docs/M7_GitHub发布准备.html", "docs/M7.2_GitHub发布报告.html",
    "scripts/scan_staged.py", "runs/m6/staged_scan_result.json",
}


def staged_paths() -> list[str]:
    out = subprocess.run(
        ["git", "-c", "core.quotepath=false", "diff", "--cached", "--name-only"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
    ).stdout
    return [p for p in out.splitlines() if p.strip()]


def blob(path: str) -> bytes | None:
    r = subprocess.run(
        ["git", "show", f":{path}"], cwd=ROOT, capture_output=True,
    )
    return r.stdout if r.returncode == 0 else None


def main() -> None:
    paths = staged_paths()
    findings: list[dict] = []
    scanned = 0
    focus = {"runs": 0, ".workbuddy": 0, "docs": 0, "data/mock": 0}
    for p in paths:
        data = blob(p)
        if data is None:
            continue
        scanned += 1
        for k in focus:
            if p == k or p.startswith(k + "/"):
                focus[k] += 1
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for name, pat, allow in PATTERNS:
            for m in pat.finditer(text):
                val = m.group(0)
                if allow == "__WB_RULE_FILE__":
                    if p in RULE_FILES:
                        continue
                elif allow == "__EMAIL_ALLOW__":
                    if "example" in val.lower() or "users.noreply.github.com" in val.lower():
                        continue
                elif allow == "__SCAN_RESULT__":
                    # 扫描结果文件记录历史 finding，属自我引用
                    if p in {"runs/m6/security_scan_result.json", "runs/m6/staged_scan_result.json"}:
                        continue
                elif allow and allow in val.lower():
                    continue  # 其它例外
                line = text.count("\n", 0, m.start()) + 1
                findings.append({"file": p, "type": name, "line": line, "matched": val[:80]})

    # 明确确认项
    forbidden = [p for p in paths if p.startswith("ForgeFlow/") or p.endswith((".db", ".pyc", ".log")) or ".workbuddy/memory" in p or p.startswith("tmp/")]
    skill_present = ".workbuddy/skills/ai-procurement/SKILL.md" in paths
    result = {
        "version": "M7-staged-v1.0",
        "notice": "扫描对象为 git index 中的暂存 blob（git show :path），非工作区文件。",
        "staged_files": len(paths),
        "scanned_files": scanned,
        "findings_count": len(findings),
        "passed": len(findings) == 0,
        "focus_counts": focus,
        "forbidden_staged": forbidden,
        "skill_present": skill_present,
        "findings": findings,
    }
    out = ROOT / "runs" / "m6"
    out.mkdir(parents=True, exist_ok=True)
    (out / "staged_scan_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"staged files: {len(paths)}, scanned blobs: {scanned}")
    print(f"focus counts: {focus}")
    print(f"findings: {len(findings)}, passed: {result['passed']}")
    print(f"forbidden staged: {forbidden if forbidden else 'none'}")
    print(f"SKILL.md present: {skill_present}")
    for f in findings[:20]:
        print("  ", f["type"], f["file"], "L"+str(f["line"]), "|", f["matched"])


if __name__ == "__main__":
    main()
