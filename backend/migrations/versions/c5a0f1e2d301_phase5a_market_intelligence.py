"""phase 5A: procurement events, evidence, status history, fx rates, watchlists and alerts

Revision ID: c5a0f1e2d301
Revises: 064bfbf57c93
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision: str = 'c5a0f1e2d301'
down_revision: Union[str, Sequence[str], None] = '064bfbf57c93'
branch_labels = None
depends_on = None

TSV = "to_tsvector('simple', coalesce(title_original,'') || ' ' || coalesce(title_en,'') || ' ' || coalesce(description,''))"


def upgrade() -> None:
    op.create_table(
        'procurement_events',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('kind', sa.String(16), server_default='procurement', nullable=False),
        sa.Column('stage', sa.String(14), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('buyer_iso2', sa.String(2), sa.ForeignKey('countries.iso2')),
        sa.Column('buyer_entity_id', sa.Integer(), sa.ForeignKey('entities.id', ondelete='SET NULL')),
        sa.Column('supplier_entity_id', sa.Integer(), sa.ForeignKey('entities.id', ondelete='SET NULL')),
        sa.Column('supplier_iso2', sa.String(2), sa.ForeignKey('countries.iso2')),
        sa.Column('item_entity_id', sa.Integer(), sa.ForeignKey('entities.id', ondelete='SET NULL')),
        sa.Column('technology_tags', pg.JSONB(), server_default='[]', nullable=False),
        sa.Column('title_original', sa.Text(), nullable=False),
        sa.Column('title_en', sa.Text()),
        sa.Column('language', sa.String(5)),
        sa.Column('description', sa.Text()),
        sa.Column('amount_original', sa.Float()),
        sa.Column('currency', sa.String(3)),
        sa.Column('currency_ambiguous', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('amount_text', sa.String(80)),
        sa.Column('quantity', sa.String(60)),
        sa.Column('procedure', sa.String(60)),
        sa.Column('classification_codes', pg.JSONB(), server_default='[]', nullable=False),
        sa.Column('deadline_at', sa.DateTime(timezone=True)),
        sa.Column('event_date', sa.DateTime(timezone=True)),
        sa.Column('announced_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('source_id', sa.Integer(), sa.ForeignKey('sources.id', ondelete='SET NULL')),
        sa.Column('url', sa.Text()),
        sa.Column('licence', sa.String(60)),
        sa.Column('confidence', sa.Float(), server_default='0.5', nullable=False),
        sa.Column('legacy_contract_id', sa.Integer(), sa.ForeignKey('contracts.id', ondelete='SET NULL'), unique=True),
        sa.Column('supersedes_id', sa.BigInteger(), sa.ForeignKey('procurement_events.id', ondelete='SET NULL')),
        sa.Column('dedupe_key', sa.String(200), nullable=False, unique=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('search_tsv', pg.TSVECTOR(), sa.Computed(TSV, persisted=True)),
        sa.CheckConstraint("status in ('confirmed','announced','reported','anticipated','signal')"),
        sa.CheckConstraint("stage in ('budget','requirement','tender','award','contract','delivery','export','investment','partnership','other')"),
    )
    op.create_index('ix_pe_buyer', 'procurement_events', ['buyer_iso2'])
    op.create_index('ix_pe_supplier', 'procurement_events', ['supplier_entity_id'])
    op.create_index('ix_pe_announced', 'procurement_events', ['announced_at'])
    op.create_index('ix_pe_status', 'procurement_events', ['status'])
    op.create_index('ix_pe_tsv', 'procurement_events', ['search_tsv'], postgresql_using='gin')

    op.create_table(
        'procurement_evidence',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('event_id', sa.BigInteger(), sa.ForeignKey('procurement_events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source_id', sa.Integer(), sa.ForeignKey('sources.id', ondelete='SET NULL')),
        sa.Column('article_id', sa.Integer(), sa.ForeignKey('articles.id', ondelete='SET NULL')),
        sa.Column('award_id', sa.Integer(), sa.ForeignKey('procurement_awards.id', ondelete='SET NULL')),
        sa.Column('document_ref', sa.Text()),
        sa.Column('sentence', sa.Text()),
        sa.Column('source_class', sa.String(18), nullable=False),
        sa.Column('is_official', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('language', sa.String(5)),
        sa.Column('retrieved_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("is_official = (source_class in ('government','intergovernmental','regulator','statistics'))", name='ck_pev_official_class'),
    )
    op.create_index('ix_pev_event', 'procurement_evidence', ['event_id'])

    op.create_table(
        'procurement_status_history',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('event_id', sa.BigInteger(), sa.ForeignKey('procurement_events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('old_status', sa.String(12)),
        sa.Column('new_status', sa.String(12), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('evidence_id', sa.BigInteger(), sa.ForeignKey('procurement_evidence.id', ondelete='SET NULL')),
        sa.Column('at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_psh_event', 'procurement_status_history', ['event_id'])

    op.create_table(
        'fx_rates',
        sa.Column('day', sa.Date(), primary_key=True),
        sa.Column('currency', sa.String(3), primary_key=True),
        sa.Column('per_eur', sa.Float(), nullable=False),
        sa.Column('source', sa.String(20), server_default='ecb', nullable=False),
    )

    op.create_table(
        'watchlists',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(80), nullable=False, unique=True),
        sa.Column('description', sa.String(300)),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        'watch_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('watchlist_id', sa.Integer(), sa.ForeignKey('watchlists.id', ondelete='CASCADE'), nullable=False),
        sa.Column('target_type', sa.String(10), nullable=False),
        sa.Column('target_ref', sa.String(80), nullable=False),
        sa.Column('label', sa.String(120)),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('watchlist_id', 'target_type', 'target_ref'),
        sa.CheckConstraint("target_type in ('country','entity','keyword','technology','domain','region')"),
    )
    op.create_table(
        'alert_rules',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('watchlist_id', sa.Integer(), sa.ForeignKey('watchlists.id', ondelete='CASCADE'), nullable=False, unique=True),
        sa.Column('enabled', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('triggers', pg.JSONB(), nullable=False),
        sa.Column('min_status', sa.String(12), server_default='anticipated', nullable=False),
        sa.Column('include_articles', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('cursor_event_id', sa.BigInteger()),
        sa.Column('cursor_history_id', sa.BigInteger()),
        sa.Column('cursor_article_id', sa.BigInteger()),
        sa.Column('last_evaluated_at', sa.DateTime(timezone=True)),
    )
    op.create_table(
        'alerts',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('watchlist_id', sa.Integer(), sa.ForeignKey('watchlists.id', ondelete='CASCADE'), nullable=False),
        sa.Column('trigger', sa.String(16), nullable=False),
        sa.Column('event_id', sa.BigInteger(), sa.ForeignKey('procurement_events.id', ondelete='CASCADE')),
        sa.Column('article_id', sa.Integer(), sa.ForeignKey('articles.id', ondelete='CASCADE')),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('detail', pg.JSONB(), nullable=False),
        sa.Column('matched', pg.JSONB(), nullable=False),
        sa.Column('status', sa.String(12)),
        sa.Column('state', sa.String(10), server_default='new', nullable=False),
        sa.Column('dedupe_key', sa.String(200), nullable=False, unique=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("state in ('new','seen','dismissed')"),
    )
    op.create_index('ix_alerts_state_created', 'alerts', ['state', 'created_at'])

    # Invariant: an event may be 'confirmed' only if it has at least one official evidence row (checked at commit).
    op.execute("""
    create function pe_confirmed_needs_official() returns trigger language plpgsql as $$
    begin
      if exists (select 1 from procurement_events e where e.id = new.id and e.status = 'confirmed')
         and not exists (select 1 from procurement_evidence v where v.event_id = new.id and v.is_official) then
        raise exception 'procurement_events % is confirmed without official evidence', new.id using errcode = '23514';
      end if;
      return null;
    end $$;
    create constraint trigger trg_pe_confirmed after insert or update of status on procurement_events
      deferrable initially deferred for each row execute function pe_confirmed_needs_official();
    create function pev_delete_keeps_confirmed() returns trigger language plpgsql as $$
    begin
      if exists (select 1 from procurement_events e where e.id = old.event_id and e.status = 'confirmed')
         and not exists (select 1 from procurement_evidence v where v.event_id = old.event_id and v.is_official) then
        raise exception 'procurement_events % would lose its last official evidence while confirmed', old.event_id using errcode = '23514';
      end if;
      return null;
    end $$;
    create constraint trigger trg_pev_delete after delete or update on procurement_evidence
      deferrable initially deferred for each row execute function pev_delete_keeps_confirmed();
    """)


def downgrade() -> None:
    op.execute("drop trigger if exists trg_pev_delete on procurement_evidence; drop trigger if exists trg_pe_confirmed on procurement_events;"
               "drop function if exists pev_delete_keeps_confirmed(); drop function if exists pe_confirmed_needs_official();")
    for t in ('alerts', 'alert_rules', 'watch_items', 'watchlists', 'fx_rates', 'procurement_status_history', 'procurement_evidence', 'procurement_events'):
        op.drop_table(t)
