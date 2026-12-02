"""phase 5B: source licence/attribution, event publisher fields, budget figures

Revision ID: d7c1b2a90f12
Revises: c5a0f1e2d301
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'd7c1b2a90f12'
down_revision: Union[str, Sequence[str], None] = 'c5a0f1e2d301'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('sources', sa.Column('licence', sa.String(160)))
    op.add_column('sources', sa.Column('attribution', sa.String(200)))
    op.add_column('procurement_events', sa.Column('buyer_name', sa.Text()))
    op.add_column('procurement_events', sa.Column('supplier_name', sa.Text()))
    op.add_column('procurement_events', sa.Column('external_id', sa.String(160)))
    op.add_column('procurement_events', sa.Column('defence_basis', sa.String(24)))
    op.create_index('ix_pe_external', 'procurement_events', ['external_id'])
    op.create_table(
        'budget_figures',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('iso2', sa.String(2), sa.ForeignKey('countries.iso2'), nullable=False),
        sa.Column('year', sa.SmallInteger(), nullable=False),
        sa.Column('metric', sa.String(30), nullable=False),
        sa.Column('value', sa.Float(), nullable=False),
        sa.Column('unit', sa.String(30), nullable=False),
        sa.Column('basis', sa.String(120)),
        sa.Column('is_estimate', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('source_id', sa.Integer(), sa.ForeignKey('sources.id'), nullable=False),
        sa.Column('retrieved_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('iso2', 'year', 'metric', 'source_id', name='uq_budget_fig'),
    )
    op.create_index('ix_budget_iso_year', 'budget_figures', ['iso2', 'year'])


def downgrade() -> None:
    op.drop_table('budget_figures')
    op.drop_index('ix_pe_external', 'procurement_events')
    for c in ('defence_basis', 'external_id', 'supplier_name', 'buyer_name'):
        op.drop_column('procurement_events', c)
    op.drop_column('sources', 'attribution')
    op.drop_column('sources', 'licence')
