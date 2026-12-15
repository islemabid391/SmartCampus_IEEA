"""SA-75 : créneaux de rendez-vous et verrou anti double réservation."""
from alembic import op
import sqlalchemy as sa

revision = "b75d4f8a2c36"
down_revision = "a74c3e9b5d12"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "creneau_rendez_vous",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("responsable_id", sa.Integer(), nullable=False),
        sa.Column("debut", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fin", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lieu_ou_lien", sa.String(length=255), nullable=True),
        sa.Column("date_creation", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("fin > debut", name=op.f("ck_creneau_rendez_vous_fin_apres_debut")),
        sa.ForeignKeyConstraint(["responsable_id"], ["utilisateur.id"],
                                name=op.f("fk_creneau_rendez_vous_responsable_id_utilisateur"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_creneau_rendez_vous")),
        sa.UniqueConstraint("responsable_id", "debut", name=op.f("uq_creneau_rendez_vous_responsable_debut")),
    )
    op.create_index(op.f("ix_creneau_rendez_vous_responsable_id"), "creneau_rendez_vous", ["responsable_id"])
    op.create_index(op.f("ix_creneau_rendez_vous_debut"), "creneau_rendez_vous", ["debut"])

    op.add_column("rendez_vous", sa.Column("creneau_id", sa.Integer(), nullable=True))
    op.add_column("rendez_vous", sa.Column("date_creation", sa.DateTime(timezone=True),
                                           server_default=sa.func.now(), nullable=True))
    op.add_column("rendez_vous", sa.Column("date_modification", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(op.f("fk_rendez_vous_creneau_id_creneau_rendez_vous"), "rendez_vous",
                          "creneau_rendez_vous", ["creneau_id"], ["id"], ondelete="SET NULL")
    op.create_index("uq_rendez_vous_creneau_actif", "rendez_vous", ["creneau_id"], unique=True,
                    postgresql_where=sa.text("statut IN ('propose','confirme','realise')"))


def downgrade() -> None:
    op.drop_index("uq_rendez_vous_creneau_actif", table_name="rendez_vous")
    op.drop_constraint(op.f("fk_rendez_vous_creneau_id_creneau_rendez_vous"), "rendez_vous", type_="foreignkey")
    op.drop_column("rendez_vous", "date_modification")
    op.drop_column("rendez_vous", "date_creation")
    op.drop_column("rendez_vous", "creneau_id")
    op.drop_index(op.f("ix_creneau_rendez_vous_debut"), table_name="creneau_rendez_vous")
    op.drop_index(op.f("ix_creneau_rendez_vous_responsable_id"), table_name="creneau_rendez_vous")
    op.drop_table("creneau_rendez_vous")
