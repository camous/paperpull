"""What makes the Credit Agricole Professionnel app different. Everything else is paperpull_core.

This file holds Credit Agricole's own facts, the folders it files into, how a
document routes to one, its CSV columns, and its config defaults.

To repair Credit Agricole's *page* behavior, edit `creditagricole_site.py` instead.
"""
from __future__ import annotations

from pathlib import Path

from paperpull_core import storage as _core
from paperpull_core.spec import (AppSpec, CsvSpec, DOCUMENT, Folder,
                                 INFRASTRUCTURE_FOLDERS)

DOCUMENT_INDEX_COLUMNS = [
    "Account Holder",
    "Document Date", "Category", "Document Summary", "Document Title",
    "Period", "PDF Filename", "PDF Full Path", "PDF File Size",
    "PDF Page Count", "Source URL", "Classification Confidence",
    "Downloaded At", "Verified At", "Processing Status", "Notes",
]

# The kinds this app files by. A document's kind comes from the hub's own
# type and category (creditagricole_site.kind_of), and each key of CA_KINDS
# goes to one of these. The core knows "Statement" and "Tax Document". The
# folders carry French names, without accents.
STATEMENT = "Statement"
SECURITIES = "Securities Statement"
FEES = "Fee Statement"
TAX = "Tax Document"
CERTIFICATE = "Certificate"
CONTRACT = "Contract"
OTHER = "Other Document"
ALL_CATEGORIES = [STATEMENT, SECURITIES, FEES, TAX, CERTIFICATE, CONTRACT]

CA_KINDS = {
    "statement": STATEMENT,
    "securities": SECURITIES,
    "fees": FEES,
    "tax": TAX,
    "certificate": CERTIFICATE,
    "contract": CONTRACT,
}

SPEC = AppSpec(
    provider="Credit Agricole Professionnel",
    countries=("FR",),
    project_dir=Path(__file__).resolve().parent,
    kind=DOCUMENT,
    folders=[
        Folder("statements", "Releves de compte", precreate=False),
        Folder("securities_statements", "Releves titres et epargne", precreate=False),
        Folder("fee_statements", "Factures et frais", precreate=False),
        Folder("tax_documents", "Documents fiscaux", precreate=False),
        Folder("certificates", "Attestations", precreate=False),
        Folder("contracts", "Contrats et conditions", precreate=False),
        Folder("other_documents", "Autres documents", precreate=False),
        *INFRASTRUCTURE_FOLDERS,
    ],
    routes={
        STATEMENT: "statements",
        SECURITIES: "securities_statements",
        FEES: "fee_statements",
        TAX: "tax_documents",
        CERTIFICATE: "certificates",
        CONTRACT: "contracts",
    },
    default_route="other_documents",
    csv_files=[
        # The name it had before the app was called Professionnel, so an
        # existing index carries on.
        CsvSpec("document_index_csv", "Credit Agricole Document Index.csv", DOCUMENT_INDEX_COLUMNS),
    ],
    config_defaults={
        "pilot_count": 5,
        # The regional bank, the first part of every address.
        "caisse": "ca-paris",
        # The sign-in's professional space. Its Banque Privee space is the
        # creditagricolebp app's.
        "espace": "professionnel",
        # Which kinds a run downloads. A person who only wants some drops
        # the rest.
        "document_types": list(ALL_CATEGORIES) + [OTHER],
        # A PDF the core finds to be another listed document is never filed.
        "refuse_wrong_documents": True,
    },
    base_url="https://espace-client.credit-agricole.fr/ca-paris/professionnel",
    rules_filename="document_rules.json",
)

_core.bind(SPEC)

PROJECT_DIR = SPEC.project_dir

# The shared API, re-exported so the orchestrator's imports read as they always did.
from paperpull_core.storage import (  # noqa: E402  (must follow bind)
    CsvFile, JsonStore, Paths, atomic_write_json, atomic_write_text,
    backup_file, build_pdf_filename, ensure_owner, load_config, now_iso,
    sanitize_component, set_filename_owner, title_case, unique_path,
)
