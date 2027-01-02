"""0010_person_org_and_sites

Add nullable person.default_org_id and person_site table for multi-site access.

Revision ID: 0010_person_org_and_sites
Revises: 0009_role_members
Create Date: 2027-01-02 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0010_person_org_and_sites'
down_revision: Union[str, None] = '0009_role_members'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The app creates the same table/column when it starts, so either may already exist.
    inspector = sa.inspect(op.get_bind())

    person_columns = {col['name'] for col in inspector.get_columns('person')}
    if 'default_org_id' not in person_columns:
        op.add_column('person', sa.Column('default_org_id', sa.String(length=50), nullable=True))

    if not inspector.has_table('person_site'):
        op.create_table(
            'person_site',
            sa.Column('person_id', sa.String(length=50), nullable=False),
            sa.Column('site_id', sa.String(length=50), nullable=False),
            sa.ForeignKeyConstraint(['person_id'], ['person.person_id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['site_id'], ['site.site_id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('person_id', 'site_id'),
        )
        op.create_index(op.f('ix_person_site_site_id'), 'person_site', ['site_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_person_site_site_id'), table_name='person_site')
    op.drop_table('person_site')
    op.drop_column('person', 'default_org_id')
