"""devices.refresh_expires_at (model có cột này nhưng 0001 thiếu)

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('devices') as b:
        b.add_column(sa.Column('refresh_expires_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('devices') as b:
        b.drop_column('refresh_expires_at')
