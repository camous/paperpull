"""Crédit Agricole documents, listed and fetched through the signed-in
browser, from the client space's document hub.

When the site changes, repair this file only.

Built 2026-12-03 at Crédit Agricole Paris, against a current account, a
securities account and a capitalisation contract, by reading the portal's
own calls. No code of anyone else's was read or copied.

  page      https://espace-client.credit-agricole.fr/{caisse}/{espace}/,
            an Angular app. Its "Mes documents" page,
            documents/mes-documents.html, asks its own API for a one-time
            context (POST /bff/api/context/sso/v1) and shows the hub in an
            iframe, which signs itself in with it and keeps its session in
            a cookie of its own host
  hub       https://hubdocumentaire.credit-agricole.fr/{caisse}/bff/api/hub/
              documents             every document of the sign-in, each with
                                    id, key, origine, formatDocument,
                                    idCategorie, idTypeDocument, libelle,
                                    contrat {id, libelle}, dateCreation
              download_document/{name}?document_id=&key_id=&origine=&format=
                                    &categorie_id=   the PDF itself
            Both are GETs the hub's session cookie answers, with no token.

The run opens the "Mes documents" page in its tab, which is what signs the
hub in, and asks the hub through the browser (page.context.request), with
its cookies and no redirect followed. Nothing is run inside the page.

A document's date is the first date its name gives, "Relevé n°011 du
05/11/2026", "E-IFU - 2025(31/03/2026)", else the day it was put online.

SAFETY. A bank, which can pay, transfer, add a payee, block a card, order a
chequebook, trade and sign.
  Strictly READ-ONLY. This app activates no control and submits nothing. It
  navigates a tab only to the "Mes documents" page and GETs the hub's list
  and files. The guard below is what Record marks each control a person
  pressed against.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date as _date
from hashlib import sha256
from typing import Optional
from urllib.parse import quote, urlencode, urlsplit

from paperpull_core import identity, intake, redirects
from paperpull_core.api_census import shape_of
from paperpull_core.controls import AUTH_CONTROL_RE, SETTINGS_CONTROL_RE
from paperpull_core.urls import is_safe_url as _host_allows

log = logging.getLogger("creditagricolebp_docs.site")

PAGE_HOST = "espace-client.credit-agricole.fr"
HUB_HOST = "hubdocumentaire.credit-agricole.fr"
ALLOWED_HOSTS = (PAGE_HOST, HUB_HOST)
# The regional bank, the first part of every address, and the space of the
# sign-in a run reads. One sign-in can hold a professional space and a
# private one, and the hub lists the documents of whichever is active, which
# the session names (marche). Set by configure().
CAISSE = "ca-paris"
CAISSE_RE = re.compile(r"^ca-[a-z0-9-]{2,40}$")
ESPACES = {"professionnel": "PROFESSIONNEL", "banque-privee": "BANQUE_PRIVEE"}
ESPACE = "banque-privee"
USER = f"https://{PAGE_HOST}/bff/api/security/user"
URLS: dict = {}
PAGE = DOCUMENTS = HUB = ""


def configure(caisse: str, espace: str = "banque-privee") -> None:
    """Every address of one regional bank's space, ca-paris's Banque Privee
    one by default."""
    global CAISSE, ESPACE, PAGE, DOCUMENTS, HUB
    caisse = (caisse or "ca-paris").strip().lower()
    espace = (espace or "banque-privee").strip().lower()
    if not CAISSE_RE.fullmatch(caisse):
        raise ValueError("caisse must read like ca-paris")
    if espace not in ESPACES:
        raise ValueError("espace must be one of " + ", ".join(ESPACES))
    CAISSE, ESPACE = caisse, espace
    PAGE = f"https://{PAGE_HOST}/{caisse}/{espace}"
    DOCUMENTS = f"{PAGE}/documents/mes-documents.html"
    HUB = f"https://{HUB_HOST}/{caisse}/bff/api/hub"
    URLS.update(home=PAGE, login=PAGE, documents=DOCUMENTS)


configure(CAISSE, ESPACE)

# Where a signed-out tab ends. The sign-in itself is the space's root, told
# by its password field.
LOGIN_URL_MARKERS = ("/acceder-a-mes-comptes", "/authentification", "/loggedout")

DOCUMENT_ID = re.compile(r"^[0-9]{1,20}$")
KEY = re.compile(r"^[A-Za-z0-9._-]{8,256}$")
CODE = re.compile(r"^[0-9]{1,10}$")
_ISO_DAY = re.compile(r"^([0-9]{4}-[0-9]{2}-[0-9]{2})")
_DAY = re.compile(r"\b([0-9]{2})[/-]([0-9]{2})[/-]([0-9]{4})\b")
PDF_MIME = "application/pdf"

# The hub's own categories and document types, by id, as it lists them.
STATEMENTS, CERTIFICATES, TAX, CONTRACTS = "00004", "00005", "00006", "00014"
ACCOUNTS, INVESTMENTS, SERVICES = "00008", "00009", "00013"
# General conditions and their changes are filed with the contracts.
_TERMS = re.compile(r"\bCG\b|conditions\s+g[ée]n[ée]rales|\bconvention\b", re.I)

LIST_BYTES = 8_000_000
MAX_DOCUMENTS = 20000
HUB_SECONDS = 30
# What the hub answers once its session has lapsed, a 500 among them, which
# opening the documents page again renews (open_documents).
LAPSED = (301, 302, 303, 307, 401, 403, 500)
# How long to wait before asking once more for a file the hub's document
# store failed to hand over (store_failed).
STORE_RETRY_MS = 5000
# The hub answers 429 to requests closer than about a second apart.
BUSY_RETRY_MS = (5000, 15000)

# ---------------------------------------------------------------------------
# HARD SAFETY GUARD. Tuned for a French bank's client space, in French with
# a little English. Never pay, transfer or add a payee, never touch a card,
# a chequebook, a loan or an investment, never mark a document a favourite,
# never write to the adviser, never upload, sign or subscribe, never change
# how documents arrive or a setting. "Avis d'échéance" and "Relevé" are
# documents, so neither "avis" nor "relevé" is refused.
# ---------------------------------------------------------------------------
FORBIDDEN_CONTROL_RE = re.compile(
    # Paying and money, French and English
    r"(\bpa(yer|yez|iements?)\b|\br[ée]gl(er|ez)\b|\br[éè]glements?\b|\bacquitt|\brembours|"
    r"virement|\bvirer\b|transf[ée]r|pr[ée]l[èe]vement|\bmandat|\brib\b|\biban\b|"
    r"coordonn[ée]es\s+bancaires|carte\s+bancaire|\bcb\b|\bencaiss|\bverser\b|\bversement|"
    r"\bpay\b|\bpays\b|payment|transfer|\bdirect\s+debit|\bbank\s+details|"
    # The bank: payees, cards, chequebooks, loans, savings and orders, and
    # the hub's own favourites
    r"b[ée]n[ée]ficiaire|\bopposition|\bplafond|\bch[ée]quier|\bcommand(er|ez)\b|\bbourse\b|"
    r"\bordres?\b|\bpr[êe]ts?\b|\bemprunt|\bsimul|\b[ée]pargner\b|\bplacer\b|\bfavori|"
    r"\bpayee|\bcard\s+(lock|block)|\bfavou?rite|"
    # The assembly, French and English. A convocation and its minutes are
    # documents, a vote and a proxy are not.
    r"\bvot(e|es|er|ez|ant|ing)\b|\bpouvoirs?\b|\bprocuration|\bmandataire|\bproxy\b|"
    # Requests, incidents, messages and giving notice
    r"\bdemand|\bd[ée]clar(er|ez)\b|\bsignal|\bincident|\bsinistre|\bintervention|\br[ée]clamation|"
    r"\bcontact|\bmessag|\b[ée]crire|\benvoy|\br[ée]pond|\bchat\b|\brendez[\s-]vous|"
    r"\br[ée]sili|\bpr[ée]avis|\bcong[ée]\b|\bquitter\b|"
    r"\brequest|\breport\b|\bsend\b|\breply\b|"
    # Uploading, signing, subscribing and selling or letting, French and
    # English
    r"\bt[ée]l[ée]vers|\bjoindre|\bimport|\bd[ée]poser|\bsign(er|ez|ature)|\be-?sign|"
    r"\bsouscri|\bassurance|\bdevis\b|\bestim|\bvend(re|ez)\b|\bmettre\s+en\s+(vente|location)|"
    r"\blou(er|ez)\b|\boffres?\b|\bupload|\bsign\b|\bsubscribe|\bbuy\b|\bsell\b|"
    # How documents arrive. Paper or e-mail delivery, and consent to an
    # electronic convocation.
    r"\bd[ée]mat|\bconsen(s|t)|\be-convocation|\bopt(er|ez)\b|\badh[ée]r|\babonn|\brecevoir|\bpapier|\bpaperless|"
    # The person's own data, the account and settings, French
    r"mot\s+de\s+passe|\bprofil\b|\bparam[èe]tres|\bpr[ée]f[ée]rences|\bnotifications?\b|"
    r"\balertes?\b|\badresse\b|\be-?mail\b|\bcourriel|\bt[ée]l[ée]phone|\bidentifiant|"
    r"\bmodifi|\bchanger|\bsupprim|\bannul|\bajout(er|ez)\b|\bvalid(er|ez|ation)\b|"
    r"\bconfirm|\baccept|\bsoumettre|\benregistr|\bcr[ée](er|ez)\b|\binscri|\binvit|"
    r"\barchiv|marquer\s+comme\s+lu|d[ée]connex|se\s+d[ée]connecter|"
    # And English
    r"\bpassword|\bprofile\b|\bsettings?\b|\bpreferences?\b|\baddress\b|\bphone\b|"
    r"\bchang(e|es|ed|ing)\b|\bedit(s|ed|ing)?\b|\bupdat(e|es|ed|ing)\b|\bmodif|"
    r"\bdelet|\bremov(e|es|ed|ing|al)\b|\bcancel|\bsubmit|\bagree\b|\bmark\s+as\s+read\b|"
    r"log\s*out|logout|log\s*off|sign\s*out|sign\s*off)",
    re.I)

# What a document control may look like. A control must match this AND not
# match the blocklist. "Voir", "Ouvrir", "Afficher" and "Consulter" alone are
# a document's own button. Beside any other word they need a document's
# word too.
SAFE_DOC_CONTROL_RE = re.compile(
    r"(download|\bpdf\b|^\s*(view|open)\s*$|documents?\b|statements?\b|"
    r"t[ée]l[ée]charg|^\s*(ouvrir|afficher|voir|consulter)\s*$|"
    r"(afficher|voir|charger)\s+(plus|tout)|(show|load|see)\s+(more|all)|"
    r"appels?\s+de\s+fonds|avis\s+d.\s?[ée]ch[ée]ances?|quittances?|relev[ée]s?\b|"
    r"d[ée]comptes?|r[ée]gularisations?|proc[èe]s[\s-]verba|\bpv\b|convocations?|"
    r"comptes?[\s-]rendus?|\bbudgets?\b|\bannexes?\b|\bbail\b|\bbaux\b|"
    r"[ée]tats?\s+des\s+lieux|biblioth[èe]que|attestations?|\bifu\b)", re.I)


def is_safe_control(name: str) -> bool:
    name = (name or "").strip()
    if not name:
        return False
    if (FORBIDDEN_CONTROL_RE.search(name) or SETTINGS_CONTROL_RE.search(name)
            or AUTH_CONTROL_RE.search(name)):
        return False
    return bool(SAFE_DOC_CONTROL_RE.search(name))


FALLBACK = {"documents_link": "a[href*='/documents/mes-documents']"}

# The phrases of a prompt, never a bare product or menu name, which an
# ordinary signed-in page can show too.
SECURITY_CHALLENGE_MARKERS = [
    # French
    "code de vérification", "code à usage unique", "saisissez le code", "entrez le code",
    "nous vous avons envoyé un code", "validez avec sécuripass", "authentification forte", "votre session a expiré", "session expirée",
    "trop de tentatives", "compte bloqué", "compte verrouillé",
    # English
    "verification code", "enter the code", "we sent a code", "are you a robot", "captcha",
    "access denied", "your session has expired", "too many attempts",
]
RATE_LIMIT_MARKERS = ["too many requests", "rate limit", "try again later",
                      "temporarily unavailable", "http error 429",
                      "trop de demandes", "réessayer plus tard", "réessayez plus tard"]


class SessionExpired(RuntimeError):
    """Crédit Agricole answered as signed out."""


class ListStopped(RuntimeError):
    """The documents list could not be read whole."""


class Refused(RuntimeError):
    """Crédit Agricole did not hand over one document's file."""


@dataclass(frozen=True)
class RawDoc:
    document_id: str
    key: str              # the hub's key_id, which the file is asked by
    origine: str
    category_id: str      # the hub's idCategorie, which the file is asked by
    account: str          # a digest of the contract's id, "" for none
    account_label: str    # its kind and the end of its number, CCOU-123
    category_key: str     # a kind_of key
    created: str          # ISO day
    title: str
    contract_name: str    # the contract's label, part of the file's address

    @property
    def key_part(self) -> str:
        return f"{self.account}:{self.document_id}"


# What the last listing found, kept for the run's downloads and for
# Diagnose.
_RUN: dict = {}


def is_safe_url(url: str) -> bool:
    return _host_allows(url, ALLOWED_HOSTS, subdomains=False)


def is_page_url(url: str) -> bool:
    """An address on the client space itself, not the hub."""
    if not is_safe_url(url):
        return False
    return (urlsplit(url).hostname or "").lower() == PAGE_HOST


def tag(value: str) -> str:
    # The professional app's prefix, so a contract keeps its key whichever
    # of the two apps reads it.
    return sha256(("creditagricole:" + value).encode()).hexdigest()


def looks_signed_out(page) -> bool:
    """True on a sign-in or signed-out address or a page with a password
    field. A page of another site is not a signed-out client space."""
    try:
        url = page.url or ""
    except Exception:
        return True
    if not is_safe_url(url):
        return False
    if any(m in urlsplit(url).path.lower() for m in LOGIN_URL_MARKERS):
        return True
    try:
        return page.locator("input[type='password']").count() > 0
    except Exception:
        return True


def detect_security_challenge(page) -> Optional[str]:
    """Names the code, CAPTCHA or throttling prompt on screen, or None."""
    try:
        if not is_safe_url(page.url or ""):
            return None
        title = (page.title() or "").lower()
    except Exception:
        return None
    try:
        body = page.locator("body").inner_text(timeout=5000).lower()
    except Exception:
        body = ""
    hay = title + "\n" + body[:2000]
    for m in SECURITY_CHALLENGE_MARKERS:
        if m in hay:
            return f"Security challenge detected: '{m}'"
    for m in RATE_LIMIT_MARKERS:
        if m in hay:
            return f"Possible rate limiting detected: '{m}'"
    return None


def _hub_frame(page):
    for frame in page.frames:
        try:
            if (urlsplit(frame.url).hostname or "") == HUB_HOST:
                return frame
        except Exception:
            continue
    return None


def open_documents(page) -> bool:
    """The "Mes documents" page in the tab, which signs the hub in. True
    once the hub's frame is past its own sign-in, on the client space."""
    try:
        redirects.open_sign_in(page, DOCUMENTS, is_safe_url)
    except Exception as e:
        log.info("the documents page did not open: %s", type(e).__name__)
    for _ in range(HUB_SECONDS * 2):
        try:
            if not is_page_url(page.url or "") or looks_signed_out(page):
                return False
        except Exception:
            return False
        frame = _hub_frame(page)
        if frame is not None and "/fe/home" in urlsplit(frame.url).path:
            return True
        page.wait_for_timeout(500)
    return False


# -- the hub ----------------------------------------------------------------------

def _get(page, url: str):
    """One GET by the browser, with its cookies and no redirect followed,
    waiting and asking again when the hub says it is asked too fast.
    Returns (status, response)."""
    for wait in (*BUSY_RETRY_MS, None):
        resp = page.context.request.get(url, max_redirects=0, timeout=60000,
                                        headers={"Accept": "application/json, application/pdf"})
        if resp.status != 429 or wait is None:
            return resp.status, resp
        try:
            resp.dispose()
        except Exception:
            pass
        page.wait_for_timeout(wait)
    raise AssertionError("unreachable")


def store_failed(status: int, resp) -> bool:
    """The hub's own error page, a 500 in HTML, which it answers when its
    document store is slow or down. A lapsed session answers a 500 in JSON,
    so only that one is worth opening the documents page again for."""
    try:
        kind = (resp.headers or {}).get("content-type") or ""
    except Exception:
        kind = ""
    return status == 500 and "html" in kind.lower()


def _check_space(page) -> None:
    """Stops unless the sign-in's active space is the one this config reads,
    since the hub lists the active one's documents. Never switches it."""
    _RUN.pop("space_note", None)
    try:
        status, resp = _get(page, USER)
        marche = intake.json_of(resp, LIST_BYTES).get("marche") if status == 200 else None
    except Exception as e:
        raise ListStopped(f"Crédit Agricole's session did not answer ({type(e).__name__})") from None
    _RUN.setdefault("statuses", {})["user"] = status
    if status in LAPSED:
        raise SessionExpired("Crédit Agricole answered as signed out")
    if marche != ESPACES[ESPACE]:
        others = {v: k for k, v in ESPACES.items()}
        now = others.get(marche, "another space")
        _RUN["space_note"] = (f"The browser is on your {now} space, and this config reads your "
                              f"{ESPACE} space. Switch to it in the browser window, then run again.")
        raise ListStopped("the active space is another one")


def space_note() -> str:
    """What to do when the sign-in's active space is not this config's, or "".
    Made of the space names only, so a run can print it (no exception text)."""
    return _RUN.get("space_note", "")


def _list(page) -> list:
    """The hub's documents answer, signing the hub in once by opening the
    documents page when it answers as signed out."""
    _check_space(page)
    for attempt in (0, 1):
        try:
            status, resp = _get(page, f"{HUB}/documents")
        except Exception as e:
            raise ListStopped(f"Crédit Agricole's documents did not answer ({type(e).__name__})") from None
        _RUN.setdefault("statuses", {})["documents"] = status
        if status == 200:
            try:
                body = intake.json_of(resp, LIST_BYTES)
            except intake.TooLarge:
                raise ListStopped("Crédit Agricole's documents answer was larger than "
                                  "PaperPull reads") from None
            except Exception:
                raise ListStopped("Crédit Agricole's documents answer is not JSON.") from None
            docs = body.get("listeDocument") if isinstance(body, dict) else None
            if not isinstance(docs, list):
                raise ListStopped("Crédit Agricole's documents answer is not a shape PaperPull knows.")
            _RUN.setdefault("shapes", {})["documents"] = shape_of(docs[:1])
            return docs
        if status == 429:
            raise ListStopped("Crédit Agricole is limiting requests. Try again later.")
        if status not in LAPSED:
            raise ListStopped(f"Crédit Agricole's documents answered {status}.")
        if attempt or not open_documents(page):
            break
    raise SessionExpired("Crédit Agricole's document hub answered as signed out")


def doc_date(name: str, created) -> str:
    """The first real dd/mm/yyyy day a name gives, else the day the hub put
    it online, or "" for neither."""
    for d, m, y in _DAY.findall(name or ""):
        try:
            return _date(int(y), int(m), int(d)).isoformat()
        except ValueError:
            continue
    match = _ISO_DAY.match(created) if isinstance(created, str) else None
    if match:
        try:
            return _date.fromisoformat(match[1]).isoformat()
        except ValueError:
            pass
    return ""


def kind_of(category: str, doc_type: str, title: str) -> str:
    """A kind_of key, from the hub's type first, then its category."""
    if doc_type == TAX:
        return "tax"
    if doc_type == CERTIFICATES:
        return "certificate"
    if doc_type == CONTRACTS or _TERMS.search(title or ""):
        return "contract"
    if doc_type == STATEMENTS:
        return {ACCOUNTS: "statement", INVESTMENTS: "securities",
                SERVICES: "fees"}.get(category, "statement")
    return "other"


def account_label(contract: str, who: str = "") -> str:
    """CCOU-123: the contract's kind and the last three digits of its
    number. Contrat and the start of its digest for a label read otherwise,
    and Banque for a document of no one contract."""
    words = (contract or "").split()
    digits = next((w for w in words[1:] if w.isdigit() and len(w) >= 5), "")
    if words and re.fullmatch(r"[A-Z]{2,8}", words[0]) and digits:
        return f"{words[0]}-{digits[-3:]}"
    return f"Contrat-{who[:3]}" if who else "Banque"


def clean_title(name: str) -> str:
    text = (name or "").replace("’", "'").replace("/", "-").replace("\\", "-")
    return re.sub(r"\s+", " ", text).strip(" .-")


def collect_documents(page) -> list:
    """Every PDF the hub lists. Raises unless the list answered whole and
    each document is one PaperPull knows."""
    _RUN.clear()
    docs: dict = {}
    not_pdf = 0
    labels: dict = {}
    for d in _list(page):
        if not isinstance(d, dict):
            raise ListStopped("Crédit Agricole listed a document PaperPull does not recognize.")
        doc_id, key, origine = d.get("id"), d.get("key"), d.get("origine")
        cat, dtype, name = d.get("idCategorie"), d.get("idTypeDocument"), d.get("libelle")
        contract = d.get("contrat") if isinstance(d.get("contrat"), dict) else {}
        cid, cname = contract.get("id") or "", contract.get("libelle") or ""
        created = doc_date(name if isinstance(name, str) else "", d.get("dateCreation"))
        if (not isinstance(doc_id, str) or not DOCUMENT_ID.fullmatch(doc_id)
                or not isinstance(key, str) or not KEY.fullmatch(key)
                or not isinstance(origine, str) or not re.fullmatch(r"[A-Z]{2,12}", origine)
                or not isinstance(cat, str) or not CODE.fullmatch(cat)
                or not isinstance(dtype, str) or not CODE.fullmatch(dtype)
                or not isinstance(name, str) or not clean_title(name)
                or not isinstance(cid, str) or not isinstance(cname, str) or not created):
            raise ListStopped("Crédit Agricole listed a document PaperPull does not recognize.")
        if d.get("formatDocument") != PDF_MIME:
            # shortcut: only PDFs are saved, as every PaperPull check is a PDF's;
            # read other formats if the hub ever lists one.
            not_pdf += 1
            continue
        who = tag(cid) if cid else ""
        label = account_label(cname, who)
        if labels.setdefault(label, who) != who:
            raise ListStopped("Two Crédit Agricole contracts would carry one name, which "
                              "PaperPull cannot tell apart.")
        raw = RawDoc(doc_id, key, origine, cat, who, label, kind_of(cat, dtype, name),
                     created, clean_title(name), cname)
        if raw.key_part in docs:
            raise ListStopped("Crédit Agricole listed one document twice.")
        docs[raw.key_part] = raw
        if len(docs) > MAX_DOCUMENTS:
            raise ListStopped("Crédit Agricole listed more documents than PaperPull reads.")
    _RUN.update(page=page, docs=docs, not_pdf=not_pdf, accounts=len(labels))
    return list(docs.values())


def session_proven(page) -> bool:
    """Whether a signed-in read answered: the hub's documents list. Raises
    what stopped it, so Login can say which."""
    _list(page)
    return True


def listed_now(page, account: str, document_id: str):
    """The document as the hub lists it now, or None when it is not listed.
    Read again when this run's list was of another tab."""
    if _RUN.get("page") is not page:
        collect_documents(page)
    return _RUN["docs"].get(f"{account}:{document_id}")


def last_listing() -> dict:
    """Counts and shapes from the last listing, for Diagnose. Never a value."""
    docs = _RUN.get("docs") or {}
    kinds: dict = {}
    for d in docs.values():
        kinds[d.category_key] = kinds.get(d.category_key, 0) + 1
    return {"accounts": _RUN.get("accounts", 0),
            "documents_total": len(docs),
            "documents_by_kind": kinds,
            "not_pdf": _RUN.get("not_pdf", 0),
            "statuses": dict(_RUN.get("statuses") or {}),
            "shapes": dict(_RUN.get("shapes") or {})}


# -- the file ------------------------------------------------------------------

def _file_name(raw: RawDoc) -> str:
    """The name the hub's own page puts in a file's address: its title, and
    for a statement its contract's too, cleaned as the page cleans them."""
    def clean(text):
        text = text.strip().replace("/", "-")
        text = re.sub(r'[:*?"<>|,;=]', "_", text)
        text = re.sub(r"""[<>\\^~`"'!@#$%&+.]""", "", text)
        return re.sub(r"\s{2,}", "", text)
    name = clean(raw.title)
    if raw.category_key in ("statement", "securities", "fees") and raw.origine == "EDOC":
        contract = clean(raw.contract_name)
        return f"{name}_{contract}.pdf" if contract else f"{name}.pdf"
    return name


def fetch_file(page, raw: RawDoc) -> bytes:
    """One document's PDF, asked of the hub by the browser. Raises Refused
    for anything that is not a PDF, a sign-out included, which the list
    read again tells apart (paperpull_core.refused)."""
    if not (DOCUMENT_ID.fullmatch(raw.document_id or "") and KEY.fullmatch(raw.key or "")
            and CODE.fullmatch(raw.category_id or "")):
        raise Refused("not a document")
    url = (f"{HUB}/download_document/{quote(_file_name(raw), safe='')}?"
           + urlencode({"document_id": raw.document_id, "key_id": raw.key, "origine": raw.origine,
                        "format": PDF_MIME, "categorie_id": raw.category_id}))
    try:
        status, resp = _get(page, url)
        if store_failed(status, resp):
            log.info("the hub's document store answered %d, asked once more", status)
            page.wait_for_timeout(STORE_RETRY_MS)
            status, resp = _get(page, url)
        if status in LAPSED and not store_failed(status, resp) and open_documents(page):
            _RUN["renewed"] = _RUN.get("renewed", 0) + 1
            status, resp = _get(page, url)
        if status != 200:
            log.info("the hub answered %d for a document", status)
            raise Refused(f"file {status}")
        data = intake.body(resp, intake.DOCUMENT_BYTES)
    except Refused:
        raise
    except intake.TooLarge:
        raise Refused("too large") from None
    except Exception as e:
        raise Refused(type(e).__name__) from None
    if not data.startswith(b"%PDF-"):
        raise Refused("not a pdf")
    return data


def identity_for(doc) -> identity.Identity:
    """What delivery checks the bytes against. The title, as a label only:
    the day a name gives is a statement's closing day or a form's issue,
    which the PDF need not print as such."""
    return identity.Identity(kind=str(getattr(doc, "category", "") or ""),
                             label=str(getattr(doc, "title", "") or ""))
