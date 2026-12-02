"""phase 5C-2a: registry channel metadata and probe log

Revision ID: e8b3c4d5f601
Revises: d7c1b2a90f12
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'e8b3c4d5f601'
down_revision: Union[str, Sequence[str], None] = 'd7c1b2a90f12'
branch_labels = None
depends_on = None


def _access_check_name() -> str | None:
    bind = op.get_bind()
    return bind.execute(sa.text("""select conname from pg_constraint where conrelid = 'sources'::regclass and contype = 'c'
                                   and pg_get_constraintdef(oid) like '%link-only%'""")).scalar()


def upgrade() -> None:
    name = _access_check_name()
    if name:
        op.drop_constraint(name, 'sources', type_='check')
    op.create_check_constraint('ck_sources_access', 'sources', "access in ('rss','link-only','api','sitemap','html-list')")
    op.add_column('sources', sa.Column('reliability_tier', sa.SmallInteger()))       # 1 official record, 2 official announcement, 3 company, 4 trade/regional press
    op.add_column('sources', sa.Column('terms_url', sa.Text()))
    op.add_column('sources', sa.Column('robots_checked_at', sa.DateTime(timezone=True)))
    op.add_column('sources', sa.Column('cadence_h', sa.SmallInteger()))
    op.add_column('sources', sa.Column('channel_spec', postgresql.JSONB(), server_default='{}', nullable=False))  # sitemap_url, list_url, selectors, api params
    op.add_column('sources', sa.Column('state_media', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('sources', sa.Column('source_class', sa.String(18)))               # government | intergovernmental | regulator | company | media | analysis
    op.create_table(
        'source_probes',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('source_key', sa.String(40), nullable=False),
        sa.Column('at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('channel', sa.String(12), nullable=False),         # rss | sitemap | html-list | api | none
        sa.Column('url', sa.Text()),
        sa.Column('robots_state', sa.String(20), nullable=False),    # allowed | disallowed | unreachable | unavailable-4xx | error-5xx
        sa.Column('http_status', sa.SmallInteger()),
        sa.Column('items_found', sa.Integer()),
        sa.Column('newest_item_at', sa.DateTime(timezone=True)),
        sa.Column('decision', sa.String(12), nullable=False),        # adopt | reject | retry
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('retry_after', sa.DateTime(timezone=True)),
    )
    op.create_index('ix_probe_key_at', 'source_probes', ['source_key', 'at'])


def downgrade() -> None:
    op.drop_table('source_probes')
    for c in ('source_class', 'state_media', 'channel_spec', 'cadence_h', 'robots_checked_at', 'terms_url', 'reliability_tier'):
        op.drop_column('sources', c)
    op.drop_constraint('ck_sources_access', 'sources', type_='check')
    op.create_check_constraint('sources_access_check', 'sources', "access in ('rss','link-only','api')")
