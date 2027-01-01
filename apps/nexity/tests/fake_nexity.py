"""A stand-in for a signed-in Mon espace immo tab, with invented values only.

It answers what the page scripts of nexity_site would hand back, holds the
owner space's iframe once the app opens it, and answers the handler and the
signed links the browser is asked for, so the Python side can be driven
without a browser.
"""
import json
from urllib.parse import parse_qs, urlsplit

from paperpull_core.testkit import text_pdf

import nexity_site as site

HOME = "https://mon-espace-immo-particuliers.fr/"
CONTRACT = "001TESTREF0AB1"
OTHER_CONTRACT = "001TESTREF0CD2"
SIGNED = "https://document-ged.prd.evoriel.fr/std/PDF/ORA/%s.pdf?Expires=1&Signature=x&Key-Pair-Id=k"


def pdf_for(title: str) -> bytes:
    return text_pdf(["Oralia Exemple", title, "Document fictif pour les tests."])


def zip_of(*members) -> bytes:
    import io
    import zipfile
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for i, data in enumerate(members):
            z.writestr("piece%d.pdf" % i, data)
    return out.getvalue()


def row(link, doc_id, name, section, ref=CONTRACT):
    call = site.CALLS[link][1]
    return [{"link": link, "id": doc_id, "ref": ref, "call": call, "name": name, "section": section},
            # Each document is linked twice, by its name and by its icon.
            {"link": link, "id": doc_id, "ref": ref, "call": call, "name": "", "section": section}]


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

    def get(self, url, max_redirects=None, timeout=None):
        assert max_redirects == 0, "a redirect would take the browser's cookies elsewhere"
        page, parts = self.page, urlsplit(url)
        page.asked.append(("get", parts.hostname))
        if parts.hostname == site.EPC_HOST:
            assert parts.path == "/PrivateZone/Controllers/DocumentsHandler.ashx"
            q = {k: v[0] for k, v in parse_qs(parts.query).items()}
            link = "link" if "refdocument" in q else "get"
            doc_id = q.get("refdocument") or q.get("prefdocument")
            assert q["typeCall"] == site.CALLS[link][1] and q["Ref"] in page.contracts
            if page.status.get(doc_id, 200) != 200 or doc_id not in page.files:
                return Response(page.status.get(doc_id, 404), b"<html></html>")
            target = page.links.get(doc_id, SIGNED % doc_id)
            if link == "link":
                return Response(200, json.dumps({"link": target}).encode(),
                                {"content-type": "text/html; charset=utf-8"})
            return Response(302, b"", {"location": target})
        assert parts.hostname == site.FILE_HOST, "only the signed link's host is fetched"
        doc_id = parts.path.rsplit("/", 1)[1].split(".")[0]
        return Response(200, page.files[doc_id], {"content-type": "binary/octet-stream"})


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
    """The owner space, in the iframe the app adds."""

    def __init__(self, page):
        self.page, self.name = page, site.FRAME_NAME
        self.url = "https://%s/PrivateZone/default.aspx" % site.EPC_HOST
        self.ref = None

    def goto(self, url, **kw):
        parts = urlsplit(url)
        assert parts.hostname == site.EPC_HOST
        self.ref = parse_qs(parts.query)["Ref"][0]
        self.url = url

    def evaluate(self, js, arg=None):
        assert "ppRead" in js, "the page script is not wrapped by intake.reading"
        if self.page.signed_out_epc:
            return {"where": "signedout"}
        return {"where": "ok", "menu": True, "rows": list(self.page.documents.get(self.ref, []))}


class FakePage:
    """One management contract with two management reports, a rent notice,
    a lease that arrives as a ZIP of two PDFs and a diagnostic."""

    def __init__(self):
        self.url = HOME
        self.token = True
        self.contracts = {CONTRACT: "MANAGEMENT"}
        self.epc = {CONTRACT: True}
        self.documents = {CONTRACT: [
            *row("link", "ORA0001", "Compte-rendu de gérance du 20/10/2026", "Compte rendu de gérance"),
            *row("link", "ORA0002", "Compte-rendu de gérance du 21/07/2026", "Compte rendu de gérance"),
            *row("get", "500001", "Avis d’échéance du 01/12/2026 au 31/12/2026", "Avis d'échéance"),
            *row("link", "ORA0003", "Bail du 14/09/2026", "Mes contrats de location"),
            *row("link", "XGE0004", "Performance Energetique - Valide du 01/02/2025 au 01/02/2035",
                 "Mes diagnostics"),
        ]}
        self.files = {"ORA0001": pdf_for("Compte rendu de gerance octobre"),
                      "ORA0002": pdf_for("Compte rendu de gerance juillet"),
                      "500001": pdf_for("Avis d echeance decembre"),
                      "ORA0003": zip_of(pdf_for("Bail"), pdf_for("Annexe")),
                      "XGE0004": pdf_for("Diagnostic de performance energetique")}
        self.links = {}            # doc id -> a signed link other than the usual
        self.status = {}           # doc id -> handler status instead of 200
        self.signed_out_epc = False
        self.expired = False
        self.renews = True
        self.frames_ = [self]
        self.opened = []
        self.asked = []
        self.context = Context(self)
        self.name = ""

    @property
    def frames(self):
        return self.frames_

    def evaluate(self, js, arg=None):
        if arg is None and "ppToken" in js:
            return self.token and not self.expired
        if js == site._CLOSE_EPC_JS:
            self.frames_ = [self]
            return None
        assert "ppRead" in js, "the page script is not wrapped by intake.reading"
        assert arg["host"] == site.PAGE_HOST and arg["epcHost"] == site.EPC_HOST
        if not self.url.startswith(HOME):
            return {"status": 0, "where": "offsite"}
        if not self.token:
            return {"status": 0, "where": "notoken"}
        if self.expired:
            return {"status": 0, "where": "expired"}
        if "createElement('iframe')" in js:
            self.asked.append(("open", arg["ref"]))
            if not self.epc.get(arg["ref"]):
                return {"where": "offhost"}
            self.frames_ = [self, Frame(self)]
            return {"where": "opened"}
        self.asked.append(("contracts", None))
        return {"status": 200, "contracts": [{"ref": r, "type": t, "epc": self.epc.get(r, False)}
                                             for r, t in self.contracts.items()]}

    # -- the rest of a page the app touches -------------------------------------
    def goto(self, url, **kw):
        self.opened.append(url)
        self.url = url
        if self.renews:
            self.expired = False

    def wait_for_timeout(self, ms):
        pass

    def title(self):
        return "Mon espace immo"

    def is_closed(self):
        return False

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
