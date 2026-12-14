"""Veille des sites officiels : table veille_page (architecture révision 3, §12.5)

Revision ID: c5f2a9d4e781
Revises: a34e1e007659
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c5f2a9d4e781"
down_revision = "a34e1e007659"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "veille_page",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("url", sa.String(length=500), nullable=False),
        sa.Column("empreinte", sa.String(length=64), nullable=True),
        sa.Column("montants", postgresql.JSONB(), nullable=False),
        sa.Column("statut", sa.String(length=20), nullable=False),
        sa.Column("echecs_consecutifs", sa.Integer(), nullable=False),
        sa.Column("derniere_verification", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dernier_changement", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_veille_page")),
        sa.UniqueConstraint("url", name=op.f("uq_veille_page_url")),
    )


def downgrade() -> None:
    op.drop_table("veille_page")