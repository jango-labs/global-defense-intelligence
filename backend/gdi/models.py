"""Normalized schema. All timestamps are timestamptz in UTC. Countries use ISO 3166-1 alpha-2 codes
(plus the user-assigned XK/XN/XS/... codes Natural Earth needs for disputed territories).
Full article bodies are never stored: only metadata, the publisher's feed excerpt and derived data."""
from datetime import datetime

from sqlalchemy import (text, BigInteger, Boolean, CheckConstraint, Computed, Date, DateTime, Float, ForeignKey, Index, Integer,
                        SmallInteger, String, Text, UniqueConstraint, func)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


DOMAINS = ("air", "land", "sea", "space", "cyber_ai")
REGIONS = ("NORTH_AMERICA", "EUROPE_NATO", "ASIA_PACIFIC", "MIDDLE_EAST", "AFRICA", "LATIN_AMERICA", "ANTARCTICA")
ARTICLE_TYPES = ("contract_award", "procurement", "budget", "research_development", "technology", "industrial",
                 "exercise", "policy", "operational", "other")


class Region(Base):
    __tablename__ = "regions"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(60))


class Country(Base):
    __tablename__ = "countries"
    iso2: Mapped[str] = mapped_column(String(2), primary_key=True)
    iso3: Mapped[str | None] = mapped_column(String(3))
    iso_numeric: Mapped[str | None] = mapped_column(String(3))
    name: Mapped[str] = mapped_column(String(80))
    region_code: Mapped[str] = mapped_column(ForeignKey("regions.code"))
    centroid_lon: Mapped[float] = mapped_column(Float)
    centroid_lat: Mapped[float] = mapped_column(Float)


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12))
    homepage: Mapped[str] = mapped_column(Text)
    access: Mapped[str] = mapped_column(String(12))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    home_iso2: Mapped[str | None] = mapped_column(String(2))
    region_focus: Mapped[str | None] = mapped_column(String(20))
    language: Mapped[str] = mapped_column(String(5), default="en")
    hint_domains: Mapped[list] = mapped_column(JSONB, default=list)
    filter_relevance: Mapped[bool] = mapped_column(Boolean, default=False)
    show_images: Mapped[bool] = mapped_column(Boolean, default=False)
    us_centric: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text)
    licence: Mapped[str | None] = mapped_column(String(160))      # e.g. "CC BY 3.0 AU", "OGL v3.0"
    attribution: Mapped[str | None] = mapped_column(String(200))  # text to display when the data is shown
    reliability_tier: Mapped[int | None] = mapped_column(SmallInteger)  # 1 official record, 2 official announcement, 3 company, 4 trade/regional press
    terms_url: Mapped[str | None] = mapped_column(Text)
    robots_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cadence_h: Mapped[int | None] = mapped_column(SmallInteger)
    channel_spec: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")  # sitemap_url, list_url, selectors
    state_media: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    source_class: Mapped[str | None] = mapped_column(String(18))
    feeds: Mapped[list["SourceFeed"]] = relationship(back_populates="source", cascade="all, delete-orphan")
    __table_args__ = (CheckConstraint("kind in ('journalism','official','analysis','company')", name="ck_sources_kind"), CheckConstraint("access in ('rss','link-only','api','sitemap','html-list')", name="ck_sources_access"))


class SourceFeed(Base):
    __tablename__ = "source_feeds"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(Text, unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    etag: Mapped[str | None] = mapped_column(Text)
    last_modified: Mapped[str | None] = mapped_column(Text)
    last_fetch_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[int | None] = mapped_column(SmallInteger)
    last_error: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    last_item_count: Mapped[int | None] = mapped_column(Integer)
    newest_item_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[Source] = relationship(back_populates="feeds")


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trigger: Mapped[str] = mapped_column(String(20))  # schedule | full | manual | test
    status: Mapped[str] = mapped_column(String(12), default="running")  # running | ok | partial | failed
    feeds_ok: Mapped[int] = mapped_column(Integer, default=0)
    feeds_failed: Mapped[int] = mapped_column(Integer, default=0)
    feeds_not_modified: Mapped[int] = mapped_column(Integer, default=0)
    items_seen: Mapped[int] = mapped_column(Integer, default=0)
    items_new: Mapped[int] = mapped_column(Integer, default=0)
    items_duplicate: Mapped[int] = mapped_column(Integer, default=0)
    items_filtered: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(Text)


class IngestionError(Base):
    __tablename__ = "ingestion_errors"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("ingestion_runs.id", ondelete="SET NULL"))
    feed_id: Mapped[int | None] = mapped_column(ForeignKey("source_feeds.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    kind: Mapped[str] = mapped_column(String(30))  # http | timeout | parse | robots | item
    message: Mapped[str] = mapped_column(Text)
    __table_args__ = (Index("ix_ingestion_errors_at", "at"),)


class Article(Base):
    __tablename__ = "articles"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    canonical_url: Mapped[str] = mapped_column(Text, unique=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    feed_id: Mapped[int | None] = mapped_column(ForeignKey("source_feeds.id", ondelete="SET NULL"))
    guid: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    title_key: Mapped[str] = mapped_column(String(64))  # hash of the normalized title, for cross-feed duplicate detection
    author: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(5), default="en")
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_estimated: Mapped[bool] = mapped_column(Boolean, default=False)  # feed had no usable date: first-seen time used
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    feed_excerpt: Mapped[str | None] = mapped_column(Text)  # publisher-provided summary from the feed, HTML stripped, truncated
    image_url: Mapped[str | None] = mapped_column(Text)
    raw_meta: Mapped[dict] = mapped_column(JSONB, default=dict)  # original feed metadata (categories, original dates, guid, link)
    duplicate_of: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="SET NULL"))

    # classification (deterministic rules first, AI only where it adds value)
    classification_status: Mapped[str] = mapped_column(String(12), default="pending")  # pending | classified | uncertain
    classifier_version: Mapped[str | None] = mapped_column(String(20))
    classified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    primary_iso2: Mapped[str | None] = mapped_column(ForeignKey("countries.iso2"))
    scope: Mapped[str | None] = mapped_column(String(14))  # national | multinational | regional | global
    region_codes: Mapped[list] = mapped_column(JSONB, default=list)
    article_type: Mapped[str | None] = mapped_column(String(24))
    relevance: Mapped[float | None] = mapped_column(Float)
    relevance_basis: Mapped[dict] = mapped_column(JSONB, default=dict)
    confidence: Mapped[float | None] = mapped_column(Float)
    entity_text: Mapped[str] = mapped_column(Text, default="")
    kg_version: Mapped[str | None] = mapped_column(String(12))  # knowledge-graph extraction version applied (incremental processing)

    # AI summary (from the authorized feed text only) + provenance
    ai_summary: Mapped[str | None] = mapped_column(Text)
    ai_summary_model: Mapped[str | None] = mapped_column(String(60))
    ai_summary_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ai_input_hash: Mapped[str | None] = mapped_column(String(64))  # skip repeat AI calls for unchanged text

    search_tsv = mapped_column(TSVECTOR, Computed(
        "setweight(to_tsvector('english', coalesce(title,'')), 'A') || "
        "setweight(to_tsvector('english', coalesce(entity_text,'')), 'B') || "
        "setweight(to_tsvector('english', coalesce(feed_excerpt,'') || ' ' || coalesce(ai_summary,'')), 'C')", persisted=True))

    source: Mapped[Source] = relationship()
    countries: Mapped[list["ArticleCountry"]] = relationship(cascade="all, delete-orphan")
    domains: Mapped[list["ArticleDomain"]] = relationship(cascade="all, delete-orphan")
    __table_args__ = (
        Index("ix_articles_published", "published_at"),
        Index("ix_articles_title_key", "title_key"),
        Index("ix_articles_status", "classification_status"),
        Index("ix_articles_source_pub", "source_id", "published_at"),
        Index("ix_articles_search", "search_tsv", postgresql_using="gin"),
        UniqueConstraint("source_id", "guid", name="uq_articles_source_guid"),
    )


class ArticleCountry(Base):
    __tablename__ = "article_countries"
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True)
    iso2: Mapped[str] = mapped_column(ForeignKey("countries.iso2"), primary_key=True)
    role: Mapped[str] = mapped_column(String(10))  # primary | mentioned
    score: Mapped[float] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String(20))  # gazetteer | source-home | ai
    __table_args__ = (Index("ix_article_countries_iso", "iso2", "article_id"),)


class ArticleDomain(Base):
    __tablename__ = "article_domains"
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True)
    domain: Mapped[str] = mapped_column(String(10), primary_key=True)
    score: Mapped[float] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String(20))  # lexicon | source-hint | ai
    __table_args__ = (Index("ix_article_domains_domain", "domain", "article_id"),)


class Entity(Base):
    """Canonical knowledge-graph node (organisation, programme, platform, technology...). Countries are nodes via `countries`."""
    __tablename__ = "entities"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # agency | service | contractor | program | platform | technology | contract_vehicle
    name: Mapped[str] = mapped_column(String(120))
    origin: Mapped[str] = mapped_column(String(12), default="reference", server_default="reference")  # reference | extracted
    confidence: Mapped[float] = mapped_column(Float, default=1.0, server_default="1")
    hq_iso2: Mapped[str | None] = mapped_column(ForeignKey("countries.iso2"))
    hq_basis: Mapped[str | None] = mapped_column(Text)  # provenance of the headquarters fact
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(10), default="active", server_default="active")  # active | merged
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    article_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # cached
    first_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("kind", "name"), Index("ix_entities_kind_count", "kind", "article_count"))


class EntityAlias(Base):
    """Alias -> entity. `norm` is the normalised form (case, punctuation and corporate suffixes removed) and is unique,
    so one surface form can never resolve to two organisations."""
    __tablename__ = "entity_aliases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    alias: Mapped[str] = mapped_column(String(160))
    norm: Mapped[str] = mapped_column(String(160), unique=True)
    case_sensitive: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(12))  # reference | extracted
    __table_args__ = (Index("ix_entity_aliases_entity", "entity_id"),)


class Relationship(Base):
    """Typed, evidence-backed edge. A node is an entity or a country (exactly one of *_entity_id / *_iso2 is set).
    status: confirmed | reported | anticipated | reference. Co-mention is NOT a relationship and is never stored here."""
    __tablename__ = "relationships"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(80), unique=True)
    subj_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    subj_iso2: Mapped[str | None] = mapped_column(ForeignKey("countries.iso2"))
    predicate: Mapped[str] = mapped_column(String(24))
    obj_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    obj_iso2: Mapped[str | None] = mapped_column(ForeignKey("countries.iso2"))
    status: Mapped[str] = mapped_column(String(12))
    confidence: Mapped[float] = mapped_column(Float)
    verification: Mapped[str] = mapped_column(String(14))  # reference | official | corroborated | single-source
    evidence_count: Mapped[int] = mapped_column(Integer, default=0)
    source_count: Mapped[int] = mapped_column(Integer, default=0)
    first_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    __table_args__ = (Index("ix_rel_subj_e", "subj_entity_id"), Index("ix_rel_obj_e", "obj_entity_id"), Index("ix_rel_subj_c", "subj_iso2"),
                      Index("ix_rel_obj_c", "obj_iso2"),
                      CheckConstraint("(subj_entity_id is null) <> (subj_iso2 is null)"), CheckConstraint("(obj_entity_id is null) <> (obj_iso2 is null)"))


class RelationshipEvidence(Base):
    __tablename__ = "relationship_evidence"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    relationship_id: Mapped[int] = mapped_column(ForeignKey("relationships.id", ondelete="CASCADE"))
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    award_id: Mapped[int | None] = mapped_column(ForeignKey("procurement_awards.id", ondelete="CASCADE"))
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id"))
    sentence: Mapped[str | None] = mapped_column(Text)  # the supporting sentence from the headline/feed excerpt (<= 300 chars)
    method: Mapped[str] = mapped_column(String(24))      # extraction rule name, or "reference"
    status: Mapped[str] = mapped_column(String(12))
    confidence: Mapped[float] = mapped_column(Float)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("relationship_id", "article_id", "method"), Index("ix_relev_article", "article_id"),
                      Index("uq_relev_award", "relationship_id", "award_id", unique=True, postgresql_where=text("award_id is not null")))


class ProcurementAward(Base):
    """Official contract award record from a government procurement data API (e.g. USAspending.gov, public domain).
    Fields are stored as published; `url` is the public permalink."""
    __tablename__ = "procurement_awards"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    external_id: Mapped[str] = mapped_column(String(120), unique=True)
    award_ref: Mapped[str | None] = mapped_column(String(80))       # e.g. PIID
    recipient_name: Mapped[str] = mapped_column(String(200))
    recipient_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    awarding_agency: Mapped[str | None] = mapped_column(String(160))
    awarding_subagency: Mapped[str | None] = mapped_column(String(160))
    customer_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    customer_iso2: Mapped[str | None] = mapped_column(ForeignKey("countries.iso2"))
    amount: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    action_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    description: Mapped[str | None] = mapped_column(Text)
    place_iso3: Mapped[str | None] = mapped_column(String(3))
    url: Mapped[str] = mapped_column(Text)
    raw: Mapped[dict] = mapped_column(JSONB, default=dict)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    kg_version: Mapped[str | None] = mapped_column(String(12))
    search_tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', coalesce(recipient_name,'') || ' ' || coalesce(awarding_subagency,'') || ' ' || coalesce(description,''))", persisted=True))
    __table_args__ = (Index("ix_awards_date", "action_date"), Index("ix_awards_recipient", "recipient_entity_id"), Index("ix_awards_search", "search_tsv", postgresql_using="gin"))


class ArticleText(Base):
    """Full article text obtained through an authorised channel whose licence permits storage (e.g. GOV.UK Content API, OGL v3.0)."""
    __tablename__ = "article_texts"
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    license: Mapped[str] = mapped_column(String(80))
    source_url: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String(30))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    search_tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', coalesce(text,''))", persisted=True))
    __table_args__ = (Index("ix_article_texts_search", "search_tsv", postgresql_using="gin"),)


class AskRun(Base):
    """Audit record for every Ask GDI question: scope, retrieval, model, validation outcome. No prompts or secrets stored."""
    __tablename__ = "ask_runs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    client_hash: Mapped[str | None] = mapped_column(String(16))
    question: Mapped[str] = mapped_column(Text)
    scope: Mapped[dict] = mapped_column(JSONB, default=dict)
    retrieval: Mapped[dict] = mapped_column(JSONB, default=dict)
    source_ids: Mapped[list] = mapped_column(JSONB, default=list)
    provider: Mapped[str | None] = mapped_column(String(12))
    model: Mapped[str | None] = mapped_column(String(60))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    ms: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(20))   # answered | insufficient | model_failed | rejected | error
    validation: Mapped[dict] = mapped_column(JSONB, default=dict)
    answer: Mapped[dict] = mapped_column(JSONB, default=dict)
    __table_args__ = (Index("ix_ask_runs_created", "created_at"),)


class Contract(Base):
    """Contract / procurement announcement extracted from a sentence. Values are kept exactly as stated (value_text);
    value_amount is set only when an explicit currency and amount were parsed."""
    __tablename__ = "contracts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    award_id: Mapped[int | None] = mapped_column(ForeignKey("procurement_awards.id", ondelete="CASCADE"), unique=True)
    contractor_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    customer_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    customer_iso2: Mapped[str | None] = mapped_column(ForeignKey("countries.iso2"))
    item_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))  # programme / platform
    kind: Mapped[str] = mapped_column(String(12))   # award | procurement
    status: Mapped[str] = mapped_column(String(12))  # confirmed | reported | anticipated
    value_text: Mapped[str | None] = mapped_column(String(60))
    value_amount: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    sentence: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    announced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("article_id", "contractor_entity_id", "customer_iso2", "item_entity_id", "kind", name="uq_contract_article"),
                      Index("ix_contracts_contractor", "contractor_entity_id"), Index("ix_contracts_customer", "customer_iso2"),
                      Index("ix_contracts_announced", "announced_at"))


class CountryDayStat(Base):
    """Cached aggregate for the historical timeline: classified, de-duplicated articles per country per UTC day
    (country = primary, or named in the headline)."""
    __tablename__ = "country_day_stats"
    iso2: Mapped[str] = mapped_column(ForeignKey("countries.iso2"), primary_key=True)
    day: Mapped[datetime] = mapped_column(Date, primary_key=True)
    n: Mapped[int] = mapped_column(Integer)
    __table_args__ = (Index("ix_cds_day", "day"),)


class ArticleEntity(Base):
    __tablename__ = "article_entities"
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), primary_key=True)
    mentions: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (Index("ix_article_entities_entity", "entity_id"),)


class AiRun(Base):
    """Provenance for every model call: what, which model and prompt version, outcome. Never stores secrets."""
    __tablename__ = "ai_runs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    task: Mapped[str] = mapped_column(String(30))  # summary | domain | briefing
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="SET NULL"))
    briefing_id: Mapped[int | None] = mapped_column(ForeignKey("briefings.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(12))
    model: Mapped[str] = mapped_column(String(60))
    prompt_version: Mapped[str] = mapped_column(String(20))
    ms: Mapped[int | None] = mapped_column(Integer)
    ok: Mapped[bool] = mapped_column(Boolean)
    outcome: Mapped[str | None] = mapped_column(Text)  # accepted | rejected: reason | error: ...
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)


class Briefing(Base):
    __tablename__ = "briefings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    briefing_date: Mapped[datetime] = mapped_column(Date, unique=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10))  # ok | partial | failed
    generator: Mapped[str] = mapped_column(String(80))
    article_count: Mapped[int] = mapped_column(Integer, default=0)
    sections: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(String(12), default="schedule")


class BriefingCitation(Base):
    __tablename__ = "briefing_citations"
    briefing_id: Mapped[int] = mapped_column(ForeignKey("briefings.id", ondelete="CASCADE"), primary_key=True)
    n: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"))


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class JobRun(Base):
    """Operational log for scheduled jobs (ingest, classify, briefing, backup)."""
    __tablename__ = "job_runs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    job: Mapped[str] = mapped_column(String(30))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(12), default="running")
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    __table_args__ = (Index("ix_job_runs_job_started", "job", "started_at"),)


# ---------------------------------------------------------------- Phase 5: global market intelligence
PROC_STATUSES = ("confirmed", "announced", "reported", "anticipated", "signal")
PROC_STAGES = ("budget", "requirement", "tender", "award", "contract", "delivery", "export", "investment", "partnership", "other")
OFFICIAL_CLASSES = ("government", "intergovernmental", "regulator", "statistics")


class ProcurementEvent(Base):
    """One procurement-lifecycle fact (tender, award, budget line, export, investment...) with an explicit evidence status.
    Original-language title and amount are preserved; English text and conversions are derived and labelled as such."""
    __tablename__ = "procurement_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), default="procurement", server_default="procurement")
    stage: Mapped[str] = mapped_column(String(14))
    status: Mapped[str] = mapped_column(String(12))
    buyer_iso2: Mapped[str | None] = mapped_column(ForeignKey("countries.iso2"))
    buyer_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    supplier_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    supplier_iso2: Mapped[str | None] = mapped_column(ForeignKey("countries.iso2"))
    item_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"))
    technology_tags: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    title_original: Mapped[str] = mapped_column(Text)
    title_en: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(5))
    description: Mapped[str | None] = mapped_column(Text)
    amount_original: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    currency_ambiguous: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    amount_text: Mapped[str | None] = mapped_column(String(80))
    quantity: Mapped[str | None] = mapped_column(String(60))
    procedure: Mapped[str | None] = mapped_column(String(60))
    classification_codes: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    event_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    announced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"))
    url: Mapped[str | None] = mapped_column(Text)
    licence: Mapped[str | None] = mapped_column(String(60))
    confidence: Mapped[float] = mapped_column(Float, default=0.5, server_default="0.5")
    buyer_name: Mapped[str | None] = mapped_column(Text)        # as published, original language
    supplier_name: Mapped[str | None] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(String(160))  # publisher's notice / ocid reference
    defence_basis: Mapped[str | None] = mapped_column(String(24))  # why this notice is treated as defence: buyer | cpv | buyer+cpv
    procedure_ref: Mapped[str | None] = mapped_column(String(160))  # publisher procedure/process identifier; the only basis for verified lifecycle links
    relevance_state: Mapped[str] = mapped_column(String(10), default="active", server_default="active")  # active | excluded (soft; never deleted)
    defence_score: Mapped[float | None] = mapped_column(Float)
    defence_rule_version: Mapped[str | None] = mapped_column(String(16))
    legacy_contract_id: Mapped[int | None] = mapped_column(ForeignKey("contracts.id", ondelete="SET NULL"), unique=True)
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("procurement_events.id", ondelete="SET NULL"))
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    search_tsv = mapped_column(TSVECTOR, Computed("to_tsvector('simple', coalesce(title_original,'') || ' ' || coalesce(title_en,'') || ' ' || coalesce(description,''))", persisted=True))
    __table_args__ = (CheckConstraint("status in ('confirmed','announced','reported','anticipated','signal')"),
                      CheckConstraint("stage in ('budget','requirement','tender','award','contract','delivery','export','investment','partnership','other')"),
                      Index("ix_pe_buyer", "buyer_iso2"), Index("ix_pe_supplier", "supplier_entity_id"), Index("ix_pe_announced", "announced_at"),
                      Index("ix_pe_status", "status"), Index("ix_pe_tsv", "search_tsv", postgresql_using="gin"))


class ProcurementEvidence(Base):
    """Evidence supporting a procurement event. An event may be 'confirmed' only if at least one row has is_official = true."""
    __tablename__ = "procurement_evidence"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("procurement_events.id", ondelete="CASCADE"))
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"))
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="SET NULL"))
    award_id: Mapped[int | None] = mapped_column(ForeignKey("procurement_awards.id", ondelete="SET NULL"))
    document_ref: Mapped[str | None] = mapped_column(Text)
    sentence: Mapped[str | None] = mapped_column(Text)
    source_class: Mapped[str] = mapped_column(String(18))  # government | intergovernmental | regulator | statistics | company | media | analysis
    is_official: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    language: Mapped[str | None] = mapped_column(String(5))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (Index("ix_pev_event", "event_id"),
                      CheckConstraint("is_official = (source_class in ('government','intergovernmental','regulator','statistics'))", name="ck_pev_official_class"))


class ProcurementStatusHistory(Base):
    __tablename__ = "procurement_status_history"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("procurement_events.id", ondelete="CASCADE"))
    old_status: Mapped[str | None] = mapped_column(String(12))
    new_status: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(Text)
    evidence_id: Mapped[int | None] = mapped_column(ForeignKey("procurement_evidence.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (Index("ix_psh_event", "event_id"),)


class FxRate(Base):
    """Reference exchange rates (units of currency per 1 EUR, ECB). Used only for labelled indicative conversions."""
    __tablename__ = "fx_rates"
    day: Mapped[datetime] = mapped_column(Date, primary_key=True)
    currency: Mapped[str] = mapped_column(String(3), primary_key=True)
    per_eur: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(20), default="ecb", server_default="ecb")


class Watchlist(Base):
    __tablename__ = "watchlists"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    items: Mapped[list["WatchItem"]] = relationship(back_populates="watchlist", cascade="all, delete-orphan")
    rule: Mapped["AlertRule | None"] = relationship(back_populates="watchlist", cascade="all, delete-orphan", uselist=False)


class WatchItem(Base):
    __tablename__ = "watch_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    watchlist_id: Mapped[int] = mapped_column(ForeignKey("watchlists.id", ondelete="CASCADE"))
    target_type: Mapped[str] = mapped_column(String(10))  # country | entity | keyword | technology | domain | region
    target_ref: Mapped[str] = mapped_column(String(80))
    label: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    watchlist: Mapped[Watchlist] = relationship(back_populates="items")
    __table_args__ = (UniqueConstraint("watchlist_id", "target_type", "target_ref"),
                      CheckConstraint("target_type in ('country','entity','keyword','technology','domain','region')"))


class AlertRule(Base):
    """Per-watchlist alerting rule. Cursors make evaluation incremental and idempotent (first evaluation starts from now)."""
    __tablename__ = "alert_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    watchlist_id: Mapped[int] = mapped_column(ForeignKey("watchlists.id", ondelete="CASCADE"), unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    triggers: Mapped[list] = mapped_column(JSONB, default=lambda: ["new", "status_up"])  # new | status_up | amount_changed | deadline_near
    min_status: Mapped[str] = mapped_column(String(12), default="anticipated", server_default="anticipated")
    include_articles: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    cursor_event_id: Mapped[int | None] = mapped_column(BigInteger)
    cursor_history_id: Mapped[int | None] = mapped_column(BigInteger)
    cursor_article_id: Mapped[int | None] = mapped_column(BigInteger)
    last_evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    watchlist: Mapped[Watchlist] = relationship(back_populates="rule")


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    watchlist_id: Mapped[int] = mapped_column(ForeignKey("watchlists.id", ondelete="CASCADE"))
    trigger: Mapped[str] = mapped_column(String(16))
    event_id: Mapped[int | None] = mapped_column(ForeignKey("procurement_events.id", ondelete="CASCADE"))
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    matched: Mapped[list] = mapped_column(JSONB, default=list)  # which watch items matched, e.g. ["country:TR"]
    status: Mapped[str | None] = mapped_column(String(12))  # evidence status of the event at alert time
    state: Mapped[str] = mapped_column(String(10), default="new", server_default="new")  # new | seen | dismissed
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (Index("ix_alerts_state_created", "state", "created_at"), CheckConstraint("state in ('new','seen','dismissed')"))


class BudgetFigure(Base):
    """Published national defence-budget / expenditure statistics (SIPRI, NATO, ...). Values are as published; `basis` states the unit and price basis."""
    __tablename__ = "budget_figures"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    iso2: Mapped[str] = mapped_column(ForeignKey("countries.iso2"))
    year: Mapped[int] = mapped_column(SmallInteger)
    metric: Mapped[str] = mapped_column(String(30))   # milex_constant_usd | milex_current_usd | milex_gdp_share
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(30))     # "US$ million", "% of GDP"
    basis: Mapped[str | None] = mapped_column(String(120))
    is_estimate: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("iso2", "year", "metric", "source_id", name="uq_budget_fig"), Index("ix_budget_iso_year", "iso2", "year"))


class SourceProbe(Base):
    """Every discovery probe is recorded, adopted or not, so non-adoptions keep their reason and robots-unreachable sites are retried."""
    __tablename__ = "source_probes"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source_key: Mapped[str] = mapped_column(String(40))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    channel: Mapped[str] = mapped_column(String(12))
    url: Mapped[str | None] = mapped_column(Text)
    robots_state: Mapped[str] = mapped_column(String(20))
    http_status: Mapped[int | None] = mapped_column(SmallInteger)
    items_found: Mapped[int | None] = mapped_column(Integer)
    newest_item_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(Text)
    retry_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_probe_key_at", "source_key", "at"),)


class ArticleProvenance(Base):
    """Where a stored item came from and exactly what was stored: channel, HTTP status and robots state at fetch, licence, a hash of the stored original
    text and its language. Nothing original is overwritten; derived text (translations, summaries) lives elsewhere and is regenerable."""
    __tablename__ = "article_provenance"
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True)
    source_key: Mapped[str] = mapped_column(String(40))
    channel: Mapped[str] = mapped_column(String(12))
    http_status: Mapped[int | None] = mapped_column(SmallInteger)
    robots_state: Mapped[str] = mapped_column(String(20), default="unknown", server_default="unknown")
    licence: Mapped[str | None] = mapped_column(String(160))
    terms_url: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    original_lang: Mapped[str] = mapped_column(String(5))
    source_lang: Mapped[str | None] = mapped_column(String(5))
    lang_confidence: Mapped[float | None] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_prov_source", "source_key"),)


class DocumentTranslation(Base):
    """Machine translation of a stored original (derived, regenerable, always labelled as machine translation)."""
    __tablename__ = "document_translations"
    doc_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True)
    target_lang: Mapped[str] = mapped_column(String(5), primary_key=True, default="en")
    title: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(60))
    source_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ArticleExtraction(Base):
    """Facts (parties, amounts, dates, identifiers) each verified verbatim against the original text; failed proposals are kept in `rejected`."""
    __tablename__ = "article_extractions"
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True)
    facts: Mapped[list] = mapped_column(JSONB, default=list)
    rejected: Mapped[list] = mapped_column(JSONB, default=list)
    method: Mapped[str] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(60))
    source_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProcurementRelevanceHistory(Base):
    """Every change of a procurement event's defence-relevance state, with the rule version and reason. Excluded events stay in the database."""
    __tablename__ = "procurement_relevance_history"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("procurement_events.id", ondelete="CASCADE"))
    from_state: Mapped[str] = mapped_column(String(10))
    to_state: Mapped[str] = mapped_column(String(10))
    basis_before: Mapped[str | None] = mapped_column(String(24))
    basis_after: Mapped[str | None] = mapped_column(String(24))
    rule_version: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProcurementLink(Base):
    """Lifecycle link between two events. Verified links exist only through an official identifier; fuzzy matches are `possible_link` (unverified, never change status or counts)."""
    __tablename__ = "procurement_links"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    from_event_id: Mapped[int] = mapped_column(ForeignKey("procurement_events.id", ondelete="CASCADE"))
    to_event_id: Mapped[int] = mapped_column(ForeignKey("procurement_events.id", ondelete="CASCADE"))
    link_type: Mapped[str] = mapped_column(String(20))
    identifier_type: Mapped[str | None] = mapped_column(String(24))
    identifier_value: Mapped[str | None] = mapped_column(String(160))
    verified: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    similarity: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
