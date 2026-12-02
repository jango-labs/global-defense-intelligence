"""Currency and amount parsing for multilingual procurement text.

Rules (conservative by design):
* The original amount, currency and raw text are always kept; this module never converts (see fx.py).
* A symbol that names more than one currency ($, ¥, kr, Rs, 'dollars', 'francs', 'kroner') resolves only from an explicit
  qualifier (US$, A$, 'Australian dollars', ...) or from a country hint; otherwise currency is None and ambiguous=True.
* Magnitude words that mean different things in different languages (billion/billón/Billion) give amount=None unless the
  text language is English. Ambiguous digit grouping ('1.234 millones') also gives amount=None.
"""
import re
from dataclasses import dataclass

ISO = set("""USD EUR GBP JPY CNY INR AUD CAD NZD CHF SEK NOK DKK PLN CZK HUF RON BGN TRY KRW SGD HKD MXN BRL ZAR ILS AED SAR QAR KWD
TWD THB IDR MYR PHP VND RUB UAH EGP NGN KES PKR BDT CLP COP ARS PEN ISK""".split())

# Currencies that share the '$' sign, by country of the buying/publishing context.
DOLLAR_HINT = {"US": "USD", "AU": "AUD", "CA": "CAD", "NZ": "NZD", "SG": "SGD", "HK": "HKD", "MX": "MXN", "CL": "CLP", "CO": "COP", "AR": "ARS"}
YEN_HINT = {"JP": "JPY", "CN": "CNY"}
KR_HINT = {"SE": "SEK", "NO": "NOK", "DK": "DKK", "IS": "ISK"}
RS_HINT = {"IN": "INR", "PK": "PKR"}
DECIMAL_COMMA = {"es", "fr", "de", "pt", "it", "pl", "tr", "ru", "uk", "cs", "nl", "sv", "no", "da", "fi", "hu", "ro", "bg", "hr", "sk", "sl"}

_PRE_MAP = {"US$": "USD", "U.S.$": "USD", "AU$": "AUD", "A$": "AUD", "CA$": "CAD", "C$": "CAD", "NZ$": "NZD", "S$": "SGD", "HK$": "HKD", "R$": "BRL",
            "€": "EUR", "£": "GBP", "₹": "INR", "₺": "TRY", "₩": "KRW", "₪": "ILS", "₽": "RUB", "₴": "UAH", "TL": "TRY", "RMB": "CNY"}
_SUF_MAP = {"€": "EUR", "euro": "EUR", "euros": "EUR", "zł": "PLN", "złotych": "PLN", "złote": "PLN", "złoty": "PLN", "pounds sterling": "GBP",
            "tl": "TRY", "lira": "TRY", "liras": "TRY", "reais": "BRL", "yuan": "CNY", "rmb": "CNY", "renminbi": "CNY", "yen": "JPY", "won": "KRW",
            "kronor": "SEK", "rubles": "RUB", "ruble": "RUB", "roubles": "RUB", "rouble": "RUB", "hryvnias": "UAH", "hryvnia": "UAH",
            "shekels": "ILS", "shekel": "ILS"}
_ADJ_DOLLAR = {"us": "USD", "u.s.": "USD", "american": "USD", "australian": "AUD", "canadian": "CAD", "new zealand": "NZD",
               "singapore": "SGD", "hong kong": "HKD", "swedish": "SEK", "norwegian": "NOK", "danish": "DKK", "swiss": "CHF",
               "indian": "INR", "pakistani": "PKR", "mexican": "MXN", "chilean": "CLP", "colombian": "COP", "argentine": "ARS"}

_MULT = {"thousand": 1e3, "k": 1e3, "tsd": 1e3, "mil": 1e3, "million": 1e6, "millions": 1e6, "m": 1e6, "mn": 1e6, "mln": 1e6, "mio": 1e6,
         "millionen": 1e6, "millón": 1e6, "millones": 1e6, "milhão": 1e6, "milhões": 1e6, "milione": 1e6, "milioni": 1e6, "milion": 1e6,
         "miliony": 1e6, "milionów": 1e6, "milyon": 1e6, "millioner": 1e6, "miljoner": 1e6, "miljon": 1e6, "mill": 1e6,
         "billion": 1e9, "bn": 1e9, "b": 1e9, "bln": 1e9,  # English short scale (language-gated below)
         "milliard": 1e9, "milliards": 1e9, "milliarde": 1e9, "milliarden": 1e9, "mrd": 1e9, "mld": 1e9, "miliard": 1e9, "miliardów": 1e9,
         "miliardy": 1e9, "milliarder": 1e9, "miljarder": 1e9, "miljard": 1e9, "mia": 1e9, "miliardi": 1e9, "miliardo": 1e9, "milyar": 1e9, "mil millones": 1e9, "bilhão": 1e9, "bilhões": 1e9,
         "trillion": 1e12, "crore": 1e7, "lakh": 1e5, "lac": 1e5}
_LANG_DEPENDENT = {"billion", "billions", "billón", "billones", "billion", "billionen", "bi"}
_UNIT_RE = (r"(?P<unit>mil millones|thousand|millions?|millioner|miljoner|miljon|miljarder|miljard|milliarder|mia|mill|millionen|millón|millones|milhões|milhão|milione|milioni|milion(?:ów|y)?|milyon|milyar|"
            r"miliard(?:ów|y|i|o)?|milliards?|milliarden?|billions?|billionen|bill[oó]n(?:es)?|bilh(?:ão|ões)|trillion|crore|lakh|lac|bln|mln|mrd|mld|mio|tsd|bn|mn|bi|mil|k|m|b)\.?(?![A-Za-zÀ-ÿ])")
_NUM = r"(?P<num>\d{1,3}(?:[.,  ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
_PRE = (r"(?<![A-Za-z])(?P<pre>U\.S\.\s?\$|US\$|AU\$|A\$|CA\$|C\$|NZ\$|S\$|HK\$|R\$|€|£|₹|₺|₩|₪|₽|₴|¥|\$|"
        r"USD|EUR|GBP|JPY|CNY|RMB|INR|AUD|CAD|NZD|CHF|SEK|NOK|DKK|PLN|CZK|HUF|RON|BGN|TRY|KRW|SGD|HKD|MXN|BRL|ZAR|ILS|AED|SAR|QAR|KWD|TWD|THB|IDR|MYR|PHP|UAH|RUB|"
        r"Rs\.?|TL|kr\.?)")
_SUF = (r"(?P<adj>U\.S\.|US|American|Australian|Canadian|New Zealand|Singapore|Hong Kong|Swedish|Norwegian|Danish|Swiss|Indian|Pakistani|Mexican|Chilean|Colombian|Argentine)?\s?"
        r"(?P<suf>€|euros?|EUR|USD|GBP|JPY|CNY|RMB|INR|AUD|CAD|NZD|CHF|SEK|NOK|DKK|PLN|zł|złot\w+|pounds sterling|TL|lira|liras|reais|yuan|renminbi|yen|won|"
        r"kronor|kroner|rubles?|roubles?|hryvnias?|shekels?|dollars?|dólares|dolares|francs?|rupees?|kr\.?)(?![A-Za-zÀ-ÿ])")
_RX_A = re.compile(rf"{_PRE}\s?{_NUM}(?:\s?{_UNIT_RE})?", re.I | re.U)
_RX_B = re.compile(rf"{_NUM}(?:\s?{_UNIT_RE})?\s?(?:de\s|di\s|of\s|d['’]|von\s)?{_SUF}", re.I | re.U)


def _matches(text: str):
    ms = sorted([*_RX_A.finditer(text), *_RX_B.finditer(text)], key=lambda m: (m.start(), -(m.end() - m.start())))
    last = -1
    for m in ms:
        if m.start() >= last:
            last = m.end()
            yield m


@dataclass
class Amount:
    raw: str
    amount: float | None
    currency: str | None
    ambiguous: bool
    start: int
    end: int


def _resolve_symbol(sym: str, hint: str | None, adj: str | None = None) -> tuple[str | None, bool]:
    """Returns (currency, ambiguous)."""
    s = sym.strip()
    low = s.lower().rstrip(".")
    h = (hint or "").upper()
    if adj and adj.lower() in _ADJ_DOLLAR and low in ("dollar", "dollars", "dólares", "dolares", "kroner", "kronor", "kr", "francs", "franc", "rupee", "rupees"):
        return _ADJ_DOLLAR[adj.lower()], False
    if s.upper() in ISO:
        return s.upper(), False
    if s in _PRE_MAP or s.replace(" ", "") in _PRE_MAP:
        return _PRE_MAP.get(s) or _PRE_MAP[s.replace(" ", "")], False
    if low in _SUF_MAP:
        return _SUF_MAP[low], False
    if low.startswith("złot"):
        return "PLN", False
    if low == "$" or low in ("dollar", "dollars", "dólares", "dolares"):
        if adj and adj.lower() in _ADJ_DOLLAR:
            return _ADJ_DOLLAR[adj.lower()], False
        return (DOLLAR_HINT[h], False) if h in DOLLAR_HINT else (None, True)
    if low == "¥":
        return (YEN_HINT[h], False) if h in YEN_HINT else (None, True)
    if low == "kr" or low in ("kroner", "kronor"):
        if low == "kronor":
            return "SEK", False
        return (KR_HINT[h], False) if h in KR_HINT else (None, True)
    if low in ("rs", "rupee", "rupees"):
        return (RS_HINT[h], False) if h in RS_HINT else (None, True)
    if low in ("franc", "francs"):
        return ("CHF", False) if h == "CH" else (None, True)
    return None, True


def parse_number(tok: str, lang: str | None) -> float | None:
    """Parse a digit string with either grouping convention; None when the convention cannot be determined safely."""
    t = tok.replace(" ", ".").replace(" ", ".") if re.search(r"\d[  ]\d", tok) else tok
    dec_comma = (lang or "en") in DECIMAL_COMMA
    has_dot, has_com = "." in t, "," in t
    try:
        if has_dot and has_com:
            dec = "." if t.rfind(".") > t.rfind(",") else ","
            grp = "," if dec == "." else "."
            return float(t.replace(grp, "").replace(dec, "."))
        sep = "." if has_dot else "," if has_com else None
        if sep is None:
            return float(t)
        parts = t.split(sep)
        if len(parts) > 2:  # 1.234.567 -> grouping
            return float("".join(parts)) if all(len(p) == 3 for p in parts[1:]) else None
        tail = parts[1]
        if len(tail) != 3:
            return float(parts[0] + "." + tail)
        # exactly three digits after a single separator: grouping or decimals?
        if len(parts[0]) > 3 or parts[0].startswith("0"):
            return float(parts[0] + "." + tail)  # 1234.567 / 0.123 -> decimal
        if sep == "," and not dec_comma:
            return float(parts[0] + tail)  # English 1,234
        if sep == "." and dec_comma:
            return None  # 1.234 in a decimal-comma language: grouping or decimal -> ambiguous
        if sep == "." and not dec_comma:
            return float(parts[0] + "." + tail)  # English 1.234 million -> decimal
        return float(parts[0] + "." + tail)  # decimal comma: 1,234 -> 1.234
    except ValueError:
        return None


def find_amounts(text: str, hint_iso2: str | None = None, lang: str | None = None) -> list[Amount]:
    out = []
    for m in _matches(text or ""):
        g = m.groupdict()
        sym = g.get("pre") or g.get("suf")
        if not sym:
            continue
        cur, amb = _resolve_symbol(sym, hint_iso2, g.get("adj"))
        num = parse_number(g["num"], lang)
        if re.match(r" \d{3}(?!\d)", text[m.start("num") + len(g["num"]):m.start("num") + len(g["num"]) + 5]):
            num = None  # space-grouped digits ('1 234 567') are not parsed: never read just the first group
        unit = (g.get("unit") or "").lower().rstrip(".")
        mult = 1.0
        if unit:
            if unit in _LANG_DEPENDENT or unit == "billions":
                if unit in ("billion", "billions") and (lang or "en") not in DECIMAL_COMMA:
                    mult = 1e9  # English short scale
                elif unit == "bi" and lang == "pt":
                    mult = 1e9
                else:
                    num = None  # long/short scale differs by language
            elif unit in _MULT:
                mult = _MULT[unit]
            else:
                num = None
        if not unit and num is not None:
            tail = text[m.end("num"):m.end("num") + 14] if g.get("pre") else ""
            if re.match(r"\s?(mi[a-zà-ÿ]{1,9}|bi[a-zà-ÿ]{1,8}|tri[a-z]{1,8})\b", tail, re.I):
                num = None  # a magnitude word we do not know: never read just the leading digits
        amount = None if num is None else round(num * mult, 2)
        out.append(Amount(m.group(0).strip(), amount, cur, amb, m.start(), m.end()))
    return out


def first_amount(text: str, hint_iso2: str | None = None, lang: str | None = None) -> Amount | None:
    r = find_amounts(text, hint_iso2, lang)
    return r[0] if r else None
