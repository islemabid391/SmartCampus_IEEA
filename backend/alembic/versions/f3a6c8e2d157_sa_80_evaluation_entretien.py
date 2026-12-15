"""SA-80 : évaluation des entretiens et rapport de compétences

Revision ID: f3a6c8e2d157
Revises: e7b3d9a1c264
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f3a6c8e2d157"
down_revision = "e7b3d9a1c264"
branch_labels = None
depends_on = None

JSON_VIDE = sa.text("'{}'::jsonb")
LISTE_VIDE = sa.text("'[]'::jsonb")


def upgrade() -> None:
    op.create_table(
        "evaluation_entretien",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("score_global", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("niveau", sa.String(length=20), nullable=False),
        sa.Column("scores_par_competence", postgresql.JSONB(astext_type=sa.Text()), server_default=JSON_VIDE,
                  nullable=False),
        sa.Column("scores_par_critere", postgresql.JSONB(astext_type=sa.Text()), server_default=JSON_VIDE,
                  nullable=False),
        sa.Column("points_forts", postgresql.JSONB(astext_type=sa.Text()), server_default=LISTE_VIDE, nullable=False),
        sa.Column("difficultes", postgresql.JSONB(astext_type=sa.Text()), server_default=LISTE_VIDE, nullable=False),
        sa.Column("synthese", sa.Text(), nullable=False),
        sa.Column("nb_reponses", sa.Integer(), nullable=False),
        sa.Column("nb_a_verifier", sa.Integer(), nullable=False),
        sa.Column("modele", sa.String(length=100), nullable=True),
        sa.Column("date_evaluation", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("niveau IN ('insuffisant','passable','bon','excellent','indetermine')",
                           name=op.f("ck_evaluation_entretien_niveau")),
        sa.ForeignKeyConstraint(["session_id"], ["session_entretien.id"],
                                name=op.f("fk_evaluation_entretien_session_id_session_entretien"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluation_entretien")),
        sa.UniqueConstraint("session_id", name=op.f("uq_evaluation_entretien_session_id")),
    )
    op.create_table(
        "evaluation_reponse",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("evaluation_id", sa.Integer(), nullable=False),
        sa.Column("reponse_id", sa.Integer(), nullable=False),
        sa.Column("methode", sa.String(length=20), nullable=False),
        sa.Column("score", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("notes_criteres", postgresql.JSONB(astext_type=sa.Text()), server_default=JSON_VIDE, nullable=False),
        sa.Column("elements_trouves", postgresql.JSONB(astext_type=sa.Text()), server_default=LISTE_VIDE,
                  nullable=False),
        sa.Column("elements_manquants", postgresql.JSONB(astext_type=sa.Text()), server_default=LISTE_VIDE,
                  nullable=False),
        sa.Column("justification", sa.Text(), nullable=True),
        sa.Column("fiable", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("raison_non_fiable", sa.Text(), nullable=True),
        sa.CheckConstraint("methode IN ('qcm','criteres_llm','elements_attendus')",
                           name=op.f("ck_evaluation_reponse_methode")),
        sa.ForeignKeyConstraint(["evaluation_id"], ["evaluation_entretien.id"],
                                name=op.f("fk_evaluation_reponse_evaluation_id_evaluation_entretien"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reponse_id"], ["reponse_entretien.id"],
                                name=op.f("fk_evaluation_reponse_reponse_id_reponse_entretien"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluation_reponse")),
        sa.UniqueConstraint("reponse_id", name=op.f("uq_evaluation_reponse_reponse_id")),
    )
    op.create_index(op.f("ix_evaluation_reponse_evaluation_id"), "evaluation_reponse", ["evaluation_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_evaluation_reponse_evaluation_id"), table_name="evaluation_reponse")
    op.drop_table("evaluation_reponse")
    op.drop_table("evaluation_entretien")