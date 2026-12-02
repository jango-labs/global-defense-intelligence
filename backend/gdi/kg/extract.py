"""Knowledge-graph extraction (pure functions, no I/O; unit-tested).

Input: an article's headline and publisher feed excerpt, plus an alias index. Output: entity mentions, newly discovered
organisations, typed relationship candidates and contract/procurement records, each tied to the sentence that supports it.

Principles
* Only explicit sentence-level evidence creates a relationship. Two names in the same article are a *co-mention*, which
  is reported separately and never stored as a relationship.
* Every relationship has a status: "confirmed" (announced by an official government source),
  "reported" (stated by journalism), or "anticipated" (expected, planned, competing, in talks). Nothing is inferred.
* Ambiguity means no relationship: if a sentence has several candidate contractors and none is adjacent to the verb,
  nothing is extracted.
"""
import re
import unicodedata
from dataclasses import dataclass, field

# ambiguous abbreviations ("AB" = air base, "SA" = South Africa, "Co."/"Company") are deliberately not treated as corporate suffixes
CORP_SUFFIX = r"(?:Inc\.?|Incorporated|Corp\.?|Corporation|Ltd\.?|Limited|LLC|L\.L\.C\.|plc|PLC|GmbH|AG|S\.A\.|S\.p\.A\.|SpA|ASA|Oy|N\.V\.|B\.V\.|Pvt\.? Ltd\.?|Private Limited|Pty Ltd|Holdings)"
# normalisation (matching known names) strips a wider set than discovery does: "The Boeing Company" == "Boeing", "Saab AB" == "Saab"
_NORM_SUFFIX = r"(?:" + CORP_SUFFIX[3:-1] + r"|Company|Co\.?|AB|SA|SE|NV|Group Inc\.?)"
_SUFFIX_RE = re.compile(r"[,\s]+" + _NORM_SUFFIX + r"$")


def normalize(name: str) -> str:
    """Comparison key: accents folded, case folded, corporate suffixes and punctuation removed, '&'/'and' unified."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = s.strip()
    for _ in range(2):
        s = _SUFFIX_RE.sub("", s)
    s = s.lower().replace("&", " and ")
    s = re.sub(r"^the\s+", "", s)
    s = re.sub(r"[^a-z0-9/+]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


@dataclass
class AliasEntry:
    entity_key: str      # canonical name (stable key before DB ids exist)
    kind: str
    alias: str
    case_sensitive: bool


@dataclass
class Mention:
    key: str
    kind: str
    start: int
    end: int
    text: str


class AliasIndex:
    """Compiled matcher over all aliases; longest match wins and consumes its span."""

    def __init__(self, entries: list[AliasEntry]):
        self.entries = entries
        self.by_norm: dict[str, AliasEntry] = {}
        cs, ci = [], []
        for e in sorted(entries, key=lambda e: -len(e.alias)):
            self.by_norm.setdefault(normalize(e.alias), e)
            (cs if e.case_sensitive else ci).append(e)
        self._cs = {e.alias: e for e in cs}
        self._ci = {e.alias.lower(): e for e in ci}
        b = r"(?<![\w-])({})(?![\w])"
        self.rx_cs = re.compile(b.format("|".join(re.escape(a) for a in sorted(self._cs, key=len, reverse=True)))) if cs else None
        self.rx_ci = re.compile(b.format("|".join(re.escape(e.alias) for e in sorted(ci, key=lambda e: -len(e.alias)))), re.I) if ci else None

    def find(self, text: str) -> list[Mention]:
        cands = []
        if self.rx_cs:
            cands += [(m.start(), m.end(), self._cs[m.group(1)]) for m in self.rx_cs.finditer(text)]
        if self.rx_ci:
            cands += [(m.start(), m.end(), self._ci[m.group(1).lower()]) for m in self.rx_ci.finditer(text)]
        cands.sort(key=lambda c: (-(c[1] - c[0]), c[0]))
        taken: list[tuple[int, int]] = []
        out = []
        for a, b, e in cands:
            if any(not (b <= x or a >= y) for x, y in taken):
                continue
            taken.append((a, b))
            out.append(Mention(e.entity_key, e.kind, a, b, text[a:b]))
        return sorted(out, key=lambda m: m.start)

    def resolve(self, name: str) -> AliasEntry | None:
        return self.by_norm.get(normalize(name))


# ---------------- organisation discovery ----------------
_DISCOVER = re.compile(r"\b((?:[A-Z][A-Za-z0-9&'\-]+|of|and|&)(?:\s(?:[A-Z][A-Za-z0-9&'\-]+|of|and|&)){0,4}),?\s(" + CORP_SUFFIX + r")(?![\w])")
_NOT_ORG = re.compile(r"^(The|This|That|A|An|In|On|For|And|Of|U\.S\.|US|UK|EU|NATO|Army|Navy|Air Force|Ministry|Department|Government)$")


_CONNECT = {"and", "of", "&", "with", "for", "the", "to", "in", "on", "by", "from"}


def is_title_case(text: str) -> bool:
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'\-]*", text) if w.lower() not in _CONNECT]
    return len(words) >= 4 and sum(w[0].isupper() for w in words) / len(words) >= 0.7


def discover_orgs(text: str) -> list[tuple[str, str, int, int]]:
    """Organisation names written with an explicit corporate suffix ('Safe Pro Group Inc.', 'Bharat Dynamics Ltd').
    Returns (full surface form, base name, start, end). Without a suffix nothing is discovered (no guessing), and nothing is
    discovered from Title Case headlines, where every word is capitalised and the name's start cannot be determined."""
    out = []
    if is_title_case(text):
        return out
    for m in _DISCOVER.finditer(text):
        base = m.group(1).strip()
        base = re.sub(r"^(?:(?:and|of|&|with|for)\s+)+", "", base)
        base = re.sub(r"\s+(?:Pvt\.?|Private)$", "", base)
        if len(base) < 3 or not base[0].isupper() or _NOT_ORG.match(base) or base.split()[0] in ("The", "A", "An") and len(base.split()) == 1:
            continue
        out.append((m.group(0), base, m.start(), m.end()))
    return out


# ---------------- sentence splitting ----------------
_ABBR = re.compile(r"\b(U\.S|U\.K|U\.N|E\.U|Adm|Gen|Lt|Col|Maj|Capt|Sgt|Sen|Rep|Gov|Dr|Mr|Ms|Mrs|St|No|Inc|Corp|Co|Ltd|vs|approx|est|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|L\.L\.C|S\.A|S\.p\.A|N\.V|B\.V)\.")


def sentences(title: str, text: str | None) -> list[str]:
    out = [title.strip()]
    if text:
        prot = _ABBR.sub(lambda m: m.group(0).replace(".", "\x00"), text)
        for part in re.split(r"(?<=[.!?])\s+(?=[A-Z“\"(])", prot):
            part = part.replace("\x00", ".").strip()
            if 12 <= len(part):
                out.append(part[:300])
    return out


# ---------------- relationship & contract rules ----------------
AWARD_VERB = re.compile(r"\b(awarded|awards|award|wins|won|win|secures|secured|secure|receives|received|receive|lands|landed|gets|got|inks|inked|signs|signed|"
                        r"selected|selects|books|booked|was given|has been given|picks|picked|taps|tapped|chooses|chose)\b", re.I)
CONTRACT_NOUN = re.compile(r"\b(contract|contracts|deal|order|orders|task order|delivery order|IDIQ|agreement|award|modification|option)\b", re.I)
PROCURE_VERB = re.compile(r"\b(orders|ordered|order|buys|bought|buy|acquires|acquired|acquire|procures|procured|procure|purchases|purchased|purchase|receives|received|"
                          r"takes delivery|took delivery|inducts|inducted|commissions|commissioned|signs for|signed for|approves sale|approved the sale|selects|selected)\b", re.I)
ANTICIPATED = re.compile(r"\b(expected to|is expected|are expected|plans? to|planning to|intends? to|could|may|might|would|will likely|poised to|set to|in talks|"
                         r"negotiat\w*|considering|consider|eyes|eyeing|seeks?|seeking|bid|bids|bidding|compet\w*|shortlist\w*|pursu\w*|potential|proposed|"
                         r"possible|request for (proposals|information)|RFP|RFI|tender|wants|looks to|aims to|hopes to)\b", re.I)
PAST_CONFIRMED = re.compile(r"\b(awarded|won|secured|received|landed|inked|signed|selected|booked|picked|tapped|ordered|bought|acquired|procured|purchased|took delivery|"
                            r"inducted|commissioned|approved)\b", re.I)
DEVELOP_VERB = re.compile(r"\b(builds?|built|develops?|developed|developing|produces?|produced|manufactures?|manufactured|makes|made|designs?|designed|supplies|supplied|"
                          r"delivers|delivered|integrat\w+|upgrades?|upgraded)\b", re.I)
PARTNER = re.compile(r"\b(partner(s|ed|ing|ship)?|teaming|team(s|ed)? (up )?with|joint venture|JV|memorandum of understanding|MoU|MOU|collaborat\w+|alliance|"
                     r"consortium|agreement to (jointly|co-)?develop|co-develop\w*|co-produc\w*)\b", re.I)
COMPETE = re.compile(r"\b(compet\w*|rival\w*|against|versus|vs\.?|protest\w*|beat|beats|lost to|loses to|loss of)\b", re.I)
PASSIVE_AWARD = re.compile(r"\b(has been|have been|was|were|is|are|been)\s+(awarded|selected|picked|tapped|chosen|given)\b", re.I)
SUBJECT_AWARD = re.compile(r"\b(wins|won|secures|secured|receives|received|has received|lands|landed|gets|got|inks|inked|books|booked|bags|bagged|clinches|clinched|nabs|nabbed)\b", re.I)
OBJECT_AWARD = re.compile(r"\b(awarded|awards|award|selected|selects|picked|picks|tapped|taps|chose|chooses|contracted|contracts with)\b", re.I)
WITH_ORG = re.compile(r"\b(contract|deal|agreement|order)\b[^.;]{0,70}?\bwith\s+(the\s+)?", re.I)
TO_ORG = re.compile(r"\b(award(ed)?|contract|deal|order)\b[^.;]{0,50}?\bto\s+(the\s+)?(?=[A-Z])", re.I)
PROCURE_SUBJ = re.compile(r"^(?:['’]s\s+[\w\- ]{2,30}?\s+|\s+(?:has|have|will|is|are)?\s*)?\s*(orders|ordered|buys|bought|acquires|acquired|procures|procured|"
                          r"purchases|purchased|receives|received|takes delivery of|took delivery of|inducts|inducted|commissions|commissioned|signs for|signed for)\b", re.I)
DEVELOP_DIRECT = re.compile(r"\s+(?:\w+ly\s+)?(builds|develops|produces|manufactures|makes|designs|supplies|delivers|is building|is developing|has developed|has built|built|developed)\b", re.I)
US_STATE_WORDS = re.compile(r"(Alabama|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|"
                            r"Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|"
                            r"North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|"
                            r"West Virginia|Wisconsin|Wyoming|Norfolk|San Diego|Huntsville|Colorado Springs|Hawaii|Alaska|Guam)")


def iso_is_location_only(sent: str, start: int) -> bool:
    """A U.S. state or city ('Virginia-based', 'in Arizona') locates a company; it does not make the U.S. a customer."""
    return bool(US_STATE_WORDS.match(sent, start))


def _customer_country(sent: str, countries, contractor) -> str | None:
    """Customer country only from customer positions: '<Country> (has) awarded/ordered', '<Demonym> order/contract/deal',
    '(order|contract|deal) from/for/by (the) <Country>'."""
    for iso, cs, ce in countries:
        if iso_is_location_only(sent, cs):
            continue
        after = sent[ce:ce + 40]
        before = sent[max(0, cs - 40):cs]
        if re.match(r"\s+(?:has\s+|have\s+)?(awarded|ordered|selected|signed|picked|tapped|contracted)\b", after, re.I):
            return iso
        if re.match(r"\s+(order|contract|deal|tender|procurement)\b", after, re.I) and contractor.start < cs:
            return iso
        if re.search(r"\b(order|contract|deal)\s+(from|for|by)\s+(the\s+)?$", before, re.I):
            return iso
        if re.search(r"\bfrom\s+(the\s+)?$", before, re.I) and contractor.start < cs:
            return iso
    return None


MONEY = re.compile(r"(?:(US|A|C|NZ)?\$|£|€|₹|Rs\.?\s?|USD\s?|EUR\s?|GBP\s?)\s?([\d][\d,]*(?:\.\d+)?)\s?(billion|million|bn|mn|m|b|crore|lakh)?\b", re.I)
CUR = {"$": "USD", "£": "GBP", "€": "EUR", "₹": "INR", "Rs": "INR", "USD": "USD", "EUR": "EUR", "GBP": "GBP"}
ORG_KINDS = {"contractor"}
CUSTOMER_KINDS = {"agency", "service"}
ITEM_KINDS = {"program", "platform"}


@dataclass
class Rel:
    subj: tuple[str, str]   # ("entity", key) | ("country", iso2)
    predicate: str
    obj: tuple[str, str]
    status: str
    confidence: float
    sentence: str
    method: str


@dataclass
class ContractRec:
    kind: str                       # award | procurement
    contractor: str | None          # entity key
    customer_entity: str | None
    customer_iso2: str | None
    item: str | None
    status: str
    value_text: str | None
    value_amount: float | None
    currency: str | None
    sentence: str
    confidence: float


@dataclass
class Extraction:
    mentions: list[Mention] = field(default_factory=list)
    discovered: list[tuple[str, str]] = field(default_factory=list)   # (surface, base)
    relations: list[Rel] = field(default_factory=list)
    contracts: list[ContractRec] = field(default_factory=list)


def parse_money(s: str) -> tuple[str | None, float | None, str | None]:
    m = MONEY.search(s)
    if not m:
        return None, None, None
    sym = m.group(0).strip()
    cur = next((v for k, v in CUR.items() if sym.startswith(k) or (k == "$" and "$" in sym)), None)
    if m.group(1) and "$" in sym:
        cur = {"US": "USD", "A": "AUD", "C": "CAD", "NZ": "NZD"}[m.group(1).upper()]
    try:
        n = float(m.group(2).replace(",", ""))
    except ValueError:
        return m.group(0).strip(), None, cur
    unit = (m.group(3) or "").lower()
    mult = {"billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6, "crore": 1e7, "lakh": 1e5}.get(unit, 1)
    return m.group(0).strip(), n * mult, cur


def _nearest(mentions: list[Mention], pos: int, max_gap: int = 70) -> Mention | None:
    best = min(mentions, key=lambda m: min(abs(m.start - pos), abs(m.end - pos)), default=None)
    if best and min(abs(best.start - pos), abs(best.end - pos)) <= max_gap:
        return best
    return None


def extract(title: str, text: str | None, index: AliasIndex, country_finder, official: bool) -> Extraction:
    """country_finder(text) -> list of (iso2, start, end)."""
    ex = Extraction()
    seen = set()
    for si, sent in enumerate(sentences(title, text)):
        ms = index.find(sent)
        for surface, base, a, b in discover_orgs(sent):
            if any(not (b <= m.start or a >= m.end) for m in ms) or index.resolve(surface) or index.resolve(base):
                hit = index.resolve(surface) or index.resolve(base)
                if hit and not any(not (b <= m.start or a >= m.end) for m in ms):
                    ms.append(Mention(hit.entity_key, hit.kind, a, b, surface))
                continue
            key = "new:" + base
            ex.discovered.append((surface, base))
            ms.append(Mention(key, "contractor", a, b, surface))
        ms.sort(key=lambda m: m.start)
        for m in ms:
            if (m.key, si) not in seen:
                ex.mentions.append(m)
                seen.add((m.key, si))
        countries = country_finder(sent)
        orgs = [m for m in ms if m.kind in ORG_KINDS]
        customers = [m for m in ms if m.kind in CUSTOMER_KINDS]
        items = [m for m in ms if m.kind in ITEM_KINDS]
        anticipated = bool(ANTICIPATED.search(sent))

        def status(conf_ok: bool) -> str:
            # confirmed = announced by an official government source; reported = journalism states it happened;
            # anticipated = expected/planned/competing. (A plain co-mention is never a relationship.)
            if anticipated:
                return "anticipated"
            return "confirmed" if official and conf_ok else "reported"

        # --- contract award. The recipient must be in a grammatical recipient position, otherwise nothing is extracted:
        #   object mode : "<customer> (has) awarded/selected/picked/tapped <Org>"  |  "award(ed) ... to <Org>"  |  "contract ... with <Org>"
        #   subject mode: "<Org> wins/won/secures/receives/lands/books/inks ..."  |  "<Org> has been/was awarded/selected ..."
        if CONTRACT_NOUN.search(sent) and orgs and not COMPETE.search(sent):
            contractor, cust, cust_iso, mode = None, None, None, None
            pas = PASSIVE_AWARD.search(sent)
            subj = SUBJECT_AWARD.search(sent)
            obj = OBJECT_AWARD.search(sent)
            if pas or subj:
                v = pas or subj
                before = [o for o in orgs if o.end <= v.start() and ";" not in sent[o.end:v.start()]]
                contractor = before[0] if before else None   # sentence subject (first organisation), robust to appositives
                mode = "subject"
            elif obj:
                after = sent[obj.end():obj.end() + 14]
                contractor = next((o for o in orgs if 0 <= o.start - obj.end() <= 6), None)
                if contractor is None and re.match(r"\s*(the company|the firm|it)\b", after) and orgs[0].end <= obj.start():
                    contractor = orgs[0]          # "<Org> said <customer> awarded the company ..."
                mode = "object"
            if contractor is None:
                w = WITH_ORG.search(sent)
                if w:
                    contractor = next((o for o in orgs if 0 <= o.start - w.end() <= 2), None)
                    mode = "object" if contractor else None
            if contractor is None:
                t = TO_ORG.search(sent)
                if t:
                    contractor = next((o for o in orgs if 0 <= o.start - t.end() <= 2), None)
                    mode = "object" if contractor else None
            if contractor is not None:
                others = [c for c in customers]
                if mode == "object":
                    v = obj or WITH_ORG.search(sent) or TO_ORG.search(sent)
                    cust = next((c for c in reversed(others) if c.end <= v.start()), None)
                else:
                    frm = re.search(r"\b(from|by|for)\s+(the\s+)?", sent[contractor.end:])
                    cust = next((c for c in others if frm and 0 <= c.start - (contractor.end + frm.end()) <= 2), None) or (others[0] if len(others) == 1 else None)
                if cust is None:
                    cust_iso = _customer_country(sent, countries, contractor)
                item = next((i for i in items if i.start > contractor.end), None) or (items[0] if len(items) == 1 else None)
                vt, va, cur = parse_money(sent)
                st = status(True)
                conf = 0.85 if (cust or cust_iso) else 0.7
                ex.contracts.append(ContractRec("award", contractor.key, cust.key if cust else None, cust_iso, item.key if item else None, st, vt, va, cur, sent, conf))
                if cust:
                    ex.relations.append(Rel(("entity", contractor.key), "contracted_by", ("entity", cust.key), st, conf, sent, "award"))
                if cust_iso:
                    ex.relations.append(Rel(("entity", contractor.key), "supplies", ("country", cust_iso), st, 0.75, sent, "award-country"))
                if item:
                    ex.relations.append(Rel(("entity", contractor.key), "works_on", ("entity", item.key), st, 0.75, sent, "award-item"))
        # --- country procurement: the country (or its forces) is the subject directly before a procurement verb
        for iso, cs, ce in countries:
            pv = PROCURE_SUBJ.match(sent[ce:ce + 60])
            if not pv or iso_is_location_only(sent, cs):
                continue
            vpos = ce + pv.end()
            item = next((i for i in items if 0 <= i.start - vpos <= 45), None)
            if not item:
                continue
            st = status(True)
            ex.relations.append(Rel(("country", iso), "procures", ("entity", item.key), st, 0.8, sent, "procure"))
            frm = re.search(r"\bfrom\s+(the\s+)?", sent[item.end:item.end + 40])
            supplier = next((o for o in orgs if frm and 0 <= o.start - (item.end + frm.end()) <= 2), None)
            vt, va, cur = parse_money(sent)
            ex.contracts.append(ContractRec("procurement", supplier.key if supplier else None, None, iso, item.key, st, vt, va, cur, sent, 0.8))
            if supplier:
                ex.relations.append(Rel(("entity", supplier.key), "supplies", ("country", iso), st, 0.8, sent, "procure-from"))
            break
        # --- develops / builds: possessive "<Contractor>'s <Platform>" or "<Platform> built by <Contractor>" or "<Contractor> builds <Platform>"
        for o in orgs:
            nxt = sent[o.end:o.end + 3]
            if nxt.startswith(("'s ", "’s ")):
                it = next((i for i in items if 0 <= i.start - (o.end + 3) <= 12), None)
                if it:
                    ex.relations.append(Rel(("entity", o.key), "develops", ("entity", it.key), "reported", 0.7, sent, "possessive"))
            dv = DEVELOP_DIRECT.match(sent, o.end)
            if dv and not anticipated:
                it = next((i for i in items if 0 <= i.start - dv.end() <= 25), None)
                if it:
                    ex.relations.append(Rel(("entity", o.key), "develops", ("entity", it.key), "reported", 0.75, sent, "develop-verb"))
        for it in items:
            by = re.match(r"[\s,]*(?:\w+\s){0,3}?(?:built|made|developed|produced|manufactured|designed)\s+by\s+", sent[it.end:it.end + 50])
            if by:
                o = next((o for o in orgs if o.start == it.end + by.end()), None)
                if o:
                    ex.relations.append(Rel(("entity", o.key), "develops", ("entity", it.key), "reported", 0.8, sent, "built-by"))
        # --- partnership between organisations (explicit partnership wording; exactly two organisations)
        pw = [m for m in PARTNER.finditer(sent) if not any(x.start <= m.start() < x.end for x in ms)]
        if COMPETE.search(sent):
            pw = []
        if pw and len({o.key for o in orgs}) == 2 and not anticipated:
            a, b = sorted({o.key for o in orgs})
            ex.relations.append(Rel(("entity", a), "partners_with", ("entity", b), "reported", 0.75, sent, "partnership"))
        elif pw and len({o.key for o in orgs}) == 2 and anticipated:
            a, b = sorted({o.key for o in orgs})
            ex.relations.append(Rel(("entity", a), "partners_with", ("entity", b), "anticipated", 0.6, sent, "partnership"))
    return ex
