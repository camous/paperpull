"""Credit Agricole's guard, host allowlist and document kinds.
Invented values only, never a real account's."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import storage  # binds this provider's AppSpec
import creditagricolebp_docs as app_mod
import creditagricolebp_site as site
from paperpull_core import doc_types

APP = Path(__file__).resolve().parents[1]


def test_the_folders_and_categories_are_what_the_index_expects():
    assert storage.SPEC.provider == "Credit Agricole Banque Privee"
    assert storage.SPEC.countries == ("FR",)
    assert [f.name for f in storage.SPEC.folders
            if not f.name.startswith(("Backups", "Logs", "Diagnostics", "Manual"))] == \
        ["Releves de compte", "Releves titres et epargne", "Factures et frais",
         "Documents fiscaux", "Attestations", "Contrats et conditions", "Autres documents"]
    assert set(storage.SPEC.routes) == set(storage.ALL_CATEGORIES)
    assert set(storage.CA_KINDS.values()) == set(storage.ALL_CATEGORIES)


def test_an_install_starts_with_every_kind_the_real_build_may_file():
    """An install keeps the document_types it was set up with, and a kind
    added to the template later reaches new installs only, so a tester who
    sets up this shell would never get one. Every kind is in from the
    first build, the template and the defaults alike."""
    every = storage.ALL_CATEGORIES + [storage.OTHER]
    template = json.loads((APP / "config.example.json").read_text(encoding="utf-8"))
    assert template["document_types"] == every
    assert storage.SPEC.config_defaults["document_types"] == every
    assert template["cdp_url"] == "http://127.0.0.1:9356"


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


def test_only_the_client_space_and_its_hub_are_allowed():
    assert site.is_safe_url("https://espace-client.credit-agricole.fr/ca-paris/professionnel")
    assert site.is_safe_url("https://hubdocumentaire.credit-agricole.fr/ca-paris/bff/api/hub/documents")
    assert not site.is_safe_url("https://www.credit-agricole.fr/ca-paris/professionnel.html")
    assert not site.is_safe_url("https://e-documents.credit-agricole.fr/ca-paris/fe/")
    assert not site.is_safe_url("https://credit-agricole.fr/")
    assert not site.is_safe_url("http://espace-client.credit-agricole.fr/")            # not https
    assert not site.is_safe_url("https://espace-client.credit-agricole.fr.example/")
    assert not site.is_safe_url("https://espace-client.credit-agricole.fr@evil.test/")
    assert not site.is_safe_url("https://espace-client.credit-agricole.fr:8443/")


def test_the_sign_in_pages_look_signed_out_and_the_space_does_not():
    class Page:
        def __init__(self, url, password=0):
            self.url, self.password = url, password

        def locator(self, selector):
            page = self

            class _Count:
                def count(self):
                    return page.password
            return _Count()
    base = "https://espace-client.credit-agricole.fr/ca-paris/professionnel"
    assert site.looks_signed_out(Page(base, password=1))
    assert site.looks_signed_out(Page(base + "/acceder-a-mes-comptes.html"))
    assert not site.looks_signed_out(Page(base + "/synthese"))
    assert not site.looks_signed_out(Page("https://www.example.test/", password=1))


def test_each_regional_bank_and_space_has_its_own_addresses():
    try:
        site.configure("ca-centrest", "banque-privee")
        assert site.DOCUMENTS == ("https://espace-client.credit-agricole.fr/ca-centrest/"
                                  "banque-privee/documents/mes-documents.html")
        assert site.HUB == "https://hubdocumentaire.credit-agricole.fr/ca-centrest/bff/api/hub"
        for caisse, espace in (("paris", "professionnel"), ("ca-paris/../x", "professionnel"),
                               ("ca-paris", "particulier")):
            with pytest.raises(ValueError):
                site.configure(caisse, espace)
    finally:
        site.configure("ca-paris", "banque-privee")
    assert site.URLS["login"] == "https://espace-client.credit-agricole.fr/ca-paris/banque-privee"


def test_the_document_key_tells_two_contracts_apart():
    def doc(tag):
        return app_mod.Document(category="Statement", date="2026-04-01", title="Relevé n°001",
                                account="CCOU-123", account_tag=tag, document_id="1")
    assert doc("t1").key != doc("t2").key


@pytest.mark.parametrize("category,doc_type,title,kind", [
    ("00008", "00004", "Relevé n°011 du 05/11/2026", "statement"),
    ("00009", "00004", "E-Relevés comptes TITRES (30/09/2026)", "securities"),
    ("00013", "00004", "E-Relevés de factures", "fees"),
    ("00009", "00006", "E-IFU - 2025(31/03/2026)", "tax"),
    ("00009", "00005", "Attestation", "certificate"),
    ("00009", "00014", "Contrat", "contract"),
    ("00000", "00016", "CG CONVENTION COMPTE REGLEMENTATION IPR - 01/01/2025", "contract"),
    ("00000", "00016", "Questionnaire ESG", "other"),
    ("00042", "00004", "Relevé", "statement"),
])
def test_a_kind_comes_from_the_hubs_type_then_its_category(category, doc_type, title, kind):
    assert site.kind_of(category, doc_type, title) == kind


def test_a_contract_is_named_by_its_kind_and_the_end_of_its_number():
    assert site.account_label("CCOU 12345678901 S.A.S. EXEMPLE") == "CCOU-901"
    assert site.account_label("LIV A 12345678 M EXEMPLE", "abcdef") == "LIV-678"
    assert site.account_label("Contrat sans numero", "abcdef") == "Contrat-abc"
    assert site.account_label("") == "Banque"


def test_the_date_is_the_first_real_day_a_name_gives_else_the_day_online():
    assert site.doc_date("Relevé n°011 du 05/11/2026", "2026-11-06") == "2026-11-05"
    assert site.doc_date("E-IFU - 2025(31/03/2026)", "2026-04-01") == "2026-03-31"
    assert site.doc_date("E-Relevés de factures", "2026-11-05T00:00:00") == "2026-11-05"
    assert site.doc_date("Relevé du 31/02/2026", "2026-03-01") == "2026-03-01"
    assert site.doc_date("Sans date", None) == ""


def test_a_statement_is_asked_for_by_the_name_the_hub_page_gives_it():
    raw = site.RawDoc("1", "k" * 10, "EDOC", "00008", "t", "CCOU-901", "statement", "2026-11-05",
                      "Relevé n°011 du 05-11-2026", "CCOU 12345678901 S.A.S. EXEMPLE")
    assert site._file_name(raw) == "Relevé n°011 du 05-11-2026_CCOU 12345678901 SAS EXEMPLE.pdf"
    other = site.RawDoc("2", "k" * 10, "EDOC", "00000", "t", "Banque", "other", "2026-01-01",
                        "Questionnaire ESG", "")
    assert site._file_name(other) == "Questionnaire ESG"
