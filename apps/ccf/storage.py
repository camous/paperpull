"""What makes the CCF app different. Everything else is paperpull_core.

This file holds CCF's own facts, the folders it files into, how a
document routes to one, its CSV columns, and its config defaults.

To repair CCF's *page* behavior, edit `ccf_site.py` instead.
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

# The kinds this app files by. A safe document's kind comes from its type,
# a broker document's from its type code (ccf_site.kind_of, BOURSE_TYPES),
# and each key of CCF_KINDS goes to one of these. The core knows "Statement"
# and "Tax Document". The folders carry French names, without accents.
STATEMENT = "Statement"
SECURITIES = "Securities Statement"
TRADE = "Trade Notice"
FEES = "Fee Statement"
TAX = "Tax Document"
CONTRACT = "Contract"
LETTER = "Letter"
OTHER = "Other Document"
ALL_CATEGORIES = [STATEMENT, SECURITIES, TRADE, FEES, TAX, CONTRACT, LETTER]

CCF_KINDS = {
    "statement": STATEMENT,
    "securities": SECURITIES,
    "trade": TRADE,
    "fees": FEES,
    "tax": TAX,
    "contract": CONTRACT,
    "letter": LETTER,
}

SPEC = AppSpec(
    provider="CCF",
    countries=("FR",),
    project_dir=Path(__file__).resolve().parent,
    kind=DOCUMENT,
    folders=[
        Folder("statements", "Releves de compte", precreate=False),
        Folder("securities", "Releves titres et portefeuille", precreate=False),
        Folder("trades", "Avis d opere et operations sur titres", precreate=False),
        Folder("fees", "Frais", precreate=False),
        Folder("tax_documents", "Documents fiscaux", precreate=False),
        Folder("contracts", "Contrats et conseil", precreate=False),
        Folder("letters", "Courriers", precreate=False),
        Folder("other_documents", "Autres documents", precreate=False),
        *INFRASTRUCTURE_FOLDERS,
    ],
    routes={
        STATEMENT: "statements",
        SECURITIES: "securities",
        TRADE: "trades",
        FEES: "fees",
        TAX: "tax_documents",
        CONTRACT: "contracts",
        LETTER: "letters",
    },
    default_route="other_documents",
    csv_files=[
        CsvSpec("document_index_csv", "CCF Document Index.csv", DOCUMENT_INDEX_COLUMNS),
    ],
    config_defaults={
        "pilot_count": 5,
        # Which kinds a run downloads. A person who only wants some drops
        # the rest.
        "document_types": list(ALL_CATEGORIES) + [OTHER],
        # A PDF the core finds to be another listed document is never filed.
        "refuse_wrong_documents": True,
    },
    base_url="https://mabanque.ccf.fr/",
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
