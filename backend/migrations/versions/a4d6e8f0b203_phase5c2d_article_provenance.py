"""phase 5C-2d: article provenance records (and backfill for existing articles)

Revision ID: a4d6e8f0b203
Revises: f2c4d6e8a102
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a4d6e8f0b203'
down_revision: Union[str, Sequence[str], None] = 'f2c4d6e8a102'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'article_provenance',
        sa.Column('article_id', sa.BigInteger(), sa.ForeignKey('articles.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('source_key', sa.String(40), nullable=False),
        sa.Column('channel', sa.String(12), nullable=False),            # rss | sitemap | html-list | api
        sa.Column('http_status', sa.SmallInteger()),
        sa.Column('robots_state', sa.String(20), nullable=False, server_default='unknown'),  # allowed | unavailable-4xx | unknown (backfilled)
        sa.Column('licence', sa.String(160)),
        sa.Column('terms_url', sa.Text()),
        sa.Column('content_hash', sa.String(64), nullable=False),        # sha256(title \x1f excerpt) exactly as stored
        sa.Column('original_lang', sa.String(5), nullable=False),        # language of the stored text
        sa.Column('source_lang', sa.String(5)),                          # language the registry declares for the source
        sa.Column('lang_confidence', sa.Float()),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_prov_source', 'article_provenance', ['source_key'])
    op.execute(sa.text("""
        insert into article_provenance (article_id, source_key, channel, robots_state, licence, terms_url, content_hash, original_lang, source_lang, fetched_at)
        select a.id, x.key, x.access, 'unknown', x.licence, x.terms_url,
               encode(sha256(convert_to(a.title || E'\\x1f' || coalesce(a.feed_excerpt, ''), 'UTF8')), 'hex'), a.language, x.language, a.fetched_at
        from articles a join sources x on x.id = a.source_id
        on conflict do nothing"""))


def downgrade() -> None:
    op.drop_table('article_provenance')
