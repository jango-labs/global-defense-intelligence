"""phase 5C-2f: procedure identifiers and identifier-based lifecycle links (possible links kept separate and unverified)

Revision ID: d0b2c4e6f708
Revises: c8a0b2d4e506
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'd0b2c4e6f708'
down_revision: Union[str, Sequence[str], None] = 'c8a0b2d4e506'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('procurement_events', sa.Column('procedure_ref', sa.String(160)))   # publisher's procedure/process identifier (TED procedure-identifier, ocid, PNCP compra no., ...)
    op.create_index('ix_pe_procref', 'procurement_events', ['source_id', 'procedure_ref'])
    op.create_table(
        'procurement_links',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('from_event_id', sa.BigInteger(), sa.ForeignKey('procurement_events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('to_event_id', sa.BigInteger(), sa.ForeignKey('procurement_events.id', ondelete='CASCADE'), nullable=False),
        sa.Column('link_type', sa.String(20), nullable=False),          # same_procedure | amends | possible_link
        sa.Column('identifier_type', sa.String(24)),                    # procedure_ref | amendment_suffix  (NULL for possible_link)
        sa.Column('identifier_value', sa.String(160)),
        sa.Column('verified', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('similarity', sa.Float()),                            # only for possible_link
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("(link_type = 'possible_link') = (verified = false)", name='ck_pl_possible_unverified'),
        sa.CheckConstraint("link_type = 'possible_link' or identifier_value is not null", name='ck_pl_identifier_required'),
        sa.UniqueConstraint('from_event_id', 'to_event_id', 'link_type', name='uq_pl_pair'),
    )
    op.create_index('ix_pl_to', 'procurement_links', ['to_event_id'])


def downgrade() -> None:
    op.drop_table('procurement_links')
    op.drop_index('ix_pe_procref', 'procurement_events')
    op.drop_column('procurement_events', 'procedure_ref')
