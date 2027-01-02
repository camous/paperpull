"""What makes the Foncia app different. Everything else is paperpull_core.

This file holds Foncia's own facts, the folders it files into, how a
document routes to one, its CSV columns, and its config defaults.

To repair Foncia's *page* behavior, edit `foncia_site.py` instead.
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

# The kinds this app files by. MyFoncia sorts documents into its own
# categories (FONCIA_KINDS's keys), and each goes to one of these. The core
# knows "Statement" and "Tax Document". The folders carry French names,
# without accents.
STATEMENT = "Statement"
FUND_CALL = "Fund Call"
RENT_NOTICE = "Rent Notice"
CHARGES = "Charges Statement"
ASSEMBLY = "General Assembly"
MANAGEMENT = "Management Report"
TAX = "Tax Document"
INVOICE = "Invoice"
LEASE = "Lease"
CONTRACT = "Contract"
BUILDING = "Building Document"
WORKS = "Works"
OTHER = "Other Document"
ALL_CATEGORIES = [STATEMENT, FUND_CALL, RENT_NOTICE, CHARGES, ASSEMBLY, MANAGEMENT, TAX,
                  INVOICE, LEASE, CONTRACT, BUILDING, WORKS]

# MyFoncia's own category keys, as its documents pages and its API name
# them. A key not here is an Other Document.
FONCIA_KINDS = {
    "accountSituation": STATEMENT,
    "tenantStatementOfAccount": STATEMENT,
    "provisionCalls": FUND_CALL,
    "dueNotice": RENT_NOTICE,
    "expensesRepartition": CHARGES,
    "statementGeneralExpenses": CHARGES,
    "propertyExpenseStatement": CHARGES,
    "propertyAccountingDistribution": CHARGES,
    "propertyRepairExpenseStatement": CHARGES,
    "propertyRepairAccountingDistribution": CHARGES,
    "regularization_Rental_Management": CHARGES,
    "lessorCoOwnershipDocuments": CHARGES,
    "generalAssembly": ASSEMBLY,
    "period_generalAssembly": ASSEMBLY,
    "councilMeetingReport": ASSEMBLY,
    "operatingLeaseReport": MANAGEMENT,
    "endOfRentalManagement": MANAGEMENT,
    "landIncomes": TAX,
    "landlordPropertyTaxes": TAX,
    "household_waste_tax": TAX,
    "invoices": INVOICE,
    "propertyAccountingInvoices": INVOICE,
    "propertyRepairAccountingInvoices": INVOICE,
    "leases": LEASE,
    "residentialRentalInspection": LEASE,
    "rentReview": LEASE,
    "deposit": LEASE,
    "contract": CONTRACT,
    "trusteeContract": CONTRACT,
    "signedManagementMandate": CONTRACT,
    "mandate": CONTRACT,
    "mandateDebit": CONTRACT,
    "insurance": CONTRACT,
    "RCPSettlement": BUILDING,
    "maintenanceBook": BUILDING,
    "coOwnershipIdentificationNumber": BUILDING,
    "coOwnershipTransfer": BUILDING,
    "administrativeDecisions": BUILDING,
    "diagnosesGl": BUILDING,
    "diagnosesTech": BUILDING,
    "boiler_certificate": BUILDING,
    "repair": WORKS,
    "missionPropertyRepair": WORKS,
    "serviceOrder": WORKS,
    "sinister": WORKS,
    "reportVisit": WORKS,
    "litigation": WORKS,
}

SPEC = AppSpec(
    provider="Foncia",
    countries=("FR",),
    project_dir=Path(__file__).resolve().parent,
    kind=DOCUMENT,
    folders=[
        # Each kind belongs to one profile, co-owner, landlord or tenant, so
        # a folder is made only when a document lands in it.
        Folder("statements", "Releves de compte", precreate=False),
        Folder("fund_calls", "Appels de fonds", precreate=False),
        Folder("rent_notices", "Avis d echeance", precreate=False),
        Folder("charges_statements", "Decomptes de charges", precreate=False),
        Folder("general_assemblies", "Assemblees generales", precreate=False),
        Folder("management_reports", "Comptes rendus de gerance", precreate=False),
        Folder("tax_documents", "Documents fiscaux", precreate=False),
        Folder("invoices", "Factures", precreate=False),
        Folder("leases", "Baux et etats des lieux", precreate=False),
        Folder("contracts", "Contrats et mandats", precreate=False),
        Folder("building_documents", "Immeuble et copropriete", precreate=False),
        Folder("works", "Travaux et sinistres", precreate=False),
        Folder("other_documents", "Autres documents", precreate=False),
        *INFRASTRUCTURE_FOLDERS,
    ],
    routes={
        STATEMENT: "statements",
        FUND_CALL: "fund_calls",
        RENT_NOTICE: "rent_notices",
        CHARGES: "charges_statements",
        ASSEMBLY: "general_assemblies",
        MANAGEMENT: "management_reports",
        TAX: "tax_documents",
        INVOICE: "invoices",
        LEASE: "leases",
        CONTRACT: "contracts",
        BUILDING: "building_documents",
        WORKS: "works",
    },
    default_route="other_documents",
    csv_files=[
        CsvSpec("document_index_csv", "Foncia Document Index.csv", DOCUMENT_INDEX_COLUMNS),
    ],
    config_defaults={
        "pilot_count": 5,
        # Which kinds a run downloads. A person who only wants some drops
        # the rest.
        "document_types": list(ALL_CATEGORIES) + [OTHER],
        # A PDF the core finds to be another listed document is never filed.
        "refuse_wrong_documents": True,
    },
    base_url="https://my-foncia.fonciamillenium.net/",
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
