# Crédit Agricole Banque Privée document downloader

Downloads your own documents from the **Crédit Agricole** client space
(espace-client.credit-agricole.fr): account statements, invoice and
securities statements, IFU tax forms, certificates, contracts and general
conditions. Read-only, delete-safe, and part of [PaperPull](../../README.md).

Tested at Crédit Agricole Paris, on a sign-in with a professional space
and a Banque Privée space.

## How it works

You sign in yourself, in a browser window of its own (customer ID, keypad
code, SécuriPass). The app opens the "Mes documents" page in that browser,
which signs the document hub in, then asks the hub for its list and each
PDF through the browser, with its cookies. Nothing on the page is clicked,
and nothing runs inside it.

- **Spaces**: one sign-in can hold a professional space and a Banque Privée
  space, and the hub lists the documents of the one that is active. This
  app reads the Banque Privée one, and `creditagricole` the professional
  one. Each checks the active space before each list and stops if it is
  the other one. Neither switches it: you do, in the window.
- **Regional bank**: `"caisse": "ca-paris"`, the first part of every
  address. Other regional banks use the same site, but only ca-paris has
  been run.
- **Folders**: `Releves de compte`, `Releves titres et epargne`,
  `Factures et frais`, `Documents fiscaux`, `Attestations`,
  `Contrats et conditions` and `Autres documents`, from the hub's own type
  and category (`creditagricole_site.kind_of`).
- **File names** are the first date the document's name gives, else the day
  it was put online, and its name,
  `2026-11-05 Credit Agricole Banque Privee Relevé N°011 Du 05-11-2026.pdf`.

## Both spaces

Add both providers, Credit Agricole Professionnel and Credit Agricole
Banque Privee. Each has its own browser window, so one can stay on each
space.

## Commands

```
paperpull creditagricolebp setup
paperpull creditagricolebp login      sign in yourself, leave the window open
paperpull creditagricolebp discover   list every document, download nothing
paperpull creditagricolebp pilot      download the newest few
paperpull creditagricolebp all        download everything in scope
paperpull creditagricolebp resume     carry on after a run that stopped
paperpull creditagricolebp diagnose   counts and shapes, download nothing
```

## Safety

A bank can pay, transfer, add a payee, block a card, order a chequebook,
trade and sign. This app reads which space is active, opens the "Mes
documents" page, and GETs the hub's list and files. It presses nothing,
types nothing and submits nothing. Every address it asks is on
`espace-client.credit-agricole.fr` or `hubdocumentaire.credit-agricole.fr`.

## Tests

```
python -m pytest tests -q
```
