"""add nullable provenance metadata to route alternatives

Revision ID: 0015_add_route_provenance
Revises: 0014_align_postgresql_enums
"""

import sqlalchemy as sa
from alembic import op

revision = "0015_add_route_provenance"
down_revision = "0014_align_postgresql_enums"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("rota_alternativas", sa.Column("procedencia", sa.String(32), nullable=True))
    op.add_column("rota_alternativas", sa.Column("metricas_estimadas", sa.Boolean(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("rota_alternativas") as batch:
        batch.drop_column("metricas_estimadas")
        batch.drop_column("procedencia")
