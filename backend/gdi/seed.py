"""Idempotent reference-data seed: regions, countries (from the same Natural Earth index the globe uses), sources."""
import json
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .models import Country, Region, Source, SourceFeed

ROOT = Path(__file__).resolve().parents[2]
REGION_NAMES = {
    "NORTH_AMERICA": "North America", "EUROPE_NATO": "Europe & NATO", "ASIA_PACIFIC": "Asia-Pacific",
    "MIDDLE_EAST": "Middle East", "AFRICA": "Africa", "LATIN_AMERICA": "Latin America", "ANTARCTICA": "Antarctica",
}


def seed_reference(s: Session) -> None:
    for code, name in REGION_NAMES.items():
        s.execute(insert(Region).values(code=code, name=name).on_conflict_do_update(index_elements=[Region.code], set_={"name": name}))
    rows = json.loads((ROOT / "data" / "countries.json").read_text())
    seen: set[str] = set()
    for r in rows:  # first feature per ISO code wins (e.g. Australia before Ashmore and Cartier Is.)
        if r["iso2"] in seen:
            continue
        seen.add(r["iso2"])
        vals = dict(iso2=r["iso2"], iso3=r["iso3"], iso_numeric=r["iso_numeric"], name=r["name"], region_code=r["region"],
                    centroid_lon=r["centroid"][0], centroid_lat=r["centroid"][1])
        s.execute(insert(Country).values(**vals).on_conflict_do_update(index_elements=[Country.iso2], set_=vals))
    s.flush()


ENABLED_ACCESS = ("rss", "sitemap", "html-list")   # fetched by the news ingester; "api" sources are run by market/feeds and stay as before


def _default_tier(d: dict) -> int:
    """1 official record (procurement/statistics APIs), 2 official announcement, 3 company, 4 trade/regional press."""
    if d["access"] == "api":
        return 1
    return 3 if d["kind"] == "company" or d.get("class") == "company" else {"official": 2, "journalism": 4, "analysis": 4}[d["kind"]]


def _default_class(d: dict) -> str:
    if d.get("class"):
        return d["class"]
    return {"official": "government", "journalism": "media", "analysis": "analysis", "company": "company"}[d["kind"]]


def seed_sources(s: Session, path: Path | None = None) -> None:
    data = yaml.safe_load((path or Path(__file__).with_name("sources.yaml")).read_text())
    for d in data["sources"]:
        src = s.scalar(select(Source).where(Source.key == d["key"])) or Source(key=d["key"])
        src.name, src.kind, src.homepage, src.access = d["name"], d["kind"], d["homepage"], d["access"]
        src.home_iso2 = d.get("home")
        src.region_focus = d.get("region")
        src.language = d.get("language", "en")
        src.hint_domains = d.get("hint_domains", [])
        src.filter_relevance = bool(d.get("filter", False))
        src.show_images = bool(d.get("images", False))
        src.us_centric = bool(d.get("us_centric", False))
        src.notes = d.get("notes")
        src.licence = d.get("licence")
        src.attribution = d.get("attribution")
        src.reliability_tier = d.get("tier") or _default_tier(d)
        src.terms_url = d.get("terms_url")
        src.cadence_h = d.get("cadence_h")
        src.channel_spec = d.get("spec", {})
        src.state_media = bool(d.get("state_media", False))
        src.source_class = d.get("class") or _default_class(d)
        # the registry is the source of truth for activity: automated channels (including "api", which market/feeds runs) are enabled unless the entry says
        # "disabled: true"; link-only sources are never enabled. (A previous version disabled every "api" source on re-seed, silently stopping TED/UK/AU/SIPRI.)
        src.enabled = (d["access"] in ENABLED_ACCESS or d["access"] == "api") and not d.get("disabled")
        if src.id is None:
            s.add(src)
            s.flush()
        if not src.enabled:
            for f in src.feeds:
                f.enabled = False
        existing = {f.url: f for f in src.feeds}
        wanted = d.get("feeds", []) if d["access"] == "rss" else ([d["spec"]["url"]] if d["access"] in ("sitemap", "html-list") else [])
        for url in wanted:
            if url not in existing:
                src.feeds.append(SourceFeed(url=url))
        for url, f in existing.items():
            f.enabled = url in wanted and src.enabled
    s.flush()


if __name__ == "__main__":
    from .db import session
    with session() as s:
        seed_reference(s)
        seed_sources(s)
    print("seeded")
