
"""SA-63 : confirmation sécurisée des préinscriptions."""

from alembic import op
import sqlalchemy as sa


revision = "c63a1f8e9d20"
down_revision = "e1a4c7b93d52"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "confirmation_preinscription",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("utilisateur_id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("formation_id", sa.Integer(), nullable=False),
        sa.Column(
            "date_creation",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "date_expiration",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "date_consommation",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["utilisateur_id"],
            ["utilisateur.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversation.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["formation_id"],
            ["formation.id"],
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "token_hash",
            name="uq_confirmation_preinscription_token_hash",
        ),
    )

    op.create_index(
        "ix_confirmation_preinscription_utilisateur_id",
        "confirmation_preinscription",
        ["utilisateur_id"],
    )

    op.create_index(
        "ix_confirmation_preinscription_conversation_id",
        "confirmation_preinscription",
        ["conversation_id"],
    )

    op.create_index(
        "ix_confirmation_preinscription_formation_id",
        "confirmation_preinscription",
        ["formation_id"],
    )

    op.create_index(
        "ix_confirmation_preinscription_utilisateur_creation",
        "confirmation_preinscription",
        ["utilisateur_id", "date_creation"],
    )


def downgrade():
    op.drop_index(
        "ix_confirmation_preinscription_utilisateur_creation",
        table_name="confirmation_preinscription",
    )
    op.drop_index(
        "ix_confirmation_preinscription_formation_id",
        table_name="confirmation_preinscription",
    )
    op.drop_index(
        "ix_confirmation_preinscription_conversation_id",
        table_name="confirmation_preinscription",
    )
    op.drop_index(
        "ix_confirmation_preinscription_utilisateur_id",
        table_name="confirmation_preinscription",
    )
    op.drop_table("confirmation_preinscription")
