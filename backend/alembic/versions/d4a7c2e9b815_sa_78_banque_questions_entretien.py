"""SA-78 : banque de questions et critères d'évaluation de l'entretien (par formation)

Revision ID: d4a7c2e9b815
Revises: c76e5a1b9d47
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d4a7c2e9b815"
down_revision = "c76e5a1b9d47"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "question_entretien",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("formation_id", sa.Integer(), nullable=False),
        sa.Column("enonce", sa.Text(), nullable=False),
        sa.Column("type_question", sa.String(length=20), server_default="ouverte", nullable=False),
        sa.Column("reponse_reference", sa.Text(), nullable=False),
        sa.Column("elements_attendus", postgresql.JSONB(astext_type=sa.Text()),
                  server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("bonne_option", sa.Integer(), nullable=True),
        sa.Column("competence", sa.String(length=100), nullable=False),
        sa.Column("difficulte", sa.String(length=10), nullable=False),
        sa.Column("points", sa.Numeric(precision=5, scale=2), server_default="1", nullable=False),
        sa.Column("actif", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("cree_par_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "(type_question = 'ouverte' AND options IS NULL AND bonne_option IS NULL) OR "
            "(type_question = 'choix_multiple' AND options IS NOT NULL AND bonne_option >= 0)",
            name=op.f("ck_question_entretien_options_coherentes")),
        sa.CheckConstraint("difficulte IN ('facile','moyen','difficile')",
                           name=op.f("ck_question_entretien_difficulte")),
        sa.CheckConstraint("type_question IN ('ouverte','choix_multiple')",
                           name=op.f("ck_question_entretien_type_question")),
        sa.CheckConstraint("points > 0", name=op.f("ck_question_entretien_points_positifs")),
        sa.ForeignKeyConstraint(["cree_par_id"], ["utilisateur.id"],
                                name=op.f("fk_question_entretien_cree_par_id_utilisateur"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["formation_id"], ["formation.id"],
                                name=op.f("fk_question_entretien_formation_id_formation"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_question_entretien")),
    )
    op.create_index(op.f("ix_question_entretien_formation_id"), "question_entretien", ["formation_id"])
    op.create_index(op.f("ix_question_entretien_competence"), "question_entretien", ["competence"])
    op.create_index(op.f("ix_question_entretien_difficulte"), "question_entretien", ["difficulte"])

    op.create_table(
        "critere_evaluation",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("formation_id", sa.Integer(), nullable=False),
        sa.Column("nom", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("poids", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("note_max", sa.Integer(), server_default="5", nullable=False),
        sa.Column("actif", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("cree_par_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("note_max BETWEEN 1 AND 20", name=op.f("ck_critere_evaluation_note_max")),
        sa.CheckConstraint("poids > 0 AND poids <= 100", name=op.f("ck_critere_evaluation_poids")),
        sa.ForeignKeyConstraint(["cree_par_id"], ["utilisateur.id"],
                                name=op.f("fk_critere_evaluation_cree_par_id_utilisateur"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["formation_id"], ["formation.id"],
                                name=op.f("fk_critere_evaluation_formation_id_formation"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_critere_evaluation")),
        sa.UniqueConstraint("formation_id", "nom", name=op.f("uq_critere_evaluation_formation_id")),
    )
    op.create_index(op.f("ix_critere_evaluation_formation_id"), "critere_evaluation", ["formation_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_critere_evaluation_formation_id"), table_name="critere_evaluation")
    op.drop_table("critere_evaluation")
    op.drop_index(op.f("ix_question_entretien_difficulte"), table_name="question_entretien")
    op.drop_index(op.f("ix_question_entretien_competence"), table_name="question_entretien")
    op.drop_index(op.f("ix_question_entretien_formation_id"), table_name="question_entretien")
    op.drop_table("question_entretien")