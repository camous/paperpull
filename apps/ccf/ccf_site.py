"""CCF documents, listed and fetched through the signed-in browser: the
bank's document safe and its broker's documents.

When the site changes, repair this file only.

Built 2026-12-05 against bank accounts and a PEA, by reading the sites' own pages and scripts. No code of anyone else's
was read or copied.

  bank      https://mabanque.ccf.fr/, signed in with an identifier and a
            password, the session a token in the tab's sessionStorage (a new
            tab is signed out). Its own fetch adds the token, the API key
            and the CSRF header to every call to window.config.apigeeUrl,
            https://api.ccf.fr
    list    GET /documentapi/api/v2/documents?type=RELEVE|CONTRAT
              &startDate=YYYY-01-01&endDate=YYYY-12-31&orderType=DATE&order=DESC,
            a JSON list of {Id, documentType, contractLabel, dataBase,
            depositDate, documentName, mimeType}, one call per year from
            the oldest (nbResults=1&order=ASC)
    file    GET /documentapi/api/v2/documents/{Id}/content?database={dataBase}
  broker    https://bourse.ccf.fr/, in a tab of its own, its token in that
            tab's sessionStorage (PC-TOKEN), sent as a Bearer to
            https://api-bourse.ccf.fr/web-backend/api
    open    as the bank's Bourse menu does: GET (bank)
              /sso-domifront/cypher?service=bourse, {cypher}, then the tab
              goes to https://bourse.ccf.fr/receiver?cypher={cypher}
    list    GET /me (the accounts), then for each
            GET /documents/{accountNumber}?typeDocument=ZALL&startDate&endDate,
            a JSON list of {id, typeCode, date (epoch ms, midnight in Paris)}
    file    GET /documents/{accountNumber}/pdf/{id}?typeDocument={typeCode}

Every call is made inside the tab that holds its token, by a fixed snippet
that checks the tab's address and the API's before it asks. The token never
leaves the page, and only JSON or a file's bytes come back. When no broker
tab is open, or it is signed out, the run opens Bourse itself from the
bank's session. When that fails, the bank's documents are still listed and
the run says to open Bourse.

SAFETY. A bank and a broker, which can pay, transfer, add a payee, place an
order, answer a corporate action and change settings.
  Strictly READ-ONLY. This app activates no control and submits nothing. It
  GETs the lists and each document's file, and navigates a tab only to the
  bank's document safe and to the broker's receiver, with the cypher the
  bank's own Bourse menu would use. The guard below is what Record marks each control
  a person pressed against.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import date as _date, datetime, timezone
from hashlib import sha256
from typing import Optional
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from paperpull_core import identity, intake, redirects
from paperpull_core.characters import whole_json
from paperpull_core.controls import AUTH_CONTROL_RE, SETTINGS_CONTROL_RE
from paperpull_core.urls import is_safe_url as _host_allows

log = logging.getLogger("ccf_docs.site")

PAGE_HOST = "mabanque.ccf.fr"
BOURSE_HOST = "bourse.ccf.fr"
ALLOWED_HOSTS = (PAGE_HOST, BOURSE_HOST)
BANK_API = "https://api.ccf.fr"
BOURSE_API = "https://api-bourse.ccf.fr/web-backend/api"
# How the bank's Bourse menu opens the broker: a one-time cypher from the
# bank's API, handed to the broker's receiver (window.config.urlSSOProcapital).
BOURSE_CYPHER = "/sso-domifront/cypher?service=bourse"
BOURSE_RECEIVER = f"https://{BOURSE_HOST}/receiver?cypher="
CYPHER = re.compile(r"^[A-Za-z0-9._~+/=%-]{8,8192}$")
BOURSE_WAIT_MS = 1000
BOURSE_WAITS = 20
PAGE = f"https://{PAGE_HOST}/"
DOCUMENTS = f"https://{PAGE_HOST}/coffre/"
LOGIN = f"https://{PAGE_HOST}/auth/login"
URLS = {"home": PAGE, "login": LOGIN, "documents": DOCUMENTS}
LOGIN_URL_MARKERS = ("/auth/",)
PARIS = ZoneInfo("Europe/Paris")

SAFE_TYPES = ("RELEVE", "CONTRAT")
SAFE_ID = re.compile(r"^[A-Za-z0-9]{6,40}$")
DATABASE = re.compile(r"^[A-Z]{2,12}$")
ACCOUNT = re.compile(r"^[0-9]{6,20}$")
BOURSE_ID = re.compile(r"^[A-Z0-9]{4,30}$")
TYPE_CODE = re.compile(r"^[A-Z]{2,6}$")
_ISO_DAY = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})")
# The earliest year the safe is asked for, whatever its oldest document says.
FIRST_YEAR = 2000

# The broker's document types, as its own French labels name them, and the
# kind each is filed as.
BOURSE_TYPES = {
    "AO": ("Avis d'opéré", "trade"),
    "TTF": ("Avis de TTF", "trade"),
    "GOST": ("Avis de résultat d'OST", "trade"),
    "GOCR": ("Avis d'OST avec coupon réponse", "trade"),
    "GOCS": ("Avis d'OST sans coupon réponse", "trade"),
    "ARP": ("Avis de retrait partiel PEA", "trade"),
    "ACP": ("Avis de clôture PEA", "trade"),
    "GCPN": ("Avis de coupons", "trade"),
    "RCM": ("Relevé de compte titres", "securities"),
    "EVA": ("Evaluation de portefeuille", "securities"),
    "RDG": ("Rapport de gestion", "securities"),
    "FEP": ("Rapport des frais ex-post", "fees"),
    "MIL": ("Relevé d'aide à la déclaration des plus ou moins values", "tax"),
}

# A safe document's kind, from its type. The keys are storage.CCF_KINDS's.
KIND_PATTERNS = (
    ("tax", re.compile(r"fiscal|\bifu\b|imp[oô]ts?\b|attest\w*\s+int[ée]r[êe]ts|plus.{0,4}values", re.I)),
    ("fees", re.compile(r"frais|tarif", re.I)),
    ("trade", re.compile(r"avis\s+d.\s?op[ée]r", re.I)),
    ("letter", re.compile(r"courrier|information|garantie\s+des\s+d[ée]p[ôo]ts|\bfgdr\b|opposition", re.I)),
    ("statement", re.compile(r"relev[ée]", re.I)),
    ("contract", re.compile(r"contrat|conditions|amortissement|conseil|ad[ée]quation|patrimon|"
                            r"profil|tol[ée]rance|questionnaire|mifid|pr[ée]f[ée]rences|versement|op[ée]rations|divers", re.I)),
)

LIST_BYTES = 8_000_000
MAX_DOCUMENTS = 20000
# How long to wait before asking once more for a file a server failed to
# hand over, and between list calls, so a listing is not one burst.
RETRY_MS = 5000
LIST_PAUSE_MS = 300

# ---------------------------------------------------------------------------
# HARD SAFETY GUARD. Tuned for a French bank and its broker, in French with a
# little English. Never pay, transfer or add a payee, never place an order or
# answer a corporate action, never upload, sign or subscribe, never change
# the profile or how documents arrive. "Avis d'opéré", "Avis de coupons" and
# "Relevé" are documents, so none is refused.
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
    r"\bt[ée]l[ée]vers|\bjoindre|\btransmettre|\barbitr|\bach(at|ats|eter|etez)\b|\binvestiss|\bimport|\bd[ée]poser|\bsign(er|ez|ature)|\be-?sign|"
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


FALLBACK = {"documents_link": "a[href='/coffre/']"}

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
    """The bank answered as signed out."""


class ListStopped(RuntimeError):
    """The documents list could not be read whole."""


class Refused(RuntimeError):
    """CCF did not hand over one document's file."""


@dataclass(frozen=True)
class RawDoc:
    document_id: str
    account: str          # "coffre", or a digest of the securities account
    account_label: str
    category_key: str     # a kind key
    created: str          # ISO day
    title: str
    source: str           # "bank" or "bourse"
    database: str = ""    # the safe's dataBase
    type_code: str = ""   # the broker's typeCode
    number: str = ""      # the broker's account number, asked for, never kept

    @property
    def key_part(self) -> str:
        return f"{self.account}:{self.document_id}"


# What the last listing found, kept for the run's downloads and for
# Diagnose.
_RUN: dict = {}


def is_safe_url(url: str) -> bool:
    return _host_allows(url, ALLOWED_HOSTS, subdomains=False)


def _on(url: str, host: str) -> bool:
    return is_safe_url(url) and urlsplit(url).hostname == host


def is_page_url(url: str) -> bool:
    """An address of the bank that is not its sign-in."""
    return _on(url, PAGE_HOST) and not any(
        urlsplit(url).path.lower().startswith(m) for m in LOGIN_URL_MARKERS)


def tag(value: str) -> str:
    return sha256(("ccf:" + value).encode()).hexdigest()


def looks_signed_out(page) -> bool:
    """True on the sign-in page or a page with a password field. A page of
    another site is not a signed-out bank."""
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
    """The document safe in the tab. True when the tab ended on the bank,
    signed in. The session is the tab's own, so only that tab will do."""
    try:
        redirects.open_sign_in(page, DOCUMENTS, is_safe_url)
        page.wait_for_timeout(3000)
    except Exception as e:
        log.info("the document safe did not open: %s", type(e).__name__)
    try:
        return is_page_url(page.url or "") and not looks_signed_out(page)
    except Exception:
        return False


# One GET inside a tab. The bank's own fetch adds its headers, and the
# broker's token is read from its tab and sent to its API only. Only the
# status and the body, as base64, come back.
_ASK_JS = r"""async ({host, api, kind, path}) => {
  if (location.protocol !== 'https:' || location.hostname !== host) {
    return {status: 0, where: 'offsite'};
  }
  // The bank's own fetch is called as the bank calls it, with no options:
  // one it does not expect ends the session.
  let init;
  if (kind === 'bank') {
    if (!window.config || window.config.apigeeUrl !== api) return {status: 0, where: 'noconfig'};
    // The bank signs out after 4.5 minutes without a click, scroll or key
    // in the page, which the run's calls are not. Each call counts as a
    // scroll, so a run is activity and an idle tab still signs out.
    window.dispatchEvent(new Event('scroll'));
  } else {
    let token = null;
    try { token = JSON.parse(sessionStorage.getItem('PC-TOKEN') || 'null'); } catch (e) {}
    if (typeof token !== 'string' || !/^[A-Za-z0-9._~+\/=-]{8,4096}$/.test(token)) {
      return {status: 0, where: 'notoken'};
    }
    init = {headers: {Authorization: 'Bearer ' + token}};
  }
  let r;
  try { r = await fetch(api + path, init); } catch (e) { return {status: 0, where: 'network'}; }
  const ct = (r.headers.get('content-type') || '').toLowerCase();
  if (r.status !== 200) {
    try { if (r.body) await r.body.cancel(); } catch (e) {}
    return {status: r.status, where: 'answer', ct};
  }
  const buf = await ppRead(r);
  let s = '';
  for (let i = 0; i < buf.length; i += 0x8000) {
    s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
  }
  return {status: 200, ct, b64: btoa(s)};
}"""


def _ask(page, kind: str, path: str, limit: int) -> tuple:
    """(status, bytes) of one GET asked in the tab, or (0, where)."""
    host, api = (PAGE_HOST, BANK_API) if kind == "bank" else (BOURSE_HOST, BOURSE_API)
    answer = intake.evaluate(page, _ASK_JS, {"host": host, "api": api, "kind": kind,
                                             "path": path}, limit=limit)
    if not isinstance(answer, dict):
        return 0, "unreadable"
    status = answer.get("status") or 0
    _RUN.setdefault("statuses", {})[f"{kind} {status}"] = \
        _RUN.get("statuses", {}).get(f"{kind} {status}", 0) + 1
    if status != 200:
        return status, answer.get("where") or ""
    return 200, intake.decode(answer.get("b64") or "", limit=limit)


def _json(page, kind: str, path: str):
    """A list's JSON, or raises. The bank answering as signed out raises
    SessionExpired, once the safe opened again did not help."""
    for attempt in (0, 1):
        try:
            status, body = _ask(page, kind, path, LIST_BYTES)
        except intake.TooLarge:
            raise ListStopped("A CCF list was larger than PaperPull reads.") from None
        except Exception as e:
            raise ListStopped(f"A CCF list did not answer ({type(e).__name__}).") from None
        if status == 200:
            try:
                return whole_json(json.loads(body.decode("utf-8")))
            except ValueError:
                raise ListStopped("A CCF list was not one PaperPull reads.") from None
        if kind == "bourse":
            return status, body
        if status == 429:
            raise ListStopped("CCF is limiting requests. Try again later.")
        if status in (401, 403) or body in ("noconfig", "offsite"):
            if attempt or not open_documents(page):
                raise SessionExpired("CCF answered as signed out")
            continue
        raise ListStopped(f"CCF's document safe answered {status or body}.")
    raise SessionExpired("CCF answered as signed out")


def iso_day(text) -> str:
    m = _ISO_DAY.match(text or "") if isinstance(text, str) else None
    if not m:
        return ""
    try:
        return _date(int(m[1]), int(m[2]), int(m[3])).isoformat()
    except ValueError:
        return ""


def paris_day(epoch_ms) -> str:
    """The broker's date, an instant at midnight in Paris, as its day."""
    if isinstance(epoch_ms, bool) or not isinstance(epoch_ms, int) or epoch_ms <= 0:
        return ""
    try:
        return datetime.fromtimestamp(epoch_ms / 1000, timezone.utc).astimezone(PARIS).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return ""


def kind_of(doc_type: str, safe_type: str = "RELEVE") -> str:
    for key, pattern in KIND_PATTERNS:
        if pattern.search(doc_type or ""):
            return key
    return "contract" if safe_type == "CONTRAT" else "other"


def clean_title(name: str) -> str:
    text = (name or "").replace("’", "'").replace("/", "-").replace("\\", "-")
    return re.sub(r"\s+", " ", text).strip(" .-")


def _safe_docs(page, docs: dict) -> None:
    this_year = datetime.now(PARIS).year
    for safe_type in SAFE_TYPES:
        oldest = _json(page, "bank", f"/documentapi/api/v2/documents?type={safe_type}"
                                     "&nbResults=1&orderType=DATE&order=ASC")
        if not isinstance(oldest, list):
            raise ListStopped("CCF's document safe answered in a shape PaperPull does not know.")
        if not oldest:
            continue
        first = iso_day(oldest[0].get("depositDate") if isinstance(oldest[0], dict) else "")
        if not first:
            raise ListStopped("CCF's document safe listed a document PaperPull does not recognize.")
        for year in range(max(int(first[:4]), FIRST_YEAR), this_year + 1):
            page.wait_for_timeout(LIST_PAUSE_MS)
            rows = _json(page, "bank", f"/documentapi/api/v2/documents?type={safe_type}"
                                       f"&startDate={year}-01-01&endDate={year}-12-31"
                                       "&orderType=DATE&order=DESC")
            if not isinstance(rows, list):
                raise ListStopped("CCF's document safe answered in a shape PaperPull does not know.")
            for d in rows:
                if not isinstance(d, dict):
                    raise ListStopped("CCF's document safe listed a document PaperPull does not recognize.")
                if (d.get("mimeType") or "application/pdf") != "application/pdf":
                    _RUN["not_pdf"] = _RUN.get("not_pdf", 0) + 1
                    continue
                doc_id, database = str(d.get("Id") or ""), str(d.get("dataBase") or "")
                doc_type = clean_title(str(d.get("documentType") or ""))
                label = clean_title(str(d.get("contractLabel") or ""))
                created = iso_day(d.get("depositDate"))
                if (not SAFE_ID.fullmatch(doc_id) or not DATABASE.fullmatch(database)
                        or not doc_type or not created):
                    raise ListStopped("CCF's document safe listed a document PaperPull does not recognize.")
                title = f"{doc_type} {label}" if label else doc_type
                raw = RawDoc(doc_id, "coffre", label or "Banque", kind_of(doc_type, safe_type),
                             created, title, "bank", database=database)
                docs.setdefault(raw.key_part, raw)


def bourse_tab(page):
    """The broker's tab in the bank's window, or None."""
    try:
        return next((p for p in page.context.pages if _on(p.url or "", BOURSE_HOST)
                     and not p.is_closed()), None)
    except Exception:
        return None


def open_bourse(page, tab=None):
    """Open the broker as the bank's Bourse menu does: ask the bank for a
    one-time cypher and hand it to the broker's receiver, in `tab` or a new
    tab. The tab once it holds the broker's token, None when the bank gave
    no cypher. Nothing on the page is clicked."""
    try:
        status, body = _ask(page, "bank", BOURSE_CYPHER, LIST_BYTES)
        answer = whole_json(json.loads(body.decode("utf-8"))) if status == 200 else None
    except Exception as e:
        log.info("no Bourse cypher: %s", type(e).__name__)
        return None
    cypher = answer.get("cypher") if isinstance(answer, dict) else None
    if not isinstance(cypher, str) or not CYPHER.fullmatch(cypher):
        log.info("the Bourse cypher was not one PaperPull reads")
        return None
    try:
        tab = tab or page.context.new_page()
        tab.goto(BOURSE_RECEIVER + cypher, wait_until="domcontentloaded", timeout=30000)
    except Exception as e:
        log.info("Bourse did not open: %s", type(e).__name__)
        return None
    for _ in range(BOURSE_WAITS):
        if _on(tab.url or "", BOURSE_HOST) and _ask(tab, "bourse", "/me", LIST_BYTES)[0] == 200:
            break
        tab.wait_for_timeout(BOURSE_WAIT_MS)
    return tab


def _bourse_docs(page, docs: dict) -> None:
    tab = bourse_tab(page)
    me = _json(tab, "bourse", "/me") if tab is not None else None
    if tab is None or (isinstance(me, tuple) and me[0] in (0, 401, 403)):
        tab = open_bourse(page, tab)
        if tab is None:
            _RUN["bourse"] = "not opened"
            return
        me = _json(tab, "bourse", "/me")
    if isinstance(me, tuple):
        _RUN["bourse"] = "signed out" if me[0] in (0, 401, 403) else f"answered {me[0]}"
        return
    accounts = me.get("accounts") if isinstance(me, dict) else None
    if not isinstance(accounts, list):
        raise ListStopped("CCF Bourse answered in a shape PaperPull does not know.")
    today = datetime.now(PARIS).date().isoformat()
    for a in accounts:
        number = str((a or {}).get("accountNumber") or "") if isinstance(a, dict) else ""
        kind = clean_title(str((a or {}).get("accountType") or "")) if isinstance(a, dict) else ""
        if not ACCOUNT.fullmatch(number) or not re.fullmatch(r"[A-Z_]{2,20}", kind):
            raise ListStopped("CCF Bourse listed an account PaperPull does not recognize.")
        page.wait_for_timeout(LIST_PAUSE_MS)
        rows = _json(tab, "bourse", f"/documents/{number}?typeDocument=ZALL"
                                    f"&startDate={FIRST_YEAR}-01-01&endDate={today}")
        if isinstance(rows, tuple) or not isinstance(rows, list):
            raise ListStopped("CCF Bourse's documents did not answer.")
        account = tag(number)[:16]
        for d in rows:
            doc_id = str(d.get("id") or "") if isinstance(d, dict) else ""
            code = str(d.get("typeCode") or "") if isinstance(d, dict) else ""
            created = paris_day(d.get("date")) if isinstance(d, dict) else ""
            if not BOURSE_ID.fullmatch(doc_id) or not TYPE_CODE.fullmatch(code) or not created:
                raise ListStopped("CCF Bourse listed a document PaperPull does not recognize.")
            label, key = BOURSE_TYPES.get(code, (code, "other"))
            raw = RawDoc(doc_id, account, kind, key, created, f"{label} {kind}", "bourse",
                         type_code=code, number=number)
            docs.setdefault(raw.key_part, raw)
    _RUN["bourse"] = "read"
    _RUN["accounts"] = len(accounts)


def collect_documents(page) -> list:
    """Every document of the safe and of each securities account. Raises
    unless each is one PaperPull recognizes."""
    _RUN.clear()
    docs: dict = {}
    _safe_docs(page, docs)
    _bourse_docs(page, docs)
    if len(docs) > MAX_DOCUMENTS:
        raise ListStopped("CCF listed more documents than PaperPull reads.")
    _RUN.update(page=page, docs=docs)
    return list(docs.values())


def bourse_note() -> str:
    """What to tell the person when the broker's documents were left out."""
    state = _RUN.get("bourse")
    if state == "not opened":
        return ("CCF Bourse could not be opened from the bank, so its documents were left out. "
                "Open Bourse from the bank's menu, keep its tab open, and run this again.")
    if state and state != "read":
        return ("CCF Bourse's tab is signed out, so its documents were left out. Open Bourse "
                "again from the bank's menu, keep its tab open, and run this again.")
    return ""


def session_proven(page) -> bool:
    """Whether a signed-in read answered: the lists. Raises what stopped
    it, so Login can say which."""
    collect_documents(page)
    return True


def listed_now(page, account: str, document_id: str):
    """The document as CCF lists it now, or None when it is not listed.
    Read again when this run's list was of another tab."""
    if _RUN.get("page") is not page:
        collect_documents(page)
    return _RUN["docs"].get(f"{account}:{document_id}")


def last_listing() -> dict:
    """Counts from the last listing, for Diagnose. Never a value."""
    docs = _RUN.get("docs") or {}
    kinds: dict = {}
    for d in docs.values():
        kinds[d.category_key] = kinds.get(d.category_key, 0) + 1
    return {"accounts": 1 + (_RUN.get("accounts") or 0) if docs else 0,
            "documents_total": len(docs),
            "documents_by_kind": kinds,
            "not_pdf": _RUN.get("not_pdf", 0),
            "bourse": _RUN.get("bourse", ""),
            "statuses": dict(_RUN.get("statuses") or {}),
            "shapes": {}}


# -- the file ------------------------------------------------------------------

def fetch_file(page, raw: RawDoc) -> bytes:
    """One document's PDF, asked in the tab that holds its token. Raises
    Refused for anything that is not a PDF, a sign-out included, which the
    list read again tells apart (paperpull_core.refused)."""
    if raw.source == "bank":
        if not SAFE_ID.fullmatch(raw.document_id or "") or not DATABASE.fullmatch(raw.database or ""):
            raise Refused("not a document")
        tab, kind = page, "bank"
        path = f"/documentapi/api/v2/documents/{raw.document_id}/content?database={raw.database}"
    else:
        if (not BOURSE_ID.fullmatch(raw.document_id or "") or not TYPE_CODE.fullmatch(raw.type_code or "")
                or not ACCOUNT.fullmatch(raw.number or "")):
            raise Refused("not a document")
        tab, kind = bourse_tab(page), "bourse"
        if tab is None:
            raise Refused("no bourse tab")
        path = f"/documents/{raw.number}/pdf/{raw.document_id}?typeDocument={raw.type_code}"
    try:
        status, data = _ask(tab, kind, path, intake.DOCUMENT_BYTES)
        if status >= 500:
            log.info("CCF answered %d for a document, asked once more", status)
            page.wait_for_timeout(RETRY_MS)
            status, data = _ask(tab, kind, path, intake.DOCUMENT_BYTES)
        if status != 200:
            log.info("CCF answered %d for a document", status)
            raise Refused(f"file {status}")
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
    the listed day is the day the document was put online, which the PDF
    need not print."""
    return identity.Identity(kind=str(getattr(doc, "category", "") or ""),
                             label=str(getattr(doc, "title", "") or ""))
