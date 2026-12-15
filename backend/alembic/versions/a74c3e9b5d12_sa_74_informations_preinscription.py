"""SA-74 : informations du candidat dans la préinscription (brouillon, soumission)."""
from alembic import op
import sqlalchemy as sa

revision = "a74c3e9b5d12"
down_revision = "c5f2a9d4e781"
branch_labels = None
depends_on = None

COLONNES = [
    ("telephone", sa.String(30)),
    ("date_naissance", sa.Date()),
    ("nationalite", sa.String(80)),
    ("ville", sa.String(100)),
    ("niveau_etudes", sa.String(30)),
    ("diplome_obtenu", sa.String(200)),
    ("etablissement_origine", sa.String(200)),
    ("annee_obtention", sa.Integer()),
    ("moyenne", sa.Numeric(4, 2)),
    ("motivation", sa.Text()),
    ("date_modification", sa.DateTime(timezone=True)),
    ("date_soumission", sa.DateTime(timezone=True)),
]


def upgrade() -> None:
    for nom, type_ in COLONNES:
        op.add_column("preinscription", sa.Column(nom, type_, nullable=True))


def downgrade() -> None:
    for nom, _ in reversed(COLONNES):
        op.drop_column("preinscription", nom)
