# Foncia (MyFoncia) document downloader

Downloads your own **MyFoncia documents** as PDFs, for your records: appels
de fonds, décomptes de charges, assemblées générales, comptes rendus de
gérance, avis de taxe foncière and revenus fonciers, factures, baux,
contrats, diagnostics and the rest. Every account of your sign-in is read,
co-owner (copropriétaire), landlord (bailleur) or tenant (locataire).
Read-only, delete-safe, and part of [PaperPull](../../README.md).

Tested on co-owner and landlord accounts.

## How it works

You sign in to MyFoncia yourself, in a browser window of its own. The app
then asks MyFoncia's own API, from inside that signed-in tab, for your
accounts, each account's document categories and each category's
documents, and for each PDF's download link. Nothing on the page is clicked.
The sign-in token and the download links stay inside the page, never in
PaperPull's files or logs.

- **Folders** follow MyFoncia's own categories: `Appels de fonds`,
  `Decomptes de charges`, `Assemblees generales`, `Comptes rendus de gerance`,
  `Documents fiscaux`, `Factures`, `Baux et etats des lieux`,
  `Contrats et mandats`, `Immeuble et copropriete`, `Travaux et sinistres`,
  `Releves de compte`, `Avis d echeance` and `Autres documents`.
  `storage.FONCIA_KINDS` says which category goes where.
- **File names** are the date the document was put online and its own file
  name on MyFoncia, `2026-10-06 Foncia Avis De Taxes Foncieres 2026.pdf`.
  That date is not always the one printed on the document. To tell your
  accounts apart in the name, use a naming pattern with `{account}`, which
  is the account's role and the end of its id, such as `Bailleur-73c`.
- **Only PDFs** are saved. A `.doc` or `.xlsx` on MyFoncia is counted and
  left out.
- MyFoncia's sign-in lasts a few minutes at a time. When it runs out
  during a run, the app opens the MyFoncia home page again in its tab,
  which renews it, and carries on.

## Commands

```
paperpull foncia setup
paperpull foncia login      sign in yourself, leave the window open
paperpull foncia discover   list every document, download nothing
paperpull foncia pilot      download the newest few
paperpull foncia all        download everything in scope
paperpull foncia resume     carry on after a run that stopped
paperpull foncia diagnose   counts and shapes, download nothing
```

## Safety

MyFoncia can pay rent and charges, set up a direct debit, change bank
details, vote and give a proxy for a general assembly, report an incident
and write to the agency. This app sends four read-only queries (accounts,
document categories, documents, a document's link) and downloads the files
they point to. It presses nothing, types nothing and submits nothing. Every
address it acts on is on `my-foncia.fonciamillenium.net`, its sign-in and
its two API gateways, and the PDFs come only from Foncia's own file store.

## Tests

```
python -m pytest tests -q
```
