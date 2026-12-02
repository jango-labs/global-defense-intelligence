"""Labelled currency/amount set (author-written; NOT independently sourced, so it is a development set — see docs/PHASE5_REPORT.md).
Expected values come from the templates / hand labels, never from the parser. Ambiguous currency must give None, never a guess."""
import itertools

import pytest

from gdi.market.currency import find_amounts, parse_number
from gdi.market.lang import detect

# (text, hint_iso2, lang, expected_amount, expected_currency)  -- expected_currency None means "must stay unresolved"
CASES: list[tuple] = []

# 1. unambiguous prefix symbols x magnitude forms (60)
SYMS = {"€": "EUR", "£": "GBP", "₹": "INR", "US$": "USD", "A$": "AUD", "C$": "CAD", "NZ$": "NZD", "S$": "SGD", "HK$": "HKD", "R$": "BRL", "₺": "TRY", "₩": "KRW"}
FORMS = [("2.5", " billion", 2.5e9), ("750", " million", 7.5e8), ("12", "m", 1.2e7), ("3.2", "bn", 3.2e9), ("45", " thousand", 4.5e4)]
for (sym, cur), (v, u, amt) in itertools.product(SYMS.items(), FORMS):
    CASES.append((f"The ministry approved {sym}{v}{u} for the programme", None, "en", amt, cur))

# 2. ISO-code prefix with grouping (20)
for code in ["EUR", "GBP", "USD", "AUD", "CAD", "CHF", "SEK", "NOK", "DKK", "PLN"]:
    CASES.append((f"contract value {code} 1,250,000 awarded", None, "en", 1250000.0, code))
    CASES.append((f"contract value {code} 3.5 million awarded", None, "en", 3.5e6, code))

# 3. hand-labelled multilingual / regional forms
CASES += [
    ("contrato de 12,5 millones de euros", "ES", "es", 12.5e6, "EUR"),
    ("un marché de 3,2 milliards d'euros", "FR", "fr", 3.2e9, "EUR"),
    ("Auftrag über 1,2 Mrd. Euro", "DE", "de", 1.2e9, "EUR"),
    ("Auftragswert € 450 Mio.", "DE", "de", 450e6, "EUR"),
    ("kontrakt wart 3 mld zł", "PL", "pl", 3e9, "PLN"),
    ("umowa na 850 mln zł", "PL", "pl", 850e6, "PLN"),
    ("2,5 milyar TL tutarında ihale", "TR", "tr", 2.5e9, "TRY"),
    ("contrato de R$ 1,5 bilhão", "BR", "pt", 1.5e9, "BRL"),
    ("contrato de R$ 300 milhões", "BR", "pt", 300e6, "BRL"),
    ("appalto da 2 miliardi di euro", "IT", "it", 2e9, "EUR"),
    ("gara da 45 milioni di euro", "IT", "it", 45e6, "EUR"),
    ("Rs 5 crore order", "IN", "en", 5e7, "INR"),
    ("₹ 12 lakh tender", "IN", "en", 1.2e6, "INR"),
    ("₹2,500 crore deal", "IN", "en", 2.5e10, "INR"),
    ("USD 1.234,56", "DE", "de", 1234.56, "USD"),
    ("EUR 1.234.567", "DE", "de", 1234567.0, "EUR"),
    ("EUR 1,234,567.89", None, "en", 1234567.89, "EUR"),
    ("€1 234 567", None, "fr", None, "EUR"),  # space grouping is not parsed: amount stays unset (never just "1")
    ("10 million euros", None, "en", 10e6, "EUR"),
    ("5 million Swiss francs", None, "en", 5e6, "CHF"),
    ("200 million Swedish kronor", None, "en", 200e6, "SEK"),
    ("3 million Danish kroner", None, "en", 3e6, "DKK"),
    ("40 million Australian dollars", None, "en", 40e6, "AUD"),
    ("40 million Canadian dollars", None, "en", 40e6, "CAD"),
    ("12 million US dollars", None, "en", 12e6, "USD"),
    ("12 million U.S. dollars", None, "en", 12e6, "USD"),
    ("7 million zł", "PL", "pl", 7e6, "PLN"),
    ("600 million yuan", None, "en", 600e6, "CNY"),
    ("12 billion yen", None, "en", 12e9, "JPY"),
    ("2 trillion won", None, "en", 2e12, "KRW"),
    ("80 million reais", None, "en", 80e6, "BRL"),
    ("90 million hryvnias", None, "en", 90e6, "UAH"),
    ("1.5 billion roubles", None, "en", 1.5e9, "RUB"),
    ("4 million shekels", None, "en", 4e6, "ILS"),
    ("US$ 1,5 bi", "BR", "pt", 1.5e9, "USD"),
    ("£750m", None, "en", 750e6, "GBP"),
    ("$1.2 billion", "US", "en", 1.2e9, "USD"),
    ("$1.2 billion", "AU", "en", 1.2e9, "AUD"),
    ("$1.2 billion", "CA", "en", 1.2e9, "CAD"),
    ("$1.2 billion", "NZ", "en", 1.2e9, "NZD"),
    ("$1.2 billion", "SG", "en", 1.2e9, "SGD"),
    ("$300 million", "MX", "es", 300e6, "MXN"),
]
# 4. ambiguous symbols without a resolving hint: currency must stay None (never guessed)
for hint, lang in [(None, "en"), ("TR", "en"), ("DE", "de"), ("FR", "fr"), ("PL", "pl"), ("GB", "en")]:
    CASES.append(("a $5 million agreement", hint, lang, 5e6, None))
    CASES.append(("a contract of 5 million dollars", hint, lang, 5e6, None))
CASES += [
    ("¥2 billion", None, "en", 2e9, None), ("¥2 billion", "JP", "ja", 2e9, "JPY"), ("¥2 billion", "CN", "zh", 2e9, "CNY"),
    ("¥2 billion", "KR", "en", 2e9, None), ("kr 500 million", None, "en", 500e6, None), ("kr 500 million", "SE", "sv", 500e6, "SEK"),
    ("kr 500 million", "NO", "no", 500e6, "NOK"), ("kr 500 million", "DK", "da", 500e6, "DKK"), ("500 kroner", None, "no", 500.0, None),
    ("Rs 5 crore", None, "en", 5e7, None), ("Rs 5 crore", "PK", "en", 5e7, "PKR"), ("12 million francs", None, "fr", 12e6, None),
    ("12 million francs", "CH", "de", 12e6, "CHF"), ("20 million rupees", None, "en", 20e6, None), ("20 million rupees", "IN", "en", 20e6, "INR"),
    ("US$ 5 million", "TR", "en", 5e6, "USD"), ("A$5 million", "TR", "en", 5e6, "AUD"),
]
# 5. magnitude/format that cannot be read safely -> amount None (currency may still be known)
CASES += [
    ("5 billion euros", None, "fr", None, "EUR"), ("5 billion euros", None, "de", None, "EUR"), ("5 billones de euros", None, "es", None, "EUR"),
    ("1.234 millones de euros", None, "es", None, "EUR"), ("1.234 milioni di euro", None, "it", None, "EUR"),
    ("€ 2 Billionen", None, "de", None, "EUR"), ("R$ 2 bilhões", "BR", "pt", 2e9, "BRL"),
]
# 7. number + magnitude + currency word (suffix form), templated (36)
WORDS = {"euros": "EUR", "zł": "PLN", "yuan": "CNY", "yen": "JPY", "won": "KRW", "reais": "BRL", "hryvnias": "UAH", "shekels": "ILS", "kronor": "SEK",
         "Swiss francs": "CHF", "Australian dollars": "AUD", "US dollars": "USD"}
for (w, cur), (v, u, amt) in itertools.product(WORDS.items(), [("4", "million", 4e6), ("1.5", "billion", 1.5e9), ("250", "thousand", 2.5e5)]):
    CASES.append((f"worth {v} {u} {w} in total", None, "en", amt, cur))

# 6. text with no monetary amount: must return nothing
NO_AMOUNT = ["12 tanks were delivered", "5 million rounds of ammunition", "the 2.5 billion barrel reserve", "a fleet of 40 aircraft", "contract number 12345",
             "the F-35A programme", "in 2026 the army", "3.5% growth", "0.5 m wide", "range of 500 km", "a 120mm gun", "8 000 troops", "100 soldiers",
             "the 5th Brigade", "Mk 45 gun", "T-72 tanks"]
for t in NO_AMOUNT:
    CASES.append((t, None, "en", "NONE", "NONE"))


def _check(case):
    text, hint, lang, amt, cur = case
    got = find_amounts(text, hint, lang)
    if amt == "NONE" or (amt is None and cur is None):
        return not got
    if not got:
        return False
    a = got[0]
    amt_ok = (a.amount is None) if amt is None else (a.amount is not None and abs(a.amount - amt) <= max(0.01, abs(amt) * 1e-9))
    cur_ok = a.currency == cur
    amb_ok = (a.ambiguous is True) if cur is None else (a.ambiguous is False)
    return amt_ok and cur_ok and amb_ok


def test_labelled_set_size_and_accuracy():
    assert len(CASES) >= 200
    bad = [c for c in CASES if not _check(c)]
    rate = 1 - len(bad) / len(CASES)
    print(f"currency labelled set: {len(CASES) - len(bad)}/{len(CASES)} exact ({rate:.1%})")
    assert rate >= 0.98, bad[:10]


def test_ambiguous_symbol_never_guessed():
    for t, h in [("$5 million", None), ("$5 million", "TR"), ("¥5 million", "KR"), ("kr 5 million", "FI"), ("5 million dollars", "GB")]:
        a = find_amounts(t, h, "en")[0]
        assert a.currency is None and a.ambiguous


def test_number_formats():
    assert parse_number("1,234.56", "en") == 1234.56
    assert parse_number("1.234,56", "de") == 1234.56
    assert parse_number("1,234", "en") == 1234
    assert parse_number("1,5", "es") == 1.5
    assert parse_number("1.234", "es") is None
    assert parse_number("1.234.567", "de") == 1234567


@pytest.mark.parametrize("text,lang", [
    ("El ministerio de defensa firmó un contrato para la compra de vehículos blindados", "es"),
    ("Le ministère des Armées a signé un contrat pour des drones de reconnaissance", "fr"),
    ("Das Bundesministerium der Verteidigung hat einen Auftrag für neue Fahrzeuge erteilt", "de"),
    ("O Ministério da Defesa assinou um contrato para a compra de aeronaves", "pt"),
    ("Il ministero della Difesa ha firmato un appalto per nuovi elicotteri", "it"),
    ("Ministerstwo Obrony Narodowej podpisało umowę na dostawę czołgów dla armii", "pl"),
    ("Savunma Sanayii Başkanlığı yeni ihale sözleşmesi imzaladı", "tr"),
    ("The Ministry of Defence signed a contract with the company for new vehicles", "en"),
    ("국방부는 새로운 방공 시스템 도입을 위한 계약을 체결했다", "ko"),
    ("防衛省は新型ミサイルの調達契約を締結した", "ja"),
    ("国防部宣布采购新型无人机系统", "zh"),
    ("Министерство обороны заключило контракт на поставку бронетехники", "ru"),
    ("وزارة الدفاع وقعت عقدا لشراء طائرات جديدة", "ar"),
])
def test_language_detection(text, lang):
    assert detect(text)[0] == lang


def test_language_unsure_returns_none():
    assert detect("F-35")[0] is None
    assert detect("")[0] is None
