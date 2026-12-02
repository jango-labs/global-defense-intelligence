"""phase 5C-2f: soft relevance state + history for procurement events (no record is deleted because a classification changes)

Revision ID: c8a0b2d4e506
Revises: b6e8a0c2d304
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c8a0b2d4e506'
down_revision: Union[str, Sequence[str], None] = 'b6e8a0c2d304'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('procurement_events', sa.Column('relevance_state', sa.String(10), nullable=False, server_default='active'))
    op.add_column('procurement_events', sa.Column('defence_score', sa.Float()))
    op.add_column('procurement_events', sa.Column('defence_rule_version', sa.String(16)))
    op.create_check_constraint('ck_pe_relevance_state', 'procurement_events', "relevance_state in ('active','excluded')")
    op.create_index('ix_pe_relstate', 'procurement_events', ['relevance_state'])
    op.create_table(
        'procurement_relevance_history',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('event_id', sa.BigInteger(), sa.ForeignKey('procurement_events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('from_state', sa.String(10), nullable=False),
        sa.Column('to_state', sa.String(10), nullable=False),
        sa.Column('basis_before', sa.String(24)),
        sa.Column('basis_after', sa.String(24)),
        sa.Column('rule_version', sa.String(16), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_prh_event', 'procurement_relevance_history', ['event_id'])


def downgrade() -> None:
    op.drop_table('procurement_relevance_history')
    op.drop_index('ix_pe_relstate', 'procurement_events')
    op.drop_constraint('ck_pe_relevance_state', 'procurement_events')
    for c in ('defence_rule_version', 'defence_score', 'relevance_state'):
        op.drop_column('procurement_events', c)
