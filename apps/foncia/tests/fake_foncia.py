"""A stand-in for a signed-in MyFoncia tab, with invented values only.

It answers what the page's own scripts (foncia_site._GQL_JS and _FILE_JS)
would hand back, so the Python side can be driven without a browser.
"""
import base64
import json

from paperpull_core.testkit import text_pdf

import foncia_site as site

TOKEN = "CANARYtok_x9q7"
HOME = "https://my-foncia.fonciamillenium.net/"


def uuid_for(account_id: str, quality: str) -> str:
    raw = json.dumps({"accountId": account_id, "customerId": "c0ffee", "quality": quality})
    return base64.b64encode(raw.encode()).decode().rstrip("=")


CO_OWNER = uuid_for("aaaaaaaaaaaaaaaaaaaa0a1b", "CO_OWNER")
LANDLORD = uuid_for("bbbbbbbbbbbbbbbbbbbb0c2d", "LANDLORD")


def pdf_for(title: str) -> bytes:
    return text_pdf(["Foncia Exemple", title, "Document fictif pour les tests."])


def node(doc_id, name, created, mime="application/pdf", category="x"):
    return {"id": doc_id, "hashFile": "h" + doc_id, "mimeType": mime,
            "originalFilename": name, "category": category, "createdAt": created}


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
    def new_cdp_session(self, page):
        return CDPSession()


class FakePage:
    """A co-owner account with a fund call and an assembly's minutes, and a
    landlord account with two management reports and a spreadsheet."""

    def __init__(self):
        self.context = Context()
        self.url = HOME
        self.cookie = "okta-token-storage_accessToken=" + json.dumps({"accessToken": TOKEN})
        self.accounts = [{"uuid": CO_OWNER, "quality": "CO_OWNER"},
                         {"uuid": LANDLORD, "quality": "LANDLORD"}]
        self.documents = {
            (CO_OWNER, "provisionCalls"): [
                node("d0001", "Appel_de_provisions_charges_courantes_du_01/04/26.pdf",
                     "2026-03-31T22:30:00.000Z")],
            (CO_OWNER, "generalAssembly"): [
                node("d0002", "PV.AGO.12.06.2026.pdf", "2026-06-20T08:00:00.000Z")],
            (CO_OWNER, "maintenanceBook"): [],
            (LANDLORD, "operatingLeaseReport"): [
                node("d0003", "Compte-rendu de gestion  du 01-01-2026 au 31-03-2026.pdf",
                     "2026-04-10T07:00:00.000Z"),
                node("d0004", "Compte-rendu de gestion  du 01-04-2026 au 30-06-2026.pdf",
                     "2026-07-10T07:00:00.000Z"),
                node("d0005", "Etat locatif.xlsx", "2026-07-10T07:00:00.000Z",
                     mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")],
        }
        # The count each category says it holds, when it is not its list's length.
        self.counts = {}
        self.files = {"hd0001": pdf_for("Appel de provisions"), "hd0002": pdf_for("PV AGO"),
                      "hd0003": pdf_for("Compte rendu de gestion T1"),
                      "hd0004": pdf_for("Compte rendu de gestion T2")}
        self.page_size = None      # answer documents in pages of this size
        self.status = {}           # query name or hash -> HTTP status instead of 200
        self.errors = {}           # query name -> GraphQL errors instead of data
        self.asked = []
        self.closed = False
        # The token has expired, and opening the portal renews it, unless
        # renews is False.
        self.expired = False
        self.renews = True
        self.opened = []
        # How many of the next asks throw in the page, as a network error.
        self.flaky = 0

    # -- what intake.evaluate calls -------------------------------------------
    def evaluate(self, js, arg=None):
        if arg is None:
            # site._FRESH_JS, whether a token good for a minute is there.
            return TOKEN in self.cookie and not self.expired
        assert "ppRead" in js, "the page script is not wrapped by intake.reading"
        assert arg["host"] == "my-foncia.fonciamillenium.net"
        assert arg["gateway"] == "https://customer-portal-gateway.prod.fonciamillenium.net/graphql"
        if not self.url.startswith(HOME):
            return {"status": 0, "where": "offsite"}
        if TOKEN not in self.cookie:
            return {"status": 0, "where": "notoken"}
        if self.expired:
            return {"status": 0, "where": "expired"}
        if self.flaky:
            self.flaky -= 1
            return {"status": 0, "where": "network"}
        if "fileHost" in arg:
            assert arg["query"] == site.QUERIES["link"]
            self.asked.append(("file", arg["hash"]))
            status = self.status.get(arg["hash"], 200)
            data = self.files.get(arg["hash"])
            if status != 200 or data is None:
                return {"status": status if status != 200 else 404, "where": "file"}
            return {"status": 200, "ct": "application/pdf", "b64": base64.b64encode(data).decode()}
        name = next(k for k, q in site.QUERIES.items() if q == arg["query"])
        variables = arg["variables"]
        self.asked.append((name, variables))
        if self.status.get(name, 200) != 200:
            return {"status": self.status[name], "ct": "text/html"}
        if name in self.errors:
            body = {"errors": self.errors[name], "data": None}
        else:
            body = {"data": self._answer(name, variables)}
        return {"status": 200, "ct": "application/json", "text": json.dumps(body)}

    def _answer(self, name, v):
        if name == "accounts":
            return {"accounts": self.accounts}
        if name == "categories":
            cats = [{"key": c, "documentStats": {"count": self.counts.get((a, c), len(docs))}}
                    for (a, c), docs in self.documents.items() if a == v["a"]]
            return {"account": {"uuid": v["a"], "documentCategories": cats}}
        docs = self.documents[(v["a"], v["c"])]
        start = int(v.get("after") or 0)
        size = self.page_size or len(docs) or 1
        part = docs[start:start + size]
        more = start + size < len(docs)
        return {"account": {"uuid": v["a"], "documents": {
            "pageInfo": {"endCursor": str(start + size), "hasNextPage": more},
            "edges": [{"node": n} for n in part]}}}

    # -- the rest of a page the app touches -------------------------------------
    def goto(self, url, **kw):
        self.opened.append(url)
        self.url = url
        if self.renews:
            self.expired = False

    def wait_for_timeout(self, ms):
        self.waited = getattr(self, "waited", 0) + ms

    def title(self):
        return "MyFoncia"

    def is_closed(self):
        return self.closed

    def locator(self, selector):
        class _None:
            def count(self):
                return 0

            def inner_text(self, **kw):
                return ""

            def all_inner_texts(self):
                return []
        return _None()

    def close(self):
        raise AssertionError("the app closed the person's tab")

    def on(self, *a, **kw):
        pass

    def remove_listener(self, *a, **kw):
        pass
