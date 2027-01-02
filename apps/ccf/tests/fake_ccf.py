"""A stand-in for a signed-in CCF window, with invented values only: the
bank's tab and, beside it, the broker's.

Each tab answers the one snippet the app runs in it (ccf_site._ASK_JS),
from the arguments it is given, so the Python side can be driven without a
browser.
"""
import base64
import json
from urllib.parse import parse_qs, urlsplit

from paperpull_core.testkit import text_pdf

import ccf_site as site

BANK = "https://mabanque.ccf.fr/coffre/"
BOURSE = "https://bourse.ccf.fr/documents/12345678"
ACCOUNT = "12345678"
CYPHER = "c3ludGhldGljLWN5cGhlcg%3D%3D"
# Midnight in Paris on 2026-11-17 and 2026-12-04.
NOV_17 = 1794870000000
DEC_04 = 1796338800000


def pdf_for(title: str) -> bytes:
    return text_pdf(["Banque Exemple", title, "Document fictif pour les tests."])


def safe_doc(doc_id, day, doc_type, label="", database="COMCLI"):
    return {"Id": doc_id, "documentType": doc_type, "contractLabel": label or None,
            "dataBase": database, "depositDate": day, "documentName": "x_" + doc_id,
            "mimeType": "application/pdf"}


def ok(body) -> dict:
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    return {"status": 200, "ct": "application/json", "b64": base64.b64encode(data).decode()}


class CDPSession:
    """No browser to pause: redirects.open_sign_in's session answers its
    frame tree and the page's own goto does the load."""

    def send(self, method, params=None):
        return {"frameTree": {"frame": {"id": "main"}}}

    def on(self, *a, **kw):
        pass

    def detach(self):
        pass


class Context:
    def __init__(self, window=None):
        self.window = window
        self.pages = []

    def new_page(self):
        tab = Tab(self.window, "about:blank")
        self.pages.append(tab)
        return tab

    def new_cdp_session(self, page):
        return CDPSession()


class Tab:
    """One tab. `asked` is shared by both, in the order the app asked."""

    def __init__(self, window, url):
        self.window, self.url = window, url
        self.context = window.context
        self.opened = []
        self.closed = False

    # -- what the app may call -------------------------------------------------
    def evaluate(self, js, arg=None):
        assert "fetch(api + path, init)" in js, "only the app's one snippet"
        # Each bank call counts as activity, or the bank signs out mid-run.
        assert "window.dispatchEvent(new Event('scroll'))" in js
        host = urlsplit(self.url).hostname
        if arg["host"] != host:
            return {"status": 0, "where": "offsite"}
        w = self.window
        if arg["kind"] == "bank":
            assert arg["api"] == site.BANK_API
            return w.bank(arg["path"])
        assert arg["api"] == site.BOURSE_API
        return w.bourse(arg["path"])

    def goto(self, url, **kw):
        self.opened.append(url)
        if url.startswith(site.BOURSE_RECEIVER):
            # The receiver takes the cypher once and lands on the documents.
            assert url == site.BOURSE_RECEIVER + CYPHER and self.window.cyphers_given
            self.window.bourse_signed_in = True
            self.url = BOURSE
            return
        self.url = url if self.window.signed_in else "https://mabanque.ccf.fr/auth/login"

    def wait_for_timeout(self, ms):
        pass

    def title(self):
        return "CCF"

    def is_closed(self):
        return self.closed

    def locator(self, selector):
        tab = self

        class _Locator:
            def count(self):
                return 0 if tab.window.signed_in else 1

            def inner_text(self, **kw):
                return ""

            def all_inner_texts(self):
                return []
        return _Locator()

    def close(self):
        raise AssertionError("the app closed the person's tab")

    def on(self, *a, **kw):
        pass

    def remove_listener(self, *a, **kw):
        pass


class FakeWindow:
    """One person: a cheque account's statements, an IFU and a contract in
    the safe, and a PEA with an avis d'opéré and a coupon."""

    def __init__(self, bourse=True):
        self.context = Context(self)
        self.cypher_status = 200   # what the bank answers when asked for Bourse
        self.cyphers_given = 0
        self.signed_in = True
        self.bourse_signed_in = True
        self.safe = {
            "RELEVE": [
                safe_doc("A10001", "2026-11-08", "Relevé compte de chèques", "COMPTE CHEQUES"),
                safe_doc("A10002", "2025-10-08", "Relevé compte de chèques", "COMPTE CHEQUES"),
                safe_doc("A10003", "2026-03-15", "Imprime Fiscal Unique"),
            ],
            "CONTRAT": [safe_doc("C20001", "2024-03-21", "Devoir de Conseil (SFP)", database="JUSTCLI")],
        }
        self.broker = [
            {"id": "P0001", "idObfuscated": "x", "type": None, "typeCode": "AO", "weight": 1,
             "page": 1, "date": NOV_17},
            {"id": "P0002", "idObfuscated": "y", "type": None, "typeCode": "GCPN", "weight": 1,
             "page": 1, "date": DEC_04},
        ]
        self.files = {d["Id"]: pdf_for(d["documentType"]) for rows in self.safe.values() for d in rows}
        self.files.update({d["id"]: pdf_for(d["typeCode"]) for d in self.broker})
        self.down = {}             # doc id -> how many asks fail with a 500
        self.asked = []
        self.bank_tab = Tab(self, BANK)
        self.context.pages.append(self.bank_tab)
        self.bourse_tab = Tab(self, BOURSE)
        if bourse:
            self.context.pages.append(self.bourse_tab)

    def _file(self, doc_id):
        self.asked.append(("file", doc_id))
        if self.down.get(doc_id):
            self.down[doc_id] -= 1
            return {"status": 500, "where": "answer", "ct": "text/html"}
        if doc_id not in self.files:
            return {"status": 404, "where": "answer"}
        return ok(self.files[doc_id])

    def bank(self, path):
        if not self.signed_in:
            return {"status": 401, "where": "answer"}
        if path == site.BOURSE_CYPHER:
            self.asked.append(("cypher", ""))
            if self.cypher_status != 200:
                return {"status": self.cypher_status, "where": "answer"}
            self.cyphers_given += 1
            return ok({"cypher": CYPHER})
        u = urlsplit(path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path.endswith("/content"):
            assert q == {"database": "COMCLI"} or q == {"database": "JUSTCLI"}
            return self._file(u.path.split("/")[-2])
        assert u.path == "/documentapi/api/v2/documents"
        rows = self.safe.get(q["type"], [])
        self.asked.append(("list", q["type"]))
        if q.get("nbResults") == "1" and q.get("order") == "ASC":
            return ok(sorted(rows, key=lambda d: d["depositDate"])[:1])
        y0, y1 = q["startDate"], q["endDate"]
        return ok([d for d in rows if y0 <= d["depositDate"] <= y1])

    def bourse(self, path):
        if not self.bourse_signed_in:
            return {"status": 401, "where": "answer"}
        u = urlsplit(path)
        if u.path == "/me":
            return ok({"accounts": [{"accountNumber": ACCOUNT, "accountType": "PEA"}]})
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if "/pdf/" in u.path:
            assert u.path.startswith(f"/documents/{ACCOUNT}/pdf/")
            doc_id = u.path.rsplit("/", 1)[1]
            assert q["typeDocument"] == next(d["typeCode"] for d in self.broker if d["id"] == doc_id)
            return self._file(doc_id)
        assert u.path == f"/documents/{ACCOUNT}" and q["typeDocument"] == "ZALL"
        self.asked.append(("list", "bourse"))
        return ok(self.broker)
