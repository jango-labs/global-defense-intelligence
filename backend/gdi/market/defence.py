"""Defence relevance rules for open procurement data. Public procurement portals carry every public buyer's notices, and several CPV
divisions (notably 35 'security, fire-fighting, police and defence equipment') are used by municipalities, utilities and police.
A notice is treated as defence only when its buyer is a defence body or its CPV is specifically military. The rule and its basis are stored
on each event (`defence_basis`) so the choice is auditable, and it is deliberately conservative: some genuine defence notices are missed."""
import re

RULE_VERSION = "def-2.0"  # bump when the buyer/CPV rules change; stored with every decision

# Buyers: defence ministries, armed services and procurement agencies (multilingual). Word-boundaried; acronyms are case-sensitive.
_BUYER_CI = re.compile(
    r"(?i)(ministr\w*\s+(of|de|della|dello|delle|des|der|van|för|for|på|av|ve)\s+(the\s+)?(defen[cs]e|defensa|difesa|défense|verteidigung|defesa|obrony|försvar\w*|forsvar\w*|defensie|savunma)"
    r"|ministry of defen[cs]e|department of defen[cs]e|defen[cs]e (equipment|infrastructure|forces?|agency|procurement|logistics|housing|science)"
    r"|armed forces|bundeswehr|bundesamt für ausrüstung|ministerio de defensa|ministero della difesa|minist[eè]re des arm[eé]es|minist[eè]re de la d[eé]fense"
    r"|direction g[eé]n[eé]rale de l.armement|agencja uzbrojenia|inspektorat uzbrojenia|försvarsmakten|försvarets materielverk|forsvarsmateriel|forsvarets"
    r"|puolustusvoimat|puolustusministeri|puolustusvoimien|ej[eé]rcito|armada espa|fuerza a[eé]rea|esercito italiano|marina militare|aeronautica militare"
    r"|royal (navy|air force|marines)|british army|strategic command|savunma sanayii|sanayii ba[sş]kanl|milli savunma|defensie materieel|defensie|krigsmakt"
    r"|armasuisse|european defen[cs]e agency|australian (defence|signals)|kaitse\w*|aizsardz\w+|gynyb\w+|ministerstvo obrany|ministerstvo obrany|ministerstwo obrony|v[eé]delmi|honv[eé]d|apărării|ministerul ap\w+|отбран\w+|αμύνης|εθνικής άμυνας|landesverteidigung|heeres\w+|marineamt|luftwaffe|ministry of national defen[cs]e|wojskow\w*|jednostka wojskowa|baza lotnictwa|dow[oó]dztwo|si[lł]y zbrojne|militar\w*|milit[aä]r\w*|streitkr[aä]fte|marinha|marine nationale|\bmarine\b|armada|\bFMV\b|FORSVARSMATERIELL|army|navy|air force"
    r"|ex[eé]rcito|comando da (marinha|aeron[aá]utica)|for[cç]a a[eé]rea|minist[eé]rio da defesa|armada (nacional|de)|fuerzas? militares?|polic[ií]a militar|infanter[ií]a de marina|minist[eè]re des arm[eé]es|d[eé]fense nationale|fuerza aeroespacial|base naval|batall[oó]n|brigada (de|del)|industria militar|escuela militar|comando general de las fuerzas)\b")
_BUYER_CS = re.compile(r"\b(MoD|MOD|MND|DGA|BAAINBw|DSCA|NSPA|OCCAR|DE&S|DIO|SSB|DAPA|ATLA|AGENCJA)\b")
# Specifically military CPV groups (3-5 digit prefixes): 354 military vehicles, 355 warships, 356 military aircraft/missiles/spacecraft,
# 50630 maintenance of military vehicles, 7522 defence services.
MILITARY_CPV = ("354", "355", "356", "50630", "50620", "7522")
# Weapons and ammunition (353) are bought by police as well, so they count only together with a defence buyer.
WEAPONS_CPV = ("353",)
_EXCLUDE_BUYER = re.compile(r"(?i)\b(salvation army|army (cadet|museum)|feuerwehr|fire (brigade|service|and rescue)|stra[zż] po[zż]arn\w*|pompier\w*|sdis\d*|veterans|police|policja|polic[ií]a|polizei|politi|gemeinde|stadt|ville de|kaupunki|municipal\w*|comune|ayuntamiento|council|consejer[ií]a|hospital|sjukhus|water|wasser|universit\w*|egyetem|panepist\w*|general secretariat of the council|forschung\w*|research|komora|chamber of commerce|space agency|helmholtz|geomar)\b")


def buyer_is_defence(name: str | None) -> bool:
    if not name or re.search(r"(?i)salvation army", name):
        return False
    if _EXCLUDE_BUYER.search(name) and not re.search(r"(?i)defen[cs]e|army|navy|air force|armed forces|bundeswehr", name):
        return False
    return bool(_BUYER_CI.search(name) or _BUYER_CS.search(name))


def classify(buyer: str | None, cpvs: list[str] | None) -> str | None:
    """Returns the basis ('buyer', 'cpv', 'buyer+cpv') or None when the notice is not defence."""
    codes = [str(c) for c in (cpvs or []) if c]
    if buyer and _EXCLUDE_BUYER.search(buyer) and not re.search(r"(?i)defen[cs]e|army|navy|air force|armed forces|bundeswehr|wojsk|kaitse|militar|forsvar|försvar|marine", buyer):
        return None  # a clearly civil buyer (municipality, police, fire service, university...) is never defence, whatever the CPV
    by_buyer = buyer_is_defence(buyer)
    by_cpv = any(c.startswith(MILITARY_CPV) for c in codes)
    if by_buyer and (by_cpv or any(c.startswith(WEAPONS_CPV) for c in codes)):
        return "buyer+cpv"
    if by_buyer:
        return "buyer"
    if by_cpv:
        return "cpv"
    return None


def score(buyer: str | None, cpvs: list[str] | None) -> float:
    """0..1 confidence of the rule outcome (not a probability): buyer+cpv 0.95, buyer 0.8, cpv-only 0.7, none 0.0."""
    return {"buyer+cpv": 0.95, "buyer": 0.8, "cpv": 0.7}.get(classify(buyer, cpvs) or "", 0.0)
