"""SA-67 : configuration des outils et sources autorisés pour l'agent

Revision ID: b3e8d1f6a067
Revises: a7d9e2c4f610
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b3e8d1f6a067"
down_revision = "a7d9e2c4f610"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "configuration_agent",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("outils_autorises", postgresql.JSONB(), nullable=False),
        sa.Column("sources_autorisees", postgresql.JSONB(), nullable=False),
        sa.Column("date_maj", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("maj_par_id", sa.Integer(), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_configuration_agent_ligne_unique")),
        sa.ForeignKeyConstraint(["maj_par_id"], ["utilisateur.id"],
                                name=op.f("fk_configuration_agent_maj_par_id_utilisateur"),
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_configuration_agent")),
    )


def downgrade() -> None:
    op.drop_table("configuration_agent")