"""SA-42 statut de publication des documents

Revision ID: b7d41a2c9e10
Revises: faf9c5f7cec0
Create Date: 2026-12-05 20:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b7d41a2c9e10'
down_revision: Union[str, Sequence[str], None] = 'faf9c5f7cec0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Ajoute le statut de publication (brouillon, publie, archive) aux documents."""
    op.add_column(
        'document',
        sa.Column('statut_publication', sa.String(length=20),
                  server_default='brouillon', nullable=False),
    )
    op.create_check_constraint(
        op.f('ck_document_statut_publication'),
        'document',
        "statut_publication IN ('brouillon','publie','archive')",
    )


def downgrade() -> None:
    """Retire le statut de publication."""
    op.drop_constraint(op.f('ck_document_statut_publication'), 'document', type_='check')
    op.drop_column('document', 'statut_publication')