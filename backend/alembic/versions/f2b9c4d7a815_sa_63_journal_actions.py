
"""SA-63 : journal d'audit des actions de l'agent."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "f2b9c4d7a815"
down_revision = "c63a1f8e9d20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "journal_action",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("trace_id", sa.String(length=64), nullable=False),
        sa.Column("evenement", sa.String(length=80), nullable=False),
        sa.Column("outil", sa.String(length=80), nullable=True),
        sa.Column("statut", sa.String(length=40), nullable=False),
        sa.Column("utilisateur_id", sa.Integer(), nullable=True),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("duree_ms", sa.Integer(), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "date_creation",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["utilisateur_id"],
            ["utilisateur.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversation.id"],
            ondelete="SET NULL",
        ),
    )

    op.create_index(
        "ix_journal_action_trace_id",
        "journal_action",
        ["trace_id"],
        unique=False,
    )

    op.create_index(
        "ix_journal_action_conversation_date",
        "journal_action",
        ["conversation_id", "date_creation"],
        unique=False,
    )

    op.create_index(
        "ix_journal_action_utilisateur_date",
        "journal_action",
        ["utilisateur_id", "date_creation"],
        unique=False,
    )

    op.create_index(
        "ix_journal_action_outil_date",
        "journal_action",
        ["outil", "date_creation"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_journal_action_outil_date",
        table_name="journal_action",
    )
    op.drop_index(
        "ix_journal_action_utilisateur_date",
        table_name="journal_action",
    )
    op.drop_index(
        "ix_journal_action_conversation_date",
        table_name="journal_action",
    )
    op.drop_index(
        "ix_journal_action_trace_id",
        table_name="journal_action",
    )
    op.drop_table("journal_action")
