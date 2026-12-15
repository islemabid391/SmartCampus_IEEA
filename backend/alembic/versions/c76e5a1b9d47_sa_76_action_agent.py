"""SA-76 : actions préparées par l'agent (collecte, récapitulatif, confirmation)."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c76e5a1b9d47"
down_revision = "b75d4f8a2c36"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "action_agent",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("utilisateur_id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("type_action", sa.String(length=30), nullable=False),
        sa.Column("statut", sa.String(length=20), server_default="collecte", nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.Column("resultat", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("date_creation", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("date_modification", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("date_expiration", sa.DateTime(timezone=True), nullable=False),
        sa.Column("date_confirmation", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("type_action IN ('preinscription','rendez_vous')",
                           name=op.f("ck_action_agent_type_action")),
        sa.CheckConstraint(
            "statut IN ('collecte','a_confirmer','en_execution','executee','annulee','expiree','echouee')",
            name=op.f("ck_action_agent_statut")),
        sa.ForeignKeyConstraint(["utilisateur_id"], ["utilisateur.id"],
                                name=op.f("fk_action_agent_utilisateur_id_utilisateur"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversation.id"],
                                name=op.f("fk_action_agent_conversation_id_conversation"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_action_agent")),
    )
    op.create_index(op.f("ix_action_agent_utilisateur_id"), "action_agent", ["utilisateur_id"])
    op.create_index(op.f("ix_action_agent_conversation_id"), "action_agent", ["conversation_id"])
    op.create_index("uq_action_agent_active", "action_agent",
                    ["utilisateur_id", "conversation_id", "type_action"], unique=True,
                    postgresql_where=sa.text("statut IN ('collecte','a_confirmer','en_execution')"))


def downgrade() -> None:
    op.drop_index("uq_action_agent_active", table_name="action_agent")
    op.drop_index(op.f("ix_action_agent_conversation_id"), table_name="action_agent")
    op.drop_index(op.f("ix_action_agent_utilisateur_id"), table_name="action_agent")
    op.drop_table("action_agent")
