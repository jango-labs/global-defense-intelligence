"""Deterministic article classification (pure function, unit-tested).

Every decision records its basis so the UI and the briefing can explain it. When evidence is weak the result
is marked `uncertain` rather than guessed."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .gazetteer import ALLIANCE_RE, Gazetteer, regions_in
from .lexicon import ARTICLE_TYPES, DEFENSE_SIGNAL, DOMAIN_TERMS, ENTITY_CANON, ENTITY_RX, TYPE_PRIORITY

VERSION = "rules-1.4"
TITLE_W = 2.5
US_SERVICE_TERMS = ("Army", "Navy", "Air Force", "Marine Corps", "Space Force", "Coast Guard", "National Guard", "Pentagon", "Congress", "Hegseth",
                    "Joint Chiefs", "Missile Defense Agency", "DARPA", "CDAO", "DIU", "Defense Innovation Unit", "combatant command", "INDOPACOM",
                    "EUCOM", "CENTCOM", "AFRICOM", "SOUTHCOM", "NORTHCOM", "SOCOM", "STRATCOM", "Space Command", "Cyber Command", "Golden Dome",
                    "Columbia-class", "Virginia-class", "Constellation-class", "Arleigh Burke", "B-21", "F-47", "Sentinel ICBM", "Vice Adm.", "Rear Adm.",
                    "Lt. Gen.", "Maj. Gen.", "Brig. Gen.", "Gen. ", "Adm. ", "Sen. ", "Rep. ", "NDAA", "GAO", "CBO")


@dataclass
class SourceMeta:
    kind: str = "journalism"           # journalism | official | analysis
    home_iso2: str | None = None        # official national source
    hint_domains: list[str] = field(default_factory=list)
    us_centric: bool = False            # outlet whose unqualified "Army/Navy/Pentagon" means the US
    general_interest: bool = False      # filter source


@dataclass
class Classification:
    countries: list[dict]               # [{iso2, role, score, method}]
    primary_iso2: str | None
    scope: str                          # national | multinational | regional | global
    region_codes: list[str]
    domains: list[dict]                 # [{domain, score, method}]
    article_type: str
    entities: list[tuple[str, str, int]]  # (kind, name, mentions)
    defense_signal: int
    relevance: float
    relevance_basis: dict
    confidence: float
    status: str                         # classified | uncertain
    notes: list[str]


def defense_signal(title: str, text: str) -> int:
    return len(DEFENSE_SIGNAL.findall(title or "")) * 2 + len(DEFENSE_SIGNAL.findall(text or ""))


def detect_countries(gz: Gazetteer, title: str, text: str, src: SourceMeta) -> tuple[list[dict], str | None, list[str]]:
    notes: list[str] = []
    score: dict[str, float] = defaultdict(float)
    first_pos: dict[str, int] = {}
    in_title: set[str] = set()
    for h in gz.find(title):
        score[h.iso2] += TITLE_W * h.weight
        in_title.add(h.iso2)
        first_pos.setdefault(h.iso2, h.start)
    for h in gz.find(text):
        score[h.iso2] += 1.0 * h.weight
        first_pos.setdefault(h.iso2, 10_000 + h.start)
    found = {k: round(v, 2) for k, v in score.items() if v >= 0.9}
    primary = None
    method = "gazetteer"
    if found:
        # rank: score, then title presence, then earliest mention
        ranked = sorted(found, key=lambda k: (-found[k], k not in in_title, first_pos.get(k, 99_999)))
        primary = ranked[0]
        # an official national source speaking about itself keeps its own country unless another clearly dominates
        if src.home_iso2 and src.home_iso2 in found and found[primary] < 1.6 * found[src.home_iso2]:
            primary = src.home_iso2
    elif src.home_iso2:
        primary, method = src.home_iso2, "source-home"
        found[primary] = 0.6
        notes.append("primary country from official source's home country")
    elif src.us_centric and any(t in (title + " " + text) for t in US_SERVICE_TERMS):
        primary, method = "US", "outlet-default"
        found[primary] = 0.5
        notes.append("primary country inferred: U.S.-focused outlet referring to U.S. services")
    out = []
    for iso2, sc in sorted(found.items(), key=lambda kv: -kv[1]):
        out.append({"iso2": iso2, "role": "primary" if iso2 == primary else "mentioned", "score": sc,
                    "method": method if iso2 == primary else "gazetteer"})
    return out, primary, notes


def classify_domains(title: str, text: str, src: SourceMeta) -> list[dict]:
    sc: dict[str, float] = {}
    for d, pats in DOMAIN_TERMS.items():
        s = 0.0
        for rx, w in pats:
            s += TITLE_W * w * len(rx.findall(title or "")) + w * len(rx.findall(text or ""))
        sc[d] = s
    for d in src.hint_domains:
        sc[d] = sc.get(d, 0) + 1.5
    top = max(sc.values()) if sc else 0
    keep = [d for d, s in sorted(sc.items(), key=lambda kv: -kv[1]) if s >= 2.5 and s >= 0.45 * top][:3]
    res = [{"domain": d, "score": round(sc[d], 2), "method": "lexicon" if sc[d] - (1.5 if d in src.hint_domains else 0) >= 2.5 else "source-hint"} for d in keep]
    return res


def classify_type(title: str, text: str) -> tuple[str, dict]:
    sc: Counter = Counter()
    for name, rx, w in ARTICLE_TYPES:
        sc[name] += TITLE_W * w * len(rx.findall(title or "")) + w * len(rx.findall(text or ""))
    if not sc or max(sc.values()) < 2:
        return "other", dict(sc)
    best = max(sc.values())
    for name in TYPE_PRIORITY:  # priority among near-ties
        if sc[name] >= 0.8 * best:
            return name, dict(sc)
    return "other", dict(sc)


def extract_entities(title: str, text: str) -> list[tuple[str, str, int]]:
    blob = f"{title}\n{text}"
    found: Counter = Counter()
    for kind, name, rx in ENTITY_RX:
        n = len(rx.findall(blob))
        if n:
            found[(kind, ENTITY_CANON.get(name, name))] += n
    return [(k, n, c) for (k, n), c in found.most_common()]


SOURCE_W = {"official": 1.0, "journalism": 0.85, "analysis": 0.8}
TYPE_W = {"contract_award": 1.0, "procurement": 0.95, "budget": 0.9, "industrial": 0.8, "research_development": 0.75, "technology": 0.75,
          "policy": 0.7, "operational": 0.7, "exercise": 0.6, "other": 0.4}


def classify(gz: Gazetteer, title: str, text: str | None, src: SourceMeta) -> Classification:
    text = text or ""
    notes: list[str] = []
    countries, primary, cnotes = detect_countries(gz, title, text, src)
    notes += cnotes
    regions = regions_in(f"{title} {text}")
    alliances = ALLIANCE_RE.findall(f"{title} {text}")
    significant = [c for c in countries if c["score"] >= 1.0]
    bilateral = len(significant) >= 2 and significant[1]["score"] >= 0.7 * significant[0]["score"]
    if len(significant) >= 3 or bilateral or (alliances and len(significant) >= 2):
        scope = "multinational"
    elif primary and countries[0]["method"] != "gazetteer" and regions:
        scope = "regional"
    elif primary:
        scope = "national"
    elif regions:
        scope = "regional"
    else:
        scope = "global"
    domains = classify_domains(title, text, src)
    atype, type_scores = classify_type(title, text)
    ents = extract_entities(title, text)
    sig = defense_signal(title, text)

    src_w = SOURCE_W.get(src.kind, 0.8) * (0.75 if src.general_interest else 1.0)
    country_conf = 1.0 if primary and countries and countries[0]["method"] == "gazetteer" else (0.6 if primary else (0.5 if scope in ("regional", "multinational") else 0.3))
    dom_conf = min(1.0, (domains[0]["score"] / 6) if domains else 0.0)
    basis = {
        "source": round(src_w, 2), "type": TYPE_W[atype], "signal": round(min(1.0, sig / 5), 2),
        "entities": round(min(1.0, len(ents) / 4), 2), "country": country_conf, "domain": round(dom_conf, 2),
        "weights": {"source": 0.2, "type": 0.25, "signal": 0.2, "entities": 0.1, "country": 0.1, "domain": 0.15},
    }
    relevance = round(100 * sum(basis[k] * w for k, w in basis["weights"].items()), 1)
    confidence = round((country_conf + (dom_conf if domains else 0.2)) / 2, 2)
    # status: "classified" = defense-relevant and placed (a domain-less item is still classified; it simply belongs to
    # no domain tab). "uncertain" = the evidence is insufficient: weak relevance, or neither a country/region nor a domain.
    status = "classified"
    if not domains:
        notes.append("no specific defense domain established (shown under all domains only)")
    weak = sig < (2 if src.general_interest else 1)
    if weak and not domains:
        status = "uncertain"; notes.append("weak defense-relevance signal")
    elif not domains and scope == "global":
        status = "uncertain"; notes.append("neither a country/region nor a domain could be established")
    return Classification(countries, primary, scope, sorted(set(regions)), domains, atype, ents, sig, relevance,
                          basis | {"type_scores": type_scores}, confidence, status, notes)
