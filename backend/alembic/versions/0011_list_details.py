"""0011_list_details

Extra columns of an option list and their values, kept beside the option names.

Revision ID: 0011_list_details
Revises: 0006_locations_and_assets
Create Date: 2027-01-01 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0011_list_details'
down_revision: Union[str, None] = '0006_locations_and_assets'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_details() -> bool:
    columns = sa.inspect(op.get_bind()).get_columns('option_list')
    return any(column['name'] == 'details' for column in columns)


def upgrade() -> None:
    # The app adds the same column when it starts, so it may already exist.
    if not _has_details():
        op.add_column('option_list', sa.Column('details', sa.JSON(), nullable=True))


def downgrade() -> None:
    if _has_details():
        op.drop_column('option_list', 'details')
