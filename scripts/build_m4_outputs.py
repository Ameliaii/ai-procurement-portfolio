"""M4.1 输出脚本：把 AI 报告初稿转成 HTML，并用真实计算结果生成静态 Dashboard。

只用 Python 标准库。Dashboard 所有数字都来自 runs/m4/result.json 与 audit_context.json，
不硬编码评分、风险或推荐结果；人工审核保持三处一致的当前状态。
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESULT_PATH = ROOT / "runs" / "m4" / "result.json"
REPORT_PATH = ROOT / "runs" / "m4" / "report_draft.json"
AUDIT_PATH = ROOT / "runs" / "m4" / "audit_context.json"


def esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


def inline_md(text: str) -> str:
    """行内渲染：加粗 **x**、行内代码 `x`、换行 <br>。

    M4.2 修复：此前只做 html.escape，导致原始 Markdown 符号（**、反引号）和
    <br> 被当作纯文本显示（报告中残留 26 个 **、12 个反引号）。这里先转义、
    再把受支持的有限标记转成 HTML，既修好渲染又不引入脚本注入风险。
    """
    safe = html.escape(str(text))
    safe = safe.replace("&lt;br&gt;", "<br>")  # 允许报告里的软换行标记
    safe = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", safe)
    safe = re.sub(r"`([^`]+)`", r"<code>\1</code>", safe)
    return safe


def markdown_to_html(md: str) -> str:
    """极简 Markdown 渲染：标题、表格、有序/无序列表、引用、段落、行内标记。"""
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("|"):
            table: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in row):
                    table.append(row)
                i += 1
            if table:
                out.append("<table><thead><tr>" + "".join(f"<th>{inline_md(c)}</th>" for c in table[0]) + "</tr></thead><tbody>")
                for row in table[1:]:
                    out.append("<tr>" + "".join(f"<td>{inline_md(c)}</td>" for c in row) + "</tr>")
                out.append("</tbody></table>")
            continue
        if line.startswith("### "):
            out.append(f"<h3>{inline_md(line[4:])}</h3>")
        elif line.startswith("## "):
            out.append(f"<h2>{inline_md(line[3:])}</h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{inline_md(line[2:])}</h1>")
        elif line.startswith("> "):
            out.append(f"<blockquote>{inline_md(line[2:])}</blockquote>")
        elif re.match(r"^\d+\.\s", line):
            items: list[str] = []
            while i < len(lines) and re.match(r"^\d+\.\s", lines[i].strip()):
                items.append(inline_md(re.sub(r"^\d+\.\s+", "", lines[i].strip())))
                i += 1
            out.append("<ol>" + "".join(f"<li>{x}</li>" for x in items) + "</ol>")
            continue
        elif line.startswith("- "):
            items: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(inline_md(lines[i].strip()[2:]))
                i += 1
            out.append("<ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>")
            continue
        elif line:
            out.append(f"<p>{inline_md(line)}</p>")
        i += 1
    return "\n".join(out)


def html_shell(title: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>{esc(title)}</title>
<style>
body{{margin:0;background:#f4f7fb;color:#172b4d;font-family:"Microsoft YaHei",sans-serif;line-height:1.65}}
.wrap{{max-width:1160px;margin:0 auto;padding:28px}}
header{{background:#1d4ed8;color:#fff;padding:26px 30px;border-radius:14px;margin-bottom:20px}}
h1{{margin:0;font-size:26px}} h2{{font-size:19px;border-left:4px solid #2563eb;padding-left:10px;margin-top:28px}} h3{{font-size:16px}}
section{{background:#fff;border:1px solid #dbe4f0;border-radius:12px;padding:20px 24px;margin-bottom:18px}}
table{{width:100%;border-collapse:collapse;font-size:14px;margin:10px 0}} th,td{{border:1px solid #dbe4f0;padding:8px 10px;text-align:left;vertical-align:top}} th{{background:#eaf2ff;white-space:nowrap}}
.cards{{display:flex;gap:14px;flex-wrap:wrap}} .card{{flex:1;min-width:160px;background:#eff5ff;border-radius:10px;padding:14px}} .card b{{display:block;font-size:22px;color:#1d4ed8}}
.ok{{color:#0f9960;font-weight:600}} .warn{{color:#b8860b;font-weight:600}} .bad{{color:#d93026;font-weight:600}}
.high{{color:#d93026;font-weight:600}} .mid{{color:#b8860b;font-weight:600}} .low{{color:#0f9960;font-weight:600}}
pre{{background:#f5f7fa;border:1px solid #dbe4f0;padding:10px;border-radius:8px;white-space:pre-wrap;font-size:12px}}
code{{background:#eef3fb;color:#1d4ed8;padding:1px 5px;border-radius:4px;font-size:13px}}
blockquote{{border-left:4px solid #93b4f5;margin:10px 0;padding:8px 12px;background:#f4f8ff;color:#42526e}}
.legend span{{margin-right:16px;font-size:13px}} .legend i{{display:inline-block;width:12px;height:12px;margin-right:5px;vertical-align:middle}}
</style></head><body><div class="wrap">{body}</div></body></html>"""


def build_dashboard(result: dict[str, Any], audit: dict[str, Any]) -> str:
    req = result["requirement"]
    comparison = result["comparison"]["rows"]
    final_rows = result["final_scores"]["rows"]
    risks = result["risks"]
    summary = result["risk_summary"]
    budget = float(req["预算上限"])

    can_recommend = [r for r in final_rows if r["供应商状态"] == "可推荐"]
    severe_count = summary["严重风险条目数"]

    cards = "".join([
        f'<div class="card">预算上限<b>¥{budget:,.0f}</b></div>',
        f'<div class="card">供应商数<b>{len(comparison)}</b></div>',
        f'<div class="card">可推荐<b>{len(can_recommend)}</b></div>',
        f'<div class="card">严重风险<b>{severe_count}</b></div>',
    ])

    comp_rows = "".join(
        "<tr>" + "".join(f"<td>{esc(row[k])}</td>" for k in [
            "供应商", "单价", "需求数量报价金额", "实际最低采购金额", "MOQ",
            "超量数量", "超量金额", "交期_周", "付款条件", "付款条件_原文", "预算超支比例",
            "预计到货日期", "报价有效期",
        ]) + "</tr>" for row in comparison
    )

    # 金额图：三个系列同时展示需求数量报价金额、实际最低采购金额、预算上限。
    max_amount = max([budget] + [float(r["需求数量报价金额"]) for r in comparison] + [float(r["实际最低采购金额"]) for r in comparison])
    bars: list[str] = []
    for idx, row in enumerate(comparison):
        base_x = 60 + idx * 200
        values = [
            ("需求数量报价金额", float(row["需求数量报价金额"]), "#2563eb"),
            ("实际最低采购金额", float(row["实际最低采购金额"]), "#60a5fa"),
            ("预算上限", budget, "#b8860b"),
        ]
        for j, (_, value, color) in enumerate(values):
            h = int(value / max_amount * 160)
            x = base_x + j * 42
            bars.append(f'<rect x="{x}" y="{220-h}" width="32" height="{h}" fill="{color}"/>')
            bars.append(f'<text x="{x+16}" y="{215-h}" text-anchor="middle" font-size="10" fill="#172b4d">{value/1000:.0f}k</text>')
        bars.append(f'<text x="{base_x+55}" y="242" text-anchor="middle" font-size="11" fill="#42526e">{esc(row["供应商"][:6])}</text>')
    bars.append(f'<line x1="40" y1="{220-int(budget/max_amount*160)}" x2="640" y2="{220-int(budget/max_amount*160)}" stroke="#b8860b" stroke-dasharray="4 4"/>')
    chart = (
        '<div class="legend"><span><i style="background:#2563eb"></i>需求数量报价金额</span>'
        '<span><i style="background:#60a5fa"></i>实际最低采购金额</span>'
        '<span><i style="background:#b8860b"></i>预算上限</span></div>'
        '<svg viewBox="0 0 680 260" width="100%">' + "".join(bars) + "</svg>"
    )

    # 五维评分图：每个供应商画 5 个维度的小条，而不是只画最终总分。
    dims = [("成本分", 35, "#1d4ed8"), ("质量分", 25, "#2563eb"), ("交付分", 20, "#3b82f6"), ("付款分", 10, "#60a5fa"), ("资质分", 10, "#93b4f5")]
    score_bars: list[str] = []
    for idx, row in enumerate(final_rows):
        y = 34 + idx * 74
        score_bars.append(f'<text x="10" y="{y+14}" font-size="12" fill="#172b4d">{esc(row["供应商"])}</text>')
        for j, (dim, weight, color) in enumerate(dims):
            value = float(row[dim])
            x = 190 + j * 92
            w = int(value / weight * 70)
            score_bars.append(f'<text x="{x}" y="{y-8}" font-size="11" fill="#42526e">{dim}</text>')
            score_bars.append(f'<rect x="{x}" y="{y}" width="70" height="12" fill="#e8eef8"/>')
            score_bars.append(f'<rect x="{x}" y="{y}" width="{w}" height="12" fill="{color}"/>')
            score_bars.append(f'<text x="{x}" y="{y+28}" font-size="11" fill="#172b4d">{value}</text>')
    score_chart = '<svg viewBox="0 0 680 260" width="100%">' + "".join(score_bars) + "</svg>"

    score_rows = "".join(
        "<tr>" + "".join(f"<td>{esc(row[k])}</td>" for k in [
            "供应商", "成本分", "质量分", "交付分", "付款分", "资质分",
            "基础总分", "风险扣分", "最终得分", "供应商状态", "权重版本",
        ]) + "</tr>" for row in final_rows
    )

    def level_class(level: str) -> str:
        return "high" if level == "高" else "mid" if level == "中" else "low"

    risk_rows = "".join(
        f'<tr><td>{esc(r.get("type"))}</td><td>{esc(r.get("target"))}</td>'
        f'<td class="{level_class(r.get("level"))}">{esc(r.get("level"))}</td>'
        f'<td>{esc("；".join(r.get("evidence", [])) if isinstance(r.get("evidence"), list) else r.get("evidence"))}</td>'
        f'<td>{esc("；".join(r.get("suggestion", [])) if isinstance(r.get("suggestion"), list) else r.get("suggestion"))}</td>'
        f'<td>{esc("、".join(r.get("source", [])) if isinstance(r.get("source"), list) else r.get("source"))}</td>'
        f'<td>{esc(r.get("needs_human_review"))}</td></tr>' for r in risks
    )

    status_rows = "".join(
        f'<tr><td>{esc(r["供应商"])}</td><td class="{ "ok" if r["供应商状态"]=="可推荐" else "warn" if r["供应商状态"]=="待人工复核" else "bad"}">{esc(r["供应商状态"])}</td><td>{esc("、".join(r["严重风险"]) or "无")}</td></tr>'
        for r in final_rows
    )

    evidence_rows = "".join(
        "<tr><td>" + esc(row["供应商"]) + "</td><td><pre>" + esc(json.dumps(row.get("原始证据", {}), ensure_ascii=False, indent=2)) + "</pre></td>"
        + "<td>" + esc(row.get("来源文件")) + "</td><td>" + esc("、".join(sorted({r["type"] for r in risks if r["target"] == row["供应商"]}))) + "</td></tr>"
        for row in comparison
    )

    history = "".join(f"<li>{esc(json.dumps(h, ensure_ascii=False))}</li>" for h in audit.get("history", []))
    current = audit.get("current", {})

    body = f"""
<header><h1>AI 智能采购管理与风险评估系统 · Dashboard</h1><p>数据源：runs/m4/result.json 与 audit_context.json（实际运行结果）　统计口径：{esc(summary['统计口径'])}</p></header>
<section><h2>1. 采购需求概览与预算 KPI</h2><div class="cards">{cards}</div>
<p>采购编号：{esc(req['采购编号'])}　物料：{esc(req['物料'])}　型号：{esc(req['型号规格'])}　数量：{esc(req['数量'])}　交付截止：{esc(req['交付截止'])}</p></section>
<section><h2>2. 三家供应商报价对比</h2><table><thead><tr><th>供应商</th><th>单价</th><th>需求数量报价金额</th><th>实际最低采购金额</th><th>MOQ</th><th>超量数量</th><th>超量金额</th><th>交期</th><th>付款条件(归一化)</th><th>付款条件(原文)</th><th>超支比例</th><th>预计到货</th><th>报价有效期</th></tr></thead><tbody>{comp_rows}</tbody></table></section>
<section><h2>3. 报价金额对比（含预算上限）</h2>{chart}</section>
<section><h2>4. 五维评分可视化</h2>{score_chart}<p>成本基准单价：¥{esc(result['base_scores']['成本基准单价'])}；仅从推荐资格为 true 的供应商中选取。</p></section>
<section><h2>5. 基础得分、风险扣分与最终得分</h2><table><thead><tr><th>供应商</th><th>成本分</th><th>质量分</th><th>交付分</th><th>付款分</th><th>资质分</th><th>基础总分</th><th>风险扣分</th><th>最终得分</th><th>供应商状态</th><th>权重版本</th></tr></thead><tbody>{score_rows}</tbody></table></section>
<section><h2>6. 风险等级、去重风险清单与应对建议</h2><p>风险条目数：{esc(summary['风险条目数'])}；严重风险条目数：{esc(summary['严重风险条目数'])}；严重风险编号：{esc('、'.join(summary['严重风险编号']))}</p><p class="warn">扣分口径：高=10、中=5、低=2，同类只扣一次、累计上限 30；R-待确认（如报价有效期未提供）属于信息缺口标记，按统一规则<strong>不参与扣分（扣 0 分）</strong>，仅作待确认提示。</p><table><thead><tr><th>编号</th><th>对象</th><th>等级</th><th>证据（合并）</th><th>应对建议</th><th>来源</th><th>需人工复核</th></tr></thead><tbody>{risk_rows}</tbody></table></section>
<section><h2>7. 供应商推荐结果与理由</h2><p class="warn">{esc(result['final_scores']['推荐结论'])}</p><table><thead><tr><th>供应商</th><th>状态</th><th>严重风险</th></tr></thead><tbody>{status_rows}</tbody></table><p>无「可推荐」状态时不生成正式排名；不合格或待复核供应商仅作参考分析。低价或高分不能绕过严重风险。</p></section>
<section><h2>8. 原始证据、来源文件与关联风险</h2><table><thead><tr><th>供应商</th><th>原始证据（原文片段）</th><th>来源文件</th><th>关联风险</th></tr></thead><tbody>{evidence_rows}</tbody></table></section>
<section><h2>9. 人工审核状态与历史</h2>
<p class="warn">当前状态：{esc(current.get('decision'))}　审核人：{esc(current.get('reviewer'))}　时间：{esc(current.get('reviewed_at'))}</p>
<p>理由：{esc(current.get('reason'))}</p><p>模式：{esc(audit.get('mode'))}（模拟审核，不具真实审批效力）　一致性：{esc(audit.get('consistent'))}　历史记录数：{esc(audit.get('history_count'))}</p>
<p>静态 HTML 不直接写入 SQLite；本地审核方式：在对话中确认后由脚本写入 review.json、SQLite reviews 表与 review_history.jsonl。</p><ul>{history}</ul></section>
<section><h2>10. 工作流与 AI / Python 分工</h2><ol><li>需求抽取（AI + requirement_extract.md）</li><li>报价抽取（AI + quote_extract.md）</li><li>数据校验（Python）</li><li>比价（Python）</li><li>基础评分（Python）</li><li>风险识别（AI 语义解释 + Python 确定性规则）</li><li>风险扣分及最终排序（Python）</li><li>报告生成（AI + report_write.md）</li><li>Dashboard（Python 静态 HTML）</li><li>人工审核（模拟）</li></ol><p>当前四角色为 Prompt 角色分工，不是独立多 Agent，也不是已验证的 Skill 全自动执行。</p></section>
"""
    return html_shell("采购管理 Dashboard", body)


def main() -> None:
    result = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    md = report["markdown"]

    md_path = ROOT / "采购分析报告.md"
    md_path.write_text(md, encoding="utf-8")
    html_path = ROOT / "采购分析报告.html"
    html_path.write_text(html_shell("采购分析报告", markdown_to_html(md)), encoding="utf-8")
    dashboard_path = ROOT / "Dashboard.html"
    dashboard_path.write_text(build_dashboard(result, audit), encoding="utf-8")
    print("written:", md_path.name, html_path.name, dashboard_path.name)


if __name__ == "__main__":
    main()
