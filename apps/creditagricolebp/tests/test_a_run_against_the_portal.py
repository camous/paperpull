"""Login, Discover, Pilot and the download path against a stand-in Crédit
Agricole tab. Invented contracts, documents and PDFs only
(fake_creditagricolebp.FakePage)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import storage  # noqa: F401  binds this provider's AppSpec
import creditagricolebp_docs as app_mod
import creditagricolebp_site as site
from fake_creditagricolebp import CURRENT, FakePage, doc
from paperpull_core import delivery
from paperpull_core.testkit import StrictDelivery


@pytest.fixture
def run(monkeypatch, tmp_path):
    site._RUN.clear()
    monkeypatch.setattr(site, "HUB_SECONDS", 1)

    def make(page=None, *argv, espace=None):
        page = page or FakePage()
        cfg = {"owner": "Synthetic Owner", "output_dir": str(tmp_path), "min_pdf_bytes": 100}
        if espace:
            cfg["espace"] = espace
        config = tmp_path / "config.json"
        config.write_text(json.dumps(cfg), encoding="utf-8")
        args = app_mod.build_parser().parse_args(["--config", str(config), *argv])
        monkeypatch.setattr(app_mod.App, "_setup_logging", lambda self: None)
        app = app_mod.App(args)
        app._work_page = page
        monkeypatch.setattr(app, "page", lambda: page)
        monkeypatch.setattr(app, "_delay", lambda *a, **kw: None)
        return app, page
    yield make
    site._RUN.clear()
    site.configure("ca-paris", "banque-privee")


def pdfs(root):
    return sorted(p for p in Path(root).rglob("*.pdf") if p.is_file())


def test_login_says_success_only_after_the_documents_list_answered(run, capsys):
    app, page = run()
    app.cmd_login()
    assert "Success" in capsys.readouterr().out
    assert [a[0] for a in page.asked] == ["user", "documents"]


@pytest.mark.parametrize("spoil", [
    lambda p: setattr(p, "signed_in", False),
    lambda p: (setattr(p, "lapsed", True), setattr(p, "renews", False)),
])
def test_login_never_says_success_when_signed_out(run, capsys, spoil):
    page = FakePage()
    spoil(page)
    app, _ = run(page)
    app.cmd_login()
    assert "Success" not in capsys.readouterr().out


def test_discover_lists_every_document_and_routes_it(run):
    app, _ = run()
    app.cmd_discover(quiet=True)
    docs = {d["document_id"]: d for d in app.discovery.data.values()}
    assert {k: d["category"] for k, d in docs.items()} == {
        "100000001": "Statement", "100000002": "Statement", "100000003": "Fee Statement",
        "100000004": "Securities Statement", "100000005": "Tax Document",
        "100000006": "Other Document"}
    assert docs["100000001"]["date"] == "2026-11-05"
    assert docs["100000003"]["date"] == "2026-11-05"
    assert docs["100000005"]["date"] == "2026-03-31"
    assert docs["100000001"]["account"] == "CCOU-901"
    assert docs["100000006"]["account"] == "Banque"
    assert "12345678901" not in json.dumps(app.discovery.data)


def test_the_other_space_of_the_sign_in_stops_discovery_and_is_never_switched(run, capsys):
    page = FakePage()
    page.marche = "PROFESSIONNEL"
    app, _ = run(page)
    with pytest.raises(SystemExit):
        app.cmd_discover(quiet=True)
    assert "professionnel space" in capsys.readouterr().out
    assert not app.discovery.data and not page.opened
    assert ("documents", None) not in page.asked


def test_a_config_for_the_professional_space_reads_it(run):
    page = FakePage()
    page.marche = "PROFESSIONNEL"
    app, _ = run(page, espace="professionnel")
    app.cmd_discover(quiet=True)
    assert len(app.discovery.data) == 6


@pytest.mark.parametrize("spoil", [
    lambda p: p.documents.append(dict(p.documents[0], id="x1")),
    lambda p: p.documents.append(dict(p.documents[0], key="bad key")),
    lambda p: p.documents.append(dict(p.documents[0], id="100000099", libelle="Sans date",
                                      dateCreation="")),
    lambda p: p.documents.append(dict(p.documents[0])),
    lambda p: p.documents.append(doc("100000099", "Relevé", "00008", "00004",
                                     "CCOU 99999999901 AUTRE")),
])
def test_a_list_it_does_not_recognize_stops_discovery(run, spoil):
    page = FakePage()
    spoil(page)
    app, _ = run(page)
    with pytest.raises(SystemExit):
        app.cmd_discover(quiet=True)
    assert not app.discovery.data


def test_a_document_that_is_not_a_pdf_is_counted_and_left_out(run):
    page = FakePage()
    page.documents[0]["formatDocument"] = "text/html"
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    assert len(app.discovery.data) == 5
    assert site.last_listing()["not_pdf"] == 1


def test_a_pilot_saves_each_pdf_in_its_kind_folder_and_a_second_skips_them(run, tmp_path):
    app, page = run()
    app.cmd_discover(quiet=True)
    app.process(app._select())
    saved = pdfs(tmp_path)
    assert len(saved) == 6
    assert {p.parent.name for p in saved} == {"Releves de compte", "Factures et frais",
                                             "Releves titres et epargne", "Documents fiscaux",
                                             "Autres documents"}
    # A statement is asked for by the name the hub's page gives it.
    assert ("file", "Relevé n°011 du 05-11-2026_" + CURRENT.replace(".", "") + ".pdf") in page.asked
    fetched = len([a for a in page.asked if a[0] == "file"])
    app2, _ = run(page)
    app2.cmd_discover(quiet=True)
    app2.process(app2._select())
    assert app2.stats["skipped_completed"] == 6
    assert len([a for a in page.asked if a[0] == "file"]) == fetched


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


def test_a_refused_file_is_tried_again_next_run(run, tmp_path):
    page = FakePage()
    page.status["100000002"] = 404
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    app.process(app._select())
    assert app.stats["failed"] == 1 and len(pdfs(tmp_path)) == 5
    del page.status["100000002"]
    app2, _ = run(page)
    app2.cmd_discover(quiet=True)
    app2.process(app2._select())
    assert len(pdfs(tmp_path)) == 6


def test_a_lapsed_hub_is_signed_in_again_by_opening_the_documents_page(run, tmp_path):
    page = FakePage()
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    page.lapsed = True
    app.process(app._select())
    assert len(pdfs(tmp_path)) == 6
    assert page.opened == [site.DOCUMENTS]


def test_a_hub_that_will_not_sign_in_again_stops_the_run(run, tmp_path):
    page = FakePage()
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    page.lapsed, page.renews = True, False
    with pytest.raises(SystemExit):
        app.process(app._select())
    assert not pdfs(tmp_path)


def test_a_hub_asked_too_fast_is_asked_again(run, tmp_path):
    page = FakePage()
    page.busy = 2
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    assert len(app.discovery.data) == 6


def test_bytes_that_are_not_a_pdf_are_refused(run):
    page = FakePage()
    page.files["100000001"] = b"<html>signed out</html>"
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    raw = next(r for r in site._RUN["docs"].values() if r.document_id == "100000001")
    with pytest.raises(site.Refused):
        site.fetch_file(page, raw)


def test_a_store_that_fails_once_is_asked_again_without_reopening_the_page(run, tmp_path):
    page = FakePage()
    page.store_down["100000001"] = 1
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    app.process(app._select())
    assert len(pdfs(tmp_path)) == 6 and app.stats["failed"] == 0
    assert not page.opened


def test_a_store_that_keeps_failing_refuses_the_file_without_reopening_the_page(run, tmp_path):
    page = FakePage()
    page.store_down["100000001"] = 99
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    app.process(app._select())
    assert app.stats["failed"] == 1 and len(pdfs(tmp_path)) == 5
    assert not page.opened
