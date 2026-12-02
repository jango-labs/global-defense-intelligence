"""Country detection gazetteer: names, short forms, demonyms, capitals and a few unambiguous institutions.
Longest match wins and consumes its span, so "Papua New Guinea" never also counts as "Guinea" and
"New Mexico" never counts as Mexico. Ambiguous short names need corroborating context (see CONTEXT_REQUIRED)."""
import re
from dataclasses import dataclass

# iso2 -> extra aliases (the official/Natural Earth names from the countries table are added automatically)
ALIASES: dict[str, list[str]] = {
    "US": ["US", "United States", "U.S.", "U.S.A.", "USA", "America's", "American", "Americans", "Pentagon", "Washington", "Department of Defense",
           "Department of War", "DoD", "Congress", "Capitol Hill", "U.S. Army", "U.S. Navy", "U.S. Air Force", "U.S. Marine Corps", "Space Force",
           "Estados Unidos", "estadounidense", "Hawaii", "Alaska", "Guam", "Puerto Rico"],
    # U.S. states (Georgia and Washington excluded: ambiguous) count as weaker U.S. mentions
    "US_STATES": ["Alabama", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware", "Florida", "Idaho", "Illinois", "Indiana",
                  "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi", "Missouri",
                  "Montana", "Nebraska", "Nevada", "New Hampshire", "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota", "Ohio",
                  "Oklahoma", "Oregon", "Pennsylvania", "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah", "Vermont",
                  "Virginia", "West Virginia", "Wisconsin", "Wyoming", "Norfolk", "San Diego", "Pearl Harbor", "Huntsville", "Colorado Springs"],
    "GB": ["United Kingdom", "UK", "U.K.", "Britain", "British", "London", "Royal Navy", "Royal Air Force", "RAF", "British Army", "MoD", "Ministry of Defence", "Reino Unido", "Scotland", "England", "Wales"],
    "FR": ["France", "French", "Paris", "DGA", "Francia", "francés", "francesa"],
    "DE": ["Germany", "German", "Berlin", "Bundeswehr", "Luftwaffe", "Alemania", "alemán", "alemana"],
    "IT": ["Italy", "Italian", "Rome", "Italia", "italiano", "italiana"],
    "ES": ["Spain", "Spanish", "Madrid", "España", "español", "española", "Ejército de Tierra", "Armada Española", "Ejército del Aire", "Ejército del Aire y del Espacio"],
    "PT": ["Portugal", "Portuguese", "Lisbon"],
    "NL": ["Netherlands", "Dutch", "The Hague", "Amsterdam", "Países Bajos"],
    "BE": ["Belgium", "Belgian", "Brussels"],
    "PL": ["Poland", "Polish", "Warsaw", "Polonia"],
    "CZ": ["Czech Republic", "Czechia", "Czech", "Prague"],
    "SK": ["Slovakia", "Slovak", "Bratislava"],
    "HU": ["Hungary", "Hungarian", "Budapest"],
    "RO": ["Romania", "Romanian", "Bucharest"],
    "BG": ["Bulgaria", "Bulgarian", "Sofia"],
    "GR": ["Greece", "Greek", "Athens", "Hellenic"],
    "TR": ["Turkey", "Türkiye", "Turkiye", "Turkish", "Ankara", "Turquía"],
    "CY": ["Cyprus", "Cypriot", "Nicosia"],
    "SE": ["Sweden", "Swedish", "Stockholm", "Suecia"],
    "NO": ["Norway", "Norwegian", "Oslo", "Noruega"],
    "FI": ["Finland", "Finnish", "Helsinki", "Finlandia"],
    "DK": ["Denmark", "Danish", "Copenhagen", "Dinamarca"],
    "IS": ["Iceland", "Icelandic", "Reykjavik"],
    "EE": ["Estonia", "Estonian", "Tallinn"],
    "LV": ["Latvia", "Latvian", "Riga"],
    "LT": ["Lithuania", "Lithuanian", "Vilnius"],
    "UA": ["Ukraine", "Ukrainian", "Ukrainians", "Kyiv", "Kiev", "Ucrania", "ucraniano", "ucraniana"],
    "RU": ["Russia", "Russian", "Russians", "Moscow", "Kremlin", "Rusia", "ruso", "rusa"],
    "BY": ["Belarus", "Belarusian", "Minsk"],
    "MD": ["Moldova", "Moldovan", "Chisinau"],
    "RS": ["Serbia", "Serbian", "Belgrade"],
    "HR": ["Croatia", "Croatian", "Zagreb"],
    "SI": ["Slovenia", "Slovenian", "Ljubljana"],
    "BA": ["Bosnia", "Bosnian", "Sarajevo"],
    "AL": ["Albania", "Albanian", "Tirana"],
    "MK": ["North Macedonia", "Macedonian", "Skopje"],
    "ME": ["Montenegro", "Montenegrin", "Podgorica"],
    "XK": ["Kosovo", "Pristina"],
    "AT": ["Austria", "Austrian", "Vienna"],
    "CH": ["Switzerland", "Swiss", "Bern"],
    "IE": ["Ireland", "Irish", "Dublin"],
    "LU": ["Luxembourg"],
    "CN": ["China", "Chinese", "Beijing", "PLA", "People's Liberation Army", "PLAN", "PLA Navy", "PLA Air Force", "chino", "china"],
    "TW": ["Taiwan", "Taiwanese", "Taipei", "Republic of China"],
    "JP": ["Japan", "Japanese", "Tokyo", "JSDF", "Self-Defense Forces", "Japón", "japonés", "japonesa"],
    "KR": ["South Korea", "South Korean", "Republic of Korea", "ROK", "Seoul", "Corea del Sur", "surcoreano"],
    "KP": ["North Korea", "North Korean", "DPRK", "Pyongyang", "Corea del Norte"],
    "IN": ["India", "Indian", "New Delhi", "Delhi", "DRDO", "Indian Army", "Indian Navy", "Indian Air Force", "IAF", "HAL"],
    "PK": ["Pakistan", "Pakistani", "Islamabad", "Rawalpindi"],
    "BD": ["Bangladesh", "Bangladeshi", "Dhaka"],
    "LK": ["Sri Lanka", "Sri Lankan", "Colombo"],
    "NP": ["Nepal", "Nepalese", "Kathmandu"],
    "AF": ["Afghanistan", "Afghan", "Kabul", "Taliban"],
    "AU": ["Australia", "Australian", "Canberra", "ADF", "Royal Australian Navy", "RAAF"],
    "NZ": ["New Zealand", "Wellington", "NZDF"],
    "PH": ["Philippines", "Philippine", "Filipino", "Manila"],
    "VN": ["Vietnam", "Vietnamese", "Hanoi"],
    "TH": ["Thailand", "Thai", "Bangkok"],
    "MY": ["Malaysia", "Malaysian", "Kuala Lumpur"],
    "SG": ["Singapore", "Singaporean"],
    "ID": ["Indonesia", "Indonesian", "Jakarta"],
    "MM": ["Myanmar", "Burma", "Burmese", "Naypyidaw"],
    "KH": ["Cambodia", "Cambodian", "Phnom Penh"],
    "MN": ["Mongolia", "Mongolian"],
    "KZ": ["Kazakhstan", "Kazakh"],
    "UZ": ["Uzbekistan", "Uzbek"],
    "AM": ["Armenia", "Armenian", "Yerevan"],
    "AZ": ["Azerbaijan", "Azerbaijani", "Baku"],
    "GE": ["Republic of Georgia", "Georgian", "Tbilisi"],
    "IL": ["Israel", "Israeli", "Israelis", "IDF", "Tel Aviv", "Jerusalem"],
    "PS": ["Palestine", "Palestinian", "Gaza", "West Bank", "Hamas"],
    "LB": ["Lebanon", "Lebanese", "Beirut", "Hezbollah"],
    "SY": ["Syria", "Syrian", "Damascus"],
    "JO": ["Jordanian", "Amman", "Kingdom of Jordan"],
    "IQ": ["Iraq", "Iraqi", "Baghdad"],
    "IR": ["Iran", "Iranian", "Tehran", "IRGC", "Irán", "iraní"],
    "SA": ["Saudi Arabia", "Saudi", "Riyadh"],
    "AE": ["United Arab Emirates", "UAE", "Emirati", "Abu Dhabi", "Dubai"],
    "QA": ["Qatar", "Qatari", "Doha"],
    "KW": ["Kuwait", "Kuwaiti"],
    "BH": ["Bahrain", "Bahraini", "Manama"],
    "OM": ["Oman", "Omani", "Muscat"],
    "YE": ["Yemen", "Yemeni", "Houthi", "Houthis", "Sanaa"],
    "EG": ["Egypt", "Egyptian", "Cairo"],
    "LY": ["Libya", "Libyan", "Tripoli"],
    "TN": ["Tunisia", "Tunisian"],
    "DZ": ["Algeria", "Algerian", "Algiers"],
    "MA": ["Morocco", "Moroccan", "Rabat"],
    "SD": ["Sudan", "Sudanese", "Khartoum", "RSF"],
    "SS": ["South Sudan", "Juba"],
    "ET": ["Ethiopia", "Ethiopian", "Addis Ababa"],
    "ER": ["Eritrea", "Eritrean"],
    "SO": ["Somalia", "Somali", "Mogadishu", "al-Shabaab", "Al-Shabaab"],
    "KE": ["Kenya", "Kenyan", "Nairobi", "KDF"],
    "UG": ["Uganda", "Ugandan", "Kampala"],
    "TZ": ["Tanzania", "Tanzanian"],
    "RW": ["Rwanda", "Rwandan", "Kigali"],
    "CD": ["Democratic Republic of the Congo", "DRC", "DR Congo", "Kinshasa", "M23"],
    "CG": ["Republic of the Congo", "Brazzaville"],
    "NG": ["Nigeria", "Nigerian", "Abuja"],
    "GH": ["Ghana", "Ghanaian", "Accra"],
    "SN": ["Senegal", "Senegalese", "Dakar"],
    "ML": ["Mali", "Malian", "Bamako"],
    "BF": ["Burkina Faso", "Burkinabe", "Ouagadougou"],
    "NE": ["Niger", "Nigerien", "Niamey"],
    "TD": ["Chadian", "N'Djamena", "Republic of Chad"],
    "CM": ["Cameroon", "Cameroonian", "Yaoundé"],
    "CF": ["Central African Republic", "CAR", "Bangui"],
    "AO": ["Angola", "Angolan", "Luanda"],
    "MZ": ["Mozambique", "Mozambican", "Maputo", "Cabo Delgado"],
    "ZA": ["South Africa", "South African", "SANDF", "SAAF", "SA Air Force", "SA Navy", "SA Army", "Pretoria", "Armscor", "Denel"],
    "NA": ["Namibia", "Namibian", "Windhoek"],
    "BW": ["Botswana"],
    "ZW": ["Zimbabwe", "Zimbabwean", "Harare"],
    "ZM": ["Zambia", "Zambian", "Lusaka"],
    "MW": ["Malawi", "Malawian"],
    "MG": ["Madagascar"],
    "CI": ["Côte d'Ivoire", "Ivory Coast", "Ivorian"],
    "MX": ["Mexico", "Mexican", "México", "mexicano", "mexicana", "SEDENA"],
    "CA": ["Canada", "Canadian", "Ottawa", "DND", "Canadá"],
    "BR": ["Brazil", "Brazilian", "Brasília", "Brasil", "brasileño", "brasileña", "Embraer"],
    "AR": ["Argentina", "Argentine", "Argentinian", "Buenos Aires", "argentino", "argentina", "Ejército Argentino", "Armada Argentina", "ARA"],
    "CL": ["Chile", "Chilean", "chileno", "chilena"],
    "CO": ["Colombia", "Colombian", "Bogotá", "colombiano", "colombiana"],
    "PE": ["Peru", "Peruvian", "Perú", "peruano", "peruana"],
    "VE": ["Venezuela", "Venezuelan", "Caracas", "venezolano"],
    "EC": ["Ecuador", "Ecuadorian", "Quito", "ecuatoriano"],
    "BO": ["Bolivia", "Bolivian", "boliviano"],
    "PY": ["Paraguay", "Paraguayan", "paraguayo"],
    "UY": ["Uruguay", "Uruguayan", "uruguayo", "uruguaya", "Armada Nacional de Uruguay", "ROU"],
    "CU": ["Cuba", "Cuban", "Havana"],
    "GT": ["Guatemala", "Guatemalan"],
    "HN": ["Honduras", "Honduran"],
    "SV": ["El Salvador", "Salvadoran"],
    "NI": ["Nicaragua", "Nicaraguan"],
    "CR": ["Costa Rica", "Costa Rican"],
    "PA": ["Panama Canal", "Panamanian", "Republic of Panama"],
    "DO": ["Dominican Republic"],
    "HT": ["Haiti", "Haitian"],
    "JM": ["Jamaica", "Jamaican"],
    "GY": ["Guyana", "Guyanese"],
}

# Natural Earth names that are too ambiguous to match on their own (people, US states, cities, ordinary words)
NAME_BLOCKLIST = {"Georgia", "Jordan", "Chad", "Panama", "Guinea", "Dominica", "Niger", "Turkey", "Mali", "Oman", "Peru", "Chile",
                  "N. Cyprus", "Somaliland", "Indian Ocean Ter.", "Siachen Glacier", "Ashmore and Cartier Is.", "W. Sahara",
                  "Fr. S. Antarctic Lands", "Br. Indian Ocean Ter.", "Heard I. and McDonald Is.", "Antarctica", "Jersey", "Guernsey",
                  "St. Kitts and Nevis", "Saint Lucia", "Nauru", "Tonga", "Fiji", "Samoa", "Palau", "Victoria"}
# re-added explicitly where safe as aliases above (e.g. Niger, Turkey, Mali, Oman, Peru, Chile are listed in ALIASES)

CASE_SENSITIVE = {"US", "UK", "USA", "DoD", "PLA", "PLAN", "ROK", "DPRK", "IDF", "IAF", "HAL", "RAF", "ADF", "RAAF", "UAE", "DRC", "CAR",
                  "RSF", "KDF", "SAAF", "DND", "MoD", "DGA", "JSDF", "NZDF", "IRGC", "SANDF", "SEDENA", "DRDO", "M23", "china", "ROU", "ARA", "argentina"}
# context-free matches that are wrong in common phrases
NEGATIVE_CONTEXT = [
    re.compile(r"\bWashington (state|State|Post|Times|Examiner)\b"),
    re.compile(r"\bChina Lake\b"), re.compile(r"\bLima,? Ohio\b"), re.compile(r"\bSantiago,? Chile\b"),
    re.compile(r"\bGulf of Mexico\b"), re.compile(r"\bNational Guard\b"), re.compile(r"\bAmerican (Samoa)\b"),
    re.compile(r"\b(Space Force|Air Force|Army|Navy) (Association|Times|Magazine)\b"),
    re.compile(r"\b(Latin|South|Central|North) Americans?\b"), re.compile(r"\bAmericas\b"), re.compile(r"\bIndian Ocean\b"),
    re.compile(r"\bIndian Point\b"), re.compile(r"\bAmerican (Airlines|Express)\b"), re.compile(r"\bAir & Space Forces\b"),
]
INSTITUTION_WEIGHT = {"Pentagon": 1.0, "Washington": 0.6, "Congress": 0.8, "Capitol Hill": 0.8, "Kremlin": 1.0, "DoD": 1.0, "Hamas": 0.8,
                      "Hezbollah": 0.8, "Houthi": 0.9, "Houthis": 0.9, "Taliban": 0.8, "al-Shabaab": 0.8, "Al-Shabaab": 0.8, "M23": 0.8, "RSF": 0.6,
                      "Embraer": 0.5, "Armscor": 0.8, "Denel": 0.8, "HAL": 0.7, "DRDO": 1.0, "DGA": 0.7, "Hawaii": 0.6, "Alaska": 0.6, "Guam": 0.6}

ALLIANCE_RE = re.compile(r"\b(NATO|North Atlantic Treaty|European Union|EU|AUKUS|Quad|G7|G20|ASEAN|African Union|Five Eyes|OTAN|UN|United Nations)\b")
REGION_TERMS = {
    "ASIA_PACIFIC": r"Indo-Pacific|Asia-Pacific|South China Sea|East China Sea|Taiwan Strait|Pacific Islands|Southeast Asia|Korean Peninsula",
    "EUROPE_NATO": r"Baltic|Eastern Europe|Black Sea|European|Europe|Nordic|Balkans|Arctic",
    "MIDDLE_EAST": r"Middle East|Persian Gulf|Gulf states|Red Sea|Levant|Strait of Hormuz",
    "AFRICA": r"Sahel|Horn of Africa|Africa|African|Gulf of Guinea|Lake Chad",
    "LATIN_AMERICA": r"Latin America|South America|Central America|Caribbean|Latinoamérica|Sudamérica|América Latina",
    "NORTH_AMERICA": r"North America|NORAD",
}
REGION_RE = {k: re.compile(rf"\b({v})\b") for k, v in REGION_TERMS.items()}


@dataclass
class Hit:
    iso2: str
    alias: str
    start: int
    end: int
    weight: float


class Gazetteer:
    def __init__(self, countries: dict[str, str]):
        """countries: iso2 -> Natural Earth name"""
        entries: dict[str, tuple[str, float]] = {}
        for iso2, name in countries.items():
            if name not in NAME_BLOCKLIST and len(name) > 3:
                entries.setdefault(name, (iso2, 1.0))
        for key, names in ALIASES.items():
            iso2 = "US" if key == "US_STATES" else key
            if iso2 not in countries:
                continue
            for a in names:
                entries[a] = (iso2, 0.6 if key == "US_STATES" else INSTITUTION_WEIGHT.get(a, 1.0))
        # Washington DC only counts weakly; "United States" etc. are full mentions
        self.entries = entries
        self._names = sorted(entries, key=len, reverse=True)
        self.ci = re.compile(r"(?<![\w.])(" + "|".join(re.escape(a) for a in self._names if a not in CASE_SENSITIVE) + r")(?![\w])", re.I)
        self.cs = re.compile(r"(?<![\w.])(" + "|".join(re.escape(a) for a in self._names if a in CASE_SENSITIVE) + r")(?![\w])")
        self._lower = {a.lower(): a for a in self._names if a not in CASE_SENSITIVE}

    def find(self, text: str) -> list[Hit]:
        if not text:
            return []
        blocked: list[tuple[int, int]] = []
        for neg in NEGATIVE_CONTEXT:
            blocked += [(m.start(), m.end()) for m in neg.finditer(text)]
        hits: list[Hit] = []
        taken: list[tuple[int, int]] = []

        def free(a: int, b: int) -> bool:
            return all(b <= x or a >= y for x, y in taken + blocked)

        cands = [(m.start(), m.end(), self._lower.get(m.group(1).lower(), m.group(1))) for m in self.ci.finditer(text)]
        cands += [(m.start(), m.end(), m.group(1)) for m in self.cs.finditer(text)]
        cands.sort(key=lambda c: (-(c[1] - c[0]), c[0]))  # longest first
        for a, b, alias in cands:
            if alias not in self.entries or not free(a, b):
                continue
            # "US" must be the country, not the pronoun in an all-caps headline
            if alias == "US" and (text.isupper() or text[max(0, a - 4):a].isupper() and text[b:b + 4].strip()[:1].isupper() and text[b:b + 4].strip().isupper()):
                continue
            taken.append((a, b))
            iso2, w = self.entries[alias]
            hits.append(Hit(iso2, alias, a, b, w))
        hits.sort(key=lambda h: h.start)
        return hits


def regions_in(text: str) -> list[str]:
    return [k for k, rx in REGION_RE.items() if rx.search(text or "")]
