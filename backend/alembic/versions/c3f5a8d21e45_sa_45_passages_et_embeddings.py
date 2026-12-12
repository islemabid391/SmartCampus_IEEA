"""SA-45 passages (chunks) : source et embedding

Revision ID: c3f5a8d21e45
Revises: b7d41a2c9e10
Create Date: 2026-12-06 19:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'c3f5a8d21e45'
down_revision: Union[str, Sequence[str], None] = 'b7d41a2c9e10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Ajoute aux passages leurs pages, leurs titres et leur embedding."""
    op.add_column('chunk_document', sa.Column('numero_page_fin', sa.Integer(), nullable=True))
    op.add_column('chunk_document', sa.Column(
        'chemin_titres', postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.add_column('chunk_document', sa.Column('nb_caracteres', sa.Integer(), server_default='0', nullable=False))
    op.add_column('chunk_document', sa.Column('modele_embedding', sa.String(length=100), nullable=True))
    op.add_column('chunk_document', sa.Column('embedding', postgresql.ARRAY(postgresql.REAL()), nullable=True))
    op.add_column('chunk_document', sa.Column(
        'date_creation', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))
    op.create_check_constraint(
        op.f('ck_chunk_document_pages_ordonnees'), 'chunk_document',
        'numero_page_fin IS NULL OR numero_page IS NULL OR numero_page_fin >= numero_page',
    )


def downgrade() -> None:
    """Retire les colonnes ajoutées par SA-45."""
    op.drop_constraint(op.f('ck_chunk_document_pages_ordonnees'), 'chunk_document', type_='check')
    for colonne in ('date_creation', 'embedding', 'modele_embedding', 'nb_caracteres',
                    'chemin_titres', 'numero_page_fin'):
        op.drop_column('chunk_document', colonne)