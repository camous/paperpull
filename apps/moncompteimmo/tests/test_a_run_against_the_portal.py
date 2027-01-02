"""Login, Discover, Pilot and the download path against a stand-in Mon
Compte Immo tab. Invented documents and PDFs only
(fake_moncompteimmo.FakePage)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import storage  # noqa: F401  binds this provider's AppSpec
import moncompteimmo_docs as app_mod
import moncompteimmo_site as site
from fake_moncompteimmo import FakePage, row
from paperpull_core import delivery
from paperpull_core.testkit import StrictDelivery


@pytest.fixture
def run(monkeypatch, tmp_path):
    site._RUN.clear()

    def make(page=None, *argv):
        page = page or FakePage()
        config = tmp_path / "config.json"
        config.write_text(json.dumps({"owner": "Synthetic Owner", "output_dir": str(tmp_path),
                                      "min_pdf_bytes": 100}), encoding="utf-8")
        args = app_mod.build_parser().parse_args(["--config", str(config), *argv])
        monkeypatch.setattr(app_mod.App, "_setup_logging", lambda self: None)
        app = app_mod.App(args)
        app._work_page = page
        monkeypatch.setattr(app, "page", lambda: page)
        monkeypatch.setattr(app, "_delay", lambda *a, **kw: None)
        return app, page
    yield make
    site._RUN.clear()


def pdfs(root):
    return sorted(p for p in Path(root).rglob("*.pdf") if p.is_file())


def test_login_says_success_only_after_the_documents_page_answered(run, capsys):
    app, page = run()
    app.cmd_login()
    assert "Success" in capsys.readouterr().out
    assert page.asked == [("documents", None)]


def test_login_never_says_success_when_signed_out(run, capsys):
    page = FakePage()
    page.signed_in = False
    app, _ = run(page)
    app.cmd_login()
    assert "Success" not in capsys.readouterr().out


def test_discover_lists_every_document_and_routes_it(run):
    app, _ = run()
    app.cmd_discover(quiet=True)
    docs = {d["document_id"]: d for d in app.discovery.data.values()}
    assert {k: d["category"] for k, d in docs.items()} == {
        "1001": "Management Report", "1002": "Management Report", "1003": "Owner Payment",
        "1004": "Lease", "1005": "Insurance"}
    assert docs["1001"]["date"] == "2026-11-30"
    assert docs["1001"]["title"] == "CRG du 30-11-2026"


@pytest.mark.parametrize("spoil", [
    lambda p: p.rows.append(row("1009", "31/02/2026", "Sans date", "Bail")),
    lambda p: p.rows.append(row("1009", "01/01/2026", "", "Bail")),
    lambda p: p.rows.append(row("1009", "01/01/2026", "Autre", "Bail", section="ELSEWHERE")),
    lambda p: p.rows.append(row("1001", "01/01/2026", "Encore", "Bail")),
    lambda p: p.rows.append(row("x1", "01/01/2026", "Bizarre", "Bail")),
])
def test_a_list_it_does_not_recognize_stops_discovery(run, spoil):
    page = FakePage()
    spoil(page)
    app, _ = run(page)
    with pytest.raises(SystemExit):
        app.cmd_discover(quiet=True)
    assert not app.discovery.data


def test_a_pilot_saves_each_pdf_in_its_kind_folder_and_a_second_skips_them(run, tmp_path):
    app, page = run()
    app.cmd_discover(quiet=True)
    app.process(app._select())
    saved = pdfs(tmp_path)
    assert len(saved) == 5
    assert {p.parent.name for p in saved} == {"Comptes rendus de gestion", "Acomptes proprietaire",
                                             "Baux et etats des lieux", "Assurances"}
    fetched = len([a for a in page.asked if a[0] == "file"])
    app2, _ = run(page)
    app2.cmd_discover(quiet=True)
    app2.process(app2._select())
    assert app2.stats["skipped_completed"] == 5
    assert len([a for a in page.asked if a[0] == "file"]) == fetched


def test_a_document_listed_again_under_a_new_id_is_not_saved_twice(run, tmp_path):
    app, page = run()
    app.cmd_discover(quiet=True)
    app.process(app._select())
    before = pdfs(tmp_path)
    # The portal renumbers every document, with the same files behind them.
    for old in list(page.files):
        new = str(int(old) + 5000)
        page.rows = [r.replace("-%s\"" % old, "-%s\"" % new).replace("(%s)" % old, "(%s)" % new)
                     for r in page.rows]
        page.files[new] = page.files.pop(old)
    app2, _ = run(page)
    app2.cmd_discover(quiet=True)
    app2.process(app2._select())
    assert pdfs(tmp_path) == before
    assert app2.stats["new_files"] == [] and app2.stats["skipped_completed"] == 10
    assert all(r["downloaded_ok"] for r in app2.progress.data.values())


def test_a_run_reaches_the_capture_with_arguments_it_accepts(run, monkeypatch):
    spy = StrictDelivery().install(monkeypatch)
    app, page = run()
    app.cmd_discover(quiet=True)
    docs = app._select()
    app.process(docs)
    assert [c.name for c in spy.calls] == ["place"] * len(docs)
    for call, d in zip(spy.calls, docs):
        assert call.arguments["data"] == page.files[d.document_id]
        assert call.arguments["expect"] == site.identity_for(d)
        assert call.arguments["strict"] is True


def test_the_core_refusing_it_is_a_wrong_document_not_a_save(run, monkeypatch):
    StrictDelivery(outcome=delivery.WRONG).install(monkeypatch)
    app, _ = run()
    app.cmd_discover(quiet=True)
    app.process(app._select()[:1])
    assert app.stats["failed"] == 1 and app.stats["wrong_document"] == 1
    assert not app.stats["new_files"]


def test_a_server_error_once_is_asked_again(run, tmp_path):
    page = FakePage()
    page.down["1001"] = 1
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    app.process(app._select())
    assert len(pdfs(tmp_path)) == 5 and app.stats["failed"] == 0


def test_a_refused_file_is_tried_again_next_run(run, tmp_path):
    page = FakePage()
    page.down["1002"] = 2
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    app.process(app._select())
    assert app.stats["failed"] == 1 and len(pdfs(tmp_path)) == 4
    app2, _ = run(page)
    app2.cmd_discover(quiet=True)
    app2.process(app2._select())
    assert len(pdfs(tmp_path)) == 5


def test_a_sign_out_while_downloading_stops_the_run(run, tmp_path):
    page = FakePage()
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    page.signed_in = False
    with pytest.raises(SystemExit):
        app.process(app._select())
    assert not pdfs(tmp_path)


def test_bytes_that_are_not_a_pdf_are_refused(run):
    page = FakePage()
    page.files["1001"] = b"<html>signed out</html>"
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    raw = next(r for r in site._RUN["docs"].values() if r.document_id == "1001")
    with pytest.raises(site.Refused):
        site.fetch_file(page, raw)
