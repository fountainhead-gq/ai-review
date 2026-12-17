# Visual Specification — Glacier Editorial (`ai-review`)

The visual deliverable is a self-contained single-page HTML brief (`render_html.py`) designed with a calm, high-clarity **Glacier Editorial** aesthetic—built for reading, browser inspection, and clean PNG export.

## 1. Design Tokens

### Light Mode (Default — Glacier Paper)
- Canvas background: `#F7FAFC`
- Card / Panel surface: `#FFFFFF`
- Hairline border: `#E2E8F0` (subtle accent rule `#CBD5E1`)
- Primary ink: `#0F172A`
- Secondary ink: `#334155`
- Muted metadata ink: `#526277` (WCAG AA ≥ 5.8:1 on `#F7FAFC`)
- Primary accent (Glacier Blue): `#0284C7` (soft tint `#E0F2FE`)
- Positive / leverage accent (Teal): `#0D9488` (soft tint `#CCFBF1`)
- Health / caution accent (Amber): `#B45309` (soft tint `#FEF3C7`)

### Dark Mode (Optional `--theme dark` — Deep Slate Ink)
- Canvas background: `#0B1120`
- Card / Panel surface: `#111827`
- Hairline border: `#1E293B`
- Primary ink: `#F1F5F9`
- Secondary ink: `#CBD5E1`
- Muted metadata ink: `#94A3B8`
- Primary accent: `#38BDF8`
- Positive accent: `#2DD4BF`
- Caution accent: `#FBBF24`

## 2. Typography & Layout Rules

- **Font stack**: System UI sans-serif (`-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif`) + monospace (`ui-monospace, "SF Mono", Menlo, Consolas, monospace`) for numerals and tags. Zero external CDN/font requests.
- **Tabular numerals**: Apply `font-variant-numeric: tabular-nums` on every KPI, table number, and axis label.
- **Max container width**: `1080px`, generous breathing room (`28px–36px` page padding, `20px–24px` section gaps).
- **Hairline discipline**: Prefer `1px solid` borders and subtle whitespace separation over heavy drop shadows or frosted-glass blurs.

## 3. Anti-AI Aesthetic Guardrails

- **No** purple-to-green neon gradients, glowing orbs, or dark cyber-grid backgrounds.
- **No** decorative emoji bullets in headings or KPI cards.
- **No** forced viral analogies or third-party plugin install CTA banners in the footer.
- **Honest empty states**: Missing or unverified metrics (e.g., Cursor/Trae cloud-only tokens) render as `—` with a concise footnote—never zero-filled as if verified or estimated as billing tokens.

## 4. Inline SVG Chart Hygiene

- Every inline `<svg>` must declare an explicit `viewBox`, XML-escape all dynamic labels via `html.escape(..., quote=True)`, and use crisp `1px` gridlines at low opacity (`0.12–0.18`).
- **24h Rhythm Chart**: Distinguish **Human Interactive** activity (Glacier Blue `#0284C7`) from **Scheduled Automation / Sidecar** runs (Muted Slate `#94A3B8`) so automated cron spikes never distort human rhythm analysis.
- **Daily Trend Chart**: Plot active-window verified tokens + sessions across dates without label overlap.

## 5. Exporting to PNG (Optional)

Because the output is a self-contained HTML file with no external assets, you can export a crisp static image using headless Edge or Chrome:

```powershell
# Windows (Edge)
msedge --headless --disable-gpu --screenshot="ai-review.png" --window-size=1200,2200 "file:///path/to/ai-review.html"
```

```bash
# macOS / Linux (Chrome / Chromium)
google-chrome --headless --screenshot="ai-review.png" --window-size=1200,2200 "file:///path/to/ai-review.html"
```
