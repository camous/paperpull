# Mon Compte Immo document downloader

Downloads your own documents from **Mon Compte Immo** (www.moncompte.immo),
the client portal many French property managers share, Gest & Loc among
them: comptes rendus de gestion, owner's payment letters, leases and
inventories, invoices, insurance certificates and letters. Read-only,
delete-safe, and part of [PaperPull](../../README.md).

Tested on an owner's management mandate at Gest & Loc.

## How it works

You sign in yourself (e-mail and password), in a browser window of its own.
The app then asks the portal, through that browser and with its cookies,
for the documents page, reads every row of its table, and asks for each
document's PDF (`/Home/GetDoc/{id}`). Nothing on the page is clicked, and
nothing runs inside it.

- **Folders**: `Comptes rendus de gestion`, `Acomptes proprietaire`,
  `Avis d echeance et quittances`, `Charges et regularisations`,
  `Baux et etats des lieux`, `Factures`, `Assurances`, `Documents fiscaux`,
  `Courriers`, `Immeuble et copropriete` and `Autres documents`. A
  document's kind comes from the type its row gives, then its name
  (`moncompteimmo_site.kind_of`).
- **File names** are the date its row gives and its name,
  `2026-11-30 Mon Compte Immo CRG Du 30-11-2026.pdf`.
- **One mandate per sign-in** has been seen. A sign-in with several would
  show as one list, which has not been tried.

## Commands

```
paperpull moncompteimmo setup
paperpull moncompteimmo login      sign in yourself, leave the window open
paperpull moncompteimmo discover   list every document, download nothing
paperpull moncompteimmo pilot      download the newest few
paperpull moncompteimmo all        download everything in scope
paperpull moncompteimmo resume     carry on after a run that stopped
paperpull moncompteimmo diagnose   counts, download nothing
```

## Safety

The portal can pay, set up a direct debit, change bank details and the
profile, and write to the agency. This app GETs the documents page and each
document's PDF, and opens nothing but the documents page. It presses
nothing, types nothing and submits nothing. Every address it asks is on
`www.moncompte.immo`.

## Tests

```
python -m pytest tests -q
```
