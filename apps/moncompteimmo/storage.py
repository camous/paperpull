"""What makes the Mon Compte Immo app different. Everything else is paperpull_core.

This file holds Mon Compte Immo's own facts, the folders it files into, how a
document routes to one, its CSV columns, and its config defaults.

To repair Mon Compte Immo's *page* behavior, edit `moncompteimmo_site.py` instead.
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

# The kinds this app files by. A document's kind comes from the type its
# row gives, then its name (moncompteimmo_site.kind_of), and each key of
# MCI_KINDS goes to one of these. The core knows "Tax Document". The folders
# carry French names, without accents.
MANAGEMENT = "Management Report"
OWNER_PAYMENT = "Owner Payment"
RENT_NOTICE = "Rent Notice"
CHARGES = "Charges Statement"
LEASE = "Lease"
INVOICE = "Invoice"
INSURANCE = "Insurance"
TAX = "Tax Document"
LETTER = "Letter"
BUILDING = "Building Document"
OTHER = "Other Document"
ALL_CATEGORIES = [MANAGEMENT, OWNER_PAYMENT, RENT_NOTICE, CHARGES, LEASE, INVOICE,
                  INSURANCE, TAX, LETTER, BUILDING]

MCI_KINDS = {
    "management_report": MANAGEMENT,
    "owner_payment": OWNER_PAYMENT,
    "rent_notice": RENT_NOTICE,
    "charges": CHARGES,
    "lease": LEASE,
    "invoice": INVOICE,
    "insurance": INSURANCE,
    "tax": TAX,
    "letter": LETTER,
    "building": BUILDING,
}

SPEC = AppSpec(
    provider="Mon Compte Immo",
    countries=("FR",),
    project_dir=Path(__file__).resolve().parent,
    kind=DOCUMENT,
    folders=[
        Folder("management_reports", "Comptes rendus de gestion", precreate=False),
        Folder("owner_payments", "Acomptes proprietaire", precreate=False),
        Folder("rent_notices", "Avis d echeance et quittances", precreate=False),
        Folder("charges", "Charges et regularisations", precreate=False),
        Folder("leases", "Baux et etats des lieux", precreate=False),
        Folder("invoices", "Factures", precreate=False),
        Folder("insurance", "Assurances", precreate=False),
        Folder("tax_documents", "Documents fiscaux", precreate=False),
        Folder("letters", "Courriers", precreate=False),
        Folder("building", "Immeuble et copropriete", precreate=False),
        Folder("other_documents", "Autres documents", precreate=False),
        *INFRASTRUCTURE_FOLDERS,
    ],
    routes={
        MANAGEMENT: "management_reports",
        OWNER_PAYMENT: "owner_payments",
        RENT_NOTICE: "rent_notices",
        CHARGES: "charges",
        LEASE: "leases",
        INVOICE: "invoices",
        INSURANCE: "insurance",
        TAX: "tax_documents",
        LETTER: "letters",
        BUILDING: "building",
    },
    default_route="other_documents",
    csv_files=[
        CsvSpec("document_index_csv", "Mon Compte Immo Document Index.csv", DOCUMENT_INDEX_COLUMNS),
    ],
    config_defaults={
        "pilot_count": 5,
        # Which kinds a run downloads. A person who only wants some drops
        # the rest.
        "document_types": list(ALL_CATEGORIES) + [OTHER],
        # A PDF the core finds to be another listed document is never filed.
        "refuse_wrong_documents": True,
    },
    base_url="https://www.moncompte.immo/",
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
