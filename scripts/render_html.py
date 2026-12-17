#!/usr/bin/env python3
"""
ai-review Glacier Editorial HTML renderer.

Renders collected metrics + optional agent narrative into a self-contained,
zero-dependency single-page HTML brief with validated inline SVG charts.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from privacy import audit_public_text

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def fmt_tokens(n: int | float | None) -> str:
    if n is None:
        return "—"
    v = float(n)
    if v >= 1_000_000_000:
        return f"{v / 1_000_000_000:.2f}B"
    if v >= 1_000_000:
        return f"{v / 1_000_000:.2f}M"
    if v >= 1_000:
        return f"{v / 1_000:.1f}K"
    return f"{int(v):,}"


def esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def build_daily_svg(daily_series: list[dict[str, Any]], lang: str) -> str:
    w, h = 980, 210
    pad_l, pad_r, pad_t, pad_b = 56, 20, 24, 34
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    if not daily_series:
        empty_lbl = "No timestamped daily activity in this window" if lang == "en" else "当前窗口暂无按日统计的活跃记录"
        return (
            f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Daily Trend">'
            f'<text x="{w // 2}" y="{h // 2}" text-anchor="middle" fill="var(--muted)" font-size="13">{esc(empty_lbl)}</text>'
            f"</svg>"
        )

    # Downsample/group if huge range (> 45 days -> show last 45 active days or evenly)
    pts = daily_series[-45:] if len(daily_series) > 45 else daily_series
    max_spent = max((p.get("spent", 0) for p in pts), default=1) or 1
    n = len(pts)
    slot_w = plot_w / max(n, 1)
    bar_w = max(4.0, min(28.0, slot_w * 0.62))

    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Daily Verified Token Spend">']
    for frac in (0.0, 0.5, 1.0):
        y = pad_t + plot_h * (1.0 - frac)
        lbl = fmt_tokens(max_spent * frac)
        parts.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w - pad_r}" y2="{y:.1f}" stroke="var(--border)" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" fill="var(--muted)" font-size="11" font-family="var(--mono)">{esc(lbl)}</text>'
        )

    step_lbl = max(1, n // 8)
    for idx, p in enumerate(pts):
        sp = p.get("spent", 0)
        bh = (sp / max_spent) * plot_h if max_spent else 0
        cx = pad_l + idx * slot_w + slot_w / 2.0
        bx = cx - bar_w / 2.0
        by = pad_t + plot_h - bh
        tip = f"{p['date']}: {fmt_tokens(sp)} spent, {p.get('sessions', 0)} sessions"
        parts.append(
            f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{max(bh, 1.5):.1f}" rx="2" fill="var(--accent)">'
            f"<title>{esc(tip)}</title></rect>"
        )
        if idx % step_lbl == 0 or idx == n - 1:
            short_d = p["date"][5:] if len(p["date"]) >= 10 else p["date"]
            parts.append(
                f'<text x="{cx:.1f}" y="{h - 10}" text-anchor="middle" fill="var(--muted)" font-size="11" font-family="var(--mono)">{esc(short_d)}</text>'
            )
    parts.append("</svg>")
    return "".join(parts)


def build_rhythm_svg(rhythm: dict[str, list[int]], lang: str) -> str:
    w, h = 980, 190
    pad_l, pad_r, pad_t, pad_b = 44, 16, 20, 32
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    hum = rhythm.get("human") or [0] * 24
    aut = rhythm.get("automation") or [0] * 24
    totals = [hum[i] + aut[i] for i in range(24)]
    max_v = max(totals) or 1

    slot_w = plot_w / 24.0
    bar_w = slot_w * 0.64
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="24 Hour Activity Rhythm">']
    for frac in (0.0, 0.5, 1.0):
        y = pad_t + plot_h * (1.0 - frac)
        parts.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w - pad_r}" y2="{y:.1f}" stroke="var(--border)" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" fill="var(--muted)" font-size="11" font-family="var(--mono)">{int(round(max_v * frac))}</text>'
        )

    for hr in range(24):
        hv = hum[hr]
        av = aut[hr]
        cx = pad_l + hr * slot_w + slot_w / 2.0
        bx = cx - bar_w / 2.0
        h_bh = (hv / max_v) * plot_h
        a_bh = (av / max_v) * plot_h
        h_y = pad_t + plot_h - h_bh
        a_y = h_y - a_bh
        if hv > 0:
            parts.append(
                f'<rect x="{bx:.1f}" y="{h_y:.1f}" width="{bar_w:.1f}" height="{max(h_bh, 1.5):.1f}" rx="2" fill="var(--accent)">'
                f'<title>{esc(f"{hr:02d}:00 Human={hv}, Automation={av}")}</title></rect>'
            )
        if av > 0:
            parts.append(
                f'<rect x="{bx:.1f}" y="{a_y:.1f}" width="{bar_w:.1f}" height="{max(a_bh, 1.5):.1f}" rx="2" fill="var(--auto-bar)">'
                f'<title>{esc(f"{hr:02d}:00 Automation={av}")}</title></rect>'
            )
        if hr % 3 == 0 or hr == 23:
            parts.append(
                f'<text x="{cx:.1f}" y="{h - 10}" text-anchor="middle" fill="var(--muted)" font-size="11" font-family="var(--mono)">{hr:02d}</text>'
            )
    parts.append("</svg>")
    return "".join(parts)


def build_tracks_svg(tracks: dict[str, Any], lang: str) -> str:
    """Compact proportional Work vs Personal dual-track SVG bar."""
    order = [k for k in ("work", "personal", "other") if k in tracks and (tracks[k].get("spent_tokens", 0) > 0 or tracks[k].get("sessions", 0) > 0)]
    if len(order) < 1:
        return ""
    metric_key = "spent_tokens" if sum(tracks[k].get("spent_tokens", 0) for k in order) > 0 else "sessions"
    total = max(1, sum(int(tracks[k].get(metric_key) or 0) for k in order))
    colors = {"work": "var(--accent)", "personal": "var(--pos)", "other": "var(--auto-bar)"}
    w, h = 880, 44
    x = 0.0
    parts = [f'<svg viewBox="0 0 {w} {h}" width="100%" class="chart-svg tracks-svg" role="img" aria-label="Dual-track ratio">']
    legend_x = 0.0
    for k in order:
        val = int(tracks[k].get(metric_key) or 0)
        pct = 100.0 * val / total
        seg_w = w * (val / total)
        if seg_w > 0.5:
            parts.append(f'<rect x="{x:.1f}" y="2" width="{seg_w:.1f}" height="14" fill="{colors[k]}"/>')
        x += seg_w
        lbl = f"{tracks[k].get('label', k)} {pct:.1f}%"
        parts.append(f'<rect x="{legend_x:.1f}" y="25" width="9" height="9" rx="2" fill="{colors[k]}"/>')
        parts.append(f'<text x="{legend_x + 14:.1f}" y="33" font-size="11.5" fill="var(--ink-2)">{esc(lbl)}</text>')
        legend_x += max(175.0, len(lbl) * 9.5 + 36.0)
    parts.append("</svg>")
    return "".join(parts)


def validate_inline_svgs(html_text: str) -> None:
    svgs = re.findall(r"<svg\b[^>]*>.*?</svg>", html_text, flags=re.S)
    for idx, svg in enumerate(svgs, 1):
        try:
            ET.fromstring(svg)
        except ET.ParseError as exc:
            raise ValueError(f"Inline SVG #{idx} failed XML parse: {exc}") from exc


def render(data: dict[str, Any], narrative: dict[str, Any], theme: str, lang: str) -> str:
    meta = data.get("meta") or {}
    ov = data.get("overview") or {}
    mode = meta.get("mode", "internal")
    win = meta.get("window") or {}
    is_zh = lang == "zh"

    mode_badge = (
        ("对外脱敏档案" if is_zh else "PUBLIC PROFILE")
        if mode == "public"
        else ("对内深度复盘" if is_zh else "INTERNAL REVIEW")
    )
    default_title = (
        f"AI 协作复盘 · {win.get('label', 'all-time')}"
        if is_zh
        else f"AI Usage Review · {win.get('label', 'all-time')}"
    )
    headline = narrative.get("headline") or default_title
    subhead = narrative.get("subhead") or (
        f"{ov.get('active_days', 0)} 个活跃日 · {ov.get('human_sessions', 0)} 次交互会话 · "
        f"{fmt_tokens(ov.get('verified_spent_tokens'))} 新付费 token · {ov.get('cache_leverage', 0)}x 缓存杠杆"
        if is_zh
        else f"{ov.get('active_days', 0)} active days · {ov.get('human_sessions', 0)} interactive sessions · "
        f"{fmt_tokens(ov.get('verified_spent_tokens'))} new tokens · {ov.get('cache_leverage', 0)}x cache leverage"
    )
    exec_summary = narrative.get("executive_summary") or ""

    # Comparison badges
    comp_metrics = ((data.get("comparison") or {}).get("metrics")) or {}

    def delta_badge(key: str, fmt_fn=str) -> str:
        m = comp_metrics.get(key)
        if not m:
            return ""
        d = m.get("delta", 0)
        pct = m.get("pct")
        sign = "+" if d > 0 else ""
        cls = "delta-pos" if d > 0 else ("delta-neg" if d < 0 else "delta-flat")
        pct_s = f" ({sign}{pct}%)" if pct is not None else ""
        return f'<span class="delta {cls}">{esc(sign + fmt_fn(d) + pct_s)}</span>'

    kpis = [
        (
            "ACTIVE DAYS" if not is_zh else "活跃天数",
            f"{ov.get('active_days', 0)}",
            f"最长连续 {ov.get('longest_streak', 0)} 天" if is_zh else f"streak {ov.get('longest_streak', 0)}d",
            delta_badge("active_days"),
        ),
        (
            "HUMAN SESSIONS" if not is_zh else "交互会话",
            f"{ov.get('human_sessions', 0)}",
            (
                f"另有 {ov.get('automation_sessions', 0)} 次定时任务"
                if is_zh and ov.get("automation_sessions")
                else f"{len(ov.get('active_tools') or [])} 个活跃工具"
                if is_zh
                else f"{len(ov.get('active_tools') or [])} active tools"
            ),
            delta_badge("human_sessions"),
        ),
        (
            "VERIFIED TOKENS" if not is_zh else "新付费 TOKEN",
            fmt_tokens(ov.get("verified_spent_tokens")),
            f"总吞吐 {fmt_tokens(ov.get('verified_total_through'))}" if is_zh else f"through {fmt_tokens(ov.get('verified_total_through'))}",
            delta_badge("verified_spent_tokens", fmt_tokens),
        ),
        (
            "CACHE LEVERAGE" if not is_zh else "缓存复用杠杆",
            f"1:{ov.get('cache_leverage', 0)}",
            f"复用 {fmt_tokens(ov.get('verified_cache_read_tokens'))}" if is_zh else f"read {fmt_tokens(ov.get('verified_cache_read_tokens'))}",
            "",
        ),
        (
            "LOCAL COMMITS" if not is_zh else "本地 GIT 提交",
            f"{ov.get('local_git_commits', 0)}",
            f"+{ov.get('local_git_additions', 0)} / -{ov.get('local_git_deletions', 0)}",
            delta_badge("local_git_commits"),
        ),
    ]

    kpi_html = "".join(
        f'<div class="kpi">'
        f'<div class="kpi-label">{esc(lbl)}</div>'
        f'<div class="kpi-val">{esc(val)}{badge}</div>'
        f'<div class="kpi-sub">{esc(sub)}</div>'
        f"</div>"
        for lbl, val, sub, badge in kpis
    )

    # Models table
    models = data.get("models") or []
    max_lev = max((m.get("leverage", 0) for m in models), default=1) or 1
    model_rows_html = ""
    for m in models:
        lev = m.get("leverage", 0)
        bar_w = min(100, int(round(100 * lev / max_lev))) if lev > 0 else 0
        model_rows_html += (
            f"<tr>"
            f"<td>{esc(m['tool'])}</td>"
            f'<td class="mono">{esc(m["model"])}</td>'
            f'<td class="num">{esc(m["turns_or_threads"])}</td>'
            f'<td class="num">{esc(fmt_tokens(m["spent"]))}</td>'
            f'<td class="num">{esc(fmt_tokens(m["cache_read"]))}</td>'
            f'<td class="num">'
            f'<div class="lev-wrap"><span class="lev-bar" style="width:{bar_w}%"></span>'
            f'<span>{esc(f"{lev}x" if lev else "—")}</span></div>'
            f"</td>"
            f'<td class="num">{esc(m["spent_share_pct"])}%</td>'
            f"</tr>"
        )
    if not model_rows_html:
        model_rows_html = '<tr><td colspan="7" class="muted">No verified model token records in this window.</td></tr>'

    # Tracks cards
    tracks = data.get("tracks") or {}
    tracks_html = ""
    for t_key, tv in tracks.items():
        if tv.get("projects", 0) == 0 and tv.get("sessions", 0) == 0:
            continue
        tracks_html += (
            f'<div class="track-card">'
            f'<div class="track-head"><span>{esc(tv["label"])}</span><span class="tag">{esc(t_key.upper())}</span></div>'
            f'<div class="track-metrics">'
            f'<span><b>{tv["projects"]}</b> {"项目" if is_zh else "projects"}</span>'
            f'<span><b>{tv["sessions"]}</b> {"会话" if is_zh else "sessions"}</span>'
            f'<span><b>{tv["turns"]}</b> {"轮次" if is_zh else "turns"}</span>'
            f'<span><b>{esc(fmt_tokens(tv["spent_tokens"]))}</b> spent</span>'
            f'<span><b>{tv["git_commits"]}</b> commits</span>'
            f"</div></div>"
        )

    # Projects table
    projects = data.get("projects") or []
    domain_overrides = narrative.get("project_domains") or {}
    proj_rows_html = ""
    for p in projects[:12]:
        dom = domain_overrides.get(p["name"], p.get("domain", "Other"))
        sess_sum = (
            p.get("antigravity_tasks", 0)
            + p.get("claude_sessions", 0)
            + p.get("codex_threads", 0)
            + p.get("opencode_sessions", 0)
        )
        git_col = str(p["git_commits"]) if p.get("is_git") else "—"
        proj_rows_html += (
            f"<tr>"
            f"<td><b>{esc(p['name'])}</b></td>"
            f'<td><span class="tag">{esc(p["track"])}</span></td>'
            f"<td>{esc(dom)}</td>"
            f"<td>{esc(p['orchestration'])}</td>"
            f'<td class="num">{sess_sum}</td>'
            f'<td class="num">{p.get("turns", 0)}</td>'
            f'<td class="num">{esc(fmt_tokens(p.get("spent_tokens")))}</td>'
            f'<td class="num">{esc(git_col)}</td>'
            f"</tr>"
        )

    # Health findings (internal only)
    health = data.get("collaboration_health") or []
    extra_recs = narrative.get("recommendations") or []
    health_html = ""
    if mode == "internal" and (health or extra_recs):
        items_html = ""
        for h_item in health:
            sev = h_item.get("severity", "info")
            items_html += (
                f'<div class="health-item sev-{esc(sev)}">'
                f'<div class="health-title">{esc(h_item.get("title"))}</div>'
                f'<div class="health-detail">{esc(h_item.get("detail"))}</div>'
                f"</div>"
            )
        for rec in extra_recs:
            items_html += (
                f'<div class="health-item sev-info">'
                f'<div class="health-title">{esc(rec.get("title", "Suggestion"))}</div>'
                f'<div class="health-detail">{esc(rec.get("detail", ""))}</div>'
                f"</div>"
            )
        sec_title = "协作体检与演进建议" if is_zh else "Collaboration Health & Suggestions"
        health_html = f'<section class="panel"><h2>{esc(sec_title)}</h2><div class="health-grid">{items_html}</div></section>'

    # Evolution timeline
    milestones = narrative.get("milestones") or []
    timeline_html = ""
    if milestones:
        tl_items = "".join(
            f'<div class="tl-item"><div class="tl-date mono">{esc(m.get("date", ""))}</div>'
            f'<div class="tl-text">{esc(m.get("text", ""))}</div></div>'
            for m in milestones
        )
        tl_title = "阶段演进" if is_zh else "Evolution"
        timeline_html = f'<section class="panel"><h2>{esc(tl_title)}</h2><div class="tl-list">{tl_items}</div></section>'

    # Keywords
    kws = data.get("keywords") or []
    kw_html = "".join(
        f'<span class="kw">{esc(k["term"])}<em>{k["count"]}</em></span>' for k in kws[:24]
    )

    # Capability Bench linkage strip (internal mode only, zero coupling)
    bench_html = ""
    cb = data.get("capability_bench") or {}
    if mode == "internal" and cb.get("available"):
        weak_str = " · ".join(
            f"{w['dimension']} {w['name']} ({w['score_pct']})"
            for w in (cb.get("weakest_dimensions") or [])
        )
        days_s = f"距今 {cb['days_since']} 天" if cb.get("days_since") is not None else ""
        sov_s = f" · 认知主权 {cb['sovereignty_index_pct']}%" if cb.get("sovereignty_index_pct") is not None else ""
        if is_zh:
            bench_html = (
                f'<section class="bench-strip">'
                f'<div class="bench-left"><span class="badge">能力基准联动</span>'
                f'<strong class="mono">{esc(cb.get("overall_score_pct"))} / 100</strong>'
                f'<span class="muted">（{esc(cb.get("window"))} {esc(days_s)}{esc(sov_s)}）</span></div>'
                f'<div class="bench-right muted">{esc("重点盯防：" + weak_str if weak_str else cb.get("headline_thesis") or "")}</div>'
                f"</section>"
            )
        else:
            bench_html = (
                f'<section class="bench-strip">'
                f'<div class="bench-left"><span class="badge">CAPABILITY BENCH</span>'
                f'<strong class="mono">{esc(cb.get("overall_score_pct"))} / 100</strong>'
                f'<span class="muted">({esc(cb.get("window"))})</span></div>'
                f'<div class="bench-right muted">{esc("Focus: " + weak_str if weak_str else "")}</div>'
                f"</section>"
            )

    # Infrastructure summary (supports both internal full lists and public scrubbed aggregate counts)
    infra = data.get("infrastructure") or {}
    plugins_cnt = infra.get("plugins_count") if "plugins_count" in infra else len(infra.get("antigravity_plugins") or [])
    sidecars_cnt = infra.get("sidecars_count") if "sidecars_count" in infra else len(infra.get("antigravity_sidecars") or [])
    hooks_cnt = infra.get("hooks_count") if "hooks_count" in infra else len(infra.get("claude_hooks") or [])
    cross_cnt = infra.get("cross_tool_skills_count") if "cross_tool_skills_count" in infra else len(infra.get("cross_tool_skills") or [])
    infra_bits = [
        f"Skills: {infra.get('skills_total', 0)}",
        f"Plugins: {plugins_cnt}",
        f"Sidecars: {sidecars_cnt}",
        f"Claude Agents: {infra.get('claude_agents_count', 0)}",
        f"Hooks: {hooks_cnt}",
        f"Cross-tool Skills: {cross_cnt}",
    ]

    daily_svg = build_daily_svg(data.get("daily_series") or [], lang)
    rhythm_svg = build_rhythm_svg(data.get("rhythm_24h") or {}, lang)
    tracks_svg = build_tracks_svg(tracks, lang)

    theme_vars = (
        """
        --bg: #0B1120;
        --surface: #111827;
        --border: #1E293B;
        --ink: #F1F5F9;
        --ink-2: #CBD5E1;
        --muted: #94A3B8;
        --accent: #38BDF8;
        --accent-soft: rgba(56, 189, 248, 0.14);
        --pos: #2DD4BF;
        --warn: #FBBF24;
        --auto-bar: #64748B;
        """
        if theme == "dark"
        else """
        --bg: #F7FAFC;
        --surface: #FFFFFF;
        --border: #E2E8F0;
        --ink: #0F172A;
        --ink-2: #334155;
        --muted: #475569;
        --accent: #0284C7;
        --accent-soft: #E0F2FE;
        --pos: #047857;
        --warn: #B45309;
        --auto-bar: #94A3B8;
        """
    )

    out_html = f"""<!DOCTYPE html>
<html lang="{esc('zh-CN' if is_zh else 'en')}">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{esc(headline)}</title>
<style>
  :root {{
    {theme_vars}
    --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    --mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: var(--sans);
    line-height: 1.55;
    -webkit-font-smoothing: antialiased;
  }}
  .wrap {{
    max-width: 1080px;
    margin: 0 auto;
    padding: 36px 28px 48px;
  }}
  header.masthead {{
    border-bottom: 1px solid var(--border);
    padding-bottom: 22px;
    margin-bottom: 24px;
  }}
  .eyebrow {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
    font-size: 12px;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--ink-2);
    margin-bottom: 10px;
  }}
  .badge {{
    display: inline-block;
    padding: 2px 9px;
    border-radius: 4px;
    background: var(--accent-soft);
    color: var(--accent);
    font-weight: 600;
  }}
  h1 {{
    margin: 0 0 8px;
    font-size: 28px;
    line-height: 1.25;
    font-weight: 700;
    letter-spacing: -0.02em;
  }}
  .subhead {{
    margin: 0;
    color: var(--ink-2);
    font-size: 15px;
    font-variant-numeric: tabular-nums;
  }}
  .exec-note {{
    margin-top: 14px;
    padding: 12px 16px;
    border-left: 3px solid var(--accent);
    background: var(--surface);
    border-top: 1px solid var(--border);
    border-right: 1px solid var(--border);
    border-bottom: 1px solid var(--border);
    border-radius: 0 6px 6px 0;
    font-size: 14.5px;
    color: var(--ink);
  }}
  .kpis {{
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 12px;
    margin-bottom: 22px;
  }}
  @media (max-width: 860px) {{
    .kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  }}
  .kpi {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 14px 16px;
  }}
  .kpi-label {{
    font-size: 11px;
    letter-spacing: 0.06em;
    color: var(--muted);
    font-weight: 600;
  }}
  .kpi-val {{
    margin-top: 6px;
    font-size: 24px;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    line-height: 1.2;
  }}
  .kpi-sub {{
    margin-top: 4px;
    font-size: 12px;
    color: var(--ink-2);
    font-variant-numeric: tabular-nums;
  }}
  .delta {{
    display: block;
    margin-left: 0;
    margin-top: 3px;
    font-size: 11px;
    font-weight: 600;
    line-height: 1.3;
  }}
  .delta-pos {{ color: var(--pos); }}
  .delta-neg {{ color: var(--warn); }}
  .delta-flat {{ color: var(--muted); }}
  .panel {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 18px 20px;
    margin-bottom: 18px;
  }}
  .panel h2 {{
    margin: 0 0 14px;
    font-size: 15px;
    font-weight: 600;
    letter-spacing: 0.01em;
    color: var(--ink);
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .legend {{
    font-size: 12px;
    font-weight: 400;
    color: var(--ink-2);
    display: inline-flex;
    gap: 14px;
    align-items: center;
  }}
  .dot {{
    display: inline-block;
    width: 9px;
    height: 9px;
    border-radius: 2px;
    margin-right: 5px;
  }}
  svg {{
    width: 100%;
    height: auto;
    display: block;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }}
  th, td {{
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid var(--border);
  }}
  th {{
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    font-weight: 600;
  }}
  td.num, th.num {{
    text-align: right;
    font-variant-numeric: tabular-nums;
  }}
  .mono {{ font-family: var(--mono); font-size: 12.5px; }}
  .muted {{ color: var(--muted); }}
  .tag {{
    display: inline-block;
    padding: 1px 7px;
    border-radius: 4px;
    border: 1px solid var(--border);
    font-size: 11px;
    color: var(--ink-2);
    font-family: var(--mono);
  }}
  .lev-wrap {{
    display: inline-flex;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
    min-width: 90px;
  }}
  .lev-bar {{
    display: inline-block;
    min-width: 3px;
    height: 6px;
    max-width: 52px;
    border-radius: 3px;
    background: var(--pos);
  }}
  .tracks-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 12px;
    margin-bottom: 14px;
  }}
  .track-card {{
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 12px 14px;
    background: var(--bg);
  }}
  .track-head {{
    display: flex;
    justify-content: space-between;
    font-weight: 600;
    font-size: 13.5px;
    margin-bottom: 8px;
  }}
  .track-metrics {{
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    font-size: 12.5px;
    color: var(--ink-2);
    font-variant-numeric: tabular-nums;
  }}
  .health-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
    gap: 12px;
  }}
  .health-item {{
    border: 1px solid var(--border);
    border-left-width: 3px;
    border-radius: 6px;
    padding: 10px 12px;
  }}
  .sev-warn {{ border-left-color: var(--warn); }}
  .sev-good {{ border-left-color: var(--pos); }}
  .sev-info {{ border-left-color: var(--accent); }}
  .health-title {{ font-weight: 600; font-size: 13px; margin-bottom: 4px; }}
  .health-detail {{ font-size: 12.5px; color: var(--ink-2); }}
  .tl-list {{ display: flex; flex-direction: column; gap: 10px; }}
  .tl-item {{ display: flex; gap: 16px; align-items: baseline; font-size: 13.5px; }}
  .tl-date {{ min-width: 90px; color: var(--accent); font-weight: 600; }}
  .kw-wrap {{ display: flex; flex-wrap: wrap; gap: 8px; }}
  .kw {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 9px;
    border-radius: 999px;
    border: 1px solid var(--border);
    font-size: 12px;
    background: var(--bg);
  }}
  .kw em {{ font-style: normal; color: var(--muted); font-family: var(--mono); font-size: 11px; }}
  .bench-strip {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px 16px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-left: 3px solid var(--pos);
    border-radius: 6px;
    padding: 10px 14px;
    margin-bottom: 18px;
    font-size: 13px;
  }}
  .bench-left {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
  .table-wrap {{ overflow-x: auto; }}
  .tracks-svg {{ margin-bottom: 12px; display: block; }}
  footer {{
    margin-top: 26px;
    padding-top: 14px;
    border-top: 1px solid var(--border);
    font-size: 12px;
    color: var(--muted);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 10px;
  }}
  @media print {{
    body {{ background: #FFFFFF; color: #0F172A; }}
    .wrap {{ max-width: 100%; padding: 12px; }}
    .panel, .kpi, .bench-strip {{ break-inside: avoid; box-shadow: none; }}
  }}
</style>
</head>
<body>
<div class="wrap">
  <header class="masthead">
    <div class="eyebrow">
      <span class="badge">{esc(mode_badge)}</span>
      <span class="mono">{esc(win.get('label', 'all-time'))}</span>
      <span>·</span>
      <span class="mono">{esc(' · '.join(ov.get('active_tools') or ['No active tools']))}</span>
    </div>
    <h1>{esc(headline)}</h1>
    <p class="subhead">{esc(subhead)}</p>
    {f'<div class="exec-note">{esc(exec_summary)}</div>' if exec_summary else ''}
  </header>

  {bench_html}
  <section class="kpis">{kpi_html}</section>

  <section class="panel">
    <h2>
      <span>{"每日人工交互新付费 Token 趋势" if is_zh else "Daily Verified Human Token Spend"}</span>
      <span class="legend"><span><i class="dot" style="background:var(--accent)"></i>{"Verified Human Tokens" if not is_zh else "人工交互新付费 Token（已剥离定时任务）"}</span></span>
    </h2>
    {daily_svg}
  </section>

  <section class="panel">
    <h2>
      <span>{"24 小时工作节律（人工交互 vs 定时任务）" if is_zh else "24-Hour Rhythm (Human vs Automation)"}</span>
      <span class="legend">
        <span><i class="dot" style="background:var(--accent)"></i>{"人工交互" if is_zh else "Human"}</span>
        <span><i class="dot" style="background:var(--auto-bar)"></i>{"定时 Sidecar" if is_zh else "Automation"}</span>
      </span>
    </h2>
    {rhythm_svg}
  </section>

  <section class="panel">
    <h2>{"模型与 Token 经济学（人工交互）" if is_zh else "Model & Token Economics (Human Interactive)"}</h2>
    <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>{"工具" if is_zh else "Tool"}</th>
          <th>{"模型" if is_zh else "Model"}</th>
          <th class="num">{"轮次/线程" if is_zh else "Turns"}</th>
          <th class="num">Spent</th>
          <th class="num">Cache Read</th>
          <th class="num">Leverage</th>
          <th class="num">{"占比" if is_zh else "Share"}</th>
        </tr>
      </thead>
      <tbody>{model_rows_html}</tbody>
    </table>
    </div>
    <p class="muted" style="font-size:12px;margin:10px 0 0">
      {esc(
        (f"另已剥离定时 Sidecar/Automation 消耗 {fmt_tokens(ov.get('automation_spent_tokens'))}（不混入上表）。" if ov.get("automation_spent_tokens") else "")
        + ("注：仅纳入本地可核验的计费口径（Antigravity / Claude Code / Codex / OpenCode）；Cursor 与 Trae token 仅存云端，本工具不联网，故不混入上表。" if is_zh else "Note: Only locally verifiable human token stores are included; scheduled automation and Cursor/Trae cloud-only metrics are isolated.")
      )}
    </p>
  </section>

  <section class="panel">
    <h2>{"双轨分布与核心项目" if is_zh else "Tracks & Active Projects"}</h2>
    {tracks_svg}
    {f'<div class="tracks-grid">{tracks_html}</div>' if tracks_html else ''}
    <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>{"项目" if is_zh else "Project"}</th>
          <th>{"轨道" if is_zh else "Track"}</th>
          <th>{"领域" if is_zh else "Domain"}</th>
          <th>{"编排模式" if is_zh else "Orchestration"}</th>
          <th class="num">{"会话" if is_zh else "Sessions"}</th>
          <th class="num">{"轮次" if is_zh else "Turns"}</th>
          <th class="num">Spent</th>
          <th class="num">Commits</th>
        </tr>
      </thead>
      <tbody>{proj_rows_html or '<tr><td colspan="8" class="muted">No project records.</td></tr>'}</tbody>
    </table>
    </div>
  </section>

  {timeline_html}
  {health_html}

  <section class="panel">
    <h2>{"主题词云与基础设施" if is_zh else "Topics & AI Infrastructure"}</h2>
    <div class="kw-wrap" style="margin-bottom:14px">{kw_html or '<span class="muted">—</span>'}</div>
    <div class="mono muted" style="font-size:12px">{esc(" · ".join(infra_bits))}</div>
  </section>

  <footer>
    <span>100% Local · Read-Only SQLite (mode=ro) · {esc(mode.upper())}</span>
    <span class="mono">ai-review v{esc(meta.get('version', '1.0.0'))} · {esc(meta.get('generated_at', ''))}</span>
  </footer>
</div>
</body>
</html>
"""
    validate_inline_svgs(out_html)
    return out_html


def main() -> int:
    ap = argparse.ArgumentParser(description="Render Glacier Editorial HTML brief for ai-review")
    ap.add_argument("--data", required=True, help="Collected JSON from collect.py")
    ap.add_argument("--narrative", default=None, help="Optional narrative JSON written by agent")
    ap.add_argument("--output", required=True, help="Output HTML file path")
    ap.add_argument("--theme", choices=("light", "dark"), default="light")
    ap.add_argument("--lang", choices=("zh", "en"), default="zh")
    ap.add_argument("--config", default=None, help="Optional config.json path for public privacy audit")
    args = ap.parse_args()

    data = json.loads(Path(args.data).read_text(encoding="utf-8", errors="replace"))
    narrative: dict[str, Any] = {}
    if args.narrative and Path(args.narrative).exists():
        narrative = json.loads(Path(args.narrative).read_text(encoding="utf-8", errors="replace"))

    html_str = render(data, narrative, args.theme, args.lang)
    if (data.get("meta") or {}).get("mode") == "public":
        cfg: dict[str, Any] = {}
        cpath = Path(args.config).expanduser() if args.config else (Path.home() / ".config/ai-review/config.json")
        if cpath.exists():
            try:
                cfg = json.loads(cpath.read_text(encoding="utf-8-sig"))
            except Exception:
                pass
        violations = audit_public_text(html_str, cfg)
        if violations:
            sys.stderr.write(
                f"PUBLIC PRIVACY GATE FAILED ({len(violations)} violation(s)): "
                + json.dumps(violations, ensure_ascii=False)
                + "\n"
            )
            return 2

    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(html_str, encoding="utf-8")
    print(f"HTML OK: {out_p} (theme={args.theme}, lang={args.lang})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
