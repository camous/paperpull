"""Nexity (Mon espace immo) documents, listed and fetched through the
signed-in tab.

When the site changes, repair this file only.

Built 2026-12-02 against a landlord's management contract, by reading the portal's own calls. No code of anyone else's was
read or copied.

  page      https://mon-espace-immo-particuliers.fr/, a single-page app for
            Nexity's former property managers, Lamy, Oralia and Richardiere.
            Signed in with AWS Cognito (Amplify), which keeps the ID token
            in localStorage under CognitoIdentityServiceProvider.*.idToken
  api       GET /mynexity/api/contracts, every contract of the sign-in, and
            GET /mynexity/api/contracts/{ref}, one contract, whose "url" is
            a one-time sign-in link to the owner space below. Both with
            "Authorization: <ID token>", asked from inside the page
  owner     https://epc.mon-espace-immo-particuliers.fr/PrivateZone/, the
  space     older ASP.NET space the page shows in an iframe, its session a
            cookie. Its documents page, default.aspx?mnd_id=documents-gp&Ref=
            {ref}, lists every document as a link of one of two kinds:
              link   a.js-document-download, data-refdoc and data-refact.
                     DocumentsHandler.ashx?refdocument=&typeCall=GetDownloadLink
                     &Ref= answers JSON {"link": ...}
              get    a[href*=DocumentsHandler.ashx], prefdocument and Ref.
                     ...?prefdocument=&typeCall=GetDocument&Ref= answers 302
            Either way the link is a CloudFront signed URL to the PDF
  file      GET on that link, on document-ged.prd.evoriel.fr

The ID token is read and sent inside the page only, and the one-time link
to the owner space is opened inside it, in an iframe of this app's own, so
neither enters this process. The owner space's handler and the signed link
are asked by the browser itself (page.context.request), with its cookies
and no redirect followed, so only the PDF's bytes come back.

A document's date is the first date its name gives, "Compte-rendu de
gerance du 20/10/2026", "Avis d'echeance du 01/12/2026 au 31/12/2026".

SAFETY. A property manager's portal, which can pay rent and charges, change
bank details, sign, write to the agency and add or remove a contract.
  Strictly READ-ONLY. This app activates no control and submits nothing. It
  GETs the two API routes above, opens the owner space's documents page in
  an iframe it adds and removes, GETs the handler and the signed link of
  each document, and navigates a tab only to the portal's home page. The
  guard below is what Record marks each control a person pressed against.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date as _date
from hashlib import sha256
from typing import Optional
from urllib.parse import urlencode, urlsplit

from paperpull_core import identity, intake, redirects
from paperpull_core.api_census import shape_of
from paperpull_core.controls import AUTH_CONTROL_RE, SETTINGS_CONTROL_RE
from paperpull_core.urls import is_safe_url as _host_allows

log = logging.getLogger("nexity_docs.site")

PAGE_HOST = "mon-espace-immo-particuliers.fr"
EPC_HOST = "epc.mon-espace-immo-particuliers.fr"
# Where the signed links lead. Never a tab of the person's, so it is checked
# here and is not in ALLOWED_HOSTS.
FILE_HOST = "document-ged.prd.evoriel.fr"

PAGE = f"https://{PAGE_HOST}/"
EPC_DOCUMENTS = f"https://{EPC_HOST}/PrivateZone/default.aspx"
HANDLER = f"https://{EPC_HOST}/PrivateZone/Controllers/DocumentsHandler.ashx"
URLS = {"home": PAGE, "login": PAGE, "documents": PAGE}
ALLOWED_HOSTS = (PAGE_HOST, EPC_HOST)
# The sign-in form is the home page itself, told by its password field. A
# forgotten password is the one signed-out page with an address of its own.
LOGIN_URL_MARKERS = ("/mot-de-passe-oublie",)

# The iframe this app adds to open the owner space, and removes.
FRAME_NAME = "paperpull-epc"
CONTRACT_REF = re.compile(r"^[A-Za-z0-9]{6,40}$")
DOCUMENT_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# What each kind of link asks the handler.
CALLS = {"link": ("refdocument", "GetDownloadLink"), "get": ("prefdocument", "GetDocument")}
_DAY = re.compile(r"\b([0-9]{2})[/-]([0-9]{2})[/-]([0-9]{4})\b")

# A document's kind, from its name first, then from the section it is
# listed under. The keys are storage.NEXITY_KINDS's.
KIND_PATTERNS = (
    ("management_report", re.compile(r"compte.?rendu|g[ée]rance", re.I)),
    ("rent_notice", re.compile(r"avis\s+d.{0,2}[ée]ch[ée]ance", re.I)),
    ("lease", re.compile(r"\bbail\b|\bbaux\b|contrats?\s+de\s+location|[ée]tats?\s+des\s+lieux", re.I)),
    ("diagnostic", re.compile(r"diagnostic|performance\s+[ée]nerg|\bdpe\b|amiante|plomb|termite", re.I)),
    ("tax", re.compile(r"fiscal|imp[oô]ts?\b|revenus\s+fonciers|d[ée]claration", re.I)),
)

# How a contract is named in file names and records, by its type.
TYPE_WORDS = {"MANAGEMENT": "Gestion", "RENT": "Location", "TRUSTEE": "Copropriete",
              "TRUSTEE_SYNDICATE": "Copropriete", "NEW": "Achat"}

LIST_BYTES = 4_000_000
LINK_BYTES = 64_000
MAX_CONTRACTS = 50
MAX_DOCUMENTS = 5000
EPC_SECONDS = 30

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


FALLBACK = {"documents_link": "a[href*='/mes-biens/']"}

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
    """Nexity answered as signed out, or the page holds no sign-in."""


class ListStopped(RuntimeError):
    """The contracts or a documents list could not be read whole."""


class Refused(RuntimeError):
    """Nexity did not hand over one document's file."""


@dataclass(frozen=True)
class RawDoc:
    document_id: str
    contract_ref: str     # the activation reference, which the handler is asked by
    account: str          # a digest of the contract's reference
    account_label: str    # its type and the end of its reference, Gestion-ut8
    category_key: str     # a KIND_PATTERNS key, or "other"
    created: str          # ISO day, the first its name gives
    title: str
    link: str             # "link" or "get", which handler call fetches it

    @property
    def key_part(self) -> str:
        return f"{self.account}:{self.link}:{self.document_id}"


# What the last listing found, kept for the run's downloads and for
# Diagnose.
_RUN: dict = {}


def is_safe_url(url: str) -> bool:
    return _host_allows(url, ALLOWED_HOSTS, subdomains=False)


def is_page_url(url: str) -> bool:
    """An address on the portal's own host, not its owner space."""
    if not is_safe_url(url):
        return False
    return (urlsplit(url).hostname or "").lower() == PAGE_HOST


def tag(value: str) -> str:
    return sha256(("nexity:" + value).encode()).hexdigest()


def looks_signed_out(page) -> bool:
    """True on the forgotten-password page or a page with a password field.
    A page of another site is not a signed-out portal."""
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
    """The portal's home page in a tab. The session is in localStorage,
    which a new tab shares. True when the tab ended on the portal."""
    try:
        redirects.open_sign_in(page, PAGE, is_safe_url)
        page.wait_for_load_state("networkidle", timeout=30000)
    except Exception as e:
        log.info("the portal did not open: %s", type(e).__name__)
    try:
        return is_page_url(page.url or "")
    except Exception:
        return False


# -- inside the page -------------------------------------------------------------

# Reads Cognito's ID token for the last user signed in, in the page, and
# nowhere else. A token that expires within a minute counts as none, and
# ppHeld says whether one was there at all, an expired sign-in or none.
_TOKEN_JS = r"""
  const ppHeld = () => {
    try {
      const last = Object.keys(localStorage).find(k =>
        k.startsWith('CognitoIdentityServiceProvider.') && k.endsWith('.LastAuthUser'));
      if (!last) return '';
      const user = localStorage.getItem(last);
      if (!user) return '';
      return localStorage.getItem(last.slice(0, -'LastAuthUser'.length) + user + '.idToken') || '';
    } catch (e) { return ''; }
  };
  const ppToken = () => {
    const held = ppHeld();
    if (!held) return '';
    try {
      const part = held.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
      const exp = JSON.parse(atob(part)).exp;
      if (typeof exp !== 'number' || exp * 1000 < Date.now() + 60000) return '';
    } catch (e) { return ''; }
    return held;
  };
  const ppGet = (path) => fetch('/mynexity/api' + path, {
    method: 'GET', credentials: 'include', redirect: 'error', cache: 'no-store',
    headers: {'Accept': 'application/json', 'Authorization': ppToken(),
              'X-Source': 'monEspaceImmo - Particuliers'}});
"""

_FRESH_JS = r"""() => {""" + _TOKEN_JS + r"""
  return !!ppToken();
}"""

# Every contract, each with its type and whether its own link leads to the
# owner space. Never the link.
_CONTRACTS_JS = r"""async ({host, epcHost, max}) => {
  if (location.protocol !== 'https:' || location.hostname !== host) {
    return {status: 0, where: 'offsite'};
  }
""" + _TOKEN_JS + r"""
  if (!ppToken()) return {status: 0, where: ppHeld() ? 'expired' : 'notoken'};
  const ask = async (path) => {
    let r;
    try { r = await ppGet(path); } catch (e) { return {status: 0, where: 'network'}; }
    if (r.status !== 200) {
      try { if (r.body) await r.body.cancel(); } catch (e) {}
      return {status: r.status};
    }
    try { return {status: 200, body: JSON.parse(await ppText(r))}; }
    catch (e) { return {status: 0, where: 'unreadable'}; }
  };
  const list = await ask('/contracts');
  if (list.status !== 200) return list;
  if (!Array.isArray(list.body)) return {status: 0, where: 'shape'};
  if (list.body.length > max) return {status: 0, where: 'toomany'};
  const contracts = [];
  for (const c of list.body) {
    const ref = c && c.activationReference;
    if (typeof ref !== 'string') return {status: 0, where: 'shape'};
    const one = await ask('/contracts/' + encodeURIComponent(ref));
    if (one.status !== 200) return one;
    let epc = false;
    try {
      const u = new URL(one.body.url);
      epc = u.protocol === 'https:' && u.hostname === epcHost && u.pathname === '/ConnexionToken.aspx';
    } catch (e) {}
    contracts.push({ref, type: typeof c.type === 'string' ? c.type : '', epc});
  }
  return {status: 200, contracts};
}"""

# Opens one contract's owner space in an iframe of this app's own, by the
# contract's one-time link, which never leaves the page.
_OPEN_EPC_JS = r"""async ({host, epcHost, ref, name}) => {
  if (location.protocol !== 'https:' || location.hostname !== host) return {where: 'offsite'};
""" + _TOKEN_JS + r"""
  if (!ppToken()) return {where: ppHeld() ? 'expired' : 'notoken'};
  let r;
  try { r = await ppGet('/contracts/' + encodeURIComponent(ref)); }
  catch (e) { return {where: 'network'}; }
  if (r.status !== 200) return {where: 'status', status: r.status};
  let u;
  try { u = new URL(JSON.parse(await ppText(r)).url); } catch (e) { return {where: 'nolink'}; }
  if (u.protocol !== 'https:' || u.hostname !== epcHost || u.pathname !== '/ConnexionToken.aspx') {
    return {where: 'offhost'};
  }
  const old = document.querySelector('iframe[name="' + name + '"]');
  if (old) old.remove();
  const f = document.createElement('iframe');
  f.name = name;
  f.setAttribute('aria-hidden', 'true');
  f.style.cssText = 'position:absolute;width:1px;height:1px;left:-9999px;border:0';
  f.src = u.href;
  document.body.appendChild(f);
  return {where: 'opened'};
}"""

_CLOSE_EPC_JS = r"""(name) => {
  const f = document.querySelector('iframe[name="' + name + '"]');
  if (f) f.remove();
}"""

# Every document link on the owner space's documents page, with the
# section it is listed under. Each is listed twice, by its name and by its
# icon, and the icon's has no name.
_LIST_JS = r"""({epcHost}) => {
  if (location.protocol !== 'https:' || location.hostname !== epcHost) return {where: 'offsite'};
  if (!location.pathname.startsWith('/PrivateZone/')) return {where: 'signedout'};
  const sectionOf = (a) => {
    for (let el = a; el && el !== document.body; el = el.parentElement) {
      for (let p = el.previousElementSibling; p; p = p.previousElementSibling) {
        if (p.matches('h1, .titleline.semibig')) return (p.textContent || '').replace(/\s+/g, ' ').trim();
      }
    }
    return '';
  };
  const rows = [];
  for (const a of document.querySelectorAll('a.js-document-download')) {
    rows.push({link: 'link', id: a.dataset.refdoc || '', ref: a.dataset.refact || '',
               call: a.dataset.typecall || '', name: (a.textContent || '').replace(/\s+/g, ' ').trim(), section: sectionOf(a)});
  }
  for (const a of document.querySelectorAll('a[href*="DocumentsHandler.ashx"]')) {
    let u;
    try { u = new URL(a.href); } catch (e) { continue; }
    rows.push({link: 'get', id: u.searchParams.get('prefdocument') || '', ref: u.searchParams.get('Ref') || '',
               call: u.searchParams.get('typeCall') || '', name: (a.textContent || '').replace(/\s+/g, ' ').trim(), section: sectionOf(a)});
  }
  return {where: 'ok', rows, menu: !!document.querySelector('a[href*="mnd_id=documents-gp"]')};
}"""


# How long a renewed token is waited for after the portal is opened again.
RENEW_SECONDS = 20


def renew(page) -> bool:
    """Cognito's ID token lasts an hour, and the page renews it with its
    refresh token when it loads. True once a token good for more than a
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


def _in_page(page, ask):
    """intake.evaluate, renewing an expired token once and asking again."""
    answer = ask()
    if isinstance(answer, dict) and answer.get("where") == "expired" and renew(page):
        answer = ask()
    return answer


# -- the lists -------------------------------------------------------------------

def account_label(ref: str, kind: str) -> str:
    """Gestion-ut8: the contract's type and the last three characters of
    its reference, which tell two contracts of one type apart."""
    return f"{TYPE_WORDS.get(kind, 'Contrat')}-{ref[-3:].lower()}"


def _contracts(page) -> list:
    try:
        answer = _in_page(page, lambda: intake.evaluate(page, _CONTRACTS_JS, {"host": PAGE_HOST, "epcHost": EPC_HOST,
                                                "max": MAX_CONTRACTS}, limit=LIST_BYTES))
    except intake.TooLarge:
        raise ListStopped("Nexity's contracts answer was larger than PaperPull reads") from None
    except Exception as e:
        raise ListStopped(f"Nexity's contracts did not answer ({type(e).__name__})") from None
    if not isinstance(answer, dict):
        raise ListStopped("Nexity's contracts did not answer.")
    status, where = answer.get("status"), answer.get("where", "")
    _RUN.setdefault("statuses", {})["contracts"] = status if isinstance(status, int) else -1
    if where in ("notoken", "expired"):
        _RUN["token"] = False
        raise SessionExpired("the Mon espace immo page holds no sign-in")
    _RUN["token"] = True
    if where == "offsite":
        raise ListStopped("The Mon espace immo tab left mon-espace-immo-particuliers.fr.")
    if status in (401, 403):
        raise SessionExpired("Nexity answered the contracts as signed out")
    if status == 429:
        raise ListStopped("Nexity is limiting requests. Try again later.")
    if where == "toomany":
        raise ListStopped("Nexity listed more contracts than PaperPull reads.")
    if status != 200 or not isinstance(answer.get("contracts"), list):
        raise ListStopped("Nexity's contracts did not answer as a list.")
    out = []
    for c in answer["contracts"]:
        ref = c.get("ref") if isinstance(c, dict) else None
        if not isinstance(ref, str) or not CONTRACT_REF.fullmatch(ref):
            raise ListStopped("Nexity listed a contract PaperPull does not recognize.")
        out.append((ref, str(c.get("type") or ""), c.get("epc") is True))
    return out


def _epc_frame(page):
    for frame in page.frames:
        try:
            if frame.name == FRAME_NAME and (urlsplit(frame.url).hostname or "") == EPC_HOST:
                return frame
        except Exception:
            continue
    return None


def _open_epc(page, ref: str):
    """The contract's owner space, in this app's own iframe, signed in."""
    answer = _in_page(page, lambda: intake.evaluate(page, _OPEN_EPC_JS, {"host": PAGE_HOST, "epcHost": EPC_HOST,
                                           "ref": ref, "name": FRAME_NAME}, limit=LIST_BYTES))
    where = answer.get("where") if isinstance(answer, dict) else None
    if where in ("notoken", "expired"):
        raise SessionExpired("the Mon espace immo page holds no sign-in")
    if where != "opened":
        raise ListStopped("Nexity did not open the owner space of a contract.")
    for _ in range(EPC_SECONDS * 2):
        frame = _epc_frame(page)
        if frame is not None and urlsplit(frame.url).path.startswith("/PrivateZone/"):
            return frame
        page.wait_for_timeout(500)
    raise ListStopped("Nexity's owner space did not open in time.")


def doc_date(name: str) -> str:
    """The ISO day of the first real dd/mm/yyyy or dd-mm-yyyy date a name
    gives, or ""."""
    for d, m, y in _DAY.findall(name or ""):
        try:
            return _date(int(y), int(m), int(d)).isoformat()
        except ValueError:
            continue
    return ""


def kind_of(name: str, section: str) -> str:
    for text in (name, section):
        for key, pattern in KIND_PATTERNS:
            if pattern.search(text or ""):
                return key
    return "other"


def clean_title(name: str) -> str:
    text = (name or "").replace("’", "'").replace("/", "-").replace("\\", "-")
    return re.sub(r"\s+", " ", text).strip(" .-")


def _documents(page, ref: str, kind: str) -> list:
    """Every document the owner space lists for one contract."""
    frame = _open_epc(page, ref)
    try:
        try:
            frame.goto(EPC_DOCUMENTS + "?" + urlencode({"mnd_id": "documents-gp", "Ref": ref}),
                       wait_until="domcontentloaded", timeout=30000)
        except Exception as e:
            raise ListStopped(f"Nexity's documents page did not open ({type(e).__name__})") from None
        try:
            answer = intake.evaluate(frame, _LIST_JS, {"epcHost": EPC_HOST}, limit=LIST_BYTES)
        except Exception as e:
            raise ListStopped(f"Nexity's documents page did not answer ({type(e).__name__})") from None
    finally:
        try:
            page.evaluate(_CLOSE_EPC_JS, FRAME_NAME)
        except Exception:
            pass
    where = answer.get("where") if isinstance(answer, dict) else None
    if where == "signedout":
        raise SessionExpired("Nexity's owner space answered as signed out")
    if where != "ok" or not isinstance(answer.get("rows"), list) or not answer.get("menu"):
        raise ListStopped("Nexity's documents page is not one PaperPull knows.")
    _RUN.setdefault("shapes", {})["documents"] = shape_of(answer["rows"][:1])
    who, label = tag(ref), account_label(ref, kind)
    found: dict = {}
    for row in answer["rows"]:
        link, doc_id = row.get("link"), row.get("id")
        if (link not in CALLS or row.get("call") != CALLS[link][1]
                or not isinstance(doc_id, str) or not DOCUMENT_ID.fullmatch(doc_id)
                or row.get("ref") != ref):
            raise ListStopped("Nexity listed a document PaperPull does not recognize.")
        name = clean_title(row.get("name") or "")
        held = found.get((link, doc_id))
        if held and name and held["name"] and held["name"] != name:
            raise ListStopped("Nexity listed one document twice, differently.")
        if not held or not held["name"]:
            found[(link, doc_id)] = {"name": name, "section": str(row.get("section") or "")}
    out = []
    for (link, doc_id), row in found.items():
        created = doc_date(row["name"])
        if not row["name"] or not created:
            raise ListStopped("Nexity listed a document without a name or a date.")
        out.append(RawDoc(doc_id, ref, who, label, kind_of(row["name"], row["section"]),
                          created, row["name"], link))
    return out


def collect_documents(page) -> list:
    """Every document of every contract whose owner space PaperPull reads.
    Raises unless every list answered whole."""
    _RUN.clear()
    contracts = _contracts(page)
    docs: dict = {}
    not_read = 0
    for ref, kind, epc in contracts:
        if not epc:
            # shortcut: only contracts kept in the owner space (landlord management) are
            # read; read the others' /contracts/{ref}/documents once an account has one.
            not_read += 1
            continue
        for raw in _documents(page, ref, kind):
            docs.setdefault(raw.key_part, raw)
            if len(docs) > MAX_DOCUMENTS:
                raise ListStopped("Nexity listed more documents than PaperPull reads.")
    labels = [account_label(r, k) for r, k, _ in contracts]
    if len(set(labels)) != len(labels):
        raise ListStopped("Two Nexity contracts would carry one name, which PaperPull "
                          "cannot tell apart.")
    _RUN.update(page=page, docs=docs, contracts=len(contracts), not_read=not_read)
    return list(docs.values())


def session_proven(page) -> bool:
    """Whether a signed-in read answered: the contracts list, with at least
    one contract in it. Raises what stopped it, so Login can say which."""
    if not _contracts(page):
        raise ListStopped("Nexity listed no contract for this sign-in.")
    return True


def listed_now(page, account: str, link: str, document_id: str):
    """The document as the owner space lists it now, or None when it is not
    listed. Read again when this run's list was of another tab."""
    if _RUN.get("page") is not page:
        collect_documents(page)
    return _RUN["docs"].get(f"{account}:{link}:{document_id}")


def last_listing() -> dict:
    """Counts and shapes from the last listing, for Diagnose. Never a value."""
    docs = _RUN.get("docs") or {}
    kinds: dict = {}
    for d in docs.values():
        kinds[d.category_key] = kinds.get(d.category_key, 0) + 1
    return {"accounts": _RUN.get("contracts", 0),
            "documents_total": len(docs),
            "documents_by_nexity_kind": kinds,
            "not_read": _RUN.get("not_read", 0),
            "statuses": dict(_RUN.get("statuses") or {}),
            "token_present": _RUN.get("token"),
            "shapes": dict(_RUN.get("shapes") or {})}


# -- the file ------------------------------------------------------------------

def _signed(link) -> bool:
    try:
        parts = urlsplit(link)
    except (TypeError, ValueError):
        return False
    return (parts.scheme == "https" and parts.hostname == FILE_HOST and parts.port is None
            and not parts.username and not parts.password)


def fetch_file(page, raw: RawDoc) -> bytes:
    """One document's PDF. The owner space's handler is asked for its
    signed link and the link for the bytes, both by the browser, with its
    cookies and no redirect followed. Raises Refused for anything that is
    not a PDF, a sign-out included, which the list read again tells apart
    (paperpull_core.refused)."""
    if raw.link not in CALLS or not DOCUMENT_ID.fullmatch(raw.document_id or "") \
            or not CONTRACT_REF.fullmatch(raw.contract_ref or ""):
        raise Refused("not a document")
    param, call = CALLS[raw.link]
    ask = HANDLER + "?" + urlencode({param: raw.document_id, "typeCall": call,
                                     "Ref": raw.contract_ref})
    try:
        resp = page.context.request.get(ask, max_redirects=0, timeout=30000)
        if raw.link == "link":
            link = (intake.json_of(resp, LINK_BYTES) or {}).get("link") if resp.status == 200 else None
        else:
            link = (redirects.leads_to(ask, resp.headers) or None) if resp.status in (301, 302, 303, 307) else None
        if not _signed(link):
            raise Refused(f"no link {resp.status}")
        got = page.context.request.get(link, max_redirects=0, timeout=60000)
        if got.status != 200:
            raise Refused(f"file {got.status}")
        data = intake.body(got, intake.DOCUMENT_BYTES)
    except Refused:
        raise
    except intake.TooLarge:
        raise Refused("too large") from None
    except Exception as e:
        raise Refused(type(e).__name__) from None
    # A lease arrives as a ZIP of the lease and its annexes, which the run
    # opens or keeps whole for review (receipt_pdf.open_zip).
    if not data.startswith((b"%PDF-", b"PK\x03\x04")):
        raise Refused("not a pdf")
    return data


def identity_for(doc) -> identity.Identity:
    """What delivery checks the bytes against. The day the name gives is
    not always printed as such, a notice's period or a report's date of
    issue, so it is a label like the rest of the name, not a date."""
    return identity.Identity(kind=str(getattr(doc, "category", "") or ""),
                             label=str(getattr(doc, "title", "") or ""))
