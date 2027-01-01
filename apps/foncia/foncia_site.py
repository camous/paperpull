"""Foncia (MyFoncia) documents, listed and fetched from inside the
signed-in tab.

When the site changes, repair this file only.

Built 2026-12-02 against co-owner and landlord accounts, by reading the portal's own calls. No code of anyone else's
was read or copied.

  page      https://my-foncia.fonciamillenium.net/, a single-page app. Each
            account's documents are at /account/{uuid}/documents/{category}
  sign-in   Okta on login.my-foncia.fonciamillenium.net. The access token
            is kept in the cookie okta-token-storage_accessToken, which the
            page's own script reads (Okta's tokenManager storage "cookie")
  gateway   POST https://customer-portal-gateway.prod.fonciamillenium.net/graphql
            with "Authorization: Bearer <token>" and no cookie. The four
            queries this app sends are QUERIES below, read-only:
              accounts             every account of the sign-in, with its
                                   uuid (base64 JSON naming the account,
                                   the customer and the quality) and its
                                   quality, CO_OWNER, LANDLORD or TENANT
              documentCategories   an account's categories, each with its
                                   document count
              documents            one category's documents, paged by
                                   cursor, each with id, hashFile, mimeType,
                                   originalFilename, category, createdAt
              documentURL(hash)    a pre-signed S3 link to the file
  file      GET on that link, on fon-mil-prod-plato-prv.s3.eu-west-3.amazonaws.com

Every call runs INSIDE the page with fetch, which reads the token in the
same expression, so the token never enters this process, is never logged,
never reaches a failure file or Diagnose, and never touches disk. The
pre-signed link stays in the page too. Only the PDF's bytes come back.

A document's date is its createdAt, the day it was put online, in Paris.
It is not always the day the document itself is dated, so a PDF is not
held to printing it. Many of these PDFs are another's, a tax notice, a
contractor's invoice or a diagnostic, and print neither Foncia nor that
day. What a PDF is checked for is that it is a PDF, listed under its own
id, asked for by its own hash.

SAFETY. A property manager's portal, which can pay rent and charges by
card, set up a direct debit mandate, change bank details, vote and give a
proxy for a general assembly, report an incident and write to the agency.
  Strictly READ-ONLY. This app activates no control, submits nothing and
  navigates nowhere but the portal's home page, in a tab of its own when
  none of the person's is open, or in the tab it works in when the
  minutes-long access token has expired, which has it renewed (renew). It sends the four queries below and GETs
  the files they link to. The guard below is what Record marks each
  control a person pressed against.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import date as _date
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Optional
from urllib.parse import urlsplit

from paperpull_core import identity, intake, redirects
from paperpull_core.api_census import shape_of
from paperpull_core.characters import whole_json
from paperpull_core.controls import AUTH_CONTROL_RE, SETTINGS_CONTROL_RE
from paperpull_core.urls import is_safe_url as _host_allows

log = logging.getLogger("foncia_docs.site")

PAGE_HOST = "my-foncia.fonciamillenium.net"
LOGIN_HOST = "login.my-foncia.fonciamillenium.net"
GATEWAY_HOST = "customer-portal-gateway.prod.fonciamillenium.net"
# The page's second gateway. This app asks it nothing, and it is listed so
# Record keeps what the page asks it.
GATEWAY_NEXT_HOST = "ms-gateway-customer-portal.prod.fonciamillenium.net"
# Where documentURL's pre-signed links lead. Never a tab of the person's,
# so it is checked inside the page and is not in ALLOWED_HOSTS.
FILE_HOST = "fon-mil-prod-plato-prv.s3.eu-west-3.amazonaws.com"

PAGE = f"https://{PAGE_HOST}/"
GATEWAY = f"https://{GATEWAY_HOST}/graphql"
URLS = {"home": PAGE, "login": PAGE, "documents": PAGE}
ALLOWED_HOSTS = (PAGE_HOST, LOGIN_HOST, GATEWAY_HOST, GATEWAY_NEXT_HOST)
# The portal's own sign-in route. Okta's host is a sign-in page whatever its path.
LOGIN_URL_MARKERS = ("/login",)

# The only queries this app ever sends. Queries only, never a mutation.
QUERIES = {
    "accounts": "query ppAccounts($n: Int, $p: Int) "
                "{ accounts(itemsPerPage: $n, pageNumber: $p) { uuid quality } }",
    "categories": "query ppCategories($a: EncodedID!) { account(uuid: $a) "
                  "{ uuid documentCategories { key documentStats { count } } } }",
    "documents": "query ppDocuments($a: EncodedID!, $c: CustomerPortalFileCategoryEnum!, "
                 "$first: Int, $after: Cursor) { account(uuid: $a) { uuid "
                 "documents(first: $first, after: $after, customerPortalCategory: $c) "
                 "{ pageInfo { endCursor hasNextPage } edges { node "
                 "{ id hashFile mimeType originalFilename category createdAt } } } } }",
    "link": "query ppLink($h: String!) { documentURL(hash: $h) }",
}

ACCOUNT_UUID = re.compile(r"^[A-Za-z0-9+/_-]{8,1000}={0,2}$")
DOCUMENT_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
HASH = re.compile(r"^[A-Za-z0-9+/=_.-]{4,256}$")
CATEGORY_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_]{1,63}$")
CURSOR = re.compile(r"^[A-Za-z0-9+/=_.:-]{1,512}$")
_CREATED = re.compile(
    r"^([0-9]{4}-[0-9]{2}-[0-9]{2})"
    r"(?:[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,9})?)?(?:Z|[+-][0-9]{2}:?[0-9]{2})?)?$")

# How an account is named in file names and records, by its quality.
QUALITY_WORDS = {"CO_OWNER": "Coproprietaire", "LANDLORD": "Bailleur", "TENANT": "Locataire"}

PDF_MIME = "application/pdf"
PAGE_SIZE = 50
LIST_BYTES = 4_000_000
MAX_ACCOUNTS = 100
MAX_PAGES = 200
MAX_DOCUMENTS = 20000

# ---------------------------------------------------------------------------
# HARD SAFETY GUARD. Tuned for a French property manager's portal, in French
# with a little English. Never pay rent or charges, never set up a direct
# debit or touch bank details, never vote or give a proxy for an assembly,
# never report an incident or write to the agency, never give notice, never
# upload, sign or subscribe, never change how documents arrive or a setting.
# "Appel de fonds", "Avis d'échéance" and "Quittance" are documents, so
# neither "fonds" nor "avis" is refused.
# ---------------------------------------------------------------------------
FORBIDDEN_CONTROL_RE = re.compile(
    # Paying and money, French and English
    r"(\bpa(yer|yez|iements?)\b|\br[ée]gl(er|ez)\b|\br[éè]glements?\b|\bacquitt|\brembours|"
    r"virement|\bvirer\b|transf[ée]r|pr[ée]l[èe]vement|\bmandat|\brib\b|\biban\b|"
    r"coordonn[ée]es\s+bancaires|carte\s+bancaire|\bcb\b|\bencaiss|\bverser\b|\bversement|"
    r"\bpay\b|\bpays\b|payment|transfer|\bdirect\s+debit|\bbank\s+details|"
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
    r"[ée]tats?\s+des\s+lieux|biblioth[èe]que)", re.I)


def is_safe_control(name: str) -> bool:
    name = (name or "").strip()
    if not name:
        return False
    if (FORBIDDEN_CONTROL_RE.search(name) or SETTINGS_CONTROL_RE.search(name)
            or AUTH_CONTROL_RE.search(name)):
        return False
    return bool(SAFE_DOC_CONTROL_RE.search(name))


FALLBACK = {"documents_link": "a[href*='/documents']"}

# The phrases of a prompt, never a bare product or menu name, which an
# ordinary signed-in page can show too.
SECURITY_CHALLENGE_MARKERS = [
    # French
    "code de vérification", "code à usage unique", "saisissez le code", "entrez le code",
    "nous vous avons envoyé un code", "votre session a expiré", "session expirée",
    "trop de tentatives", "compte bloqué", "compte verrouillé",
    # English, Okta's own words
    "verification code", "enter the code", "we sent a code", "are you a robot", "captcha",
    "access denied", "your session has expired", "too many attempts",
]
RATE_LIMIT_MARKERS = ["too many requests", "rate limit", "try again later",
                      "temporarily unavailable", "http error 429",
                      "trop de demandes", "réessayer plus tard", "réessayez plus tard"]


class SessionExpired(RuntimeError):
    """Foncia answered as signed out, or the page holds no token."""


class ListStopped(RuntimeError):
    """An accounts, categories or documents list could not be read whole."""


class Refused(RuntimeError):
    """Foncia did not hand over one document's file."""


@dataclass(frozen=True)
class RawDoc:
    document_id: str
    hash: str
    account: str          # a digest of the account's uuid, never the uuid
    account_label: str    # its quality and the end of its id, Bailleur-73c
    category_key: str     # Foncia's own category, provisionCalls, landIncomes...
    created: str          # ISO day
    title: str
    mime: str

    @property
    def key_part(self) -> str:
        return f"{self.account}:{self.document_id}"


# What the last listing found, kept for the run's downloads and for
# Diagnose. The uuids stay in memory only, keyed by their digest.
_RUN: dict = {}


def is_safe_url(url: str) -> bool:
    return _host_allows(url, ALLOWED_HOSTS, subdomains=False)


def is_page_url(url: str) -> bool:
    """An address on the portal's own host, not its sign-in."""
    if not is_safe_url(url):
        return False
    return (urlsplit(url).hostname or "").lower() == PAGE_HOST


def tag(value: str) -> str:
    return sha256(("foncia:" + value).encode()).hexdigest()


def looks_signed_out(page) -> bool:
    """True on Okta's sign-in host, the portal's /login route or a page with
    a password field. A page of another site is not a signed-out portal."""
    try:
        url = page.url or ""
    except Exception:
        return True
    if not is_safe_url(url):
        return False
    parts = urlsplit(url)
    if (parts.hostname or "").lower() == LOGIN_HOST:
        return True
    if any(parts.path.lower().startswith(m) for m in LOGIN_URL_MARKERS):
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
    """The portal's home page in a tab of the run's own. The session is a
    cookie, which a new tab shares. True when the tab ended on the portal."""
    try:
        redirects.open_sign_in(page, PAGE, is_safe_url)
    except Exception as e:
        log.info("the portal did not open: %s", type(e).__name__)
    try:
        return is_page_url(page.url or "")
    except Exception:
        return False


# -- inside the page -------------------------------------------------------------

# Reads Okta's access token from its cookie, in the page, and nowhere else.
# A token that expires within a minute counts as none, and ppHeld says
# whether the cookie was there at all, an expired sign-in or no sign-in.
_TOKEN_JS = r"""
  const ppHeld = () => {
    try {
      const raw = document.cookie.split(';').map(c => c.trim())
        .find(c => c.startsWith('okta-token-storage_accessToken='));
      if (!raw) return null;
      return JSON.parse(decodeURIComponent(raw.slice(raw.indexOf('=') + 1)));
    } catch (e) { return null; }
  };
  const ppToken = () => {
    const held = ppHeld();
    if (!held || typeof held.accessToken !== 'string') return '';
    if (typeof held.expiresAt === 'number' && held.expiresAt * 1000 < Date.now() + 60000) return '';
    return held.accessToken;
  };
  const ppAsk = (gateway, query, variables) => fetch(gateway, {
    method: 'POST', credentials: 'omit', redirect: 'error', cache: 'no-store',
    headers: {'Content-Type': 'application/json', 'Accept': 'application/json',
              'Authorization': 'Bearer ' + ppToken()},
    body: JSON.stringify({query, variables})});
"""

# One query to the gateway. Hands back the status and the answer's text,
# and never the token or a header.
_GQL_JS = r"""async ({host, gateway, query, variables}) => {
  if (location.protocol !== 'https:' || location.hostname !== host) {
    return {status: 0, where: 'offsite'};
  }
""" + _TOKEN_JS + r"""
  if (!ppToken()) return {status: 0, where: ppHeld() ? 'expired' : 'notoken'};
  let r;
  try { r = await ppAsk(gateway, query, variables); }
  catch (e) { return {status: 0, where: 'network'}; }
  const ct = (r.headers.get('content-type') || '').toLowerCase();
  if (r.status !== 200) {
    try { if (r.body) await r.body.cancel(); } catch (e) {}
    return {status: r.status, ct};
  }
  return {status: 200, ct, text: await ppText(r)};
}"""

# One document's file. Asks the gateway for its link and GETs the link
# without a cookie, and only on the file host. The link never leaves the
# page, and only the bytes come back, as base64.
_FILE_JS = r"""async ({host, gateway, fileHost, query, hash}) => {
  if (location.protocol !== 'https:' || location.hostname !== host) {
    return {status: 0, where: 'offsite'};
  }
""" + _TOKEN_JS + r"""
  if (!ppToken()) return {status: 0, where: ppHeld() ? 'expired' : 'notoken'};
  let r;
  try { r = await ppAsk(gateway, query, {h: hash}); }
  catch (e) { return {status: 0, where: 'network'}; }
  if (r.status !== 200) {
    try { if (r.body) await r.body.cancel(); } catch (e) {}
    return {status: r.status, where: 'link'};
  }
  let answer;
  try { answer = JSON.parse(await ppText(r)); } catch (e) { return {status: 0, where: 'nolink'}; }
  if (answer && Array.isArray(answer.errors) && answer.errors.length) {
    const codes = answer.errors.map(e => String((e.extensions && e.extensions.code) || ''));
    return {status: 0, where: 'errors', codes};
  }
  const link = answer && answer.data && answer.data.documentURL;
  if (typeof link !== 'string') return {status: 0, where: 'nolink'};
  let u;
  try { u = new URL(link); } catch (e) { return {status: 0, where: 'nolink'}; }
  if (u.protocol !== 'https:' || u.hostname !== fileHost || u.port !== ''
      || u.username !== '' || u.password !== '') {
    return {status: 0, where: 'offhost'};
  }
  let f;
  try { f = await fetch(u.href, {method: 'GET', credentials: 'omit', redirect: 'error',
                                 cache: 'no-store'}); }
  catch (e) { return {status: 0, where: 'network'}; }
  const ct = (f.headers.get('content-type') || '').toLowerCase();
  if (f.status !== 200) {
    try { if (f.body) await f.body.cancel(); } catch (e) {}
    return {status: f.status, where: 'file', ct};
  }
  const buf = await ppRead(f);
  let s = '';
  for (let i = 0; i < buf.length; i += 0x8000) {
    s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
  }
  return {status: 200, ct, b64: btoa(s)};
}"""


# How long a renewed token is waited for after the portal is opened again.
RENEW_SECONDS = 20
_FRESH_JS = r"""() => {""" + _TOKEN_JS + r"""
  return !!ppToken();
}"""


def renew(page) -> bool:
    """Okta's access token lasts minutes, and the page renews it only while
    it is in use. Opening the portal's home page in the run's tab has it
    renewed with its refresh token. True once a token good for more than a
    minute is there. A sign-in it lands on instead is left for the person."""
    if not open_documents(page):
        return False
    for _ in range(RENEW_SECONDS * 2):
        try:
            if page.evaluate(_FRESH_JS):
                _RUN["renewed"] = _RUN.get("renewed", 0) + 1
                return True
        except Exception:
            pass
        if looks_signed_out(page):
            return False
        page.wait_for_timeout(500)
    return False


# Waits before asking again after a fetch that threw. Seen live after a
# burst of calls: the gateway turns them away for a while, without the
# headers a page may read, which the page sees as a network error.
NETWORK_RETRY_MS = (3000, 10000, 30000)
# A pause between list calls, so a listing is not one burst.
LIST_PAUSE_MS = 300


def _in_page(page, ask):
    """intake.evaluate, renewing an expired token once and asking again
    after a network error, as often as NETWORK_RETRY_MS has waits."""
    renewed = False
    waits = list(NETWORK_RETRY_MS)
    while True:
        answer = ask()
        where = answer.get("where") if isinstance(answer, dict) else None
        if where == "expired" and not renewed:
            # A sign-in that will not renew is answered as expired, which
            # the caller says as signed out.
            renewed = True
            if not renew(page):
                return answer
        elif where == "network" and waits:
            page.wait_for_timeout(waits.pop(0))
        else:
            return answer


def _signed_out_errors(errors) -> bool:
    for e in errors or ():
        if not isinstance(e, dict):
            continue
        ext = e.get("extensions") if isinstance(e.get("extensions"), dict) else {}
        code = str(ext.get("code") or "").upper()
        text = str(e.get("message") or "").lower()
        if code in ("UNAUTHENTICATED", "UNAUTHORIZED", "FORBIDDEN") or "unauth" in text:
            return True
    return False


def _gql(page, name: str, variables: dict, what: str):
    """One of QUERIES, asked from inside the page, and its data. Sign-out,
    refusal and anything unreadable are each raised as what they are."""
    if name not in QUERIES or name == "link":
        raise ValueError("refusing a query this app does not send")
    page.wait_for_timeout(LIST_PAUSE_MS)
    try:
        answer = _in_page(page, lambda: intake.evaluate(page, _GQL_JS, {"host": PAGE_HOST, "gateway": GATEWAY,
                                          "query": QUERIES[name], "variables": variables}, limit=LIST_BYTES))
    except intake.TooLarge:
        raise ListStopped(f"Foncia's {what} answer was larger than PaperPull reads") from None
    except Exception as e:
        raise ListStopped(f"Foncia's {what} did not answer ({type(e).__name__})") from None
    if not isinstance(answer, dict):
        raise ListStopped(f"Foncia's {what} did not answer.")
    status, where = answer.get("status"), answer.get("where", "")
    _RUN.setdefault("statuses", {})[name] = status if isinstance(status, int) else -1
    if where in ("notoken", "expired"):
        _RUN["token"] = False
        raise SessionExpired("the MyFoncia page holds no sign-in")
    _RUN["token"] = True
    if where == "offsite":
        raise ListStopped("The MyFoncia tab left my-foncia.fonciamillenium.net.")
    if status == 401:
        raise SessionExpired(f"Foncia answered the {what} as signed out")
    if status == 403:
        raise ListStopped(f"Foncia refused the {what}.")
    if status == 429:
        raise ListStopped("Foncia is limiting requests. Try again later.")
    if status != 200 or "json" not in str(answer.get("ct", "")):
        raise ListStopped(f"Foncia's {what} did not answer.")
    try:
        body = whole_json(json.loads(answer.get("text") or ""))
    except (TypeError, ValueError):
        raise ListStopped(f"Foncia's {what} did not answer as a list.") from None
    if not isinstance(body, dict):
        raise ListStopped(f"Foncia's {what} did not answer as a list.")
    if body.get("errors"):
        if _signed_out_errors(body["errors"]):
            raise SessionExpired(f"Foncia answered the {what} as signed out")
        raise ListStopped(f"Foncia's {what} answered with an error.")
    data = body.get("data")
    if not isinstance(data, dict):
        raise ListStopped(f"Foncia's {what} did not answer as a list.")
    _RUN.setdefault("shapes", {})[name] = shape_of(data)
    return data


# -- the lists -------------------------------------------------------------------

def account_label(uuid: str, quality: str) -> str:
    """Bailleur-73c: the account's quality, and the last three characters
    of the account id its uuid carries, which tell two accounts of one
    quality apart and never change. The digest's when the uuid says none."""
    word = QUALITY_WORDS.get(quality, "Compte")
    tail = ""
    try:
        padded = uuid.replace("-", "+").replace("_", "/")
        held = whole_json(json.loads(intake.decode(padded + "=" * (-len(padded) % 4), limit=4096)))
        account_id = held.get("accountId") if isinstance(held, dict) else None
        if isinstance(account_id, str) and re.fullmatch(r"[A-Za-z0-9]{3,64}", account_id):
            tail = account_id[-3:].lower()
    except (ValueError, TypeError):
        tail = ""
    return f"{word}-{tail or tag(uuid)[:3]}"


def _accounts(page) -> list:
    data = _gql(page, "accounts", {"n": MAX_ACCOUNTS, "p": 1}, "accounts list")
    items = data.get("accounts")
    if not isinstance(items, list):
        raise ListStopped("Foncia's accounts answer is not a shape PaperPull knows.")
    if len(items) >= MAX_ACCOUNTS:
        raise ListStopped("Foncia listed more accounts than PaperPull reads.")
    out = []
    for item in items:
        uuid = item.get("uuid") if isinstance(item, dict) else None
        quality = item.get("quality") if isinstance(item, dict) else None
        if not isinstance(uuid, str) or not ACCOUNT_UUID.fullmatch(uuid) \
                or not isinstance(quality, str):
            raise ListStopped("Foncia listed an account PaperPull does not recognize.")
        if uuid not in [u for u, _ in out]:
            out.append((uuid, quality))
    return out


def _categories(page, uuid: str) -> list:
    data = _gql(page, "categories", {"a": uuid}, "document categories")
    account = data.get("account")
    cats = account.get("documentCategories") if isinstance(account, dict) else None
    if not isinstance(cats, list):
        raise ListStopped("Foncia's document categories are not a shape PaperPull knows.")
    out = []
    for c in cats:
        key = c.get("key") if isinstance(c, dict) else None
        stats = c.get("documentStats") if isinstance(c, dict) else None
        count = stats.get("count") if isinstance(stats, dict) else None
        if not isinstance(key, str) or not CATEGORY_KEY.fullmatch(key) \
                or not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise ListStopped("Foncia listed a document category PaperPull does not recognize.")
        out.append((key, count))
    return out


def created_date(value) -> str:
    """The ISO day a createdAt names, in Paris, or "" for anything that is
    not an ISO date or timestamp of a real day."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    match = _CREATED.fullmatch(text)
    if not match:
        return ""
    try:
        day = _date.fromisoformat(match[1])
    except ValueError:
        return ""
    if not (text.endswith("Z") or re.search(r"[+-][0-9]{2}:?[0-9]{2}$", text)):
        return day.isoformat()
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00").replace(" ", "T"))
    except ValueError:
        return ""
    return _paris(moment.astimezone(timezone.utc)).date().isoformat()


def _last_sunday(year: int, month: int) -> int:
    last = _date(year, month, 31)
    return 31 - (last.weekday() + 1) % 7


def _paris(moment: datetime) -> datetime:
    """A moment in UTC as the time in France, which keeps summer time from
    01:00 UTC on the last Sunday of March to 01:00 UTC on the last Sunday
    of October."""
    year = moment.year
    starts = datetime(year, 3, _last_sunday(year, 3), 1, tzinfo=timezone.utc)
    ends = datetime(year, 10, _last_sunday(year, 10), 1, tzinfo=timezone.utc)
    return moment + timedelta(hours=2 if starts <= moment < ends else 1)


def clean_title(name: str) -> str:
    """A file name read as a title, its extension, underscores and runs of
    spaces gone."""
    text = re.sub(r"\.(pdf|docx?|xlsx?|csv|zip)\s*$", "", (name or "").strip(), flags=re.I)
    text = re.sub(r"[_\s]+", " ", text.replace("/", "-").replace("\\", "-")).strip(" .-")
    return text


def _documents(page, uuid: str, key: str, count: int) -> list:
    """Every document of one category, page by page, held to the count the
    categories answer gave, so a list cut short is never read as whole."""
    nodes, after = [], None
    for _ in range(MAX_PAGES):
        variables = {"a": uuid, "c": key, "first": PAGE_SIZE}
        if after:
            variables["after"] = after
        data = _gql(page, "documents", variables, "documents")
        account = data.get("account")
        docs = account.get("documents") if isinstance(account, dict) else None
        edges = docs.get("edges") if isinstance(docs, dict) else None
        info = docs.get("pageInfo") if isinstance(docs, dict) else None
        if not isinstance(edges, list) or not isinstance(info, dict):
            raise ListStopped("Foncia's documents answer is not a shape PaperPull knows.")
        nodes += [e.get("node") if isinstance(e, dict) else None for e in edges]
        if info.get("hasNextPage") is not True:
            break
        after = info.get("endCursor")
        if not isinstance(after, str) or not CURSOR.fullmatch(after) or not edges:
            raise ListStopped("Foncia's documents answer is not a shape PaperPull knows.")
    else:
        raise ListStopped("Foncia listed more pages of documents than PaperPull reads.")
    if len(nodes) != count:
        raise ListStopped("Foncia's documents list did not hold as many documents as "
                          "its category says.")
    out = []
    for n in nodes:
        if not isinstance(n, dict):
            raise ListStopped("Foncia listed a document PaperPull does not recognize.")
        doc_id, file_hash = n.get("id"), n.get("hashFile")
        name, mime = n.get("originalFilename"), n.get("mimeType")
        created = created_date(n.get("createdAt"))
        title = clean_title(name) if isinstance(name, str) else ""
        if (not isinstance(doc_id, str) or not DOCUMENT_ID.fullmatch(doc_id)
                or not isinstance(file_hash, str) or not HASH.fullmatch(file_hash)
                or not isinstance(mime, str) or not created or not title):
            raise ListStopped("Foncia listed a document PaperPull does not recognize.")
        out.append((doc_id, file_hash, created, title, mime.strip().lower()))
    return out


def collect_documents(page) -> list:
    """Every PDF of every category of every account of the sign-in. Raises
    unless every list answered whole. A file that is not a PDF, a .doc or
    a spreadsheet, is counted and left out."""
    _RUN.clear()
    accounts = _accounts(page)
    _RUN["accounts"] = {}
    docs: dict = {}
    not_pdf = 0
    for uuid, quality in accounts:
        who, label = tag(uuid), account_label(uuid, quality)
        _RUN["accounts"][label] = _RUN["accounts"].get(label, 0) + 1
        for key, count in _categories(page, uuid):
            if not count:
                continue
            for doc_id, file_hash, created, title, mime in _documents(page, uuid, key, count):
                if mime != PDF_MIME:
                    # shortcut: only PDFs are saved, as every PaperPull check is a
                    # PDF's; save .doc and .xlsx too if they turn out to matter.
                    not_pdf += 1
                    continue
                raw = RawDoc(doc_id, file_hash, who, label, key, created, title, mime)
                if raw.key_part in docs:
                    # A document listed under two categories is filed once, under
                    # the first.
                    if docs[raw.key_part].hash != raw.hash:
                        raise ListStopped("Foncia listed one document twice, differently.")
                    continue
                docs[raw.key_part] = raw
                if len(docs) > MAX_DOCUMENTS:
                    raise ListStopped("Foncia listed more documents than PaperPull reads.")
    if any(n > 1 for n in _RUN["accounts"].values()):
        raise ListStopped("Two Foncia accounts would carry one name, which PaperPull "
                          "cannot tell apart.")
    _RUN.update(page=page, docs=docs, not_pdf=not_pdf)
    return list(docs.values())


def session_proven(page) -> bool:
    """Whether a signed-in read answered: the accounts list, with at least
    one account in it. Raises what stopped it, so Login can say which."""
    if not _accounts(page):
        raise ListStopped("Foncia listed no account for this sign-in.")
    return True


def listed_now(page, account: str, document_id: str):
    """The document as the portal lists it now, or None when it is not
    listed. Read again when this run's list was of another tab."""
    if _RUN.get("page") is not page:
        collect_documents(page)
    return _RUN["docs"].get(f"{account}:{document_id}")


def last_listing() -> dict:
    """Counts and shapes from the last listing, for Diagnose. Never a value."""
    docs = _RUN.get("docs") or {}
    kinds: dict = {}
    for d in docs.values():
        kinds[d.category_key] = kinds.get(d.category_key, 0) + 1
    return {"accounts": len(_RUN.get("accounts") or {}),
            "documents_total": len(docs),
            "documents_by_foncia_category": kinds,
            "not_pdf": _RUN.get("not_pdf", 0),
            "statuses": dict(_RUN.get("statuses") or {}),
            "token_present": _RUN.get("token"),
            "shapes": dict(_RUN.get("shapes") or {})}


# -- the file ------------------------------------------------------------------

def fetch_file(page, raw: RawDoc) -> bytes:
    """One document's PDF, asked for from inside the page by its hash.
    Raises Refused for anything that is not a PDF, a sign-out included,
    which the list read again tells apart (paperpull_core.refused)."""
    if not HASH.fullmatch(raw.hash or ""):
        raise Refused("not a hash")
    try:
        answer = _in_page(page, lambda: intake.evaluate(page, _FILE_JS, {
            "host": PAGE_HOST, "gateway": GATEWAY, "fileHost": FILE_HOST,
            "query": QUERIES["link"], "hash": raw.hash}, limit=intake.DOCUMENT_BYTES))
    except intake.TooLarge:
        raise Refused("too large") from None
    except Exception as e:
        raise Refused(type(e).__name__) from None
    if not isinstance(answer, dict):
        raise Refused("unreadable")
    if answer.get("status") != 200 or not answer.get("b64"):
        raise Refused("%s %s" % (answer.get("where", ""), answer.get("status")))
    try:
        data = intake.decode(answer["b64"], limit=intake.DOCUMENT_BYTES)
    except Exception:
        raise Refused("unreadable") from None
    if not data.startswith(b"%PDF-"):
        raise Refused("not a pdf")
    return data


def identity_for(doc) -> identity.Identity:
    """What delivery checks the bytes against. The title, as a label only.
    createdAt is the day the document went online, which the PDF need not
    print, so it is not handed over as the document's date."""
    return identity.Identity(kind=str(getattr(doc, "category", "") or ""),
                             label=str(getattr(doc, "title", "") or ""))
