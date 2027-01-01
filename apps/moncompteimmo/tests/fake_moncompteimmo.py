"""A stand-in for a signed-in Mon Compte Immo tab, with invented values only.

It answers the documents page and the files the browser is asked for
(page.context.request), so the Python side can be driven without a browser.
"""
from html import escape
from urllib.parse import urlsplit

from paperpull_core.testkit import text_pdf

import moncompteimmo_site as site

HOME = "https://www.moncompte.immo/Home/Synthese"


def pdf_for(title: str) -> bytes:
    return text_pdf(["Agence Exemple", title, "Document fictif pour les tests."])


def row(doc_id, day, name, doc_type, section="PERSONAL"):
    # Each document's row links it once, by its name.
    return ('<tr class="noread" data-section="%s" data-type="%s"><td><span id="document-date-%s">'
            ' %s </span></td><td><span id="document-subject-%s"><a onclick="openDocument(%s)" '
            'href="#">%s</a></span></td></tr>' % (section, escape(doc_type), doc_id, day, doc_id,
                                                  doc_id, escape(name)))


class Response:
    def __init__(self, status=200, body=b"", headers=None):
        self.status, self._body = status, body
        self.headers = headers or {}
        self.ok = 200 <= status < 300

    def body(self):
        return self._body

    def text(self):
        return self._body.decode()

    def dispose(self):
        pass


class Request:
    def __init__(self, page):
        self.page = page

    def get(self, url, max_redirects=None, timeout=None, headers=None):
        assert max_redirects == 0, "a redirect would take the browser's cookies elsewhere"
        page, parts = self.page, urlsplit(url)
        assert parts.hostname == site.PAGE_HOST
        if not page.signed_in:
            return Response(302, b"", {"location": "/Login?ReturnUrl=%2fHome%2fDocuments"})
        if parts.path == "/Home/Documents":
            page.asked.append(("documents", None))
            html = ('<html><body><a href="/Home/Documents">Documents</a><table><tbody>%s'
                    '</tbody></table></body></html>' % "".join(page.rows))
            return Response(200, html.encode(), {"content-type": "text/html; charset=utf-8"})
        assert parts.path.startswith("/Home/GetDoc/")
        doc_id = parts.path.rsplit("/", 1)[1]
        page.asked.append(("file", doc_id))
        if page.down.get(doc_id):
            page.down[doc_id] -= 1
            return Response(500, b"<html></html>", {"content-type": "text/html"})
        if doc_id not in page.files:
            return Response(404, b"<html></html>")
        return Response(200, page.files[doc_id], {"content-type": "application/pdf"})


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


class FakePage:
    """One owner's mandate: two management reports, an owner's payment
    letter, a lease and an insurance certificate."""

    def __init__(self):
        self.url = HOME
        self.signed_in = True
        self.rows = [
            row("1001", "30/11/2026", "CRG du 30/11/2026", "Compte Rendu de Gestion"),
            row("1002", "30/10/2026", "CRG du 30/10/2026", "Compte Rendu de Gestion"),
            row("1003", "12/11/2026", "Courrier information acompte", "Acompte propriétaire"),
            row("1004", "03/04/2026", "Bail", "Bail"),
            row("1005", "30/03/2026", "PNO", "Attestation assurance multirisque habitation"),
        ]
        self.files = {i: pdf_for("Document %s" % i) for i in ("1001", "1002", "1003", "1004", "1005")}
        self.down = {}             # doc id -> how many asks fail with a 500
        self.opened = []
        self.asked = []
        self.context = Context(self)

    def goto(self, url, **kw):
        self.opened.append(url)
        self.url = url if self.signed_in else "https://www.moncompte.immo/Login"

    def wait_for_timeout(self, ms):
        pass

    def title(self):
        return "Documents"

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
