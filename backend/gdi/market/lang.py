"""Lightweight language detection (no dependency): Unicode script first, then stop-word profiles for Latin-script languages.
Returns (code, confidence) or (None, 0) when unsure. Used for source metadata, never to alter the original text."""
import re

_STOP = {
    "en": "the of and to in for with by on is are was were has have will from as at an be this that its it new",
    "es": "el la los las de del y en para con por un una que se su al es fue ha han sus como más contrato",
    "fr": "le la les des du de et en pour avec par un une que qui est sont son sa ses au aux dans sur marché",
    "de": "der die das den dem des und für mit von zu im ist sind wird wurde auf ein eine einen bei nach auftrag",
    "pt": "o a os as de do da dos das e em para com por um uma que se seu sua ao é foi são não contrato",
    "it": "il lo la i gli le di del della dei delle e in per con da un una che è sono suo sua al nel appalto",
    "pl": "i w z na do się że jest są dla przez od po to oraz nie jak przetarg umowa",
    "tr": "ve bir bu için ile de da çok olarak olan daha en gibi sonra ihale sözleşme savunma",
    "nl": "de het een van en in op voor met is zijn wordt door naar bij niet als ook aan defensie",
    "sv": "och i att det som en är på för av med till den har de inte om ett men försvar avtal",
    "no": "og i er det som en på for av med til den har de ikke om et men forsvaret avtale fra",
    "da": "og i at det som en er på for af med til den har de ikke om et men forsvaret aftale fra",
    "fi": "ja on ei se että oli ovat hän mutta kun puolustusvoimat sopimus myös tai jotta kanssa",
    "id": "dan yang di ke dari untuk dengan ini itu pada adalah dalam tidak akan oleh kontrak pertahanan",
    "ro": "și de la în cu pe un o este sunt care pentru din mai nu apărării fost",
    "hr": "i u je na za se da su od s kao koji ministarstvo obrane ugovor iz",
}
_SETS = {k: set(v.split()) for k, v in _STOP.items()}
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_SPECIAL = {"es": "ñ¿¡", "fr": "çœ", "de": "ß", "pt": "ãõ", "pl": "ąęłńśźż", "tr": "ğışİ", "sv": "åä", "no": "øå", "da": "øå", "fi": "äö", "ro": "ăşţșț", "hr": "čćđšž"}


# Languages by evaluation wave (see docs/PHASE5C2_PLAN.md and the language report): wave 1 is active; wave 2 stays inactive until its
# evaluation passes and it is added to the `languages.active_wave2` setting. Anything else is "original-only": stored and displayed in the
# original language, with no translation or relevance claims made for it.
WAVE1 = ("en", "es", "fr", "de", "pt", "it", "pl", "tr", "sv", "no", "fi", "nl", "ko", "ja")
WAVE2 = ("ru", "uk", "ar", "zh", "fa", "hi", "id", "he")


def detect(text: str) -> tuple[str | None, float]:
    t = (text or "").strip()
    if len(t) < 12:
        return None, 0.0
    sample = t[:2000]
    counts = {"hangul": 0, "kana": 0, "han": 0, "cyr": 0, "arab": 0, "deva": 0, "hebr": 0, "latin": 0}
    for ch in sample:
        o = ord(ch)
        if 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF:
            counts["hangul"] += 1
        elif 0x3040 <= o <= 0x30FF:
            counts["kana"] += 1
        elif 0x4E00 <= o <= 0x9FFF:
            counts["han"] += 1
        elif 0x0400 <= o <= 0x04FF:
            counts["cyr"] += 1
        elif 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F:
            counts["arab"] += 1
        elif 0x0900 <= o <= 0x097F:
            counts["deva"] += 1
        elif 0x0590 <= o <= 0x05FF:
            counts["hebr"] += 1
        elif ch.isalpha():
            counts["latin"] += 1
    total = sum(counts.values()) or 1
    top = max(counts, key=counts.get)
    if counts[top] / total > 0.5 and top != "latin":
        if top == "kana" or (counts["kana"] > 0 and counts["han"] > 0):
            return "ja", 0.95
        if top == "han":
            return ("ja", 0.9) if counts["kana"] else ("zh", 0.85)
        if top == "cyr":
            return ("uk" if re.search("[іїєґ]", sample.lower()) else "ru"), 0.9
        if top == "arab":   # Persian adds پ چ ژ گ (and Persian yeh/kaf) to the Arabic letters
            return ("fa", 0.85) if re.search("[پچژگ]", sample) else ("ar", 0.9)
        return {"hangul": "ko", "deva": "hi", "hebr": "he"}[top], 0.95
    if counts["kana"] > 0 and counts["kana"] / total > 0.1:
        return "ja", 0.8
    words = [w.lower() for w in _WORD.findall(sample)]
    if len(words) < 4:
        return None, 0.0
    scores = {}
    low = sample.lower()
    for lang, stops in _SETS.items():
        hits = sum(1 for w in words if w in stops)
        bonus = sum(low.count(c) for c in _SPECIAL.get(lang, "")) * 0.5
        scores[lang] = (hits + bonus) / len(words)
    best = sorted(scores.items(), key=lambda kv: -kv[1])
    (l1, s1), (_, s2) = best[0], best[1]
    if s1 < 0.12 or s1 < s2 * 1.25:
        return None, 0.0
    return l1, round(min(0.99, 0.5 + (s1 - s2)), 2)
