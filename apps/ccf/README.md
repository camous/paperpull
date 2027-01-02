# CCF document downloader

Downloads your own documents from **CCF** (Crédit Commercial de France):
the bank's document safe (mabanque.ccf.fr, "Mes documents à disposition")
and its broker's documents (bourse.ccf.fr): account and savings statements,
IFU and other tax documents, fee statements, contracts and advice
documents, letters, and for each securities account the avis d'opéré,
coupons, portfolio valuations and statements. Read-only, delete-safe, and
part of [PaperPull](../../README.md).

Tested on bank accounts and a PEA.

## How it works

You sign in to the bank yourself, in a browser window of its own. The run
opens **Bourse** itself, as the bank's Bourse menu does: it asks the bank
for a one-time cypher and opens `bourse.ccf.fr/receiver` with it in a tab
beside the bank's. Each site keeps its session
in its own tab, so the app asks each list and file from inside the tab that
holds it, with the site's own token, and only the JSON or the file comes
back. Nothing on the page is clicked.

- **Bank**: `api.ccf.fr/documentapi`, statements (`RELEVE`) and contracts
  (`CONTRAT`), one list per year from the oldest document.
- **Broker**: `api-bourse.ccf.fr/web-backend/api`, every document type of
  each securities account.
- When Bourse cannot be opened that way, the bank's documents are still
  fetched and the run says to open Bourse from the bank's menu.
- **Folders**: `Releves de compte`, `Releves titres et portefeuille`,
  `Avis d opere et operations sur titres`, `Frais`, `Documents fiscaux`,
  `Contrats et conseil`, `Courriers` and `Autres documents`
  (`ccf_site.kind_of`, `ccf_site.BOURSE_TYPES`).
- **File names** are the listed day, the type and the account,
  `2026-11-17 CCF Avis D'opéré PEA.pdf`. An account's number is never kept.

## Commands

```
paperpull ccf setup
paperpull ccf login      sign in to the bank yourself, leave the window open
paperpull ccf discover   list every document, download nothing
paperpull ccf pilot      download the newest few
paperpull ccf all        download everything in scope
paperpull ccf resume     carry on after a run that stopped
paperpull ccf diagnose   counts, download nothing
```

## Safety

The bank and the broker can pay, transfer, add a payee, place an order,
answer a corporate action and change settings. This app GETs the lists and
each document's PDF, and opens nothing but the bank's document safe and
Bourse's receiver, with the cypher the bank's own Bourse menu uses. It
presses nothing, types nothing and submits nothing.

## Tests

```
python -m pytest tests -q
```
