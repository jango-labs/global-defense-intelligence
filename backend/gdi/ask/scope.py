"""Deterministic question understanding for Ask GDI (no model involved): countries, regions, domains, entities, reporting
period, intent and search keywords, plus follow-up context carry-over. Unit-tested."""
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone

from ..classify.gazetteer import REGION_RE

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], 1)}
MONTHS |= {m[:3]: i for m, i in list(MONTHS.items())} | {"sept": 9}
DOMAIN_WORDS = {
    "air": r"air ?force|aircraft|fighter|aviation|airspace|air defen[cs]e|bomber|helicopter|drone|uav|uas|missile defen[cs]e|\bair\b",
    "land": r"\barmy\b|armies|tank|armou?r|artillery|howitzer|ground forces|land forces|infantry|\bland\b|munition",
    "sea": r"\bnavy\b|navies|naval|ship|frigate|destroyer|submarine|maritime|fleet|carrier|\bsea\b",
    "space": r"\bspace\b|satellite|orbit|launch vehicle|space force",
    "cyber_ai": r"cyber|\bai\b|artificial intelligence|machine learning|autonom|software|data|digital|c2\b|command and control",
}
REGION_NAMES = {"NORTH_AMERICA": r"north america", "EUROPE_NATO": r"europe|european|nato", "ASIA_PACIFIC": r"asia|asia-pacific|indo-pacific|pacific",
                "MIDDLE_EAST": r"middle east|gulf states|persian gulf", "AFRICA": r"africa|african", "LATIN_AMERICA": r"latin america|south america|central america|caribbean"}
INTENTS = {
    "compare": r"\bcompar\w*|\bversus\b|\bvs\.?\b|\bdifference|\bwhich (country|countries|of)\b|\brank\w*",
    "contracts": r"contract\w*|\baward\w*|procure\w*|\border\w*|\bbuy\w*|\bbought\b|purchas\w*|\bdeal\w*|acquisition\w*|spend\w*|obligat\w*|\btender\w*",
    "trend": r"\btrend\w*|over time|\bincreas\w*|\bdeclin\w*|\bhistor\w*|\bchang\w*|week by week|\bmomentum\b|\bgrowth\b",
    "technology": r"technolog\w*|emerging|hypersonic|\bai\b|artificial intelligence|autonom\w*|laser|directed energy|quantum|counter-?drone|c-uas|swarm",
}
STOP = set("""a an the and or of to in on for with from by at as is are was were be been being this that these those it its into over about what which who whom
whose when where why how do does did done have has had can could should would will may might shall show tell me give list find any all some most more much
many latest recent recently new news report reports reporting article articles source sources please about regarding between during within since last past
next this week weeks month months year years day days today yesterday us our we you i they them their there here vs versus compare comparison
than then also between among across per each other like just only still very really include including summary summarize analysis analyse analyze
intelligence defense defence military happened happening happen going developments development activity activities status update updates overview
contract contracts award awards awarded procurement procure procured order orders ordered buy buys buying bought purchase purchases deal deals
acquisition acquisitions spending spend received receive receives win wins won relationship relationships connection connections related
country countries trend trends change changes increase decrease compare compared comparing which whose biggest largest top main key notable important""".split())
REFERS = re.compile(r"\b(those|these|them|they|their|its|it|that|this company|the company)\b", re.I)
FOLLOWUP = re.compile(r"^\s*(and|also|what about|how about|and what|compare (that|this|it)|same for|now for|then)\b|\b(they|them|their|it|its|that|those|these|he|she)\b", re.I)


@dataclass
class Scope:
    question: str
    countries: list[str] = field(default_factory=list)
    regions: list[str] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)
    entities: list[int] = field(default_factory=list)
    entity_names: dict[int, str] = field(default_factory=dict)
    since: str | None = None
    until: str | None = None
    period_label: str | None = None
    intents: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    inherited: list[str] = field(default_factory=list)
    unknown_terms: list[str] = field(default_factory=list)
    technologies: list[str] = field(default_factory=list)
    keywords_extra: list[str] = field(default_factory=list)
    anchor: list[int] = field(default_factory=list)   # previous turn's entities when a follow-up narrows them ("which of those...")

    def as_dict(self) -> dict:
        return asdict(self)


def _month_range(mon: int, year: int) -> tuple[date, date]:
    start = date(year, mon, 1)
    end = (date(year + (mon == 12), mon % 12 + 1, 1) - timedelta(days=1))
    return start, end


def parse_period(q: str, today: date) -> tuple[date | None, date | None, str | None]:
    ql = q.lower()
    m = re.search(r"\b(?:last|past|previous)\s+(\d{1,3})\s+(day|week|month)s?\b", ql)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        days = n * {"day": 1, "week": 7, "month": 30}[unit]
        return today - timedelta(days=days - 1), today, f"last {n} {unit}{'s' if n > 1 else ''}"
    if re.search(r"\b(?:last|past)\s+(week)\b", ql):
        return today - timedelta(days=6), today, "last 7 days"
    if re.search(r"\b(?:last|past)\s+month\b", ql):
        return today - timedelta(days=29), today, "last 30 days"
    if re.search(r"\bthis week\b", ql):
        return today - timedelta(days=today.weekday()), today, "this week"
    if re.search(r"\bthis month\b", ql):
        return today.replace(day=1), today, "this month"
    if re.search(r"\btoday\b", ql):
        return today, today, "today"
    if re.search(r"\byesterday\b", ql):
        return today - timedelta(days=1), today - timedelta(days=1), "yesterday"
    m = re.search(r"\b(\d{4}-\d{2}-\d{2})\s*(?:to|-|–|and|until)\s*(\d{4}-\d{2}-\d{2})\b", ql)
    if m:
        a, b = date.fromisoformat(m.group(1)), date.fromisoformat(m.group(2))
        return min(a, b), max(a, b), f"{min(a, b)} to {max(a, b)}"
    mon_rx = "|".join(sorted(MONTHS, key=len, reverse=True))
    m = re.search(rf"\bsince\s+({mon_rx})\.?\s*(\d{{1,2}})?(?:,?\s*(\d{{4}}))?\b", ql)
    if m:
        mon, day, yr = MONTHS[m.group(1)], int(m.group(2) or 1), int(m.group(3) or today.year)
        start = date(yr if date(yr, mon, 1) <= today else yr - 1, mon, min(day, 28))
        return start, today, f"since {start.isoformat()}"
    m = re.search(rf"\b(?:in|during|for|of)\s+({mon_rx})\.?(?:\s+(\d{{4}}))?\b", ql)
    if m:
        mon = MONTHS[m.group(1)]
        yr = int(m.group(2)) if m.group(2) else (today.year if mon <= today.month else today.year - 1)
        a, b = _month_range(mon, yr)
        return a, min(b, today), f"{m.group(1).capitalize()} {yr}"
    if re.search(r"\b(recent|recently|latest|lately|new)\b", ql):
        return today - timedelta(days=13), today, "last 14 days"
    return None, None, None


def alias_index_kind(alias_index, eid: int) -> str | None:
    key = f"id:{eid}"
    return next((e.kind for e in alias_index.entries if e.entity_key == key), None)


def parse(question: str, gazetteer, alias_index, today: date | None = None, context: dict | None = None) -> Scope:
    today = today or datetime.now(timezone.utc).date()
    q = re.sub(r"\s+", " ", question).strip()
    sc = Scope(question=q)
    seen = []
    for h in gazetteer.find(q):
        if h.iso2 not in seen:
            seen.append(h.iso2)
    sc.countries = seen[:6]
    ql = q.lower()
    sc.regions = [k for k, rx in REGION_NAMES.items() if re.search(rf"\b({rx})\b", ql)] or [k for k, rx in REGION_RE.items() if rx.search(q)]
    sc.domains = [d for d, rx in DOMAIN_WORDS.items() if re.search(rx, ql)]
    ents = []
    for m in alias_index.find(q):
        eid = int(m.key[3:]) if m.key.startswith("id:") else None
        if eid and eid not in ents:
            ents.append(eid)
            sc.entity_names[eid] = m.text
    # technologies are concepts, not filters: their words become keywords (entity links for technologies are sparse)
    tech = [e for e in ents if alias_index_kind(alias_index, e) == "technology"]
    for e in tech:
        sc.keywords_extra = getattr(sc, "keywords_extra", []) + re.findall(r"[a-z][a-z0-9\-]{2,}", sc.entity_names[e].lower())
    sc.entities = [e for e in ents if e not in tech][:6]
    sc.technologies = [sc.entity_names[e] for e in tech]
    a, b, label = parse_period(q, today)
    if a:
        sc.since, sc.until, sc.period_label = a.isoformat(), b.isoformat(), label
    sc.intents = [k for k, rx in INTENTS.items() if re.search(rx, ql)]
    if len(sc.countries) + len(sc.entities) >= 2 and re.search(r"\b(and|vs\.?|versus|compared?|or)\b", ql):
        sc.intents = sorted(set(sc.intents) | {"compare"})
    # keywords: content words not already captured as scope
    scope_text = " ".join([*(h.alias for h in gazetteer.find(q)), *(m.text for m in alias_index.find(q))]).lower()
    words = re.findall(r"[a-z][a-z0-9\-]{2,}", ql)
    tech_words = getattr(sc, "keywords_extra", [])
    domain_vocab = re.compile("|".join(DOMAIN_WORDS.values()))
    region_vocab = re.compile("|".join(REGION_NAMES.values()))
    # domain/topic words stay keywords (they are topical); only entity/country surface forms, months and stop words are removed
    sc.keywords = [w for w in dict.fromkeys(tech_words + words) if w not in STOP and (w in tech_words or w not in scope_text) and w not in MONTHS
                   and not region_vocab.fullmatch(w)][:10]
    # capitalised terms that resolve to nothing known (e.g. a place or programme GDI has never seen) - used to detect evidence gaps
    known = scope_text + " " + " ".join(sc.entity_names.values()).lower()
    from ..briefing.v2 import _is_common
    vocab = re.compile("|".join(list(DOMAIN_WORDS.values()) + list(REGION_NAMES.values())), re.I)
    sc.unknown_terms = [w for w in dict.fromkeys(re.findall(r"\b[A-Z][a-zA-Z0-9\-]{2,}\b", q))
                        if w.lower() not in known and w.lower() not in STOP and w.lower() not in MONTHS and not vocab.fullmatch(w)
                        and not _is_common(w) and not gazetteer.find(w)][:5]
    # follow-up: inherit unspecified dimensions from the previous turn
    # a question that names something GDI has never seen ("the Atlantis navy") brings its own subject: nothing is carried over into it
    if context and not sc.unknown_terms and (FOLLOWUP.search(q) or not (sc.countries or sc.entities or sc.regions)):
        for dim in ("countries", "entities", "regions", "domains"):
            if not getattr(sc, dim) and context.get(dim):
                setattr(sc, dim, list(context[dim])[:6]); sc.inherited.append(dim)
        if not sc.since and context.get("since"):
            sc.since, sc.until, sc.period_label = context["since"], context.get("until"), context.get("period_label")
            sc.inherited.append("period")
        if context.get("entity_names"):
            sc.entity_names = {int(k): v for k, v in context["entity_names"].items()} | sc.entity_names
        # "which of those were for X?": X narrows the previous subject instead of replacing it
        if sc.entities and context.get("entities") and REFERS.search(q) and "entities" not in sc.inherited:
            sc.anchor = [int(e) for e in context["entities"] if int(e) not in sc.entities][:6]
            if sc.anchor:
                sc.inherited.append("anchor")
        if not sc.keywords and context.get("keywords"):
            sc.keywords = list(context["keywords"]); sc.inherited.append("keywords")
    return sc
