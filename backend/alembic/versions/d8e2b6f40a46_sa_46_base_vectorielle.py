"""SA-46 base vectorielle : pgvector et index de recherche

Revision ID: d8e2b6f40a46
Revises: c3f5a8d21e45
Create Date: 2026-12-06 22:00:00

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'd8e2b6f40a46'
down_revision: Union[str, Sequence[str], None] = 'c3f5a8d21e45'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DIMENSION = 1024   # bge-m3 ; changer de modèle = nouvelle migration


def upgrade() -> None:
    """Passe la colonne embedding en type vector(1024) et ajoute l'index HNSW (cosinus)."""
    # L'extension doit être créée une fois par un administrateur (voir db/init/02_pgvector.sql) :
    # l'utilisateur de l'application n'en a pas le droit. Si elle existe déjà, ceci ne fait rien.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        f"ALTER TABLE chunk_document ALTER COLUMN embedding TYPE vector({DIMENSION}) "
        f"USING embedding::vector({DIMENSION})"
    )
    op.execute(
        "CREATE INDEX ix_chunk_document_embedding_hnsw ON chunk_document "
        "USING hnsw (embedding vector_cosine_ops)"
    )
    # filtres de la recherche : seules les versions courantes de documents publiés sont visibles
    op.create_index('ix_document_publication', 'document', ['statut_publication', 'statut'])


def downgrade() -> None:
    op.drop_index('ix_document_publication', table_name='document')
    op.execute("DROP INDEX IF EXISTS ix_chunk_document_embedding_hnsw")
    op.execute("ALTER TABLE chunk_document ALTER COLUMN embedding TYPE real[] USING embedding::real[]")
    # l'extension est laissée en place (elle a été créée par un administrateur)