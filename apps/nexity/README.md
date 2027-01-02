# Nexity (Mon espace immo) document downloader

Downloads your own documents from **Mon espace immo**
(mon-espace-immo-particuliers.fr), the client space of Nexity's former
property managers, Lamy, Oralia and Richardière: comptes rendus de gérance,
avis d'échéance, leases and property diagnostics. Read-only, delete-safe,
and part of [PaperPull](../../README.md).

Tested on a landlord's management contract.

## How it works

You sign in to Mon espace immo yourself, in a browser window of its own.
The app then asks the portal's own API, from inside that signed-in tab, for
your contracts. Each management contract's documents are in the older owner
space (`epc.mon-espace-immo-particuliers.fr`), which the portal shows in a
frame. The app opens that space the same way, in a hidden frame of its own,
reads its documents page, and asks for each document's download link.
Nothing on the page is clicked. The sign-in token and the one-time link to
the owner space stay inside the page.

- **Folders**: `Comptes rendus de gerance`, `Avis d echeance`,
  `Baux et etats des lieux`, `Diagnostics immobiliers`, `Documents fiscaux`
  and `Autres documents`. A document's kind comes from its name, then from
  the section it is listed under (`nexity_site.kind_of`).
- **File names** are the first date the document's name gives and its name,
  `2026-10-20 Nexity Compte-rendu De Gérance Du 20-10-2026.pdf`.
- **A lease** arrives as a ZIP of the lease and its annexes. One holding a
  single PDF is filed as that PDF. One holding several is kept whole in
  `Manual Review` for you to open.
- **Only management contracts** (gestion locative) are read for now. Any
  other contract on the account is counted and said in Discover.

## Commands

```
paperpull nexity setup
paperpull nexity login      sign in yourself, leave the window open
paperpull nexity discover   list every document, download nothing
paperpull nexity pilot      download the newest few
paperpull nexity all        download everything in scope
paperpull nexity resume     carry on after a run that stopped
paperpull nexity diagnose   counts and shapes, download nothing
```

## Safety

Mon espace immo can pay rent and charges, change bank details, sign, write
to the agency and add or remove a contract. This app GETs the contracts
list and each contract, opens the owner space's documents page in a frame
it adds and removes, and GETs each document's download link and file. It
presses nothing, types nothing and submits nothing. Every address it acts
on is on `mon-espace-immo-particuliers.fr` and its owner space, and the
files come only from `document-ged.prd.evoriel.fr`.

## Tests

```
python -m pytest tests -q
```
