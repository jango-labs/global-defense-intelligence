"""Deterministic lexicons: defense domains (incl. Cyber & AI), article types, defense relevance and named entities.
Patterns are word-bounded; weights are explicit so every classification can be explained."""
import re

def _rx(terms: str, cs: bool = False) -> re.Pattern:
    return re.compile(r"(?<![\w-])(" + terms + r")(?![\w])", 0 if cs else re.I)

# (pattern, weight). Weights: 2 = unambiguous platform/term, 1 = typical, 0.5 = weak.
DOMAIN_TERMS: dict[str, list[tuple[re.Pattern, float]]] = {
    "air": [
        (_rx(r"F-(35|16|15EX|15|18|22|47)[A-Z]?|B-21|B-52|B-1B?|Rafale|Eurofighter|Typhoon fighter|Gripen|KF-21|J-(10|20|35|36)|Su-(30|35|57)|MiG-\d+|Tempest|GCAP|FCAS|NGAD|E-7|Wedgetail|KC-46|KC-135|C-130J?|C-17|A400M|P-8|CH-47|Chinook|Black Hawk|UH-60|AH-64|Apache|MV-75|V-280|V-22|Osprey|MQ-9|Reaper|MQ-25|MQ-4C|Global Hawk|Bayraktar|TB2|Shahed|Tejas|AMCA|Embraer C-390|KC-390|Dhruv|Prachand|LCH|ALH|Su-30MKI|Mirage 2000|Hawk|Hürjet|Kaan|KAAN|TEKEVER|AR5|Global Eye|Saab 340|GlobalEye|C-390|A330 MRTT|MRTT|A-10|F-117|U-2|RQ-4|MQ-1C|Gray Eagle"), 2),
        (_rx(r"fighter jets?|fighter aircraft|combat aircraft|bombers?|aircraft|airframes?|helicopters?|rotorcraft|tilt-?rotor|airlifters?|tankers? aircraft|aerial refuel\w*|air forces?|airmen|air base|airbase|airspace|aviation|sorties?|pilots?|squadrons?|wing commander"), 1),
        (_rx(r"air defen[cs]e|air-defen[cs]e|missile defen[cs]e|integrated air|Patriot|NASAMS|IRIS-T|THAAD|Iron Dome|David's Sling|SAMP/T|S-400|S-500|interceptors?|Golden Dome|counter-?UAS|C-UAS|counter-drone"), 1.5),
        (_rx(r"drones?|UAVs?|UAS|unmanned aerial|uncrewed aerial|loitering munitions?|collaborative combat aircraft|CCAs?|loyal wingman"), 1.2),
        (_rx(r"aviones?|avión de combate|cazas?|fuerza aérea|aeronaves?|helicópteros?|defensa aérea"), 1.2),
    ],
    "land": [
        (_rx(r"Abrams|M1A2|M1E3|Leopard ?2|Leopard|K2 Black Panther|K9 Thunder|K239|Challenger 3|Bradley|Stryker|CV90|Boxer|Lynx|Puma IFV|AMPV|XM30|HIMARS|M270|MLRS|Excalibur|PrSM|ATACMS|Javelin|NLAW|Archer|Caesar howitzer|CAESAR|PzH 2000|T-90|T-72|T-14|Armata|Merkava|Namer|Arjun|Zorawar"), 2),
        (_rx(r"armou?red vehicles?|armou?r|tanks?|main battle tanks?|infantry fighting vehicles?|IFVs?|APCs?|ground vehicles?|tactical vehicles?|howitzers?|artillery|rocket artillery|multiple rocket|mortars?|155 ?mm|ammunition|shells|munitions? (plant|production)|anti-tank|ground forces|land forces|infantry|brigades?|battalions?|divisions?|soldiers|troops|Army|Marine Corps|Marines|ground combat|counter-IED"), 1),
        (_rx(r"ballistic missiles?|ICBMs?|IRBMs?|SRBMs?|hypersonic (missiles?|weapons?|glide)|cruise missiles?|missile tests?|missile launch(es)?|Sentinel ICBM|Minuteman|Agni|Prithvi|Hwasong|Iskander|Oreshnik"), 1.2),
        (_rx(r"ejército|tanques?|blindados?|artillería|infantería|vehículos? (blindados?|tácticos?)|obuses?|munición"), 1.2),
    ],
    "sea": [
        (_rx(r"(HMS|USS|USNS|INS|HMAS|HMCS|HMNZS|JS|ROKS|FS|ITS|TCG|HNLMS|KNM|HDMS|ARA|BAP|BRP) [A-Z][a-z]+|Virginia-class|Columbia-class|Constellation-class|Arleigh Burke|DDG\(X\)|DDG-\d+|CVN-\d+|Ford-class|LHA-\d+|LPD-\d+|SSN-AUKUS|AUKUS|Type 26|Type 31|Type 45|Type 055|Type 054A?|Type 003|Fujian|FREMM|FDI frigate|Hunter-class|Mogami|Collins-class|Attack-class|Scorpene|Barracuda|Dreadnought-class|Aegis|SM-6|SM-3|Tomahawk|Naval Strike Missile|Orca XLUUV|MQ-25"), 2),
        (_rx(r"navy|navies|naval|warships?|frigates?|destroyers?|corvettes?|submarines?|subs|aircraft carriers?|carrier strike|amphibious|shipbuild\w*|shipyards?|vessels?|maritime|coast guard|fleet|sailors|littoral|minehunters?|mine countermeasures|torpedo(es)?|sonar|anti-submarine|ASW|sealift|patrol boats?|offshore patrol|USVs?|UUVs?|unmanned surface|uncrewed surface|unmanned underwater|uncrewed underwater|Strait of Hormuz|Red Sea|South China Sea"), 1),
        (_rx(r"armada|buques?|fragatas?|destructores?|corbetas?|submarinos?|naval|marina|astilleros?|patrulleros?|guardacostas"), 1.2),
    ],
    "space": [
        (_rx(r"Space Force|Space Command|SPACECOM|Space Development Agency|SDA|Space Systems Command|NRO|Next-Gen OPIR|OPIR|GPS III|GPS IIIF|Starshield|Starlink|Vulcan|Falcon 9|Falcon Heavy|New Glenn|Ariane 6|Vega-C|IRIS²|IRIS2|Tranche \d|PWSA|Proliferated Warfighter Space"), 2),
        (_rx(r"satellites?|space-based|in space|outer space|orbit(al|s)?|low Earth orbit|LEO|GEO|launch vehicles?|space launch|rocket launch|spaceport|constellations?|space domain awareness|space situational awareness|anti-satellite|ASAT|counterspace|missile warning|missile tracking|payloads?|space industry|space agency|lunar|cislunar"), 1),
        (_rx(r"Rocket Lab|Neutron rocket|Electron rocket|launch(es|ed)? (a |the )?(rocket|satellite|mission)|ISRO|GSLV|PSLV|NASA|ESA|JAXA|Roscosmos|CNSA|Long March|Soyuz|Space Delta|Space Wing"), 1.5),
        (_rx(r"satélites?|espacial|órbita|lanzador"), 1.2),
    ],
    "cyber_ai": [
        (_rx(r"artificial intelligence|machine learning|generative AI|large language models?|LLMs?|CDAO|Chief Digital and AI|Project Maven|Maven Smart System|JADC2|CJADC2|Cyber Command|CYBERCOM|CISA|NSA|zero trust|CMMC|ransomware|malware|cyberattacks?|cyber-attacks?|cyber ?security|cyber defen[cs]e|hackers?|hacking|cyber"), 2),
        (_rx(r"AI|A\.I\.", cs=True), 1.5),
        (_rx(r"autonom(y|ous)|algorithms?|software|cloud|data(sets?| analytics| centers?)?|digital|IT moderni[sz]ation|command and control|C2|C4ISR|C5ISR|electronic warfare|EW|signals intelligence|SIGINT|quantum|5G|networks?|encryption|DISA|DIU|Defense Innovation Unit|Palantir|Anduril|Scale AI|Shield AI|OpenAI|Anthropic|computing|semiconductors?|chips"), 0.6),
        (_rx(r"ciberseguridad|ciberataques?|ciberdefensa|inteligencia artificial|autónomos?|software"), 1.2),
    ],
}

DEFENSE_SIGNAL = _rx(r"military|militar(y|es)?|defen[cs]e|defensa|armed forces|fuerzas armadas|army|navy|air force|marines?|missiles?|misiles?|weapons?|armas|warships?|fighter|troops|soldiers|procurement|Pentagon|ministry of defen[cs]e|ministerio de defensa|NATO|OTAN|drones?|submarines?|munitions?|ammunition|artillery|warfare|combat|deterrence|military aid|arms sales?|combatant commands?|warfighters?|national security|intelligence community|defen[cs]e industry|contractor|Lockheed|Raytheon|RTX|Northrop|General Dynamics|BAE Systems|Rheinmetall|Thales|Leonardo|Saab|Hanwha|Airbus Defence|security forces|insurgen\w+|militants?|airstrikes?")

ARTICLE_TYPES: list[tuple[str, re.Pattern, float]] = [
    ("contract_award", _rx(r"^Contracts [Ff]or|awarded|awards? (a |an )?(\$[\d.,]+ ?(million|billion|mn|bn|m|b|k)?|contract)|wins? (a |an )?(\$[\d.,]+ ?(million|billion|mn|bn|m|b)?|contract|deal|order)|secures? (a |an )?(\$[\d.,]+ ?(million|billion|mn|bn|m|b)?|contract|deal|order)|\$[\d.,]+ ?(million|billion|mn|bn|m|b)? contract|contract (award|modification)|is being awarded|has been awarded|adjudica|contrato"), 3),
    ("procurement", _rx(r"orders?|ordered|to (buy|procure|purchase|acquire)|procurement|procures?|purchase|tenders?|RFPs?|request for proposals?|RFI|foreign military sales?|FMS|approved .{0,40}sale|possible sale|signs? (a )?deal|acquisition program|adquisición|compra"), 2),
    ("budget", _rx(r"budgets?|appropriations?|NDAA|defen[cs]e spending|military spending|spending bill|funding bill|continuing resolution|reconciliation|fiscal (year )?20\d\d|FY ?\d{2,4}|presupuesto"), 2.5),
    ("research_development", _rx(r"prototypes?|research|R&D|DARPA|AFRL|ONR|develop(s|ed|ing|ment)|test(s|ed|ing)?|trials?|experiment\w*|S&T|science and technology"), 1),
    ("technology", _rx(r"unveil\w*|first flight|maiden flight|demonstrat\w*|breakthrough|new (system|technology|capability)|debut\w*|rolls? out|rollout|showcase\w*|revealed"), 1.2),
    ("industrial", _rx(r"production( line| rate)?|factory|factories|plant|manufactur\w*|supply chain|industrial base|merger|acquires|acquisition of|to acquire|joint venture|partnership|partners with|teaming|teams? (up )?with|MoU|memorandum of understanding|investment|invests?|IPO|layoffs|hiring|workforce"), 1.2),
    ("exercise", _rx(r"exercises?|drills?|wargames?|war games?|maneuvers?|manoeuvres?|ejercicio|joint training"), 2),
    ("policy", _rx(r"polic(y|ies)|strategy|strategic review|regulations?|export controls?|sanctions?|legislation|law|bill|directive|doctrine|treaty|executive order|guidance|white paper|reform"), 1),
    ("operational", _rx(r"strikes?|struck|attacks?|attacked|intercept\w*|shot down|deploy\w*|patrol\w*|missions?|in combat|combat operations|offensive|clash\w*|killed|raid|ceasefire|front ?line|airstrikes?|bombard\w*"), 1),
]
TYPE_PRIORITY = ["contract_award", "procurement", "budget", "industrial", "research_development", "technology", "exercise", "policy", "operational"]

ENTITIES: dict[str, list[str]] = {
    "contractor": ["Lockheed Martin", "RTX", "Raytheon", "Boeing", "Northrop Grumman", "General Dynamics", "BAE Systems", "L3Harris", "Huntington Ingalls",
                   "HII", "Leidos", "SAIC", "Booz Allen", "CACI", "Parsons", "Textron", "General Atomics", "Anduril", "Palantir", "Shield AI", "Scale AI",
                   "SpaceX", "Blue Origin", "United Launch Alliance", "ULA", "Rocket Lab", "Sierra Nevada", "Kratos", "AeroVironment", "Oshkosh", "AM General",
                   "Pratt & Whitney", "GE Aerospace", "Rolls-Royce", "Honeywell", "Collins Aerospace", "Airbus", "Thales", "Leonardo", "Rheinmetall", "KNDS",
                   "Saab", "Dassault", "Safran", "MBDA", "Naval Group", "Fincantieri", "TKMS", "thyssenkrupp Marine Systems", "Babcock", "Kongsberg", "Nammo",
                   "Hensoldt", "Diehl", "Patria", "Navantia", "Indra", "Hanwha", "Hanwha Aerospace", "Hyundai Rotem", "Korea Aerospace Industries", "KAI", "LIG Nex1",
                   "Mitsubishi Heavy Industries", "Kawasaki Heavy Industries", "Hindustan Aeronautics", "Bharat Electronics", "BEL", "Bharat Dynamics", "Larsen & Toubro",
                   "Mazagon Dock", "Tata Advanced Systems", "Elbit Systems", "Israel Aerospace Industries", "IAI", "Rafael", "Baykar", "Aselsan", "Roketsan", "TUSAS",
                   "Turkish Aerospace", "Embraer", "Norinco", "AVIC", "CETC", "Rostec", "Almaz-Antey", "United Aircraft Corporation", "EDGE Group", "Austal",
                   "CAE", "Bombardier", "Microsoft", "Amazon Web Services", "Google", "Oracle", "OpenAI", "Anthropic", "Nvidia", "Helsing", "Quantum Systems"],
    "agency": ["DARPA", "Defense Innovation Unit", "DIU", "Missile Defense Agency", "MDA", "Defense Logistics Agency", "DLA", "DISA", "Space Development Agency",
               "Space Systems Command", "NAVSEA", "NAVAIR", "AFRL", "Air Force Research Laboratory", "Army Contracting Command", "Defense Security Cooperation Agency",
               "DSCA", "State Department", "CDAO", "Cyber Command", "NSA", "CISA", "NRO", "DRDO", "DGA", "European Defence Agency", "EDA", "NATO", "NSPA",
               "Ministry of Defence", "Ministry of Defense", "Pentagon", "Department of Defense", "Department of War", "Congress", "GAO", "Office of Strategic Capital",
               "Defence Equipment and Support", "DE&S", "BAAINBw", "OCCAR", "Armscor", "Defense Acquisition Program Administration", "DAPA", "ATLA"],
    "service": ["U.S. Army", "U.S. Navy", "U.S. Air Force", "U.S. Marine Corps", "Space Force", "Coast Guard", "Army National Guard", "Royal Navy", "Royal Air Force",
                "British Army", "Bundeswehr", "Luftwaffe", "PLA", "PLA Navy", "IDF", "Indian Navy", "Indian Air Force", "Indian Army", "JSDF", "Royal Australian Navy",
                "Royal Australian Air Force", "Australian Army", "Royal Canadian Air Force", "Royal Canadian Navy", "Ukrainian Armed Forces", "Armed Forces of Ukraine"],
    "program": ["F-35", "F-47", "NGAD", "B-21", "Sentinel ICBM", "Golden Dome", "Collaborative Combat Aircraft", "CCA", "FCAS", "GCAP", "Tempest", "AUKUS",
                "Columbia-class", "Virginia-class", "Constellation-class", "DDG(X)", "F/A-XX", "E-7", "Replicator", "JADC2", "CJADC2", "Project Maven",
                "Next-Gen OPIR", "GPS III", "PWSA", "XM30", "M1E3", "PrSM", "LRHW", "Dark Eagle", "Conventional Prompt Strike", "HACM", "Glide Phase Interceptor",
                "Next Generation Interceptor", "IBCS", "LTAMDS", "European Sky Shield", "ESSI", "KF-21", "AMCA", "Tejas", "Project 75I", "Type 26", "Type 31", "MGCS",
                "Eurodrone", "IRIS²", "SAFE", "European Defence Fund", "EDIP", "Taiwan Relief", "PURL"],
    "platform": ["F-16", "F-15EX", "F/A-18", "Rafale", "Eurofighter", "Typhoon", "Gripen", "J-20", "J-35", "Su-57", "MQ-9", "MQ-25", "Bayraktar TB2", "Shahed",
                 "Patriot", "NASAMS", "IRIS-T", "THAAD", "Iron Dome", "S-400", "HIMARS", "Abrams", "Leopard 2", "K2", "K9", "Bradley", "Stryker", "CV90", "Boxer",
                 "Arleigh Burke", "Aegis", "SM-6", "Tomahawk", "Black Hawk", "Apache", "CH-47", "C-130", "KC-46", "A400M", "P-8", "Starlink", "Starshield",
                 "Vulcan", "Falcon 9", "Javelin", "Stinger", "Caesar", "Archer", "PzH 2000", "Merkava", "T-90", "Kinzhal", "Iskander", "Zircon", "BrahMos"],
    "technology": ["hypersonic", "directed energy", "high-energy laser", "counter-drone", "counter-UAS", "electronic warfare", "artificial intelligence",
                   "machine learning", "autonomy", "quantum", "5G", "zero trust", "space domain awareness", "loitering munition", "additive manufacturing",
                   "digital engineering", "solid rocket motor", "large language model", "edge computing"],
    "contract_vehicle": ["IDIQ", "indefinite-delivery/indefinite-quantity", "other transaction", "OTA", "firm-fixed-price", "cost-plus", "multiple-award",
                         "sole-source", "undefinitized contract action", "foreign military sales", "FMS", "OASIS+", "SEWP", "Alliant 2", "GSA Schedule",
                         "letter of offer and acceptance", "LOA", "framework agreement", "multiyear procurement"],
}
_CS_ENT = {"RTX", "HII", "SAIC", "CACI", "ULA", "KAI", "BEL", "IAI", "DIU", "MDA", "DLA", "DISA", "NSA", "CISA", "NRO", "DRDO", "DGA", "EDA", "NATO", "NSPA",
           "DSCA", "CDAO", "GAO", "PLA", "IDF", "JSDF", "CCA", "OTA", "FMS", "LOA", "SEWP", "SAFE", "PURL", "DAPA", "ATLA", "OCCAR", "IDIQ", "K2", "K9", "E-7", "EDIP", "5G", "AMCA"}
ENTITY_RX: list[tuple[str, str, re.Pattern]] = [
    (kind, name, re.compile(r"(?<![\w-])" + re.escape(name) + r"(?![\w])", 0 if name in _CS_ENT else re.I))
    for kind, names in ENTITIES.items() for name in names
]
ENTITY_CANON = {"Raytheon": "RTX", "HII": "Huntington Ingalls", "ULA": "United Launch Alliance", "KAI": "Korea Aerospace Industries", "IAI": "Israel Aerospace Industries",
                "DIU": "Defense Innovation Unit", "MDA": "Missile Defense Agency", "DLA": "Defense Logistics Agency", "DSCA": "Defense Security Cooperation Agency",
                "Air Force Research Laboratory": "AFRL", "BEL": "Bharat Electronics", "TUSAS": "Turkish Aerospace", "Department of War": "Department of Defense",
                "Pentagon": "Department of Defense", "Typhoon": "Eurofighter", "CCA": "Collaborative Combat Aircraft", "OTA": "other transaction",
                "FMS": "foreign military sales", "counter-UAS": "counter-drone", "indefinite-delivery/indefinite-quantity": "IDIQ", "LOA": "letter of offer and acceptance",
                "thyssenkrupp Marine Systems": "TKMS", "Ministry of Defense": "Ministry of Defence", "Armed Forces of Ukraine": "Ukrainian Armed Forces", "EDA": "European Defence Agency"}
