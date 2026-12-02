"""phase 5C-2e: machine translations and evidence-verified extractions (both derived, regenerable)

Revision ID: b6e8a0c2d304
Revises: a4d6e8f0b203
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'b6e8a0c2d304'
down_revision: Union[str, Sequence[str], None] = 'a4d6e8f0b203'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'document_translations',
        sa.Column('doc_id', sa.BigInteger(), sa.ForeignKey('articles.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('target_lang', sa.String(5), primary_key=True, server_default='en'),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),               # translated excerpt; never replaces the original
        sa.Column('model', sa.String(60), nullable=False),
        sa.Column('source_hash', sa.String(64), nullable=False),    # hash of the original it was made from; stale if it changes
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        'article_extractions',
        sa.Column('article_id', sa.BigInteger(), sa.ForeignKey('articles.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('facts', postgresql.JSONB(), nullable=False, server_default='[]'),      # each fact has a verbatim span in the original
        sa.Column('rejected', postgresql.JSONB(), nullable=False, server_default='[]'),   # model proposals that failed verification
        sa.Column('method', sa.String(20), nullable=False),
        sa.Column('model', sa.String(60)),
        sa.Column('source_hash', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('article_extractions')
    op.drop_table('document_translations')
