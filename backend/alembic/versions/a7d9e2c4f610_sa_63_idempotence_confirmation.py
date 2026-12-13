"""SA-63 : idempotence et annulation des confirmations.

Revision ID: a7d9e2c4f610
Revises: f2b9c4d7a815
"""

from alembic import op
import sqlalchemy as sa


revision = "a7d9e2c4f610"
down_revision = "f2b9c4d7a815"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "confirmation_preinscription",
        sa.Column(
            "preinscription_id",
            sa.Integer(),
            nullable=True,
        ),
    )

    op.create_foreign_key(
        "fk_confirmation_preinscription_preinscription_id",
        "confirmation_preinscription",
        "preinscription",
        ["preinscription_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_unique_constraint(
        "uq_confirmation_preinscription_preinscription_id",
        "confirmation_preinscription",
        ["preinscription_id"],
    )

    op.add_column(
        "confirmation_preinscription",
        sa.Column(
            "date_annulation",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column(
        "confirmation_preinscription",
        "date_annulation",
    )

    op.drop_constraint(
        "uq_confirmation_preinscription_preinscription_id",
        "confirmation_preinscription",
        type_="unique",
    )

    op.drop_constraint(
        "fk_confirmation_preinscription_preinscription_id",
        "confirmation_preinscription",
        type_="foreignkey",
    )

    op.drop_column(
        "confirmation_preinscription",
        "preinscription_id",
    )