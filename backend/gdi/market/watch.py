"""Watchlist matching and incremental, idempotent alert evaluation.

An alert is created at most once per (watchlist, subject, trigger/status) thanks to a unique dedupe key. The first evaluation of a
rule only sets its cursors (no flood of historical alerts). Alerts about events carry the event's evidence status verbatim;
alerts about articles are media reports and carry no procurement status."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..models import Alert, AlertRule, Watchlist
from .status import RANK

TARGET_TYPES = ("country", "entity", "keyword", "technology", "domain", "region")
TRIGGERS = ("new", "status_up", "deadline_near")
ARTICLE_TYPES = ("contract_award", "procurement", "budget", "industrial")
MAX_ALERTS_PER_RUN = 200
DEADLINE_DAYS = 7
NEW_WINDOW_DAYS = 14  # 'new' alerts only for records announced recently: a backfill of older notices never floods the inbox


class Matcher:
    """Resolved watch items for fast in-memory matching. Entity items include child organisations and merged duplicates."""

    def __init__(self, s: Session, items):
        self.countries, self.entities, self.keywords, self.tags, self.domains, self.regions = {}, {}, {}, {}, {}, {}
        for it in items:
            label = f"{it.target_type}:{it.target_ref}"
            ref = it.target_ref.strip()
            if it.target_type == "country":
                self.countries[ref.upper()] = label
            elif it.target_type == "entity" and ref.isdigit():
                ids = s.execute(text("""with recursive d(id) as (select id from entities where id = :i union
                                          select e.id from entities e join d on e.parent_id = d.id or e.merged_into_id = d.id)
                                        select id from d"""), {"i": int(ref)}).scalars().all()
                for i in ids:
                    self.entities[i] = label
            elif it.target_type == "keyword":
                self.keywords[ref.lower()] = label
            elif it.target_type == "technology":
                self.tags[ref.lower()] = label
            elif it.target_type == "domain":
                self.domains[ref.lower()] = label
            elif it.target_type == "region":
                self.regions[ref.upper()] = label
        self._region_of = dict(s.execute(text("select iso2, region_code from countries")).all()) if self.regions else {}

    def _kw(self, blob: str) -> list[str]:
        b = blob.lower()
        return [lab for k, lab in self.keywords.items() if k in b] + [lab for k, lab in self.tags.items() if k in b]

    def event(self, r) -> list[str]:
        out = []
        for iso in (r.buyer_iso2, r.supplier_iso2, r.supplier_hq):
            if iso and iso in self.countries:
                out.append(self.countries[iso])
            if iso and self.regions and self._region_of.get(iso) in self.regions:
                out.append(self.regions[self._region_of[iso]])
        for eid in (r.buyer_entity_id, r.supplier_entity_id, r.item_entity_id):
            if eid in self.entities:
                out.append(self.entities[eid])
        for t in (r.technology_tags or []):
            if str(t).lower() in self.tags:
                out.append(self.tags[str(t).lower()])
        out += self._kw(f"{r.title_original or ''} {r.title_en or ''} {r.description or ''}")
        return sorted(set(out))

    def article(self, r) -> list[str]:
        out = []
        for iso in (r.countries or []):
            if iso in self.countries:
                out.append(self.countries[iso])
            if self.regions and self._region_of.get(iso) in self.regions:
                out.append(self.regions[self._region_of[iso]])
        for eid in (r.entity_ids or []):
            if eid in self.entities:
                out.append(self.entities[eid])
        for d in (r.domains or []):
            if d in self.domains:
                out.append(self.domains[d])
        out += self._kw(f"{r.title or ''} {r.excerpt or ''}")
        return sorted(set(out))


_EVENT_SQL = """select e.id, e.status, e.stage, e.title_original, e.title_en, e.description, e.buyer_iso2, e.supplier_iso2, e.buyer_entity_id,
                       e.supplier_entity_id, e.item_entity_id, e.technology_tags, e.currency, e.amount_original, e.deadline_at, e.announced_at,
                       (select hq_iso2 from entities x where x.id = e.supplier_entity_id) as supplier_hq
                from procurement_events e where e.relevance_state = 'active' and ({where}) order by e.id limit 2000"""
_ARTICLE_SQL = """select a.id, a.title, a.feed_excerpt as excerpt, a.article_type, a.published_at,
                         array(select iso2 from article_countries c where c.article_id = a.id and (c.role = 'primary' or c.score >= 2.5)) as countries,
                         array(select entity_id from article_entities x where x.article_id = a.id) as entity_ids,
                         array(select domain from article_domains d where d.article_id = a.id) as domains
                  from articles a where {where} order by a.id limit 3000"""


def _max(s: Session, table: str, col: str = "id") -> int:
    return s.scalar(text(f"select coalesce(max({col}), 0) from {table}")) or 0


def evaluate_rule(s: Session, rule: AlertRule, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    wl = s.get(Watchlist, rule.watchlist_id)
    out = {"watchlist": wl.name, "created": 0, "initialised": False}
    if rule.cursor_event_id is None or rule.cursor_history_id is None or rule.cursor_article_id is None:
        rule.cursor_event_id, rule.cursor_history_id = _max(s, "procurement_events"), _max(s, "procurement_status_history")
        rule.cursor_article_id, rule.last_evaluated_at = _max(s, "articles"), now
        out["initialised"] = True
        return out
    if not wl.items:
        rule.last_evaluated_at = now
        return out
    m = Matcher(s, wl.items)
    floor = RANK.get(rule.min_status, 0)
    rows, trig = [], set(rule.triggers or [])

    def add(trigger, key, title, detail, matched, status, event_id=None, article_id=None):
        rows.append({"watchlist_id": wl.id, "trigger": trigger, "event_id": event_id, "article_id": article_id, "title": title[:400], "detail": detail,
                     "matched": matched, "status": status, "dedupe_key": f"{key}:{wl.id}"})

    new_cursor_event = rule.cursor_event_id
    if "new" in trig:
        for r in s.execute(text(_EVENT_SQL.format(where="e.id > :c")), {"c": rule.cursor_event_id}).all():
            new_cursor_event = max(new_cursor_event, r.id)
            if r.announced_at < now - timedelta(days=NEW_WINDOW_DAYS):
                continue
            if RANK.get(r.status, 0) >= floor and (mt := m.event(r)):
                add("new", f"ev:{r.id}:new", r.title_en or r.title_original, _detail(r), mt, r.status, event_id=r.id)
    else:
        new_cursor_event = _max(s, "procurement_events")
    new_cursor_hist = rule.cursor_history_id
    hist = s.execute(text("select id, event_id, old_status, new_status, reason from procurement_status_history where id > :c order by id limit 2000"),
                     {"c": rule.cursor_history_id}).all()
    for h in hist:
        new_cursor_hist = max(new_cursor_hist, h.id)
        if "status_up" in trig and h.old_status and RANK.get(h.new_status, 0) > RANK.get(h.old_status, 0) and RANK.get(h.new_status, 0) >= floor:
            r = s.execute(text(_EVENT_SQL.format(where="e.id = :i")), {"i": h.event_id}).first()
            if r and (mt := m.event(r)):
                d = _detail(r) | {"from": h.old_status, "to": h.new_status, "reason": h.reason}
                add("status_up", f"ev:{r.id}:status:{h.new_status}", f"{r.title_en or r.title_original}", d, mt, h.new_status, event_id=r.id)
    if "deadline_near" in trig:
        for r in s.execute(text(_EVENT_SQL.format(where="e.deadline_at between :a and :b and e.stage = 'tender'")),
                           {"a": now, "b": now + timedelta(days=DEADLINE_DAYS)}).all():
            if RANK.get(r.status, 0) >= floor and (mt := m.event(r)):
                add("deadline_near", f"ev:{r.id}:deadline", r.title_en or r.title_original, _detail(r), mt, r.status, event_id=r.id)
    new_cursor_art = rule.cursor_article_id
    if rule.include_articles:
        for r in s.execute(text(_ARTICLE_SQL.format(where="a.id > :c and a.duplicate_of is null and a.classification_status = 'classified' "
                                                          "and a.article_type = any(:t)")), {"c": rule.cursor_article_id, "t": list(ARTICLE_TYPES)}).all():
            new_cursor_art = max(new_cursor_art, r.id)
            if mt := m.article(r):
                add("new", f"art:{r.id}:new", r.title, {"kind": "article", "article_type": r.article_type,
                                                        "published_at": r.published_at.isoformat() if r.published_at else None}, mt, None, article_id=r.id)
    else:
        new_cursor_art = _max(s, "articles")
    created, capped = 0, False
    for row in rows:
        if created >= MAX_ALERTS_PER_RUN:
            capped = True
            break
        res = s.execute(insert(Alert).values(**row).on_conflict_do_nothing(index_elements=["dedupe_key"]).returning(Alert.id))
        created += len(res.all())
    # advance cursors only when every considered row was handled; if capped, the rest is evaluated next run (duplicates are skipped)
    if not capped:
        rule.cursor_event_id, rule.cursor_history_id, rule.cursor_article_id = new_cursor_event, new_cursor_hist, new_cursor_art
    else:
        out["capped"] = True
    rule.last_evaluated_at = now
    out["created"] = created
    return out


def _detail(r) -> dict:
    d = {"kind": "event", "stage": r.stage, "buyer": r.buyer_iso2, "supplier_iso2": r.supplier_iso2 or r.supplier_hq}
    if r.amount_original is not None and r.currency:
        d["amount"] = r.amount_original
        d["currency"] = r.currency
    if r.deadline_at:
        d["deadline"] = r.deadline_at.isoformat()
    return d


def evaluate_all(s: Session) -> dict:
    out = {"rules": 0, "created": 0, "initialised": 0}
    for rule in s.query(AlertRule).filter(AlertRule.enabled.is_(True)).all():
        r = evaluate_rule(s, rule)
        out["rules"] += 1
        out["created"] += r["created"]
        out["initialised"] += int(r["initialised"])
    return out


def preview(s: Session, watchlist_id: int, days: int = 30) -> dict:
    """What the watchlist would have matched over the last N days (no alerts are written)."""
    wl = s.get(Watchlist, watchlist_id)
    m = Matcher(s, wl.items) if wl and wl.items else None
    if not m:
        return {"events": 0, "articles": 0, "days": days}
    since = datetime.now(timezone.utc) - timedelta(days=days)
    ev = [r for r in s.execute(text(_EVENT_SQL.format(where="e.announced_at >= :d")), {"d": since}).all() if m.event(r)]
    ar = [r for r in s.execute(text(_ARTICLE_SQL.format(where="a.published_at >= :d and a.duplicate_of is null and a.classification_status='classified' "
                                                              "and a.article_type = any(:t)")), {"d": since, "t": list(ARTICLE_TYPES)}).all() if m.article(r)]
    by = {}
    for r in ev:
        by[r.status] = by.get(r.status, 0) + 1
    return {"days": days, "events": len(ev), "events_by_status": by, "articles": len(ar)}
