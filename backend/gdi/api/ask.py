"""Ask GDI endpoints: question answering, data-driven suggestions, stored runs and printable research reports."""
from datetime import datetime
from html import escape

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..ask.answer import AskError, ask
from ..models import AskRun

router = APIRouter()


def _db():
    from .main import db
    yield from db()


class AskContext(BaseModel):
    countries: list[str] = Field(default_factory=list, max_length=6)
    regions: list[str] = Field(default_factory=list, max_length=6)
    domains: list[str] = Field(default_factory=list, max_length=5)
    entities: list[int] = Field(default_factory=list, max_length=6)
    entity_names: dict[str, str] = Field(default_factory=dict)
    since: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    until: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    period_label: str | None = Field(None, max_length=60)
    keywords: list[str] = Field(default_factory=list, max_length=10)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=600)
    context: AskContext | None = None


@router.post("/api/ask", tags=["ask"], summary="Ask GDI: evidence-grounded answer with citations (retrieval first; validated)")
async def ask_endpoint(body: AskRequest, request: Request):
    from .main import client_ip
    ip = client_ip(request)
    ctx = body.context.model_dump() if body.context else None
    if ctx:
        ctx["countries"] = [c.upper() for c in ctx["countries"] if len(c) == 2 and c.isalpha()]
        ctx["keywords"] = [k for k in ctx["keywords"] if isinstance(k, str) and k.isascii() and len(k) <= 30]
    try:
        return await run_in_threadpool(ask, body.question, ctx, ip)
    except AskError as e:
        raise HTTPException(e.status, str(e)) from e


@router.get("/api/ask/suggestions", tags=["ask"], summary="Research questions suggested from what is in the database right now")
def suggestions(s: Session = Depends(_db)):
    out = []
    top = s.execute(text("""select c.name from country_day_stats d join countries c on c.iso2 = d.iso2 where d.day >= current_date - 7
                            group by c.name order by sum(d.n) desc limit 2""")).scalars().all()
    if len(top) == 2:
        out.append(f"Compare defense developments in {top[0]} and {top[1]} over the last 7 days")
    con = s.execute(text("""select e.name from contracts c join entities e on e.id = c.contractor_entity_id where c.status = 'confirmed'
                            group by e.name order by sum(c.value_amount) desc nulls last limit 1""")).scalar()
    if con:
        out.append(f"What contracts has {con} received?")
    tech = s.execute(text("""select e.name from article_entities ae join entities e on e.id = ae.entity_id join articles a on a.id = ae.article_id
                             where e.kind = 'technology' and a.published_at >= now() - interval '30 days' group by e.name order by count(*) desc limit 1""")).scalar()
    if tech:
        out.append(f"What are the latest developments in {tech}?")
    prog = s.execute(text("""select e.name from article_entities ae join entities e on e.id = ae.entity_id join articles a on a.id = ae.article_id
                             where e.kind in ('program','platform') and a.published_at >= now() - interval '30 days' group by e.name order by count(*) desc limit 1""")).scalar()
    if prog:
        out.append(f"Which countries and companies are involved with {prog}?")
    out += ["Which naval procurement announcements were reported in the last 30 days?", "How has reporting on Ukraine changed over the last 60 days?"]
    return {"suggestions": out[:6]}


def _run(s: Session, run_id: int) -> AskRun:
    r = s.get(AskRun, run_id)
    if r is None or not r.answer:
        raise HTTPException(404, "Analysis not found.")
    return r


@router.get("/api/ask/runs/{run_id}", tags=["ask"], summary="A stored analysis (as returned when it was asked)")
def get_run(run_id: int, s: Session = Depends(_db)):
    return _run(s, run_id).answer


BASIS_LABEL = {"confirmed": "Confirmed", "reported": "Reported", "anticipated": "Anticipated", "analysis": "Analysis"}


@router.get("/api/ask/runs/{run_id}/report", tags=["ask"], response_class=HTMLResponse, summary="Research report (print / save as PDF)")
def report(run_id: int, s: Session = Depends(_db)):
    r = _run(s, run_id)
    a = r.answer
    ans = a["answer"]
    num = {src["id"]: n for n, src in enumerate(a["sources"], 1)}

    def cites(ids):
        return "".join(f"<sup>[{num[i]}]</sup>" for i in ids if i in num)

    def items(lst):
        if not lst:
            return "<p class='none'>None.</p>"
        return "<ul>" + "".join(f"<li><span class='tag {escape(x.get('basis', 'reported'))}'>{BASIS_LABEL.get(x.get('basis'), 'Reported')}</span> {escape(x['text'])} {cites(x['citations'])}</li>" for x in lst) + "</ul>"

    srcs = "".join(
        f"<li value='{num[x['id']]}'>{escape(x.get('title') or x.get('text') or '')[:300]} — {escape(x.get('source') or ('GDI ' + x['type']))}"
        f"{', ' + escape((x.get('published_at') or x.get('date') or '')[:10]) if (x.get('published_at') or x.get('date')) else ''}"
        f"{' (official)' if x.get('official') else ''}{' · ' + escape(x['status']) if x.get('status') else ''}"
        f"{'. <span class=url>' + escape(x['url']) + '</span>' if x.get('url') and x['url'].startswith('http') else ''}</li>" for x in a["sources"])
    gen = datetime.fromisoformat(a["generated_at"]).strftime("%Y-%m-%d %H:%M UTC")
    meta = a["meta"]
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>GDI research report #{r.id}</title>
<style>
@page {{ size: Letter; margin: 16mm 15mm; }}
body {{ font: 10.5pt/1.5 Georgia, 'Times New Roman', serif; color: #111; max-width: 800px; margin: 24px auto; padding: 0 16px; }}
header {{ border-bottom: 3px solid #1d2b5a; padding-bottom: 10px; margin-bottom: 14px; }}
.kicker {{ font: 700 8pt Arial, sans-serif; letter-spacing: .18em; text-transform: uppercase; color: #3b4a7a; }}
h1 {{ font: 700 18pt/1.2 'Helvetica Neue', Arial, sans-serif; margin: 6px 0; color: #1d2b5a; }}
h2 {{ font: 700 12.5pt Arial, sans-serif; color: #1d2b5a; border-bottom: 1px solid #ccd; padding-bottom: 3px; margin: 20px 0 8px; }}
.meta {{ font: 8.5pt Arial, sans-serif; color: #555; }} ul {{ margin: 0 0 6px 18px; padding: 0; }} li {{ margin: 4px 0; break-inside: avoid; }}
.tag {{ font: 700 6.8pt Arial, sans-serif; letter-spacing: .06em; text-transform: uppercase; border: 1px solid #999; border-radius: 3px; padding: 0 3px; }}
.tag.confirmed {{ border-color: #a07c18; color: #7a5c0c; }} .tag.analysis {{ border-color: #6b4fc4; color: #4b3497; }} .tag.anticipated {{ border-color: #c26a1d; color: #9a4f10; }}
sup {{ color: #3b4a7a; font-size: 7pt; }} .none {{ color: #888; font-style: italic; }} ol {{ font-size: 8.5pt; color: #333; }} .url {{ color: #666; word-break: break-all; }}
.note {{ font: 8.5pt Arial, sans-serif; color: #555; }} .noprint {{ margin: 12px 0; font: 10pt Arial, sans-serif; }} @media print {{ .noprint {{ display: none; }} }}
</style></head><body>
<div class="noprint"><button onclick="window.print()">Print / Save as PDF</button></div>
<header><div class="kicker">Global Defense Intelligence · Research report</div><h1>{escape(a['question'])}</h1>
<div class="meta">Reporting period: {escape(a['period_label'])} · Generated {gen} · Analysis #{r.id} · {escape(meta['provider'])}{(':' + escape(meta['model'])) if meta.get('model') else ''} · outcome: {escape(meta['outcome'])}</div></header>
<h2>Executive summary</h2><p>{escape(ans.get('summary') or '')} {cites(ans.get('summary_citations', []))}</p>
<h2>Findings</h2>{items(ans['findings'])}
<h2>Analysis and implications</h2><p class="note">Interpretation of the cited sources, not reported fact.</p>{items(ans['analysis'])}
<h2>Evidence gaps</h2>{"<ul>" + "".join(f"<li>{escape(g)}</li>" for g in ans['gaps']) + "</ul>" if ans['gaps'] else "<p class='none'>None identified.</p>"}
<h2>Supporting sources</h2><ol>{srcs}</ol>
<p class="note">Labels: Confirmed = stated by an official source or record; Reported = stated by news reporting; Anticipated = expected, not announced; Analysis = interpretation.
Every statement was checked automatically against its cited sources; statements introducing unsupported names, numbers or amounts were removed before publication.</p>
</body></html>"""
    return HTMLResponse(html, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"})
