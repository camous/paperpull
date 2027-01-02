"""Mon Compte Immo documents, listed and fetched through the signed-in
browser.

When the site changes, repair this file only.

Built 2026-12-05 against an owner's management mandate at Gest & Loc,
by reading the portal's own pages. No code of anyone else's was
read or copied.

  page      https://www.moncompte.immo/, an ASP.NET portal that many property
            managers share, drawn on the server. Signed in with an e-mail and
            a password at /Login, the session a cookie. Signed out, a page
            answers 302 to /Login
  list      GET /Home/Documents, every document of the sign-in, one table
            row each: tr[data-section][data-type], its date in
            span#document-date-{id} (dd/mm/yyyy) and its name in a link
            whose onclick is openDocument({id})
  file      GET /Home/GetDoc/{id}, the PDF itself

Both are asked by the browser (page.context.request), with its cookies and no
redirect followed, and the list is read here, so nothing is run inside the
page. A document's date is the one its row gives.

SAFETY. A property manager's portal, which can pay, set up a direct debit,
change bank details and the profile, and write to the agency.
  Strictly READ-ONLY. This app activates no control and submits nothing. It
  GETs the documents page and each document's file, and navigates a tab
  only to the documents page. The guard below is what Record marks each
  control a person pressed against.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date as _date
from hashlib import sha256
from html.parser import HTMLParser
from typing import Optional
from urllib.parse import urlsplit

from paperpull_core import identity, intake, redirects
from paperpull_core.controls import AUTH_CONTROL_RE, SETTINGS_CONTROL_RE
from paperpull_core.urls import is_safe_url as _host_allows

log = logging.getLogger("moncompteimmo_docs.site")

PAGE_HOST = "www.moncompte.immo"
ALLOWED_HOSTS = (PAGE_HOST,)
BASE = f"https://{PAGE_HOST}"
PAGE = f"{BASE}/Home/Synthese"
DOCUMENTS = f"{BASE}/Home/Documents"
LOGIN = f"{BASE}/Login"
URLS = {"home": PAGE, "login": LOGIN, "documents": DOCUMENTS}
LOGIN_URL_MARKERS = ("/login",)

DOCUMENT_ID = re.compile(r"^[0-9]{1,15}$")
_DAY = re.compile(r"^([0-9]{2})/([0-9]{2})/([0-9]{4})$")
_OPEN = re.compile(r"^\s*openDocument\(\s*([0-9]{1,15})\s*\)\s*;?\s*$")

# A document's kind, from the type its row gives first, then its name. The
# keys are storage.MCI_KINDS's.
KIND_PATTERNS = (
    ("management_report", re.compile(r"compte\s+rendu|\bcrg\b|g[ée]rance\s+du|relev[ée]\s+de\s+gestion", re.I)),
    ("owner_payment", re.compile(r"acompte", re.I)),
    ("rent_notice", re.compile(r"avis\s+d.{0,2}[ée]ch[ée]ance|quittance", re.I)),
    ("charges", re.compile(r"r[ée]gularisation|d[ée]compte\s+de\s+charges|appels?\s+de\s+fonds", re.I)),
    ("lease", re.compile(r"\bbail\b|\bbaux\b|[ée]tats?\s+des\s+lieux", re.I)),
    ("invoice", re.compile(r"factures?|honoraires", re.I)),
    ("insurance", re.compile(r"assurance|\bpno\b", re.I)),
    ("tax", re.compile(r"fiscal|imp[oô]ts?\b|revenus\s+fonciers|\b2044\b", re.I)),
    ("letter", re.compile(r"courrier|lettre", re.I)),
)
# The sections a co-owner's documents can be under, besides the person's own.
PERSONAL = "PERSONAL"
SECTIONS = {"PERSONAL", "BUILDING", "MEMBER_SYNDICATE_COUNCIL", "PRESIDENT_SYNDICATE_COUNCIL"}

LIST_BYTES = 8_000_000
MAX_DOCUMENTS = 20000
# How long to wait before asking once more for a file the portal failed to
# hand over with a server error.
RETRY_MS = 5000

# ---------------------------------------------------------------------------
# HARD SAFETY GUARD. Tuned for a French property manager's portal, in French
# with a little English. Never pay, never set up a direct debit or touch bank
# details, never send a request or a message to the agency, never upload,
# sign or subscribe, never change the profile or how documents arrive. "Avis
# d'échéance", "Acompte" and "Relevé" are documents, so none is refused.
# ---------------------------------------------------------------------------
FORBIDDEN_CONTROL_RE = re.compile(
    # Paying and money, French and English
    r"(\bpa(yer|yez|iements?)\b|\br[ée]gl(er|ez)\b|\br[éè]glements?\b|\bacquitt|\brembours|"
    r"virement|\bvirer\b|transf[ée]r|pr[ée]l[èe]vement|\bmandat|\brib\b|\biban\b|"
    r"coordonn[ée]es\s+bancaires|carte\s+bancaire|\bcb\b|\bencaiss|\bverser\b|\bversement|"
    r"\bpay\b|\bpays\b|payment|transfer|\bdirect\s+debit|\bbank\s+details|"
    # Payees, cards, chequebooks, loans, savings and orders, and favourites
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


FALLBACK = {"documents_link": "a[href='/Home/Documents']"}

# The phrases of a prompt, never a bare product or menu name, which an
# ordinary signed-in page can show too.
SECURITY_CHALLENGE_MARKERS = [
    # French
    "code de vérification", "code à usage unique", "saisissez le code", "entrez le code",
    "nous vous avons envoyé un code", "votre session a expiré", "session expirée",
    "trop de tentatives", "compte bloqué", "compte verrouillé",
    # English
    "verification code", "enter the code", "we sent a code", "are you a robot", "captcha",
    "access denied", "your session has expired", "too many attempts",
]
RATE_LIMIT_MARKERS = ["too many requests", "rate limit", "try again later",
                      "temporarily unavailable", "http error 429",
                      "trop de demandes", "réessayer plus tard", "réessayez plus tard"]


class SessionExpired(RuntimeError):
    """Mon Compte Immo answered as signed out."""


class ListStopped(RuntimeError):
    """The documents list could not be read whole."""


class Refused(RuntimeError):
    """Mon Compte Immo did not hand over one document's file."""


@dataclass(frozen=True)
class RawDoc:
    document_id: str
    account: str          # "", one sign-in is one account here
    account_label: str
    category_key: str     # a kind_of key
    created: str          # ISO day
    title: str
    section: str

    @property
    def key_part(self) -> str:
        return f"{self.account}:{self.document_id}"


# What the last listing found, kept for the run's downloads and for
# Diagnose.
_RUN: dict = {}


def is_safe_url(url: str) -> bool:
    return _host_allows(url, ALLOWED_HOSTS, subdomains=False)


def is_page_url(url: str) -> bool:
    """An address of the portal that is not its sign-in."""
    if not is_safe_url(url):
        return False
    return not any(urlsplit(url).path.lower().startswith(m) for m in LOGIN_URL_MARKERS)


def tag(value: str) -> str:
    return sha256(("moncompteimmo:" + value).encode()).hexdigest()


def looks_signed_out(page) -> bool:
    """True on the sign-in page or a page with a password field. A page of
    another site is not a signed-out portal."""
    try:
        url = page.url or ""
    except Exception:
        return True
    if not is_safe_url(url):
        return False
    if any(urlsplit(url).path.lower().startswith(m) for m in LOGIN_URL_MARKERS):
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


def open_documents(page) -> bool:
    """The documents page in a tab. True when the tab ended on the portal,
    signed in."""
    try:
        redirects.open_sign_in(page, DOCUMENTS, is_safe_url)
    except Exception as e:
        log.info("the documents page did not open: %s", type(e).__name__)
    try:
        return is_page_url(page.url or "") and not looks_signed_out(page)
    except Exception:
        return False


def _get(page, url: str):
    return page.context.request.get(url, max_redirects=0, timeout=60000)


# -- the list ---------------------------------------------------------------------

class _Rows(HTMLParser):
    """Each tr[data-section][data-type] of the documents page: its section,
    type, date cell and the openDocument links in it."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self._row, self._date, self._link, self.menu = [], None, False, None, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href") == "/Home/Documents":
            self.menu = True
        if tag == "tr" and "data-section" in a and "data-type" in a:
            self._row = {"section": a.get("data-section") or "", "type": a.get("data-type") or "",
                         "date": "", "ids": [], "name": ""}
            self.rows.append(self._row)
        elif self._row is not None:
            if tag == "span" and (a.get("id") or "").startswith("document-date-"):
                self._date = True
            elif tag == "a" and a.get("onclick") is not None:
                m = _OPEN.fullmatch(a.get("onclick") or "")
                self._row["ids"].append(m[1] if m else None)
                self._link = True

    def handle_endtag(self, tag):
        if tag == "tr":
            self._row = None
        elif tag == "span":
            self._date = False
        elif tag == "a":
            self._link = False

    def handle_data(self, data):
        if self._row is None:
            return
        if self._date:
            self._row["date"] += data
        elif self._link:
            self._row["name"] += data


def doc_date(text: str) -> str:
    m = _DAY.fullmatch((text or "").strip())
    if not m:
        return ""
    try:
        return _date(int(m[3]), int(m[2]), int(m[1])).isoformat()
    except ValueError:
        return ""


def kind_of(doc_type: str, name: str, section: str = PERSONAL) -> str:
    for text in (doc_type, name):
        for key, pattern in KIND_PATTERNS:
            if pattern.search(text or ""):
                return key
    return "building" if section != PERSONAL else "other"


def clean_title(name: str) -> str:
    text = (name or "").replace("’", "'").replace("/", "-").replace("\\", "-")
    return re.sub(r"\s+", " ", text).strip(" .-")


def _page(page) -> str:
    """The documents page's HTML, opening the documents page once when the
    portal answers as signed out, which a lapsed cookie can be."""
    for attempt in (0, 1):
        try:
            resp = _get(page, DOCUMENTS)
        except Exception as e:
            raise ListStopped(f"Mon Compte Immo's documents did not answer ({type(e).__name__})") from None
        _RUN.setdefault("statuses", {})["documents"] = resp.status
        location = redirects.leads_to(DOCUMENTS, resp.headers or {})
        if resp.status == 200:
            try:
                return intake.text_of(resp, LIST_BYTES)
            except intake.TooLarge:
                raise ListStopped("Mon Compte Immo's documents page was larger than PaperPull reads") from None
        if resp.status == 429:
            raise ListStopped("Mon Compte Immo is limiting requests. Try again later.")
        signed_out = resp.status in (401, 403) or (
            resp.status in (301, 302, 303, 307) and "/login" in location.lower())
        if not signed_out:
            raise ListStopped(f"Mon Compte Immo's documents answered {resp.status}.")
        if attempt or not open_documents(page):
            break
    raise SessionExpired("Mon Compte Immo answered as signed out")


def collect_documents(page) -> list:
    """Every document the documents page lists. Raises unless the page is
    one PaperPull knows and each row a document it recognizes."""
    _RUN.clear()
    parser = _Rows()
    parser.feed(_page(page))
    if not parser.menu:
        raise ListStopped("Mon Compte Immo's documents page is not one PaperPull knows.")
    docs: dict = {}
    for row in parser.rows:
        ids = {i for i in row["ids"]}
        doc_id = next(iter(ids)) if len(ids) == 1 else None
        created, title = doc_date(row["date"]), clean_title(row["name"])
        if (not doc_id or not DOCUMENT_ID.fullmatch(doc_id) or row["section"] not in SECTIONS
                or not created or not title):
            raise ListStopped("Mon Compte Immo listed a document PaperPull does not recognize.")
        raw = RawDoc(doc_id, "", "Mandat", kind_of(row["type"], title, row["section"]), created,
                     title, row["section"])
        if raw.key_part in docs:
            raise ListStopped("Mon Compte Immo listed one document twice.")
        docs[raw.key_part] = raw
        if len(docs) > MAX_DOCUMENTS:
            raise ListStopped("Mon Compte Immo listed more documents than PaperPull reads.")
    _RUN.update(page=page, docs=docs)
    return list(docs.values())


def session_proven(page) -> bool:
    """Whether a signed-in read answered: the documents page. Raises what
    stopped it, so Login can say which."""
    collect_documents(page)
    return True


def listed_now(page, account: str, document_id: str):
    """The document as the portal lists it now, or None when it is not
    listed. Read again when this run's list was of another tab."""
    if _RUN.get("page") is not page:
        collect_documents(page)
    return _RUN["docs"].get(f"{account}:{document_id}")


def last_listing() -> dict:
    """Counts from the last listing, for Diagnose. Never a value."""
    docs = _RUN.get("docs") or {}
    kinds: dict = {}
    for d in docs.values():
        kinds[d.category_key] = kinds.get(d.category_key, 0) + 1
    return {"accounts": 1 if docs else 0,
            "documents_total": len(docs),
            "documents_by_kind": kinds,
            "not_pdf": 0,
            "statuses": dict(_RUN.get("statuses") or {}),
            "shapes": {}}


# -- the file ------------------------------------------------------------------

def fetch_file(page, raw: RawDoc) -> bytes:
    """One document's PDF, asked of the portal by the browser. Raises
    Refused for anything that is not a PDF, a sign-out included, which the
    list read again tells apart (paperpull_core.refused)."""
    if not DOCUMENT_ID.fullmatch(raw.document_id or ""):
        raise Refused("not a document")
    url = f"{BASE}/Home/GetDoc/{raw.document_id}"
    try:
        resp = _get(page, url)
        if resp.status >= 500:
            log.info("the portal answered %d for a document, asked once more", resp.status)
            page.wait_for_timeout(RETRY_MS)
            resp = _get(page, url)
        if resp.status != 200:
            log.info("the portal answered %d for a document", resp.status)
            raise Refused(f"file {resp.status}")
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
    the row's date is the day the document was put online, which the PDF
    need not print."""
    return identity.Identity(kind=str(getattr(doc, "category", "") or ""),
                             label=str(getattr(doc, "title", "") or ""))
