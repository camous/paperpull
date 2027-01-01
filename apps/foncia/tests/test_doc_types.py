"""Foncia's guard, host allowlist and document kinds.
Invented values only, never a real account's."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import storage  # binds this provider's AppSpec
import foncia_docs as app_mod
import foncia_site as site
from paperpull_core import doc_types

APP = Path(__file__).resolve().parents[1]


def test_the_folders_and_categories_are_what_the_index_expects():
    assert storage.SPEC.provider == "Foncia"
    assert storage.SPEC.countries == ("FR",)
    assert [f.name for f in storage.SPEC.folders
            if not f.name.startswith(("Backups", "Logs", "Diagnostics", "Manual"))] == \
        ["Releves de compte", "Appels de fonds", "Avis d echeance", "Decomptes de charges",
         "Assemblees generales", "Comptes rendus de gerance", "Documents fiscaux", "Factures",
         "Baux et etats des lieux", "Contrats et mandats", "Immeuble et copropriete",
         "Travaux et sinistres", "Autres documents"]
    assert set(storage.SPEC.routes) == set(storage.ALL_CATEGORIES)
    # Every MyFoncia category goes to a kind this app files by.
    assert set(storage.FONCIA_KINDS.values()) <= set(storage.ALL_CATEGORIES)


def test_an_install_starts_with_every_kind_the_real_build_may_file():
    """An install keeps the document_types it was set up with, and a kind
    added to the template later reaches new installs only, so a tester who
    sets up this shell would never get one. Every kind is in from the
    first build, the template and the defaults alike."""
    every = storage.ALL_CATEGORIES + [storage.OTHER]
    template = json.loads((APP / "config.example.json").read_text(encoding="utf-8"))
    assert template["document_types"] == every
    assert storage.SPEC.config_defaults["document_types"] == every
    assert template["cdp_url"] == "http://127.0.0.1:9353"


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


def test_only_the_portal_its_sign_in_and_its_gateways_are_allowed():
    assert site.is_safe_url("https://my-foncia.fonciamillenium.net/")
    assert site.is_safe_url("https://my-foncia.fonciamillenium.net/documents")
    assert site.is_safe_url("https://login.my-foncia.fonciamillenium.net/oauth2/millenium/v1/authorize")
    assert site.is_safe_url("https://customer-portal-gateway.prod.fonciamillenium.net/graphql")
    assert site.is_safe_url("https://ms-gateway-customer-portal.prod.fonciamillenium.net/graphql")
    assert not site.is_safe_url("https://other.my-foncia.fonciamillenium.net/")    # no subdomains
    assert not site.is_safe_url("https://fonciamillenium.net/")
    assert not site.is_safe_url("https://fon-mil-prod-plato-prv.s3.eu-west-3.amazonaws.com/x")
    assert not site.is_safe_url("http://my-foncia.fonciamillenium.net/")          # not https
    assert not site.is_safe_url("https://fr.foncia.com/")                         # the public site
    assert not site.is_safe_url("https://myfoncia.fr/")                           # a redirect only
    assert not site.is_safe_url("https://my-foncia.fonciamillenium.net.example/")
    assert not site.is_safe_url("https://notmy-foncia.fonciamillenium.net/")
    assert not site.is_safe_url("https://my-foncia.fonciamillenium.net@evil.test/")
    assert not site.is_safe_url("https://my-foncia.fonciamillenium.net:8443/")


def test_the_sign_in_pages_look_signed_out_and_the_portal_does_not():
    class Page:
        def __init__(self, url):
            self.url = url

        def locator(self, selector):
            class _None:
                def count(self):
                    return 0
            return _None()
    assert site.looks_signed_out(Page("https://login.my-foncia.fonciamillenium.net/signin"))
    assert site.looks_signed_out(Page("https://my-foncia.fonciamillenium.net/login/callback"))
    assert not site.looks_signed_out(Page("https://my-foncia.fonciamillenium.net/"))
    assert not site.looks_signed_out(Page("https://my-foncia.fonciamillenium.net/account/x/documents"))


def test_the_sign_in_address_is_the_portal():
    assert site.URLS["login"] == "https://my-foncia.fonciamillenium.net/"
    assert site.is_safe_url(site.URLS["login"]) and site.is_safe_url(site.URLS["home"])


def test_the_document_key_tells_two_lots_apart():
    one = app_mod.Document(category="Fund Call", date="2026-04-01", title="Appel de fonds",
                           account="Bailleur-a1b", account_tag="t1", document_id="d1")
    two = app_mod.Document(category="Fund Call", date="2026-04-01", title="Appel de fonds",
                           account="Bailleur-c2d", account_tag="t2", document_id="d1")
    assert one.key != two.key
