"""phase 5C-2c: allow kind 'company' for company newsrooms

Revision ID: f2c4d6e8a102
Revises: e8b3c4d5f601
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f2c4d6e8a102'
down_revision: Union[str, Sequence[str], None] = 'e8b3c4d5f601'
branch_labels = None
depends_on = None


def upgrade() -> None:
    name = op.get_bind().execute(sa.text("""select conname from pg_constraint where conrelid = 'sources'::regclass and contype = 'c'
                                            and pg_get_constraintdef(oid) like '%journalism%'""")).scalar()
    if name:
        op.drop_constraint(name, 'sources', type_='check')
    op.create_check_constraint('ck_sources_kind', 'sources', "kind in ('journalism','official','analysis','company')")


def downgrade() -> None:
    op.drop_constraint('ck_sources_kind', 'sources', type_='check')
    op.create_check_constraint('sources_kind_check', 'sources', "kind in ('journalism','official','analysis')")
