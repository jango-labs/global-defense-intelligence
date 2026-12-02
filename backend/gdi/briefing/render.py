"""Clean print / save-as-PDF layout for a briefing (server-rendered, no external assets, all text escaped)."""
from html import escape

REGION_LABEL = {"NORTH_AMERICA": "North America", "EUROPE_NATO": "Europe & NATO", "ASIA_PACIFIC": "Asia-Pacific", "MIDDLE_EAST": "Middle East",
                "AFRICA": "Africa", "LATIN_AMERICA": "Latin America"}
DOMAIN_LABEL = {"air": "Air", "land": "Land", "sea": "Sea", "space": "Space", "cyber_ai": "Cyber & AI"}
INDUSTRY_LABEL = {"contract_awards": "Contract awards", "acquisitions": "Major acquisitions", "programs": "New defense programs", "budgets": "Defense budgets",
                  "partnerships": "Industry partnerships", "mergers": "Mergers & acquisitions", "technologies": "Emerging technologies"}


def _points(pts) -> str:
    if not pts:
        return '<p class="none">No sourced developments in this reporting window.</p>'
    out = []
    for p in pts:
        tag = f'<span class="tag {escape(p["basis"])}">{"Confirmed" if p["basis"] == "confirmed" else "Inferred signal"}</span> ' if p.get("basis") else ""
        cites = "".join(f'<sup>[{int(n)}]</sup>' for n in p["cites"])
        out.append(f"<li>{tag}{escape(p['text'])} {cites}</li>")
    return "<ul>" + "".join(out) + "</ul>"


BADGE = {"reported": "Reported", "confirmed": "Confirmed", "analysis": "Analysis", "inferred": "Inferred — not announced"}


def _devs(devs, numbered=False) -> str:
    if not devs:
        return '<p class="none">No sourced developments in this reporting window.</p>'
    out = []
    for i, d in enumerate(devs, 1):
        num = f"<span class='num'>{i}</span>" if numbered else ""
        trans = ""
        if d.get("translated_from"):
            origs = "; ".join(escape(o["title"]) for o in d.get("originals", []) if o.get("language") not in (None, "en"))
            trans = f"<div class='trans'>Translated from {escape(d['translated_from'])}. Original: “{origs}”</div>"
        elif d.get("untranslated_note"):
            trans = f"<div class='trans'>{escape(d['untranslated_note'])}</div>"
        cites = "".join(f"<sup>[{int(n)}]</sup>" for n in d["cites"])
        out.append(f"<div class='dev'>{num}<div><div class='dh'><b>{escape(d['title'])}</b> <span class='tag {escape(d['basis'])}'>{BADGE.get(d['basis'], '')}</span></div>"
                   f"<div>{escape(d['text'])} {cites}</div><div class='src'>{escape(' · '.join(d.get('sources', [])))}</div>{trans}</div></div>")
    return "".join(out)


def _ana(pts, kind) -> str:
    if not pts:
        return '<p class="none">None passed validation for this window.</p>'
    return "<ul>" + "".join(f"<li><span class='tag {kind}'>{BADGE[kind]}</span> {escape(p['text'])} {''.join(f'<sup>[{int(n)}]</sup>' for n in p['cites'])}</li>" for p in pts) + "</ul>"


def render_print(b: dict) -> str:
    s = b["sections"]
    if s.get("version") == 2:
        return render_print_v2(b)
    parts = [f"<h2>Executive Overview</h2>{_points(s.get('executive_overview', []))}", "<h2>Regional Intelligence</h2>"]
    parts += [f"<h3>{l}</h3>{_points(s.get('regions', {}).get(k, []))}" for k, l in REGION_LABEL.items()]
    parts.append("<h2>Defense Domain Intelligence</h2>")
    parts += [f"<h3>{l}</h3>{_points(s.get('domains', {}).get(k, []))}" for k, l in DOMAIN_LABEL.items()]
    parts.append("<h2>Defense Industry Developments</h2>")
    parts += [f"<h3>{l}</h3>{_points(s.get('industry', {}).get(k, []))}" for k, l in INDUSTRY_LABEL.items()]
    parts.append(f"<h2>Strategic Implications</h2>{_points(s.get('implications', []))}")
    parts.append("<h2>Emerging Procurement Signals</h2><p class='note'>Confirmed items are stated in the cited reporting; inferred signals are possibilities suggested by it, not announced procurements.</p>"
                 + _points(s.get("procurement_signals", [])))
    refs = "".join(f"<li value='{c['n']}'>{escape(c['title'])} — {escape(c['source'])}, {escape(c['published_at'][:10])}. <span class='url'>{escape(c['url'])}</span></li>"
                   for c in b["citations"])
    stale = f"<div class='stale'>Stale: {escape(b['stale_reason'] or '')}</div>" if b.get("stale") else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Global Defense Briefing — {escape(b['briefing_date'])}</title>
<style>
@page {{ size: Letter; margin: 18mm 16mm; }}
body {{ font: 10.5pt/1.45 Georgia, 'Times New Roman', serif; color: #111; max-width: 780px; margin: 24px auto; padding: 0 16px; }}
header {{ border-bottom: 2px solid #1d2b5a; padding-bottom: 8px; margin-bottom: 16px; }}
h1 {{ font: 700 20pt/1.1 'Helvetica Neue', Arial, sans-serif; margin: 0; color: #1d2b5a; letter-spacing: .02em; }}
.meta {{ font: 9pt Arial, sans-serif; color: #555; margin-top: 6px; }}
h2 {{ font: 700 13pt Arial, sans-serif; color: #1d2b5a; border-bottom: 1px solid #ccd; padding-bottom: 3px; margin: 20px 0 8px; break-after: avoid; }}
h3 {{ font: 700 9.5pt Arial, sans-serif; text-transform: uppercase; letter-spacing: .06em; color: #3b4a7a; margin: 12px 0 4px; break-after: avoid; }}
ul {{ margin: 0 0 6px 18px; padding: 0; }} li {{ margin: 3px 0; break-inside: avoid; }}
sup {{ color: #3b4a7a; font-size: 7.5pt; }} .none {{ color: #888; font-style: italic; margin: 2px 0 6px; }}
.tag {{ font: 700 7.5pt Arial, sans-serif; border: 1px solid #999; border-radius: 3px; padding: 0 3px; }} .tag.confirmed {{ border-color: #a07c18; color: #7a5c0c; }}
.note {{ font-size: 9pt; color: #555; }} .stale {{ border: 1px solid #c9a227; background: #fff8e1; padding: 6px 8px; margin-bottom: 12px; font: 9pt Arial, sans-serif; }}
ol.refs {{ font-size: 8.5pt; color: #333; }} .url {{ color: #666; word-break: break-all; }}
.noprint {{ margin: 12px 0; font: 10pt Arial, sans-serif; }} @media print {{ .noprint {{ display: none; }} }}
</style></head><body>
<div class="noprint"><button onclick="window.print()">Print / Save as PDF</button></div>
<header><h1>Global Defense Intelligence — Daily Briefing</h1>
<div class="meta">{escape(b['briefing_date'])} · reporting window {escape(b['window_start'][:16].replace('T', ' '))}–{escape(b['window_end'][:16].replace('T', ' '))} UTC · {b['article_count']} source articles · {escape(b['generator'])}</div></header>
{stale}{''.join(parts)}
<h2>Sources</h2><ol class="refs">{refs}</ol>
<p class="note">Every statement is drawn from, and cited to, stored source articles. Model-written sections are validated against the cited items.</p>
</body></html>"""


def render_print_v2(b: dict) -> str:
    s = b["sections"]
    parts = ["<h2>1. Executive summary</h2>" + _devs(s["executive"], numbered=True), "<h2>2. Regional intelligence</h2>"]
    parts += [f"<h3>{l}</h3>{_devs(s['regions'].get(k, []))}" for k, l in REGION_LABEL.items()]
    parts.append("<h2>3. Air, land, sea, space and cyber &amp; AI</h2>")
    parts += [f"<h3>{l}</h3>{_devs(s['domains'].get(k, []))}" for k, l in DOMAIN_LABEL.items()]
    parts.append("<h2>4. Defense industry: contracts &amp; procurement</h2>" + _devs(s["contracts"]) + ("<h3>Industry &amp; budgets</h3>" + _devs(s["industry"]) if s["industry"] else ""))
    parts.append("<h2>5. Strategic implications &amp; emerging trends</h2><p class='note'>Analysis: interpretation of the cited reporting, limited to its facts; not reported fact.</p>"
                 f"<h3>Strategic implications</h3>{_ana(s['implications'], 'analysis')}<h3>Emerging trends</h3>{_ana(s['trends'], 'analysis')}"
                 f"<h3>Emerging procurement signals</h3>{_ana(s['signals'], 'inferred')}")
    refs = "".join(f"<li value='{c['n']}'>{escape(c['title'])} — {escape(c['source'])}, {escape(c['published_at'][:10])}. <span class='url'>{escape(c['url'])}</span></li>" for c in b["citations"])
    stale = f"<div class='stale'>Stale: {escape(b['stale_reason'] or '')}</div>" if b.get("stale") else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Global Defense Briefing — {escape(b['briefing_date'])}</title>
<style>
@page {{ size: Letter; margin: 16mm 15mm; }}
body {{ font: 10.5pt/1.5 Georgia, 'Times New Roman', serif; color: #111; max-width: 800px; margin: 24px auto; padding: 0 16px; }}
header {{ border-bottom: 3px solid #1d2b5a; padding-bottom: 10px; margin-bottom: 14px; }}
.kicker {{ font: 700 8pt Arial, sans-serif; letter-spacing: .18em; text-transform: uppercase; color: #3b4a7a; }}
h1 {{ font: 700 22pt/1.1 'Helvetica Neue', Arial, sans-serif; margin: 6px 0 4px; color: #1d2b5a; }}
.meta {{ font: 8.5pt Arial, sans-serif; color: #555; }}
h2 {{ font: 700 13.5pt Arial, sans-serif; color: #1d2b5a; border-bottom: 1px solid #ccd; padding-bottom: 3px; margin: 22px 0 8px; break-after: avoid; }}
h3 {{ font: 700 8.5pt Arial, sans-serif; text-transform: uppercase; letter-spacing: .08em; color: #3b4a7a; margin: 12px 0 4px; break-after: avoid; }}
.dev {{ display: flex; gap: 10px; margin: 0 0 9px; break-inside: avoid; }} .num {{ font: 700 11pt Arial; color: #1d2b5a; min-width: 18px; }}
.dh b {{ font: 700 10.5pt Arial, sans-serif; }} .src {{ font: 8pt Arial, sans-serif; color: #666; margin-top: 2px; }} .trans {{ font: italic 8pt Georgia; color: #555; }}
.tag {{ font: 700 6.8pt Arial, sans-serif; letter-spacing: .06em; text-transform: uppercase; border: 1px solid #999; border-radius: 3px; padding: 0 3px; vertical-align: 1px; }}
.tag.confirmed {{ border-color: #a07c18; color: #7a5c0c; }} .tag.analysis {{ border-color: #6b4fc4; color: #4b3497; }} .tag.inferred {{ border-color: #c26a1d; color: #9a4f10; }}
ul {{ margin: 0 0 6px 18px; padding: 0; }} li {{ margin: 4px 0; break-inside: avoid; }} sup {{ color: #3b4a7a; font-size: 7pt; }}
.none {{ color: #888; font-style: italic; margin: 2px 0 6px; }} .note {{ font-size: 9pt; color: #555; }}
.stale {{ border: 1px solid #c9a227; background: #fff8e1; padding: 6px 8px; margin-bottom: 12px; font: 9pt Arial, sans-serif; }}
ol.refs {{ font-size: 8.3pt; color: #333; }} .url {{ color: #666; word-break: break-all; }}
.noprint {{ margin: 12px 0; font: 10pt Arial, sans-serif; }} @media print {{ .noprint {{ display: none; }} }}
</style></head><body>
<div class="noprint"><button onclick="window.print()">Print / Save as PDF</button></div>
<header><div class="kicker">Open-source defense intelligence · Daily briefing</div><h1>Global Defense Briefing — {escape(b['briefing_date'])}</h1>
<div class="meta">Reporting window {escape(b['window_start'][:16].replace('T', ' '))}–{escape(b['window_end'][:16].replace('T', ' '))} UTC · {s['meta']['candidates']} reports reviewed · {b['article_count']} cited sources · {escape(b['generator'])}<br>
Labels: Reported = stated in the cited reporting · Confirmed = order/award/signature stated · Analysis = interpretation · Inferred = possible, not announced.</div></header>
{stale}{''.join(parts)}
<h2>Sources</h2><ol class="refs">{refs}</ol>
<p class="note">Every development cites its sources; non-English reporting is translated with the original headline shown. Model-written text is checked against the cited reports before publication.</p>
</body></html>"""
