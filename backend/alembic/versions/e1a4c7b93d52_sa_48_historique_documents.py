"""SA-48 historique des documents et tâches de synchronisation automatiques

Revision ID: e1a4c7b93d52
Revises: d8e2b6f40a46
Create Date: 2026-12-07 11:00:00

Crée la table `historique_document` (journal de chaque ajout, modification et
suppression d'un document ou d'une version) et les triggers PostgreSQL qui
l'alimentent. Les mêmes triggers créent la tâche de synchronisation
(`tache_synchronisation`) quand le changement concerne un document publié :
la prise en compte par la synchronisation vectorielle ne dépend donc plus du
code Python appelant, même pour une modification faite directement en SQL.
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'e1a4c7b93d52'
down_revision: Union[str, Sequence[str], None] = 'd8e2b6f40a46'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SQL_TABLE = """
CREATE TABLE historique_document (
    id BIGSERIAL PRIMARY KEY,
    document_id INTEGER NOT NULL,
    version_id INTEGER,
    objet VARCHAR(20) NOT NULL,
    type_operation VARCHAR(20) NOT NULL,
    utilisateur_id INTEGER REFERENCES utilisateur(id) ON DELETE SET NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    tache_id INTEGER REFERENCES tache_synchronisation(id) ON DELETE SET NULL,
    date_changement TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_historique_document_objet CHECK (objet IN ('document', 'version')),
    CONSTRAINT ck_historique_document_type_operation
        CHECK (type_operation IN ('ajout', 'modification', 'suppression'))
);
"""
# Pas de clé étrangère sur document_id / version_id : l'historique survit à la suppression définitive.
SQL_INDEX = [
    "CREATE INDEX ix_historique_document_document ON historique_document (document_id, date_changement DESC)",
    "CREATE INDEX ix_historique_document_tache ON historique_document (tache_id)",
]

# Crée (ou retrouve) la tâche de synchronisation en attente : pas de doublon tant que la
# précédente n'est pas traitée.
SQL_FONCTION_TACHE = """
CREATE FUNCTION sa48_creer_tache(p_document_id INTEGER, p_version_id INTEGER, p_operation TEXT)
RETURNS INTEGER AS $$
DECLARE
    v_id INTEGER;
BEGIN
    SELECT id INTO v_id FROM tache_synchronisation
     WHERE document_id = p_document_id
       AND type_operation = p_operation
       AND statut = 'en_attente'
       AND version_id IS NOT DISTINCT FROM p_version_id
     ORDER BY id LIMIT 1;
    IF v_id IS NULL THEN
        INSERT INTO tache_synchronisation (document_id, version_id, type_operation)
        VALUES (p_document_id, p_version_id, p_operation)
        RETURNING id INTO v_id;
    END IF;
    RETURN v_id;
END;
$$ LANGUAGE plpgsql;
"""

SQL_FONCTION_DOCUMENT = """
CREATE FUNCTION sa48_journal_document() RETURNS trigger AS $$
DECLARE
    v_user INTEGER := NULLIF(current_setting('app.utilisateur_id', true), '')::integer;
    v_champs JSONB := '{}'::jsonb;
    v_operation TEXT;
    v_version INTEGER;
    v_tache INTEGER;
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO historique_document (document_id, objet, type_operation, utilisateur_id, details)
        VALUES (NEW.id, 'document', 'ajout', v_user, jsonb_build_object(
            'titre', NEW.titre, 'type_document', NEW.type_document,
            'statut_publication', NEW.statut_publication));
        RETURN NEW;
    END IF;

    IF TG_OP = 'DELETE' THEN
        INSERT INTO historique_document (document_id, objet, type_operation, utilisateur_id, details)
        VALUES (OLD.id, 'document', 'suppression', v_user, jsonb_build_object(
            'titre', OLD.titre, 'statut_publication', OLD.statut_publication));
        RETURN OLD;
    END IF;

    -- UPDATE : on ne garde que les champs réellement modifiés (date_maj seule ne compte pas)
    IF NEW.titre IS DISTINCT FROM OLD.titre THEN
        v_champs := v_champs || jsonb_build_object('titre', jsonb_build_object('avant', OLD.titre, 'apres', NEW.titre));
    END IF;
    IF NEW.type_document IS DISTINCT FROM OLD.type_document THEN
        v_champs := v_champs || jsonb_build_object('type_document',
            jsonb_build_object('avant', OLD.type_document, 'apres', NEW.type_document));
    END IF;
    IF NEW.formation_id IS DISTINCT FROM OLD.formation_id THEN
        v_champs := v_champs || jsonb_build_object('formation_id',
            jsonb_build_object('avant', OLD.formation_id, 'apres', NEW.formation_id));
    END IF;
    IF NEW.langue IS DISTINCT FROM OLD.langue THEN
        v_champs := v_champs || jsonb_build_object('langue', jsonb_build_object('avant', OLD.langue, 'apres', NEW.langue));
    END IF;
    IF NEW.statut IS DISTINCT FROM OLD.statut THEN
        v_champs := v_champs || jsonb_build_object('statut', jsonb_build_object('avant', OLD.statut, 'apres', NEW.statut));
    END IF;
    IF NEW.statut_publication IS DISTINCT FROM OLD.statut_publication THEN
        v_champs := v_champs || jsonb_build_object('statut_publication',
            jsonb_build_object('avant', OLD.statut_publication, 'apres', NEW.statut_publication));
    END IF;

    IF v_champs = '{}'::jsonb THEN
        RETURN NEW;
    END IF;

    IF NEW.statut_publication = 'publie' AND OLD.statut_publication <> 'publie' THEN
        -- publication : le RAG doit ajouter la version courante
        v_operation := 'ajout';
        SELECT id INTO v_version FROM version_document WHERE document_id = NEW.id AND est_courante;
        v_tache := sa48_creer_tache(NEW.id, v_version, 'ajout');
    ELSIF OLD.statut_publication = 'publie' AND NEW.statut_publication <> 'publie' THEN
        -- retrait : le RAG doit supprimer les passages du document
        v_operation := 'suppression';
        v_tache := sa48_creer_tache(NEW.id, NULL, 'suppression');
    ELSE
        v_operation := 'modification';
        IF NEW.statut_publication = 'publie' THEN
            v_tache := sa48_creer_tache(NEW.id, NULL, 'modification');
        END IF;
    END IF;

    INSERT INTO historique_document (document_id, objet, type_operation, utilisateur_id, details, tache_id)
    VALUES (NEW.id, 'document', v_operation, v_user, jsonb_build_object('champs', v_champs), v_tache);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

SQL_FONCTION_VERSION = """
CREATE FUNCTION sa48_journal_version() RETURNS trigger AS $$
DECLARE
    v_user INTEGER := COALESCE(NEW.importee_par_id,
                               NULLIF(current_setting('app.utilisateur_id', true), '')::integer);
    v_tache INTEGER;
BEGIN
    -- nouvelle version courante d'un document publié : le RAG doit la réindexer
    IF NEW.est_courante AND EXISTS (
        SELECT 1 FROM document WHERE id = NEW.document_id AND statut_publication = 'publie'
    ) THEN
        v_tache := sa48_creer_tache(NEW.document_id, NEW.id, 'modification');
    END IF;

    INSERT INTO historique_document
        (document_id, version_id, objet, type_operation, utilisateur_id, details, tache_id)
    VALUES (NEW.document_id, NEW.id, 'version', 'ajout', v_user, jsonb_build_object(
        'numero_version', NEW.numero_version, 'nom_fichier', NEW.nom_fichier,
        'format', NEW.format, 'taille_octets', NEW.taille_octets,
        'empreinte', NEW.empreinte, 'commentaire', NEW.commentaire), v_tache);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

SQL_TRIGGERS = """
CREATE TRIGGER trg_sa48_document
    AFTER INSERT OR UPDATE OR DELETE ON document
    FOR EACH ROW EXECUTE FUNCTION sa48_journal_document();
CREATE TRIGGER trg_sa48_version
    AFTER INSERT ON version_document
    FOR EACH ROW EXECUTE FUNCTION sa48_journal_version();
"""

SQL_SUPPRESSION = """
DROP TRIGGER IF EXISTS trg_sa48_version ON version_document;
DROP TRIGGER IF EXISTS trg_sa48_document ON document;
DROP FUNCTION IF EXISTS sa48_journal_version();
DROP FUNCTION IF EXISTS sa48_journal_document();
DROP FUNCTION IF EXISTS sa48_creer_tache(INTEGER, INTEGER, TEXT);
DROP TABLE IF EXISTS historique_document;
"""


def upgrade() -> None:
    """Crée le journal et les triggers (une instruction par appel : plus sûr avec psycopg)."""
    op.execute(SQL_TABLE)
    for instruction in SQL_INDEX:
        op.execute(instruction)
    op.execute(SQL_FONCTION_TACHE)
    op.execute(SQL_FONCTION_DOCUMENT)
    op.execute(SQL_FONCTION_VERSION)
    for instruction in SQL_TRIGGERS.strip().split(";\n"):
        if instruction.strip():
            op.execute(instruction.strip().rstrip(";"))


def downgrade() -> None:
    """Supprime les triggers, les fonctions et le journal."""
    for instruction in SQL_SUPPRESSION.strip().split(";\n"):
        if instruction.strip():
            op.execute(instruction.strip().rstrip(";"))
