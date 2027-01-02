"""0007_record_numbers

Short record numbers: one counter for each record type, and the number on each record.

Revision ID: 0007_record_numbers
Revises: 0006_locations_and_assets
Create Date: 2026-12-25 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0007_record_numbers'
down_revision: Union[str, None] = '0006_locations_and_assets'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The app adds the same table, columns, and indexes when it starts, so any of them may already exist.
    inspector = sa.inspect(op.get_bind())

    if not inspector.has_table('record_number_series'):
        op.create_table(
            'record_number_series',
            sa.Column('entity_type', sa.String(length=50), nullable=False),
            sa.Column('prefix', sa.String(length=20), nullable=False),
            sa.Column('last_number', sa.Integer(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint('entity_type')
        )

    # The app creates dynamic_entity when it first starts, already with these columns and indexes.
    if not inspector.has_table('dynamic_entity'):
        return

    columns = {column['name'] for column in inspector.get_columns('dynamic_entity')}
    if 'record_number' not in columns:
        op.add_column('dynamic_entity', sa.Column('record_number', sa.String(length=40), nullable=True))
    if 'record_seq' not in columns:
        op.add_column('dynamic_entity', sa.Column('record_seq', sa.Integer(), nullable=True))

    indexes = {index['name'] for index in inspector.get_indexes('dynamic_entity')}
    if 'uq_dynamic_entity_record_number' not in indexes:
        op.create_index('uq_dynamic_entity_record_number', 'dynamic_entity', ['entity_type', 'record_number'], unique=True)
    if 'ix_dynamic_entity_record_seq' not in indexes:
        op.create_index('ix_dynamic_entity_record_seq', 'dynamic_entity', ['record_seq'])


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table('dynamic_entity'):
        op.drop_index('ix_dynamic_entity_record_seq', table_name='dynamic_entity')
        op.drop_index('uq_dynamic_entity_record_number', table_name='dynamic_entity')
        op.drop_column('dynamic_entity', 'record_seq')
        op.drop_column('dynamic_entity', 'record_number')
    op.drop_table('record_number_series')
