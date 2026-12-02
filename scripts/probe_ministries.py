"""5C-1 probe: for each candidate official defence/procurement site, check robots.txt, discover feeds, fetch and parse them (read-only).
Usage: backend/.venv/bin/python scripts/probe_ministries.py out.json   (uses the same Fetcher/robots rules as ingestion)"""
import json, re, sys
from datetime import datetime, timezone
from urllib.parse import urljoin
sys.path.insert(0, "backend")
import feedparser
from gdi.config import settings
cfg = settings()
from gdi.ingest.fetch import Fetcher

# (key, country, language, homepage, extra direct feed guesses)
C = [
 ("au_defence","AU","en","https://www.defence.gov.au/news-events/news",[]),
 ("ca_dnd","CA","en","https://www.canada.ca/en/department-national-defence.html",["https://api.io.canada.ca/io-server/gc/news/en/v2?dept=departmentnationaldefence&sort=publishedDate&orderBy=desc&publishedDate%3E=2025-01-01&pick=50&format=atom&atomtitle=National%20Defence"]),
 ("fr_armees","FR","fr","https://www.defense.gouv.fr/",[]),
 ("fr_dga","FR","fr","https://www.defense.gouv.fr/dga",[]),
 ("de_bmvg","DE","de","https://www.bmvg.de/de",[]),
 ("de_bundeswehr","DE","de","https://www.bundeswehr.de/de",["https://www.bundeswehr.de/de/rss"]),
 ("pl_mon","PL","pl","https://www.gov.pl/web/obrona-narodowa",["https://www.gov.pl/web/obrona-narodowa/rss"]),
 ("pl_au","PL","pl","https://www.gov.pl/web/agencja-uzbrojenia",["https://www.gov.pl/web/agencja-uzbrojenia/rss"]),
 ("nl_defensie","NL","nl","https://www.defensie.nl/actueel/nieuws",["https://www.defensie.nl/actueel/nieuws/rss"]),
 ("no_fd","NO","no","https://www.regjeringen.no/no/dep/fd/id110/",[]),
 ("no_fma","NO","no","https://www.forsvaretsmateriell.no/",[]),
 ("se_fmv","SE","sv","https://www.fmv.se/",[]),
 ("se_forsvarsmakten","SE","sv","https://www.forsvarsmakten.se/sv/aktuellt/",[]),
 ("fi_pv","FI","fi","https://puolustusvoimat.fi/",[]),
 ("fi_defmin","FI","fi","https://defmin.fi/en/frontpage",[]),
 ("es_defensa","ES","es","https://www.defensa.gob.es/",[]),
 ("it_difesa","IT","it","https://www.difesa.it/",[]),
 ("tr_msb","TR","tr","https://www.msb.gov.tr/",[]),
 ("tr_ssb","TR","tr","https://www.ssb.gov.tr/",[]),
 ("in_pib_mod","IN","en","https://pib.gov.in/",["https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3"]),
 ("in_mod","IN","en","https://mod.gov.in/",[]),
 ("jp_mod","JP","en","https://www.mod.go.jp/en/",[]),
 ("jp_atla","JP","en","https://www.mod.go.jp/atla/en/",[]),
 ("kr_mnd","KR","en","https://www.mnd.go.kr/mbshome/mbs/mnd_eng/",[]),
 ("kr_dapa","KR","ko","https://www.dapa.go.kr/",[]),
 ("br_defesa","BR","pt","https://www.gov.br/defesa/pt-br",["https://www.gov.br/defesa/pt-br/centrais-de-conteudo/noticias/RSS"]),
 ("il_mod","IL","en","https://www.gov.il/en/departments/ministry_of_defense/govil-landing-page",[]),
 ("ua_mod","UA","en","https://www.mil.gov.ua/en/",[]),
 ("nz_nzdf","NZ","en","https://www.nzdf.mil.nz/",[]),
 ("sg_mindef","SG","en","https://www.mindef.gov.sg/news-and-events/latest-releases",[]),
 ("tw_mnd","TW","en","https://www.mnd.gov.tw/english/",[]),
 ("za_dod","ZA","en","https://www.dod.mil.za/",[]),
 ("ae_edge","AE","en","https://www.edgegroup.com/en/news",[]),
 ("sa_gama","SA","en","https://gama.gov.sa/",[]),
 ("ke_mod","KE","en","https://www.mod.go.ke/",[]),
 ("cl_defensa","CL","es","https://www.defensa.cl/",[]),
 ("co_mindefensa","CO","es","https://www.mindefensa.gov.co/",[]),
 ("mx_sedena","MX","es","https://www.gob.mx/sedena",[]),
 ("ar_defensa","AR","es","https://www.argentina.gob.ar/defensa",[]),
 ("nato","INT","en","https://www.nato.int/cps/en/natohq/news.htm",["https://www.nato.int/cps/en/natolive/rss.htm"]),
 ("nspa","INT","en","https://www.nspa.nato.int/",[]),
 ("eda","INT","en","https://eda.europa.eu/news-and-events/news",[]),
 ("eu_eeas","INT","en","https://www.eeas.europa.eu/eeas/security-and-defence_en",[]),
 ("eu_dgdefis","INT","en","https://defence-industry-space.ec.europa.eu/",[]),
 ("un_unoda","INT","en","https://disarmament.unoda.org/",[]),
]
C2 = [
 ("ca_dnd2","CA","en","https://www.canada.ca/en/department-national-defence.html",["https://api.io.canada.ca/io-server/gc/news/en/v2?dept=departmentofnationaldefence&sort=publishedDate&orderBy=desc&pick=50&format=atom&atomtitle=National%20Defence"]),
 ("uk_des","GB","en","https://www.gov.uk/government/organisations/defence-equipment-and-support",["https://www.gov.uk/government/organisations/defence-equipment-and-support.atom"]),
 ("uk_dstl","GB","en","https://www.gov.uk/government/organisations/defence-science-and-technology-laboratory",["https://www.gov.uk/government/organisations/defence-science-and-technology-laboratory.atom"]),
 ("uk_dio","GB","en","https://www.gov.uk/government/organisations/defence-infrastructure-organisation",["https://www.gov.uk/government/organisations/defence-infrastructure-organisation.atom"]),
 ("uk_ukstratcom","GB","en","https://www.gov.uk/government/organisations/uk-strategic-command",["https://www.gov.uk/government/organisations/uk-strategic-command.atom"]),
 ("nl_defensie2","NL","nl","https://www.rijksoverheid.nl/ministeries/ministerie-van-defensie",["https://feeds.rijksoverheid.nl/ministeries/ministerie-van-defensie/nieuws.rss"]),
 ("nato2","INT","en","https://www.nato.int/cps/en/natohq/news.htm",["https://www.nato.int/cps/rss/en/natohq/rssFeed.xsl/rssFeed.xml","https://www.nato.int/cps/en/natohq/rss.htm"]),
 ("ee_kaitse","EE","en","https://kaitseministeerium.ee/en",["https://kaitseministeerium.ee/en/rss.xml","https://kaitseministeerium.ee/en/news/rss"]),
 ("lt_kam","LT","en","https://kam.lt/en/",["https://kam.lt/en/feed/"]),
 ("lv_mod","LV","en","https://www.mod.gov.lv/en",["https://www.mod.gov.lv/en/rss.xml"]),
 ("cz_mo","CZ","cs","https://mocr.army.cz/",["https://mocr.army.cz/rss/"]),
 ("dk_fmi","DK","da","https://www.fmi.dk/",[]),
 ("ch_vbs","CH","en","https://www.vbs.admin.ch/en",[]),
 ("ie_dod","IE","en","https://www.gov.ie/en/department-of-defence/",["https://www.gov.ie/en/department-of-defence/rss/"]),
 ("be_defence","BE","en","https://www.mil.be/en/",[]),
 ("at_bmlv","AT","de","https://www.bmlv.gv.at/",[]),
 ("ro_mapn","RO","ro","https://www.mapn.ro/",["https://www.mapn.ro/rss/"]),
 ("hu_kormany","HU","hu","https://honvedelem.hu/",["https://honvedelem.hu/feed/"]),
 ("gr_mod","GR","en","https://www.mod.mil.gr/en/",[]),
 ("pt_defesa","PT","pt","https://www.defesa.gov.pt/",[]),
 ("ua_mod2","UA","en","https://mod.gov.ua/en",["https://mod.gov.ua/en/rss","https://www.mil.gov.ua/en/news/rss"]),
 ("in_drdo","IN","en","https://www.drdo.gov.in/",[]),
 ("pk_ispr","PK","en","https://www.ispr.gov.pk/",[]),
 ("id_kemhan","ID","id","https://www.kemhan.go.id/",["https://www.kemhan.go.id/feed"]),
 ("ph_dnd","PH","en","https://www.dnd.gov.ph/",["https://www.dnd.gov.ph/feed/"]),
 ("my_mindef","MY","en","https://www.mod.gov.my/",["https://www.mod.gov.my/feed/"]),
 ("th_rtarf","TH","en","https://www.mod.go.th/",[]),
 ("ng_army","NG","en","https://defence.gov.ng/",["https://defence.gov.ng/feed/"]),
 ("eg_mod","EG","en","https://www.mod.gov.eg/",[]),
 ("gh_mod","GH","en","https://www.mod.gov.gh/",["https://www.mod.gov.gh/feed/"]),
 ("pe_mindef","PE","es","https://www.gob.pe/mindef",[]),
 ("ec_defensa","EC","es","https://www.defensa.gob.ec/",["https://www.defensa.gob.ec/feed/"]),
 ("gov_cl_ejercito","CL","es","https://www.ejercito.cl/",[]),
]
ALT = re.compile(r'<link[^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]*>', re.I)
HREF = re.compile(r'href=["\']([^"\']+)["\']', re.I)

def probe(f, key, iso, lang, home, guesses):
    out = {"key": key, "iso2": iso, "lang": lang, "homepage": home, "robots": "ok", "feeds": []}
    h = f.fetch(home)
    cands = list(guesses)
    if h.error_kind == "robots":
        out["robots"] = "disallowed"; out["note"] = h.error
    elif h.status != 200:
        out["note"] = f"homepage {h.error or h.status}"
    else:
        html = h.content[:400000].decode("utf-8", "ignore")
        for m in ALT.findall(html):
            mm = HREF.search(m)
            if mm: cands.append(urljoin(home, mm.group(1)))
        cands += [u for u in re.findall(r'href=["\']([^"\']*(?:rss|atom|feed)[^"\']*)["\']', html, re.I)][:3]
    seen = set()
    for u in [c for c in cands if not (c in seen or seen.add(c))][:4]:
        r = f.fetch(u)
        d = {"url": u, "status": r.status, "error": r.error}
        if r.status == 200 and r.content:
            p = feedparser.parse(r.content)
            ts = [datetime(*e.published_parsed[:6], tzinfo=timezone.utc) for e in p.entries if e.get("published_parsed")]
            d.update(items=len(p.entries), newest=max(ts).isoformat() if ts else None, title=(p.feed.get("title") or "")[:80], sample=(p.entries[0].get("title") or "")[:90] if p.entries else None)
        out["feeds"].append(d)
    return out

if __name__ == "__main__":
    f = Fetcher(cfg.user_agent, 20.0, 2, 1.0)
    res = []
    for c in (C2 if len(sys.argv) > 2 else C):
        try: r = probe(f, *c)
        except Exception as e: r = {"key": c[0], "error": repr(e)[:120]}
        res.append(r)
        ok = [d for d in r.get("feeds", []) if d.get("items")]
        print(f'{r["key"]:18} robots={r.get("robots","?"):10} feeds={len(r.get("feeds",[]))} usable={len(ok)} {ok[0]["url"][:70] if ok else r.get("note","")}', flush=True)
    json.dump(res, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
