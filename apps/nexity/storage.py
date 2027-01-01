"""What makes the Nexity app different. Everything else is paperpull_core.

This file holds Nexity's own facts, the folders it files into, how a
document routes to one, its CSV columns, and its config defaults.

To repair Nexity's *page* behavior, edit `nexity_site.py` instead.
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

# The kinds this app files by. A document's kind comes from its name or the
# section the owner space lists it under (nexity_site.kind_of), and each key
# of NEXITY_KINDS goes to one of these. The core knows "Tax Document". The
# folders carry French names, without accents.
MANAGEMENT = "Management Report"
RENT_NOTICE = "Rent Notice"
LEASE = "Lease"
DIAGNOSTIC = "Diagnostic"
TAX = "Tax Document"
OTHER = "Other Document"
ALL_CATEGORIES = [MANAGEMENT, RENT_NOTICE, LEASE, DIAGNOSTIC, TAX]

NEXITY_KINDS = {
    "management_report": MANAGEMENT,
    "rent_notice": RENT_NOTICE,
    "lease": LEASE,
    "diagnostic": DIAGNOSTIC,
    "tax": TAX,
}

SPEC = AppSpec(
    provider="Nexity",
    countries=("FR",),
    project_dir=Path(__file__).resolve().parent,
    kind=DOCUMENT,
    folders=[
        Folder("management_reports", "Comptes rendus de gerance", precreate=False),
        Folder("rent_notices", "Avis d echeance", precreate=False),
        Folder("leases", "Baux et etats des lieux", precreate=False),
        Folder("property_diagnostics", "Diagnostics immobiliers", precreate=False),
        Folder("tax_documents", "Documents fiscaux", precreate=False),
        Folder("other_documents", "Autres documents", precreate=False),
        *INFRASTRUCTURE_FOLDERS,
    ],
    routes={
        MANAGEMENT: "management_reports",
        RENT_NOTICE: "rent_notices",
        LEASE: "leases",
        DIAGNOSTIC: "property_diagnostics",
        TAX: "tax_documents",
    },
    default_route="other_documents",
    csv_files=[
        CsvSpec("document_index_csv", "Nexity Document Index.csv", DOCUMENT_INDEX_COLUMNS),
    ],
    config_defaults={
        "pilot_count": 5,
        # Which kinds a run downloads. A person who only wants some drops
        # the rest.
        "document_types": list(ALL_CATEGORIES) + [OTHER],
        # A PDF the core finds to be another listed document is never filed.
        "refuse_wrong_documents": True,
    },
    base_url="https://mon-espace-immo-particuliers.fr/",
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
