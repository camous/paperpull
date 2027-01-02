"""Nexity's guard, host allowlist and document kinds.
Invented values only, never a real account's."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import storage  # binds this provider's AppSpec
import nexity_docs as app_mod
import nexity_site as site
from paperpull_core import doc_types

APP = Path(__file__).resolve().parents[1]


def test_the_folders_and_categories_are_what_the_index_expects():
    assert storage.SPEC.provider == "Nexity"
    assert storage.SPEC.countries == ("FR",)
    assert [f.name for f in storage.SPEC.folders
            if not f.name.startswith(("Backups", "Logs", "Diagnostics", "Manual"))
            or f.name == "Diagnostics immobiliers"] == \
        ["Comptes rendus de gerance", "Avis d echeance", "Baux et etats des lieux",
         "Diagnostics immobiliers", "Documents fiscaux", "Autres documents"]
    assert set(storage.SPEC.routes) == set(storage.ALL_CATEGORIES)
    assert set(storage.NEXITY_KINDS.values()) <= set(storage.ALL_CATEGORIES)
    # Every kind the site layer can name is one this app files by.
    assert {k for k, _ in site.KIND_PATTERNS} == set(storage.NEXITY_KINDS)


def test_an_install_starts_with_every_kind_the_real_build_may_file():
    """An install keeps the document_types it was set up with, and a kind
    added to the template later reaches new installs only, so a tester who
    sets up this shell would never get one. Every kind is in from the
    first build, the template and the defaults alike."""
    every = storage.ALL_CATEGORIES + [storage.OTHER]
    template = json.loads((APP / "config.example.json").read_text(encoding="utf-8"))
    assert template["document_types"] == every
    assert storage.SPEC.config_defaults["document_types"] == every
    assert template["cdp_url"] == "http://127.0.0.1:9354"


@pytest.mark.parametrize("name", [
    # Paying and money
    "Payer", "Payer mon loyer", "Payer en ligne", "Paiement par carte", "Régler", "Régler mon solde",
    "Règlement en ligne", "Virement", "Mettre en place le prélèvement", "Prélèvement automatique",
    "Mandat SEPA", "Modifier mon RIB", "IBAN", "Coordonnées bancaires", "Carte bancaire",
    "Pay now", "Make a payment", "Transfer",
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
    "Ajouter un contrat", "Supprimer le contrat",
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


def test_only_the_portal_and_its_owner_space_are_allowed():
    assert site.is_safe_url("https://mon-espace-immo-particuliers.fr/")
    assert site.is_safe_url("https://mon-espace-immo-particuliers.fr/mes-biens/mandat-de-gestion/x")
    assert site.is_safe_url("https://epc.mon-espace-immo-particuliers.fr/PrivateZone/default.aspx")
    assert not site.is_safe_url("https://other.mon-espace-immo-particuliers.fr/")   # no subdomains
    assert not site.is_safe_url("https://document-ged.prd.evoriel.fr/std/PDF/x.pdf")
    assert not site.is_safe_url("http://mon-espace-immo-particuliers.fr/")          # not https
    assert not site.is_safe_url("https://www.nexity.fr/")
    assert not site.is_safe_url("https://mon-espace-immo-particuliers.fr.example/")
    assert not site.is_safe_url("https://mon-espace-immo-particuliers.fr@evil.test/")
    assert not site.is_safe_url("https://mon-espace-immo-particuliers.fr:8443/")


def test_the_sign_in_pages_look_signed_out_and_the_portal_does_not():
    class Page:
        def __init__(self, url, password=0):
            self.url, self.password = url, password

        def locator(self, selector):
            page = self

            class _Count:
                def count(self):
                    return page.password
            return _Count()
    assert site.looks_signed_out(Page("https://mon-espace-immo-particuliers.fr/", password=1))
    assert site.looks_signed_out(Page("https://mon-espace-immo-particuliers.fr/mot-de-passe-oublie"))
    assert not site.looks_signed_out(Page("https://mon-espace-immo-particuliers.fr/"))
    assert not site.looks_signed_out(Page("https://mon-espace-immo-particuliers.fr/mes-biens/x"))


def test_the_sign_in_address_is_the_portal():
    assert site.URLS["login"] == "https://mon-espace-immo-particuliers.fr/"
    assert site.is_safe_url(site.URLS["login"]) and site.is_safe_url(site.URLS["home"])


def test_the_document_key_tells_two_contracts_and_two_link_kinds_apart():
    def doc(tag, kind):
        return app_mod.Document(category="Rent Notice", date="2026-04-01", title="Avis",
                                account="Gestion-abc", account_tag=tag, document_id="d1",
                                link_kind=kind)
    assert len({doc("t1", "link").key, doc("t2", "link").key, doc("t1", "get").key}) == 3


@pytest.mark.parametrize("name,section,kind", [
    ("Compte-rendu de gérance du 20/10/2026", "Compte rendu de gérance", "management_report"),
    ("Avis d’échéance du 01/12/2026 au 31/12/2026", "Avis d'échéance", "rent_notice"),
    ("Bail du 14/09/2026", "Mes contrats de location", "lease"),
    ("Performance Energetique - Valide du 01/02/2025 au 01/02/2035", "Mes diagnostics", "diagnostic"),
    ("Constat amiante", "", "diagnostic"),
    ("Aide à la déclaration des revenus fonciers 2025", "", "tax"),
    ("Etat des lieux d'entrée", "", "lease"),
    ("Courrier", "", "other"),
])
def test_a_document_kind_comes_from_its_name_then_its_section(name, section, kind):
    assert site.kind_of(name, section) == kind


def test_the_date_is_the_first_real_day_a_name_gives():
    assert site.doc_date("Avis d’échéance du 01/12/2026 au 31/12/2026") == "2026-12-01"
    assert site.doc_date(site.clean_title("Bail du 14/09/2026")) == "2026-09-14"
    assert site.doc_date("Relevé du 31/02/2026 au 15/03/2026") == "2026-03-15"
    assert site.doc_date("Bail") == ""
