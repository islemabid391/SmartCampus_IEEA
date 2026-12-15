"""SA-79 : sessions d'entretien et réponses du candidat (progression de l'entretien)

Revision ID: e7b3d9a1c264
Revises: d4a7c2e9b815
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e7b3d9a1c264"
down_revision = "d4a7c2e9b815"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "session_entretien",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("utilisateur_id", sa.Integer(), nullable=False),
        sa.Column("formation_id", sa.Integer(), nullable=False),
        sa.Column("preinscription_id", sa.Integer(), nullable=True),
        sa.Column("statut", sa.String(length=20), server_default="en_cours", nullable=False),
        sa.Column("nb_questions_prevues", sa.Integer(), nullable=False),
        sa.Column("date_debut", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("date_derniere_activite", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.Column("date_fin", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("statut IN ('en_cours','terminee','abandonnee')", name=op.f("ck_session_entretien_statut")),
        sa.CheckConstraint("nb_questions_prevues BETWEEN 1 AND 30",
                           name=op.f("ck_session_entretien_nb_questions_prevues")),
        sa.ForeignKeyConstraint(["formation_id"], ["formation.id"],
                                name=op.f("fk_session_entretien_formation_id_formation"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["preinscription_id"], ["preinscription.id"],
                                name=op.f("fk_session_entretien_preinscription_id_preinscription"),
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["utilisateur_id"], ["utilisateur.id"],
                                name=op.f("fk_session_entretien_utilisateur_id_utilisateur"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_session_entretien")),
    )
    op.create_index(op.f("ix_session_entretien_formation_id"), "session_entretien", ["formation_id"])
    op.create_index(op.f("ix_session_entretien_utilisateur_id"), "session_entretien", ["utilisateur_id"])
    op.create_index("uq_session_entretien_en_cours", "session_entretien", ["utilisateur_id", "formation_id"],
                    unique=True, postgresql_where=sa.text("statut = 'en_cours'"))

    op.create_table(
        "reponse_entretien",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("ordre", sa.Integer(), nullable=False),
        sa.Column("origine", sa.String(length=10), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=True),
        sa.Column("enonce", sa.Text(), nullable=False),
        sa.Column("type_question", sa.String(length=20), nullable=False),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("bonne_option", sa.Integer(), nullable=True),
        sa.Column("reponse_reference", sa.Text(), nullable=False),
        sa.Column("elements_attendus", postgresql.JSONB(astext_type=sa.Text()),
                  server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("competence", sa.String(length=100), nullable=False),
        sa.Column("difficulte", sa.String(length=10), nullable=False),
        sa.Column("points", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("reponse_texte", sa.Text(), nullable=True),
        sa.Column("reponse_option", sa.Integer(), nullable=True),
        sa.Column("date_pose", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("date_reponse", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("difficulte IN ('facile','moyen','difficile')", name=op.f("ck_reponse_entretien_difficulte")),
        sa.CheckConstraint("origine IN ('banque','generee')", name=op.f("ck_reponse_entretien_origine")),
        sa.CheckConstraint("type_question IN ('ouverte','choix_multiple')",
                           name=op.f("ck_reponse_entretien_type_question")),
        sa.ForeignKeyConstraint(["question_id"], ["question_entretien.id"],
                                name=op.f("fk_reponse_entretien_question_id_question_entretien"),
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["session_id"], ["session_entretien.id"],
                                name=op.f("fk_reponse_entretien_session_id_session_entretien"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reponse_entretien")),
        sa.UniqueConstraint("session_id", "ordre", name=op.f("uq_reponse_entretien_session_id")),
    )
    op.create_index(op.f("ix_reponse_entretien_session_id"), "reponse_entretien", ["session_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_reponse_entretien_session_id"), table_name="reponse_entretien")
    op.drop_table("reponse_entretien")
    op.drop_index("uq_session_entretien_en_cours", table_name="session_entretien",
                  postgresql_where=sa.text("statut = 'en_cours'"))
    op.drop_index(op.f("ix_session_entretien_utilisateur_id"), table_name="session_entretien")
    op.drop_index(op.f("ix_session_entretien_formation_id"), table_name="session_entretien")
    op.drop_table("session_entretien")