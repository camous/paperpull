"""Mon Compte Immo's guard, host allowlist and document kinds.
Invented values only, never a real account's."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import storage  # binds this provider's AppSpec
import moncompteimmo_docs as app_mod
import moncompteimmo_site as site
from paperpull_core import doc_types

APP = Path(__file__).resolve().parents[1]


def test_the_folders_and_categories_are_what_the_index_expects():
    assert storage.SPEC.provider == "Mon Compte Immo"
    assert storage.SPEC.countries == ("FR",)
    assert [f.name for f in storage.SPEC.folders
            if not f.name.startswith(("Backups", "Logs", "Diagnostics", "Manual"))] == \
        ["Comptes rendus de gestion", "Acomptes proprietaire", "Avis d echeance et quittances",
         "Charges et regularisations", "Baux et etats des lieux", "Factures", "Assurances",
         "Documents fiscaux", "Courriers", "Immeuble et copropriete", "Autres documents"]
    assert set(storage.SPEC.routes) == set(storage.ALL_CATEGORIES)
    assert set(storage.MCI_KINDS.values()) == set(storage.ALL_CATEGORIES)
    # Every kind the site layer can name, besides building, is one of these.
    assert {k for k, _ in site.KIND_PATTERNS} | {"building"} == set(storage.MCI_KINDS)


def test_an_install_starts_with_every_kind_the_real_build_may_file():
    """An install keeps the document_types it was set up with, and a kind
    added to the template later reaches new installs only, so a tester who
    sets up this shell would never get one. Every kind is in from the
    first build, the template and the defaults alike."""
    every = storage.ALL_CATEGORIES + [storage.OTHER]
    template = json.loads((APP / "config.example.json").read_text(encoding="utf-8"))
    assert template["document_types"] == every
    assert storage.SPEC.config_defaults["document_types"] == every
    assert template["cdp_url"] == "http://127.0.0.1:9357"


@pytest.mark.parametrize("name", [
    # Paying and money
    "Payer", "Payer mon loyer", "Payer en ligne", "Paiement par carte", "Régler", "Régler mon solde",
    "Règlement en ligne", "Virement", "Mettre en place le prélèvement", "Prélèvement automatique",
    "Mandat SEPA", "Modifier mon RIB", "IBAN", "Coordonnées bancaires", "Carte bancaire",
    "Pay now", "Make a payment", "Transfer",
    # The bank
    "Ajouter un bénéficiaire", "Faire opposition", "Modifier mon plafond", "Commander un chéquier",
    "Passer un ordre de bourse", "Simuler un prêt", "Emprunter", "Retirer des favoris",
    "Ajouter aux favoris",
    # The assembly
    "Voter", "Vote par correspondance", "Votez", "Donner pouvoir", "Procuration", "Vote",
    # Requests, incidents, messages, notice
    "Faire une demande", "Nouvelle demande", "Déclarer un incident", "Signaler un problème",
    "Déclarer un sinistre", "Demande d'intervention", "Réclamation", "Contacter mon gestionnaire",
    "Envoyer un message", "Messagerie", "Écrire à mon agence", "Répondre", "Prendre rendez-vous",
    "Résilier mon bail", "Donner mon préavis", "Donner congé",
    # Uploading, signing, subscribing, selling, letting
    "Téléverser un document", "Joindre un fichier", "Importer", "Déposer un document",
    "Signer le document", "Signature électronique", "Souscrire une assurance",
    "Assurance loyers impayés", "Demander un devis", "Estimer mon bien", "Vendre mon bien",
    "Mettre en location", "Louer", "Nos offres", "Upload", "Sign",
    # How documents arrive
    "Dématérialisation", "Je consens à la convocation électronique",
    "Recevoir mes convocations par e-mail", "Opter pour l'envoi papier", "Adhérer à l'e-convocation",
    # The person's own data and settings
    "Mot de passe", "Mon profil", "Paramètres", "Préférences", "Notifications", "Alertes",
    "Adresse", "E-mail", "Téléphone", "Identifiant", "Modifier", "Changer", "Supprimer",
    "Annuler", "Ajouter", "Valider", "Confirmer", "Accepter", "Soumettre", "Enregistrer",
    "Créer", "Inviter", "Archiver", "Marquer comme lu", "Déconnexion", "Se déconnecter",
    "Settings", "Profile", "Password", "Edit", "Update", "Delete", "Cancel", "Submit",
    "Log out", "Sign out",
    "Télécharger | Payer",
])
def test_paying_voting_writing_and_changing_the_account_are_never_safe(name):
    assert not site.is_safe_control(name), name
    # Beside a document's own word, so only the blocklist can refuse it.
    assert not site.is_safe_control("Documents " + name), name


@pytest.mark.parametrize("name", [
    "Télécharger", "Télécharger le PDF", "PDF", "Documents", "Mes documents", "Voir", "Ouvrir",
    "Afficher", "Consulter", "Afficher plus", "Voir tout", "Charger plus",
    "Appel de fonds", "Appels de fonds", "Avis d'échéance", "Avis d’échéance", "Quittance",
    "Quittances de loyer", "Relevé de compte", "Relevés", "Décompte de charges",
    "Régularisation des charges", "Procès-verbal", "PV", "Convocation",
    "Compte rendu de gérance", "Comptes rendus", "Budget prévisionnel", "Annexes", "Bail",
    "État des lieux", "Bibliothèque", "Download", "View", "Open", "Show more",
    "Télécharger l'appel de fonds", "Voir le décompte de charges",
    "Attestation", "E-IFU", "Télécharger Relevé n°011 du 05/11/2026",
])
def test_reading_a_document_is_safe(name):
    assert site.is_safe_control(name), name


@pytest.mark.parametrize("name", ["Accueil", "Mon compte", "Mes biens", "Ma copropriété",
                                  "Aide", "Actualités", "Incidents", "Overview", "Help",
                                  "Voir mon bien", "Ouvrir le menu"])
def test_a_control_that_names_no_document_is_refused(name):
    """The allowlist, which refuses whatever names no document, however
    harmless it reads."""
    assert not site.is_safe_control(name)


def test_a_verb_stem_inside_another_word_is_not_a_refusal():
    assert site.is_safe_control("Credit statement")   # "edit" inside "Credit"
    assert site.is_safe_control("Appel de fonds")     # "fonds" is no money moving
    assert site.is_safe_control("Avis d'échéance")    # "avis" is no notice given


def test_only_the_portal_is_allowed():
    assert site.is_safe_url("https://www.moncompte.immo/Home/Documents")
    assert site.is_safe_url("https://www.moncompte.immo/Home/GetDoc/1")
    assert not site.is_safe_url("https://moncompte.immo/")
    assert not site.is_safe_url("https://other.moncompte.immo/")
    assert not site.is_safe_url("http://www.moncompte.immo/")                  # not https
    assert not site.is_safe_url("https://www.moncompte.immo.example/")
    assert not site.is_safe_url("https://www.moncompte.immo@evil.test/")
    assert not site.is_safe_url("https://www.moncompte.immo:8443/")
    assert not site.is_page_url("https://www.moncompte.immo/Login")
    assert site.is_page_url("https://www.moncompte.immo/Home/Synthese")


def test_the_sign_in_page_looks_signed_out_and_the_portal_does_not():
    class Page:
        def __init__(self, url, password=0):
            self.url, self.password = url, password

        def locator(self, selector):
            page = self

            class _Count:
                def count(self):
                    return page.password
            return _Count()
    assert site.looks_signed_out(Page("https://www.moncompte.immo/Login"))
    assert site.looks_signed_out(Page("https://www.moncompte.immo/", password=1))
    assert not site.looks_signed_out(Page("https://www.moncompte.immo/Home/Documents"))
    assert not site.looks_signed_out(Page("https://www.example.test/", password=1))


def test_the_document_key_is_its_id():
    def doc(doc_id):
        return app_mod.Document(category="Management Report", date="2026-04-30", title="CRG",
                                account="Mandat", account_tag="", document_id=doc_id)
    assert doc("1").key != doc("2").key


@pytest.mark.parametrize("doc_type,name,section,kind", [
    ("Compte Rendu de Gestion", "CRG du 30/11/2026", "PERSONAL", "management_report"),
    ("Acompte propriétaire", "Courrier information acompte", "PERSONAL", "owner_payment"),
    ("Courrier administratif", "Régularisation Taxe des Ordures Ménagères", "PERSONAL", "letter"),
    ("Etat des lieux", "Etat des lieux d'entrée", "PERSONAL", "lease"),
    ("Bail", "Bail", "PERSONAL", "lease"),
    ("Facture Gérance", "HONORAIRES LOCATION", "PERSONAL", "invoice"),
    ("Attestation assurance multirisque habitation", "PNO", "PERSONAL", "insurance"),
    ("Avis d'échéance", "Avis d'échéance de décembre", "PERSONAL", "rent_notice"),
    ("Décompte de charges", "Régularisation 2025", "PERSONAL", "charges"),
    ("Aide à la déclaration", "Revenus fonciers 2025", "PERSONAL", "tax"),
    ("Procès-verbal", "AG 2026", "BUILDING", "building"),
    ("Divers", "Note", "PERSONAL", "other"),
])
def test_a_kind_comes_from_the_rows_type_then_its_name(doc_type, name, section, kind):
    assert site.kind_of(doc_type, name, section) == kind


def test_the_date_is_the_rows_own():
    assert site.doc_date(" 30/11/2026 ") == "2026-11-30"
    assert site.doc_date("31/02/2026") == ""
    assert site.doc_date("2026-11-30") == ""
