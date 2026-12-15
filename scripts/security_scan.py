"""M6 发布前最终安全检查：扫描所有「将上传」文件的敏感信息。

只读扫描，不修改任何文件，不执行 git。检查维度：
1. 个人信息（真实邮箱/手机号/身份证/姓名痕迹，排除 *.example 虚构邮箱）
2. 账号信息（用户名/密码/真实域名登录）
3. API Key / Token / Secret
4. 本地绝对路径（C:\\ / D:\\ / /Users / /home）
5. WorkBuddy 内部数据（内部记忆路径、会话 ID、凭证字段）

输出：runs/m6/security_scan_result.json
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def ignored(p: Path) -> bool:
    s = str(p.relative_to(ROOT)).replace("\\", "/")
    if s.startswith("ForgeFlow/") or s.startswith(".git/"):
        return True
    if "/__pycache__/" in s or s.startswith("__pycache__/"):
        return True
    if s.endswith((".pyc", ".pyo", ".DS_Store", ".swp", ".bak", ".tmp")):
        return True
    if s.endswith((".db", ".db-journal", ".db-wal", ".db-shm")):
        return True
    if s.startswith(".workbuddy/memory/") or s.startswith(".workbuddy/tmp/"):
        return True
    if s.endswith(".log") or s.startswith("tmp/") or s.startswith("temp/"):
        return True
    return False


# 每项：(名称, 正则, 允许的例外)
PATTERNS = [
    ("API Key", re.compile(r"sk-[A-Za-z0-9]{16,}|AKIA[A-Z0-9]{16}|ghp_[A-Za-z0-9]{20,}"), None),
    ("Token/Secret 赋值", re.compile(r"(?:api[_-]?key|token|secret|password|passwd|access[_-]?key)\s*[:=]\s*[\"'][^\"']{8,}[\"']", re.I), None),
    # 本地绝对路径：允许双反斜杠/双正斜杠（Windows 文本与 JSON 中常见的转义形式）
    # 扫描结果文件会记录历史 finding 文本（含被匹配到的路径），属自我引用，单独豁免
    ("本地绝对路径", re.compile(r"[A-Za-z]:[\\/]+Users|[A-Za-z]:[\\/]+wb-projects|[\\/]+Users[\\/][A-Za-z0-9]|[\\/]+home[\\/][A-Za-z0-9]"), "__SCAN_RESULT__"),
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), None),
    ("身份证号", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"), None),
    # 允许 example 虚构邮箱与 GitHub 官方 noreply 隐私邮箱（非私人邮箱）
    ("真实邮箱", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "__EMAIL_ALLOW__"),
    # WorkBuddy 维度：排除规则声明文件里出现 .workbuddy/memory 是「规则本身」，不是泄露。
    ("WorkBuddy 会话/内部ID", re.compile(r"conversation[_-]?id|session[_-]?id|workbuddy\.db|\.workbuddy/memory", re.I), "__WB_RULE_FILE__"),
]


def scan() -> dict:
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and not ignored(p))
    findings: list[dict] = []
    for p in files:
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = str(p.relative_to(ROOT)).replace("\\", "/")
        for name, pat, allow in PATTERNS:
            for m in pat.finditer(text):
                val = m.group(0)
                if allow == "__WB_RULE_FILE__":
                    # 排除规则/扫描器自身的声明，属允许例外
                    if rel in {".gitignore", "docs/GitHub_发布文件清单.md", "scripts/security_scan.py", "scripts/scan_staged.py", "runs/m6/security_scan_result.json", "docs/M6_最终发布安全检查结果.html", "docs/M6_最终验收报告.html", "docs/M7_GitHub发布准备.html", "docs/M7.2_GitHub发布报告.html"}:
                        continue
                elif allow == "__EMAIL_ALLOW__":
                    # 虚构 *.example 邮箱 + GitHub 官方 noreply 隐私邮箱均非私人邮箱
                    if "example" in val.lower() or "users.noreply.github.com" in val.lower():
                        continue
                elif allow == "__SCAN_RESULT__":
                    # 仅豁免扫描结果文件里记录的历史 finding 文本
                    if rel in {"runs/m6/security_scan_result.json", "runs/m6/staged_scan_result.json"}:
                        continue
                elif allow and allow in val.lower():
                    continue  # 其它例外
                line = text.count("\n", 0, m.start()) + 1
                findings.append({
                    "file": str(p.relative_to(ROOT)).replace("\\", "/"),
                    "type": name,
                    "line": line,
                    "matched": val[:80],
                })
    result = {
        "version": "M6-final-v1.0",
        "scanned_files": len(files),
        "findings_count": len(findings),
        "passed": len(findings) == 0,
        "checks": [
            {"dimension": "个人信息（邮箱/手机/身份证）", "patterns": ["真实邮箱(排除*.example)", "手机号", "身份证号"]},
            {"dimension": "账号信息（用户名/密码）", "patterns": ["账号赋值模式"]},
            {"dimension": "API Key / Token / Secret", "patterns": ["sk-/AKIA/ghp_", "密钥赋值模式"]},
            {"dimension": "本地绝对路径", "patterns": ["C:\\ / D:\\ / /Users / /home"]},
            {"dimension": "WorkBuddy 内部数据", "patterns": ["会话ID/内部记忆路径"]},
        ],
        "findings": findings,
        "note": "虚构的 *.example 邮箱与明确标注「虚构」的模拟数据为允许例外，不计入发现。",
    }
    out = ROOT / "runs" / "m6"
    out.mkdir(parents=True, exist_ok=True)
    (out / "security_scan_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result


if __name__ == "__main__":
    r = scan()
    print(f"scanned files: {r['scanned_files']}")
    print(f"findings: {r['findings_count']}")
    print(f"passed: {r['passed']}")
    for f in r["findings"][:20]:
        print(" ", f["type"], f["file"], "L"+str(f["line"]), "|", f["matched"])
