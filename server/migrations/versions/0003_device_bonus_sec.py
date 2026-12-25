"""devices.bonus_sec: giờ phụ huynh cho thêm trong ngày, do agent báo qua heartbeat

Revision ID: 0003
Revises: 0002
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('devices') as b:
        b.add_column(sa.Column('bonus_sec', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    with op.batch_alter_table('devices') as b:
        b.drop_column('bonus_sec')
