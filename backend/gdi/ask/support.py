"""Claim-level support checking for Ask GDI.

The earlier validator proved only that every name and number in a statement occurred somewhere in the cited sources. That lets a
statement recombine true fragments into a false relationship (the right amount with the wrong recipient; two companies that merely
appear in the same article). This module checks that ONE cited evidence item supports the statement as a whole:

* single-item binding - all the statement's atoms (organisations, programmes, countries, amounts, dates, numbers, other names) must
  come from the same evidence item; for articles, from the headline or one sentence (never stitched across sentences);
* roles - who received, who awarded, which country bought: read from the statement with the same positional rules the knowledge
  graph uses, and compared with the structured record (official awards, typed relationships) or with the rules applied to the source;
* a statement that asserts a typed relationship the source does not yield is rejected unless it is a close, order-preserving
  paraphrase of a single source sentence; co-occurrence is never enough;
* status - an expected/planned event may not be stated as done; the evidence label (confirmed / reported / anticipated) is derived
  from the supporting item, not taken from the model;
* dates and amounts must match the supporting item itself.

Everything here is deterministic and conservative: when support cannot be established the statement is dropped."""
import re
from dataclasses import dataclass, field

from ..classify import ai
from ..kg import extract as kx

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], 1)}
MONTHS |= {m[:3]: i for m, i in list(MONTHS.items())} | {"sept": 9}
_MON = "|".join(sorted((m.capitalize() for m in MONTHS), key=len, reverse=True))
DATE_RXS = [
    (re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b"), lambda m: (int(m.group(1)), int(m.group(2)), int(m.group(3)))),
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MON})\.?(?:,?\s+(20\d\d))?\b"), lambda m: (int(m.group(3)) if m.group(3) else None, MONTHS[m.group(2).lower()], int(m.group(1)))),
    (re.compile(rf"\b({_MON})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?!\d)(?:,?\s+(20\d\d))?\b"), lambda m: (int(m.group(3)) if m.group(3) else None, MONTHS[m.group(1).lower()], int(m.group(2)))),
    (re.compile(rf"\b({_MON})\.?,?\s+(20\d\d)\b"), lambda m: (int(m.group(2)), MONTHS[m.group(1).lower()], None)),
    (re.compile(rf"\b(?:in|on|since|during|of|by|from|until|early|late|mid)[\s-]+({_MON})\b"), lambda m: (None, MONTHS[m.group(1).lower()], None)),
]
YEAR_RX = re.compile(r"(?<![\w$.,-])(20[1-4]\d)(?![\w-])")
MONEY_RX = re.compile(r"(?:US)?\$\s?([\d][\d,]*(?:\.\d+)?)\s?(billion|million|bn|mn|m|b|k|thousand)?\b|£\s?([\d][\d,]*(?:\.\d+)?)\s?(billion|million|bn|m)?\b|€\s?([\d][\d,]*(?:\.\d+)?)\s?(billion|million|bn|m)?\b", re.I)
CUR_RX = re.compile(r"(US\s?\$|\$|€|£|¥|₹|\bINR\s?|\bUSD\s?|\bEUR\s?|\bGBP\s?|\bJPY\s?)\s?([\d][\d,]*(?:\.\d+)?)\s?(billion|million|bn|mn|m|b|k|thousand|crore|lakh)?\b", re.I)
_CUR = {"$": "USD", "us$": "USD", "usd": "USD", "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP", "¥": "JPY", "jpy": "JPY", "₹": "INR", "inr": "INR"}


def money_cur(t: str) -> list[tuple[float, float, str]]:
    """(value, tolerance, currency) for amounts written with an explicit currency sign or code."""
    out = []
    for m in CUR_RX.finditer(t or ""):
        cur = _CUR.get(re.sub(r"\s", "", m.group(1)).lower())
        unit = (m.group(3) or "").lower()
        mult = {"crore": 1e7, "lakh": 1e5}.get(unit) or _MULT.get(unit, 1)
        try:
            num = m.group(2).replace(",", "")
            dec = len(num.split(".")[1]) if "." in num else 0
            out.append((float(num) * mult, 0.5 * mult / (10 ** dec) if mult > 1 else 0.51, cur))
        except ValueError:
            pass
    return out


_MULT = {"billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6, "k": 1e3, "thousand": 1e3}
HEDGE = re.compile(r"\b(expect\w*|plans?|planned|planning|intends?|could|may|might|would|will|poised|set to|in talks|negotiat\w*|consider\w*|seeks?|seeking|"
                   r"bid\w*|compet\w*|shortlist\w*|pursu\w*|potential\w*|proposed|proposal|possible|possibly|tender|wants|aims?|hopes?|anticipat\w*|future|upcoming)\b", re.I)
NEGATION = re.compile(r"\b(not|no longer|never|denied|denies|rejected|rejects|cancel\w*|terminat\w*|scrapp\w*|withdr\w+|failed to|lost|loses|protest\w*|blocked|halt\w*|suspend\w*)\b|n['’]t\b", re.I)
REL_VERB = re.compile("|".join(r.pattern for r in (kx.AWARD_VERB, kx.PROCURE_VERB, kx.DEVELOP_VERB, kx.PARTNER, kx.CONTRACT_NOUN)), re.I)
ORG_KINDS = {"contractor", "agency", "service"}
STOP = set("""the a an and or of to in on for with from by at as is are was were be been being has have had this that these those it its their his her
which who whom whose will would could should may might can also more most than then into over about after before during under between among per each
other such new said says according including include includes valued worth value total totalling totaling approximately around about nearly received
receive receives award awarded awards contract contracts confirmed reported record records official news reports report company firm""".split())


def money_values(t: str, with_tol: bool = False) -> list:
    """(start, end, value) - or (start, end, value, tolerance) where the tolerance is half a unit of the last digit written:
    "$1.6 billion" may round 1.55-1.65 bn; "$439,387,261" must match to the dollar."""
    out = []
    for m in MONEY_RX.finditer(t or ""):
        num, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4)) if m.group(3) else (m.group(5), m.group(6))
        try:
            mult = _MULT.get((unit or "").lower(), 1)
            v = float(num.replace(",", "")) * mult
            dec = len(num.split(".")[1]) if "." in num else 0
            tol = 0.5 * mult / (10 ** dec) if mult > 1 else 0.51
            out.append((m.start(), m.end(), v, tol) if with_tol else (m.start(), m.end(), v))
        except (ValueError, AttributeError):
            pass
    return out


def amount_matches(v: float, tol: float, sources: list[float]) -> bool:
    return any(abs(v - sv) <= tol + 1e-6 for sv in sources)


def dates_in(t: str) -> list[tuple[int, int, tuple]]:
    """(start, end, (year|None, month|None, day|None)) for explicit dates; bare years are handled separately."""
    out: list[tuple[int, int, tuple]] = []
    for rx, conv in DATE_RXS:
        for m in rx.finditer(t or ""):
            if any(not (m.end() <= a or m.start() >= b) for a, b, _ in out):
                continue
            try:
                out.append((m.start(), m.end(), conv(m)))
            except (KeyError, ValueError):
                pass
    return out


def split_sentences(t: str) -> list[str]:
    prot = kx._ABBR.sub(lambda m: m.group(0).replace(".", "\x00"), t)
    return [p.replace("\x00", ".").strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-Z“\"(])", prot) if p.strip()]


@dataclass
class Window:
    """A unit of evidence that may support a statement on its own (a record, a headline, one sentence)."""
    text: str
    ents: set[str]
    countries: set[str]
    money: list[float]
    dates: list[tuple]
    years: set[int]
    sentence: str | None = None      # the article sentence used (for role / status / paraphrase checks)
    anticipated: bool = False
    part_ents: list[set[str]] = field(default_factory=list)       # headline+sentence windows: entity/country atoms must sit in one part
    part_countries: list[set[str]] = field(default_factory=list)


@dataclass
class Profile:
    item: dict
    windows: list[Window]
    roles: dict                       # structured items: contractor / customer / item keys, customer_iso2
    tuples: tuple | None = None       # articles: (contracts, relations) the KG rules derive from the source


@dataclass
class Verdict:
    ok: bool
    reason: str | None = None
    basis: str | None = None
    cites: list[str] = field(default_factory=list)
    category: str | None = None


NOT_YET = re.compile(r"\b(intended (?:for|to)|to be (?:delivered|fielded|built|installed|integrated)|plans? to|planned|aims? to|is set to|are set to|"
                     r"will be|eventually|recommend\w*|calling for|calls? for|proposal|propos\w+|urg\w+|offering to)\b", re.I)
IN_PROGRESS = re.compile(r"\b(under development|in development|being developed|being built|continued development|developing|is building|are building|"
                         r"keep building|ongoing)\b", re.I)
DONE_CLAIM = re.compile(r"\b(has|have|had) (been )?(equipped|fielded|deployed|delivered|completed|entered service|flown|built|installed|operat\w+)|"
                        r"\b(now (powers|equips|operates|flies|protects|uses)|entered service|is operational|are operational|in service|fielded|deployed)\b", re.I)
COREF = re.compile(r"\b(?:the (?:company|firm|group|manufacturer|contractor|developer|startup)(?:['’]s)?|the company's)\b", re.I)
TREND_WORDS = re.compile(r"\b(shift\w*|chang\w+|increas\w+|decreas\w+|rise|rose|risen|grew|grow\w*|fell|fall\w*|declin\w+|surg\w+|trend\w*|more|fewer|less|higher|lower|spike\w*|doubl\w+)\b", re.I)
COMPLETION = re.compile(r"\b(deliver(?:ed|y completed)|deployed|fielded|commissioned|handed over|entered service|went into service|is operational|are operational|"
                        r"completed|launched|inaugurated|commenced operations)\b", re.I)
COUNTRY_HEADS = {"government", "governments", "navy", "army", "air", "ministry", "military", "forces", "armed", "officials", "official", "defence", "defense",
                 "submarine", "submarines", "frigate", "frigates", "ship", "ships", "warships", "carrier", "carriers", "fleet", "company", "companies", "firm",
                 "firms", "industry", "shipyard", "shipyards", "troops", "soldiers", "aircraft", "jets", "fighters", "contract", "contracts", "order", "orders"}


COUNTRY_SKIP = {"said", "says", "also", "which", "where", "while", "after", "before", "through", "under", "over", "into", "with", "within"}
_FAMILIES = {
    "award": "alloc grant award awards awarded win wins won secur receiv land landed lands gets got select selects selected pick picks picked tap taps tapped chose choos contract contracts contracted order orders ordered buy buys bought procur purchas acquir",
    "supply": "suppl deliver provid sell sells sold ship ships shipped transfer export",
    "develop": "develop build builds built produc manufactur design",
    "partner": "partner team teams teamed teaming joint jointly collabor cooperat memorandum mou allianc consorti",
}
VERB_FAMILY = {w: fam for fam, ws in _FAMILIES.items() for w in ws.split()}
FAMILY_RX = re.compile(r"\b(" + "|".join(sorted({re.escape(w) for ws in _FAMILIES.values() for w in ws.split()}, key=len, reverse=True)) + r")\w*", re.I)


def _fam_key(w: str) -> str:
    w = w.lower()
    for k in sorted(VERB_FAMILY, key=len, reverse=True):
        if w.startswith(k) and (len(k) >= 5 or w == k or w.rstrip("sed") == k or w.startswith(k)):
            return k
    return w


DIRECTION_VERB = re.compile(r"\b(?:supply|supplies|supplying|supplied|deliver|delivers|delivering|delivered|sells|selling|sold|provides|providing|provided)\b"
                            r"[^.;]{0,90}?\bto\s+(?:the\s+)?(?P<b>[A-Z][\w&\-.]*(?:\s+[A-Z][\w&\-.]*){0,4})")
NAME_RX = re.compile(r"[A-Z][\w&\-]*(?:\s+(?:[A-Z][\w&\-]*|of|and|&))*(?:\s+(?:Inc|Corp|Ltd|LLC|Co)\.?)?")
_NOT_NAME = re.compile(r"^(The|This|That|It|Its|A|An|In|On|At|For|By|And|But|" + "|".join(m.capitalize() for m in MONTHS) + r")$")


def _direction_pairs(t: str) -> set[tuple[str, str]]:
    """(supplier, receiver) for 'A supplies/delivers/sells ... to B'; a pronoun subject ('it is supplying') resolves to the nearest name before it."""
    out = set()
    for m in DIRECTION_VERB.finditer(t):
        names = [n.group(0) for n in NAME_RX.finditer(t[:m.start()]) if not _NOT_NAME.match(n.group(0).split()[0]) or len(n.group(0).split()) > 1]
        names = [re.sub(r"^(The|This|That|In|On|At|For|By)\s+", "", n) for n in names if not _NOT_NAME.match(n)]
        if names:
            out.add((_norm_name(names[-1]), _norm_name(m.group("b"))))
    return out


def _norm_name(n: str) -> str:
    n = re.sub(r"\b(Inc|Corp|Corporation|Ltd|LLC|Co|plc|AG|SA)\.?$", "", n.strip()).strip(" ,.")
    return n.lower()


def _same(a: str, b: str) -> bool:
    return a == b or a.startswith(b + " ") or b.startswith(a + " ") or a.split()[0] == b.split()[0]


def _sentence_anticipated(sent: str) -> bool:
    if NOT_YET.search(sent) and not kx.PAST_CONFIRMED.search(sent[:NOT_YET.search(sent).start()]):
        return True
    a = kx.ANTICIPATED.search(sent)
    if not a:
        return False
    p = kx.PAST_CONFIRMED.search(sent)
    return not (p and p.start() < a.start())      # "has been awarded ..., which could grow" states a completed event first


class Checker:
    def __init__(self, items: list[dict], index, gaz):
        self.index, self.gaz = index, gaz
        self.by_id = {i["id"]: i for i in items}
        self._profiles: dict[str, Profile] = {}

    # ------------------------------------------------------------------ evidence side
    def _window(self, text: str, extra_ents=(), extra_countries=(), item_date: str | None = None, extra_money=(), sentence=None, anticipated=False) -> Window:
        ents = {m.key for m in self.index.find(text)} | {e for e in extra_ents if e}
        countries = {h.iso2 for h in self.gaz.find(text)} | {c for c in extra_countries if c}
        dates = [d for _, _, d in dates_in(text)]
        years = {int(y) for y in YEAR_RX.findall(text)}
        if item_date:
            y, mo, d = int(item_date[:4]), int(item_date[5:7]), int(item_date[8:10])
            dates.append((y, mo, d)); years.add(y)
        return Window(text, ents, countries, [v for _, _, v in money_values(text)] + [float(v) for v in extra_money if v], dates, years, sentence, anticipated)

    def profile(self, sid: str) -> Profile:
        if sid in self._profiles:
            return self._profiles[sid]
        it = self.by_id[sid]
        key = lambda i: f"id:{i}" if i else None  # noqa: E731
        date = (it.get("date") or it.get("published_at") or "")[:10] or None
        roles: dict = {}
        if it["type"] == "contract":
            roles = {"contractor": key(it.get("contractor_id")), "customer": key(it.get("customer_id")), "item": key(it.get("item_id")),
                     "customer_iso2": it.get("customer_iso2"), "contractor_name": it.get("contractor") or ""}
            text = " ".join(str(x) for x in (it.get("contractor"), it.get("customer"), it.get("item"), it.get("value_text"), it.get("text")) if x)
            wins = [self._window(text, (roles["contractor"], roles["customer"], roles["item"]), (it.get("customer_iso2"),), date,
                                 (it.get("value_amount"),), anticipated=it.get("status") == "anticipated")]
        elif it["type"] == "relationship":
            roles = {"subject": key(it.get("subject_id")), "object": key(it.get("object_id")), "predicate": it.get("predicate"),
                     "subject_iso2": it.get("subject_iso2"), "object_iso2": it.get("object_iso2")}
            if it.get("predicate") == "contracted_by":
                roles |= {"contractor": roles["subject"], "customer": roles["object"], "contractor_name": it.get("subject") or ""}
            text = " ".join(str(x) for x in (it.get("subject"), it.get("object"), it.get("text")) if x)
            wins = [self._window(text, (roles["subject"], roles["object"]), (it.get("subject_iso2"), it.get("object_iso2")), (it.get("last_seen") or "")[:10] or None,
                                 anticipated=it.get("status") == "anticipated")]
        elif it["type"] == "statistic":
            subj = it.get("subject") or ""
            text = " ".join(str(x) for x in (it.get("text"), it.get("period")) if x)
            wins = [self._window(text, (), (subj,) if len(subj) == 2 and subj.isupper() else ())]
        else:   # article: headline, each sentence, and headline + sentence (entities/countries must still sit in one part)
            title = it.get("title") or ""
            body = " ".join(x for x in (it.get("summary"), it.get("fulltext_excerpt")) if x)
            sents = kx.sentences(title, body)
            tw = self._window(title, item_date=date, sentence=title, anticipated=_sentence_anticipated(title))
            wins = [tw]
            prev = None
            for s in sents[1:]:
                sw = self._window(s, item_date=date, sentence=s, anticipated=_sentence_anticipated(s))
                wins.append(sw)
                if prev is not None and COREF.search(s):
                    # "... Ursa Major ... . The funding comes from the company's contract with AFRL": the company is the previous sentence's subject
                    wins.append(Window(prev[0] + " " + s, prev[1].ents | sw.ents, prev[1].countries | sw.countries, prev[1].money + sw.money, prev[1].dates + sw.dates,
                                       prev[1].years | sw.years, s, sw.anticipated or prev[1].anticipated, [prev[1].ents, sw.ents], [prev[1].countries, sw.countries]))
                prev = (s, sw)
                both = Window(title + " " + s, tw.ents | sw.ents, tw.countries | sw.countries, tw.money + sw.money, tw.dates + sw.dates, tw.years | sw.years,
                              s, sw.anticipated or tw.anticipated, [tw.ents, sw.ents], [tw.countries, sw.countries])
                wins.append(both)
        p = Profile(it, wins, roles)
        self._profiles[sid] = p
        return p

    def source_tuples(self, p: Profile) -> tuple:
        if p.tuples is None:
            it = p.item
            ex = kx.extract(it.get("title") or "", " ".join(x for x in (it.get("summary"), it.get("fulltext_excerpt")) if x), self.index, self._cf, bool(it.get("official")))
            p.tuples = ({(c.contractor, c.customer_entity, c.customer_iso2, c.item) for c in ex.contracts},
                        {(r.subj, r.predicate, r.obj) for r in ex.relations})
        return p.tuples

    def _cf(self, t: str):
        return [(h.iso2, h.start, h.end) for h in self.gaz.find(t)]

    # ------------------------------------------------------------------ statement side
    def roles_in(self, s: str, mentions) -> dict:
        """Recipient and awarding party as the sentence states them (positional; None when the sentence does not say)."""
        orgs = [m for m in mentions if m.kind in ORG_KINDS]
        if not orgs:
            return {}
        out: dict = {}
        pas, subj, obj = kx.PASSIVE_AWARD.search(s), kx.SUBJECT_AWARD.search(s), kx.OBJECT_AWARD.search(s)
        after = lambda pos, gap=3: next((o for o in orgs if 0 <= o.start - pos <= gap), None)  # noqa: E731
        if pas or subj:
            v = pas or subj
            to = re.match(r"[^.;]{0,60}?\bto\s+(?:the\s+)?", s[v.end():]) if pas else None
            rec = after(v.end() + to.end(), 1) if to else None
            if rec is None:
                before = [o for o in orgs if o.end <= v.start() and ";" not in s[o.end:v.start()]]
                rec = before[0] if before else None
            out["recipient"] = rec
            frm = re.search(r"\b(from|by)\s+(?:the\s+)?", s[v.end():])
            giver = after(v.end() + frm.end(), 1) if frm else None
            if giver is not None and (rec is None or giver.key != rec.key):
                out["giver"] = giver
        elif obj:
            rec = after(obj.end(), 6)
            if rec is None:
                to = re.match(r"[^.;]{0,60}?\bto\s+(?:the\s+)?", s[obj.end():])
                rec = after(obj.end() + to.end(), 1) if to else None
            out["recipient"] = rec
            before = [o for o in orgs if o.end <= obj.start()]
            if before and (rec is None or before[-1].key != rec.key):
                out["giver"] = before[-1]
        if out.get("recipient") is None:
            for rx in (kx.WITH_ORG, kx.TO_ORG):
                w = rx.search(s)
                rec = after(w.end(), 2) if w else None
                if rec is not None and rec.kind not in ("contractor",):
                    # "a contract with the U.S. Army": the counterparty is the customer when it is an agency or service
                    if "giver" not in out:
                        out["giver"] = rec
                    rec = None
                    continue
                if rec is not None:
                    out["recipient"] = rec
                    break
        if "giver" not in out:
            poss = next((o for o in orgs if re.match(r"(?:['’]s)?\s+(?:contract|award|order|task order|deal)\b", s[o.end:o.end + 16], re.I)), None)
            rec = out.get("recipient")
            if poss is not None and (rec is None or poss.key != rec.key):
                out["giver"] = poss
        return {k: v for k, v in out.items() if v is not None}

    def _atoms_reason(self, s: str, w: Window, mentions, hits) -> str | None:
        """None if every atom of `s` is present in window `w`."""
        low = w.text.lower()
        spans: list[tuple[int, int]] = []
        need_e, need_c = set(), set()
        for m in mentions:
            if m.key in w.ents or m.text.lower() in low:
                spans.append((m.start, m.end)); need_e.add(m.key)
            else:
                return f"“{m.text}” is not in the cited source"
        for h in hits:
            if any(a <= h.start and h.end <= b for a, b in spans):
                continue                       # country word inside an organisation name ("U.S. Navy")
            if h.iso2 in w.countries:
                spans.append((h.start, h.end)); need_c.add(h.iso2)
            else:
                return f"country “{s[h.start:h.end]}” is not in the cited source"
        if w.part_ents:   # headline + sentence: the organisations and countries must all sit in the headline or all in the sentence
            org_keys = {m.key for m in mentions if m.kind in ORG_KINDS and m.key in w.ents}
            if len(org_keys) >= 2 and not any(org_keys <= pe for pe in w.part_ents):
                return "the organisations and countries named are not stated together in one sentence of the source"
        src_cur = money_cur(w.text)
        for v, tol, cur in money_cur(s):
            if src_cur and not any(c == cur and abs(v - sv) <= tol + 1e-6 for sv, _, c in src_cur):
                if any(abs(v - sv) <= tol + 1e-6 for sv, _, c in src_cur):
                    return f"the amount is stated in a different currency in the cited source (not {cur})"
        for a, b, v, tol in money_values(s, with_tol=True):
            if not amount_matches(v, tol, w.money):
                return f"amount {s[a:b]} does not match the cited source"
            spans.append((a, b))
        for a, b, (y, mo, d) in dates_in(s):
            if not any((y is None or wy is None or y == wy) and (mo is None or wm is None or mo == wm) and (d is None or wd is None or d == wd) for wy, wm, wd in w.dates):
                return f"date “{s[a:b]}” does not match the cited source"
            spans.append((a, b))
        for m in YEAR_RX.finditer(s):
            if any(a <= m.start() < b for a, b in spans):
                continue
            if int(m.group(1)) not in w.years:
                return f"year {m.group(1)} does not match the cited source"
            spans.append((m.start(), m.end()))
        rest = list(s)
        for a, b in spans:
            rest[a:b] = " " * (b - a)
        why = ai.introduces_new_facts(w.text, "".join(rest))
        return why

    IRREG = {"sent": ("send", "sent"), "won": ("win", "won"), "built": ("buil",), "made": ("make", "made"), "given": ("give", "gave"), "taken": ("take", "took"),
             "chosen": ("choo", "chos"), "begun": ("beg",), "began": ("beg",)}

    def _perfect_gap(self, s: str, src: str) -> str | None:
        """'X has established / sent / delivered ...' asserts a completed event: the source must contain that event verb (any tense)."""
        low = src.lower()
        for m in re.finditer(r"\b(?:has|have|had)\s+(?:now\s+|already\s+|also\s+|been\s+)*([a-z]{4,})\b", s, re.I):
            w = m.group(1).lower()
            if w in ("received", "been", "also", "such") or not (w.endswith(("ed", "en")) or w in self.IRREG):
                continue
            if not any(x in low for x in self.IRREG.get(w, (w[:4],))):
                return f"the cited source does not say that “{w}” has happened"
        return None

    def _coverage(self, s: str, src: str) -> float:
        toks = [t for t in re.findall(r"[a-z][a-z0-9\-]{3,}", s.lower()) if t not in STOP]
        if not toks:
            return 1.0
        stems = {t[:5] for t in re.findall(r"[a-z][a-z0-9\-]{3,}", src.lower())}
        return sum(1 for t in toks if t[:5] in stems) / len(toks)

    def country_roles(self, t: str, mentions=None) -> set[tuple[str, str]]:
        """(country, role) pairs: the noun a country (or its demonym) modifies - 'Australian government', 'US submarines' - and
        destination/beneficiary positions - 'for Sweden', 'to India'. Countries inside organisation names are ignored."""
        mentions = self.index.find(t) if mentions is None else mentions
        out = set()
        for h in self.gaz.find(t):
            if any(m.start <= h.start and h.end <= m.end for m in mentions):
                continue
            if re.search(r"(?<![.!?]\s)\b[A-Z][\w\-]+\s+$", t[:h.start]) and h.start > 0 and not re.search(r"\b(?:The|In|By|For|To|From|And|Of|On)\s+$", t[:h.start]):
                continue    # "ARQUIMEA USA", "Naval Group India": the country word is part of a name, not a modifier or destination
            nxt = re.match(r"(?:['’]s)?\s+([a-z][a-z\-]+|[A-Z][a-z]+)", t[h.end:])
            if nxt:
                w = nxt.group(1).lower()
                if w in COUNTRY_HEADS or (nxt.group(1)[0].islower() and w not in STOP and w not in COUNTRY_SKIP and len(w) >= 4):
                    out.add((h.iso2, VERB_FAMILY.get(_fam_key(w), w[:5])))
            ends = re.match(r"\s*(?:$|[.,;:)]|(?:and|or|in|by|under|with|as|from|through|over|after|before|during|which|who|that|at|on|of|since|until)\b)", t[h.end:], re.I)
            if ends and re.search(r"\b(for|to)\s+(the\s+)?$", t[max(0, h.start - 12):h.start], re.I):
                out.add((h.iso2, "for"))      # destination / beneficiary ("built for Sweden"), not a modifier ("for Kuwait NASAMS")
        return out

    def _family_gap(self, s: str, src: str, contract: bool = False) -> str | None:
        """Every kind of relationship the statement asserts (award, supply, develop, partner) must be asserted by the source sentence."""
        need = {VERB_FAMILY[_fam_key(v.group(0))] for v in FAMILY_RX.finditer(s)} - {None}
        have = {VERB_FAMILY[_fam_key(v.group(0))] for v in FAMILY_RX.finditer(src)} - {None}
        miss = need - have - ({"award", "supply"} if contract else set())     # a contract record is itself an award; other relationships must be in its description
        return f"the cited sentence does not state a {sorted(miss)[0]} relationship" if miss else None

    def _direction_conflict(self, s: str, src: str) -> str | None:
        """'A supplies/delivers/sells X to B' must not be reversed relative to the source (names need not be in GDI's index)."""
        cs, ss = _direction_pairs(s), _direction_pairs(src)
        for a, b in cs:
            if (b, a) in ss or any(_same(b, x) and _same(a, y) for x, y in ss):
                return f"the cited source states the reverse direction ({b} to {a})"
        return None

    def _close_paraphrase(self, s: str, src: str, mentions) -> bool:
        if self._coverage(s, src) < 0.75 or bool(kx.PASSIVE_AWARD.search(s)) != bool(kx.PASSIVE_AWARD.search(src)):
            return False
        stems = {t[:5] for t in re.findall(r"[a-z]{4,}", src.lower())}
        if any(v.group(0).lower()[:5] not in stems for v in REL_VERB.finditer(s) if len(v.group(0)) >= 4):
            return False
        order_s = list(dict.fromkeys(m.key for m in mentions if m.kind in ORG_KINDS))
        order_src = list(dict.fromkeys(m.key for m in self.index.find(src) if m.kind in ORG_KINDS))
        return order_s == order_src          # every organisation of the source sentence, in the same order (none dropped or swapped)

    def _roles_reason(self, s: str, p: Profile, w: Window, mentions) -> tuple[str | None, str | None]:
        """(reason, category) if the roles / relationship the statement asserts are not supported by this item."""
        it, r = p.item, self.roles_in(s, mentions)
        rec, giver = r.get("recipient"), r.get("giver")
        orgs = {m.key: m for m in mentions if m.kind in ORG_KINDS}
        if it["type"] in ("contract", "relationship") and p.roles.get("contractor"):
            kc, ku = p.roles["contractor"], p.roles.get("customer")
            same = lambda m, k: m.key == k or (k == kc and p.roles["contractor_name"].lower().startswith(m.text.lower()))  # noqa: E731
            if rec is not None and not same(rec, kc):
                return f"the cited record names {p.roles['contractor_name'] or 'another party'} as the recipient, not {rec.text}", "recipient"
            if giver is not None and (ku is None or giver.key != ku):
                return f"the cited record does not name {giver.text} as the awarding customer", "customer"
            if rec is None and len(orgs) >= 2 and REL_VERB.search(s) and not {kc, ku} >= set(orgs):
                return "the statement relates organisations the cited record does not relate", "relationship"
            return None, None
        if it["type"] == "relationship":
            return (None, None) if set(orgs) <= {p.roles.get("subject"), p.roles.get("object")} else ("the cited relationship is between other parties", "relationship")
        if it["type"] != "article":
            return None, None
        src = w.sentence or w.text
        # role conflict: an organisation the source names as recipient may not be stated as the awarding party, and vice versa;
        # a recipient different from the source sentence's recipient is a different award
        src_roles = self.roles_in(src, self.index.find(src))
        src_by_key = {m.key: role for role, m in src_roles.items()}
        for role, m in r.items():
            if m.key in src_by_key and src_by_key[m.key] != role:
                return f"the cited source names {m.text} as the {src_by_key[m.key]}, not the {role}", "recipient" if "recipient" in (role, src_by_key[m.key]) else "customer"
        if rec is not None and src_roles.get("recipient") is not None and src_roles["recipient"].key != rec.key:
            return f"the cited source names {src_roles['recipient'].text} as the recipient, not {rec.text}", "recipient"
        ex = kx.extract(s, None, self.index, self._cf, False)
        claim_c = {(c.contractor, c.customer_entity, c.customer_iso2, c.item) for c in ex.contracts}
        claim_r = {(x.subj, x.predicate, x.obj) for x in ex.relations}
        src_c, src_r = self.source_tuples(p)
        para = None

        def paraphrase() -> bool:
            nonlocal para
            if para is None:
                para = self._close_paraphrase(s, src, mentions)
            return para

        for c in claim_c:
            match = any(c[0] == sc[0] and (c[1] is None or c[1] == sc[1]) and (c[2] is None or c[2] == sc[2] or sc[1] is not None and c[1] == sc[1])
                        and (c[3] is None or c[3] == sc[3]) for sc in src_c)
            if not match and not paraphrase():
                cat = "recipient" if not any(c[0] == sc[0] for sc in src_c) else "country" if c[2] and not any(c[2] == sc[2] for sc in src_c) else "customer"
                return "the cited article does not state this award (recipient, customer or item differs)", cat
        for t in claim_r:
            if t not in src_r and not paraphrase():
                return f"the cited article does not state this relationship ({t[1].replace('_', ' ')})", "country" if "country" in (t[0][0], t[2][0]) else "relationship"
        if rec is not None and not claim_c:
            src_roles = self.roles_in(src, self.index.find(src))
            sr = src_roles.get("recipient")
            if (sr is None or sr.key != rec.key) and not paraphrase():
                return f"the cited article does not state that {rec.text} was the recipient", "recipient"
        if not claim_c and not claim_r and rec is None and len(orgs) >= 2 and REL_VERB.search(s) and not paraphrase():
            return "the organisations are mentioned together but the cited article does not state this relationship", "relationship"
        if NEGATION.search(src) and not NEGATION.search(s) and not paraphrase():
            return "the cited sentence is negated or reports a cancellation/protest", "negation"
        return None, None

    def _support(self, s: str, sid: str, strict_article: bool = True) -> tuple[bool, str, str | None, str | None]:
        """(ok, reason, category, status) for one sentence against one cited item."""
        p = self.profile(sid)
        mentions = self.index.find(s)
        hits = self.gaz.find(s)
        last = ("not supported by the cited source", "support")
        for w in p.windows:
            why = self._atoms_reason(s, w, mentions, hits)
            if why:
                last = (why, "date" if why.startswith(("date", "year")) else "value" if why.startswith("amount") else "country" if why.startswith("country") else "entity")
                continue
            why, cat = self._roles_reason(s, p, w, mentions)
            if why:
                last = (why, cat)
                continue
            claim_cr = self.country_roles(s, mentions)
            if claim_cr and not claim_cr <= self.country_roles(w.text):
                bad = sorted(claim_cr - self.country_roles(w.text))[0]
                last = (f"the cited source does not attribute “{bad[1] if bad[1] != 'for' else 'for'}” to {bad[0]} as the statement does", "country")
                continue
            if p.item["type"] == "article" and strict_article and self._coverage(s, w.text) < 0.5:
                last = ("the statement goes beyond what the cited sentence says", "support")
                continue
            if p.item["type"] == "contract" and self._coverage(s, w.text) < 0.8:
                last = ("the statement adds detail (purpose, item or scope) that the contract record does not contain", "support")
                continue
            pg = self._perfect_gap(s, w.text)
            if pg:
                last = (pg, "status")
                continue
            done_s = {m.group(0).lower()[:6] for m in COMPLETION.finditer(s)}
            if done_s and not done_s <= {m.group(0).lower()[:6] for m in COMPLETION.finditer(w.text)} and not DONE_CLAIM.search(w.text):
                last = ("the statement reports something as completed or delivered; the cited source does not say that has happened", "status")
                continue
            hedged = bool(HEDGE.search(s))
            if w.anticipated and not hedged and not (IN_PROGRESS.search(s) and not DONE_CLAIM.search(s) and IN_PROGRESS.search(w.text)):
                last = ("the source describes this as expected or planned, not as done", "status")
                continue
            if IN_PROGRESS.search(w.text) and DONE_CLAIM.search(s) and not DONE_CLAIM.search(w.text):
                last = ("the source describes this as still in development, not completed or in service", "status")
                continue
            fam = self._family_gap(s, w.text, contract=p.item["type"] == "contract") if p.item["type"] in ("article", "contract") else None
            if fam:
                last = (fam, "relationship")
                continue
            dirn = self._direction_conflict(s, w.text)
            if dirn:
                last = (dirn, "recipient")
                continue
            it = p.item
            status = "anticipated" if w.anticipated else "confirmed" if (it.get("official") or it.get("status") == "confirmed" or it["type"] == "statistic") and \
                it.get("status") not in ("reported", "inferred", "reference") else "reported"
            return True, "", None, status
        return False, last[0], last[1], None

    def check(self, text: str, cites: list[str], kind: str = "finding") -> Verdict:
        """Check one statement. Findings need single-item support for every sentence; analysis may interpret across items but
        may not assert awards, amounts or typed relationships that fail the same test."""
        used: list[str] = []
        statuses: list[str] = []
        prev: str | None = None
        for s in split_sentences(text):
            mentions = self.index.find(s)
            atomless = not mentions and not self.gaz.find(s) and not money_values(s) and not dates_in(s) and not re.search(r"\d", s)
            order = ([prev] if prev and (atomless or not any(m.kind in ORG_KINDS for m in mentions)) else []) + [c for c in cites if c != prev]
            got, why, cat = None, "not supported by the cited source", "support"
            for sid in order:
                ok, w, c, st = self._support(s, sid)
                if ok:
                    got = (sid, st)
                    break
                if sid == order[0] or cat == "support":
                    why, cat = w, c
            if got is None and len(cites) > 1:
                got = self._clauses(s, cites, mentions)
            if got is None and kind == "analysis" and self._analysis_ok(s, cites, mentions):
                got = (None, "reported")
            if got is None:
                return Verdict(False, why, category=cat)
            for sid in ([got[0]] if isinstance(got[0], str) else got[0] or []):
                if sid not in used:
                    used.append(sid)
            prev = got[0] if isinstance(got[0], str) else prev
            statuses.append(got[1])
        if not statuses:
            return Verdict(False, "empty statement", category="support")
        basis = "analysis" if kind == "analysis" else "anticipated" if "anticipated" in statuses else "confirmed" if all(x == "confirmed" for x in statuses) else "reported"
        return Verdict(True, None, basis, used or list(cites))

    def _clauses(self, s: str, cites: list[str], mentions):
        """An enumeration across structured records ("X received A from P and B from Q"): every clause must be supported by one
        record on its own, with the sentence subject carried into clauses that name no organisation."""
        parts = [c.strip() for c in re.split(r";\s+|,\s+and\s+|\s+and\s+|,\s+while\s+|,\s+plus\s+", s) if c.strip()]
        subj = next((m for m in mentions if m.kind in ORG_KINDS), None)
        if len(parts) < 2 or subj is None:
            return None
        used, statuses = [], []
        for c in parts:
            c2 = c if any(m.kind in ORG_KINDS for m in self.index.find(c)) and subj.text in c else f"{subj.text}: {c}"
            if not (self.index.find(c) or money_values(c) or re.search(r"\d", c)):
                continue
            hit = None
            for sid in cites:
                if self.by_id[sid]["type"] == "article":
                    continue
                ok, _, _, st = self._support(c2, sid)
                if ok:
                    hit = (sid, st)
                    break
            if hit is None:
                return None
            used.append(hit[0]); statuses.append(hit[1])
        if not used:
            return None
        return (list(dict.fromkeys(used)), "confirmed" if all(x == "confirmed" for x in statuses) else "anticipated" if "anticipated" in statuses else "reported")

    def _analysis_ok(self, s: str, cites: list[str], mentions) -> bool:
        """Interpretation across cited items: allowed only when it asserts no award, amount, date or typed relationship of its own."""
        if money_values(s) or dates_in(s) or self.roles_in(s, mentions):
            return False
        ex = kx.extract(s, None, self.index, self._cf, False)
        if ex.contracts or ex.relations:
            return False
        if len({m.key for m in mentions if m.kind in ORG_KINDS}) >= 2 and re.search("|".join(r.pattern for r in (kx.AWARD_VERB, kx.PARTNER, kx.CONTRACT_NOUN)), s, re.I):
            return False
        if TREND_WORDS.search(s) and not any(self.by_id[c]["type"] == "statistic" for c in cites if c in self.by_id):
            return False       # a claim about change over time needs the computed statistic, not a handful of articles
        text = " ".join(w.text for c in cites for w in self.profile(c).windows)
        ents = {k for c in cites for w in self.profile(c).windows for k in w.ents}
        countries = {k for c in cites for w in self.profile(c).windows for k in w.countries}
        low = text.lower()
        rest = list(s)
        for m in mentions:
            if m.key not in ents and m.text.lower() not in low:
                return False
            rest[m.start:m.end] = " " * (m.end - m.start)
        for h in self.gaz.find(s):
            if h.iso2 not in countries and not any(m.start <= h.start and h.end <= m.end for m in mentions):
                return False
            rest[h.start:h.end] = " " * (h.end - h.start)
        return ai.introduces_new_facts(text, "".join(rest)) is None
