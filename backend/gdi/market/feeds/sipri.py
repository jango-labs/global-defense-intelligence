"""SIPRI Military Expenditure Database: annual public Excel file (open sources; non-commercial use with attribution).

Parsed with the standard library only (an .xlsx is a zip of XML), so no new dependency. Values are stored exactly as published with their unit
and price basis; "..." (unavailable) and "xxx" (not independent) cells are skipped; estimates are not distinguished by the file's colouring, so
`is_estimate` stays false. Country names are matched to ISO codes through the countries table plus an explicit alias table; unmatched names are
reported, never guessed."""
import io
import logging
import re
import zipfile
from datetime import date
from xml.etree import ElementTree as ET

import httpx
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ...config import settings
from ...db import session
from ...models import BudgetFigure
from . import common

PAGE = "https://www.sipri.org/databases/milex"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
SHEETS = {"Constant (2024) US$": ("milex_constant_usd", "US$ million", "constant 2024 prices and exchange rates"),
          "Current US$": ("milex_current_usd", "US$ million", "current prices"),
          "Share of GDP": ("milex_gdp_share", "% of GDP", "share of GDP (published as a fraction)")}
ALIASES = {"türkiye": "TR", "turkey": "TR", "korea, south": "KR", "south korea": "KR", "korea, north": "KP", "russia": "RU", "czechia": "CZ", "czech republic": "CZ",
           "côte d'ivoire": "CI", "cote d'ivoire": "CI", "congo, dr": "CD", "congo, democratic republic": "CD", "congo, republic": "CG", "cabo verde": "CV",
           "eswatini": "SZ", "syria": "SY", "viet nam": "VN", "vietnam": "VN", "iran": "IR", "laos": "LA", "brunei": "BN", "myanmar": "MM", "moldova": "MD",
           "north macedonia": "MK", "united states of america": "US", "united states": "US", "uk": "GB", "united kingdom": "GB", "gambia, the": "GM", "the gambia": "GM",
           "bosnia and herzegovina": "BA", "kyrgyzstan": "KG", "china": "CN", "taiwan": "TW", "timor-leste": "TL", "tanzania": "TZ", "bolivia": "BO",
           "venezuela": "VE", "kosovo": "XK", "palestine": "PS", "UAE": "AE", "united arab emirates": "AE", "oman": "OM", "libya": "LY", "yemen": "YE",
           "cape verde": "CV", "central african republic": "CF", "equatorial guinea": "GQ", "south sudan": "SS", "dominican republic": "DO", "timor leste": "TL", "kyrgyz republic": "KG", "slovakia": "SK", "luxembourg": "LU", "malta": "MT", "ireland": "IE", "netherlands": "NL"}
log = logging.getLogger("gdi.market.sipri")


def find_xlsx_url(html: str) -> str | None:
    m = re.search(r'href="((?:https?:)?//www\.sipri\.org/sites/default/files/[^"]*Milex[^"]*\.xlsx)"', html, re.I) or re.search(r'href="(/sites/default/files/[^"]*Milex[^"]*\.xlsx)"', html, re.I)
    if not m:
        return None
    u = m.group(1)
    return ("https:" + u) if u.startswith("//") else ("https://www.sipri.org" + u if u.startswith("/") else u)


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_sheets(data: bytes) -> dict[str, list[list[str | None]]]:
    z = zipfile.ZipFile(io.BytesIO(data))
    ss = [("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"]))) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)]
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    out = {}
    for sh in wb.find("m:sheets", NS):
        rid = sh.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        if sh.get("name") not in SHEETS:
            continue
        root = ET.fromstring(z.read("xl/" + rels[rid]))
        rows = []
        for row in root.find("m:sheetData", NS):
            cells: dict[int, str | None] = {}
            for c in row:
                v = c.find("m:v", NS)
                if v is None:
                    continue
                cells[_col(c.get("r"))] = ss[int(v.text)] if c.get("t") == "s" else v.text
            if cells:
                rows.append([cells.get(i) for i in range(max(cells) + 1)])
        out[sh.get("name")] = rows
    return out


def name_map(s: Session) -> dict[str, str]:
    m = {n.lower(): i for i, n in s.execute(text("select iso2, name from countries")).all()}
    m.update({k.lower(): v for k, v in ALIASES.items()})
    return m


def extract(rows: list[list], names: dict[str, str], metric: str) -> tuple[list[tuple[str, int, float]], list[str]]:
    """Returns ([(iso2, year, value)], unmatched country names). The header row is the first row whose cells include several four-digit years."""
    hdr_i, years = None, {}
    for i, r in enumerate(rows[:30]):
        ys = {j: int(float(v)) for j, v in enumerate(r) if v and re.fullmatch(r"(19|20)\d\d(\.0)?", str(v).strip())}
        if len(ys) >= 5:
            hdr_i, years = i, ys
            break
    if hdr_i is None:
        return [], []
    vals, unmatched = [], []
    for r in rows[hdr_i + 1:]:
        if not r or not r[0] or all(c is None for c in r[1:]):
            continue
        name = str(r[0]).strip()
        iso = names.get(name.lower()) or names.get(re.sub(r"\s*\[.*?\]", "", name).lower())
        if iso is None:
            if any(re.fullmatch(r"-?\d+(\.\d+)?", str(c or "")) for c in r[1:]):
                unmatched.append(name)
            continue
        for j, y in years.items():
            v = r[j] if j < len(r) else None
            if v is None or not re.fullmatch(r"-?\d+(\.\d+)?(E-?\d+)?", str(v).strip()):
                continue
            x = float(v)
            vals.append((iso, y, x * 100.0 if metric == "milex_gdp_share" else x))
    return vals, unmatched


def store(s: Session, sheets: dict[str, list[list]], source_id: int) -> dict:
    names = name_map(s)
    valid = {i for (i,) in s.execute(text("select iso2 from countries")).all()}
    res = {"figures": 0, "countries": set(), "unmatched": set()}
    for sheet, (metric, unit, basis) in SHEETS.items():
        vals, unmatched = extract(sheets.get(sheet, []), names, metric)
        res["unmatched"].update(unmatched)
        rows = [{"iso2": i, "year": y, "metric": metric, "value": v, "unit": unit if metric != "milex_gdp_share" else "% of GDP", "basis": basis, "source_id": source_id}
                for i, y, v in vals if i in valid]
        for k in range(0, len(rows), 1000):
            stmt = insert(BudgetFigure).values(rows[k:k + 1000])
            stmt = stmt.on_conflict_do_update(constraint="uq_budget_fig", set_={"value": stmt.excluded.value, "unit": stmt.excluded.unit, "basis": stmt.excluded.basis})
            s.execute(stmt)
        res["figures"] += len(rows)
        res["countries"].update(r["iso2"] for r in rows)
    return {"figures": res["figures"], "countries": len(res["countries"]), "unmatched": sorted(res["unmatched"])[:30]}


def run() -> dict:
    with session() as s:
        sid = common.source_id(s, "sipri_milex")
        last = s.scalar(text("select max(retrieved_at) from budget_figures where source_id = :i"), {"i": sid}) if sid else None
    if not sid:
        return {"skipped": "source disabled"}
    if last is not None and (date.today() - last.date()).days < 7:
        return {"skipped": "checked within 7 days"}
    try:
        with httpx.Client(headers={"User-Agent": settings().user_agent}, timeout=httpx.Timeout(90, connect=15), follow_redirects=True) as c:
            url = find_xlsx_url(c.get(PAGE).text)
            if not url:
                raise RuntimeError("download link not found on the SIPRI page")
            data = c.get(url).content
        sheets = read_sheets(data)
    except Exception as e:  # noqa: BLE001
        with session() as s:
            common.record_error(s, "sipri_milex", f"{type(e).__name__}: {str(e)[:200]}")
        return {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    with session() as s:
        return store(s, sheets, sid)
