"""0009_role_members

The people in a role, and the history of who joined and left it.

Revision ID: 0009_role_members
Revises: 0007_record_numbers
Create Date: 2027-01-01 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0009_role_members'
down_revision: Union[str, None] = '0007_record_numbers'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The app creates the same tables when it starts, so either may already exist.
    # Roles are left as they are: the person a role already has counts as its only member.
    inspector = sa.inspect(op.get_bind())

    if not inspector.has_table('workflow_role_member'):
        op.create_table(
            'workflow_role_member',
            sa.Column('role_id', sa.String(length=50), nullable=False),
            sa.Column('person_id', sa.String(length=50), nullable=False),
            sa.Column('added_by', sa.String(length=255), nullable=True),
            sa.Column('added_at', sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(['role_id'], ['workflow_role.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['person_id'], ['person.person_id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('role_id', 'person_id')
        )
        op.create_index(op.f('ix_workflow_role_member_person_id'), 'workflow_role_member', ['person_id'], unique=False)

    if not inspector.has_table('workflow_role_member_log'):
        op.create_table(
            'workflow_role_member_log',
            sa.Column('id', sa.String(length=36), nullable=False),
            sa.Column('role_id', sa.String(length=50), nullable=False),
            sa.Column('role_name', sa.String(length=100), nullable=False),
            sa.Column('person_id', sa.String(length=50), nullable=False),
            sa.Column('person_name', sa.String(length=255), nullable=False),
            sa.Column('action', sa.String(length=20), nullable=False),
            sa.Column('changed_by', sa.String(length=255), nullable=False),
            sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        op.create_index(op.f('ix_workflow_role_member_log_role_id'), 'workflow_role_member_log', ['role_id'], unique=False)
        op.create_index(op.f('ix_workflow_role_member_log_person_id'), 'workflow_role_member_log', ['person_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_workflow_role_member_log_person_id'), table_name='workflow_role_member_log')
    op.drop_index(op.f('ix_workflow_role_member_log_role_id'), table_name='workflow_role_member_log')
    op.drop_table('workflow_role_member_log')
    op.drop_index(op.f('ix_workflow_role_member_person_id'), table_name='workflow_role_member')
    op.drop_table('workflow_role_member')
