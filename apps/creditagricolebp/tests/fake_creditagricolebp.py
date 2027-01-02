"""A stand-in for a signed-in Crédit Agricole tab, with invented values only.

It answers the session and the document hub the browser is asked for
(page.context.request), and shows the hub's frame once the documents page
is opened, so the Python side can be driven without a browser.
"""
import json
from urllib.parse import parse_qs, unquote, urlsplit

from paperpull_core.testkit import text_pdf

import creditagricolebp_site as site

CURRENT = "CCOU 12345678901 S.A.S. EXEMPLE"
SECURITIES = "TITR 98765432109 S.A.S. EXEMPLE"


def pdf_for(title: str) -> bytes:
    return text_pdf(["Credit Agricole Exemple", title, "Document fictif pour les tests."])


def doc(doc_id, name, category, doc_type, contract=CURRENT, created="2026-11-06"):
    return {"id": doc_id, "key": "key0" + doc_id + ".abcdef", "origine": "EDOC",
            "formatDocument": "application/pdf", "idCategorie": category,
            "idTypeDocument": doc_type, "libelle": name, "dateCreation": created,
            "contrat": {"id": "contract-" + contract.split()[1], "libelle": contract} if contract else None,
            "titulaire": {"id": "t", "libelle": "S.A.S. EXEMPLE"}, "documentLu": True}


class Response:
    def __init__(self, status=200, body=b"", headers=None):
        self.status, self._body = status, body
        self.headers = headers or {}
        self.ok = 200 <= status < 300

    def body(self):
        return self._body

    def text(self):
        return self._body.decode()

    def json(self):
        return json.loads(self._body)

    def dispose(self):
        pass


class Request:
    def __init__(self, page):
        self.page = page

    def get(self, url, max_redirects=None, timeout=None, headers=None):
        assert max_redirects == 0, "a redirect would take the browser's cookies elsewhere"
        page, parts = self.page, urlsplit(url)
        assert site.is_safe_url(url), "only the client space and its hub are asked"
        if parts.path == "/bff/api/security/user":
            page.asked.append(("user", None))
            if not page.signed_in:
                return Response(401)
            return Response(200, json.dumps({"marche": page.marche, "id": "u"}).encode())
        assert parts.hostname == site.HUB_HOST
        if page.busy:
            page.busy -= 1
            return Response(429, b"<html></html>")
        if not page.signed_in or page.lapsed:
            return Response(500, b'{"status":500}', {"content-type": "application/json"})
        if parts.path.endswith("/hub/documents"):
            page.asked.append(("documents", None))
            return Response(200, json.dumps({"dispoDnc": False, "listeDocument": page.documents}).encode(),
                            {"content-type": "application/json"})
        assert "/hub/download_document/" in parts.path
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        listed = next(d for d in page.documents if d["id"] == q["document_id"])
        assert q["key_id"] == listed["key"] and q["categorie_id"] == listed["idCategorie"]
        assert q["origine"] == "EDOC" and q["format"] == "application/pdf"
        page.asked.append(("file", unquote(parts.path.rsplit("/", 1)[1])))
        if page.store_down.get(q["document_id"]):
            # The hub's document store failing, which it says with an error page.
            page.store_down[q["document_id"]] -= 1
            return Response(500, b"<html></html>", {"content-type": "text/html;charset=UTF-8"})
        status = page.status.get(q["document_id"], 200)
        if status != 200:
            return Response(status, b"<html></html>")
        return Response(200, page.files[q["document_id"]], {"content-type": "application/pdf"})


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
    def __init__(self, page):
        self.request = Request(page)

    def new_cdp_session(self, page):
        return CDPSession()


class Frame:
    url = "https://%s/ca-paris/fe/home/documents" % site.HUB_HOST


class FakePage:
    """A Banque Privee space with two statements, an invoice statement, a
    securities statement, a tax form and a document of no one contract."""

    def __init__(self):
        self.url = "https://%s/ca-paris/banque-privee/synthese" % site.PAGE_HOST
        self.signed_in = True
        self.marche = "BANQUE_PRIVEE"
        self.lapsed = False
        self.renews = True
        self.busy = 0
        self.documents = [
            doc("100000001", "Relevé n°011 du 05/11/2026", "00008", "00004"),
            doc("100000002", "Relevé n°010 du 05/10/2026", "00008", "00004", created="2026-10-06"),
            doc("100000003", "E-Relevés de factures", "00013", "00004", created="2026-11-05"),
            doc("100000004", "E-Relevés comptes TITRES (30/09/2026)", "00009", "00004", SECURITIES),
            doc("100000005", "E-IFU - 2025(31/03/2026)", "00009", "00006", SECURITIES),
            doc("100000006", "Questionnaire ESG", "00000", "00016", None, created="2025-06-01"),
        ]
        self.files = {d["id"]: pdf_for(d["libelle"]) for d in self.documents}
        self.status = {}
        self.store_down = {}       # doc id -> how many asks the store fails
        self.frames = [self]
        self.opened = []
        self.asked = []
        self.context = Context(self)

    def goto(self, url, **kw):
        self.opened.append(url)
        self.url = url
        if self.signed_in and self.renews:
            self.lapsed = False
            self.frames = [self, Frame()]

    def wait_for_timeout(self, ms):
        pass

    def title(self):
        return "Crédit Agricole"

    def is_closed(self):
        return False

    def evaluate(self, *a, **kw):
        raise AssertionError("this app runs nothing inside the page")

    def locator(self, selector):
        page = self

        class _Locator:
            def count(self):
                return 0 if page.signed_in else 1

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
