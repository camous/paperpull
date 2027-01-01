"""Login, Discover, Pilot and the download path against a stand-in CCF
window, the bank's tab and the broker's. Invented documents and PDFs only
(fake_ccf.FakeWindow)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import storage  # noqa: F401  binds this provider's AppSpec
import ccf_docs as app_mod
import ccf_site as site
from fake_ccf import CYPHER, FakeWindow, ok, safe_doc
from paperpull_core import delivery
from paperpull_core.testkit import StrictDelivery


@pytest.fixture
def run(monkeypatch, tmp_path):
    site._RUN.clear()

    def make(window=None, *argv):
        window = window or FakeWindow()
        config = tmp_path / "config.json"
        config.write_text(json.dumps({"owner": "Synthetic Owner", "output_dir": str(tmp_path),
                                      "min_pdf_bytes": 100}), encoding="utf-8")
        args = app_mod.build_parser().parse_args(["--config", str(config), *argv])
        monkeypatch.setattr(app_mod.App, "_setup_logging", lambda self: None)
        app = app_mod.App(args)
        page = window.bank_tab
        app._work_page = page
        monkeypatch.setattr(app, "page", lambda: page)
        monkeypatch.setattr(app, "_delay", lambda *a, **kw: None)
        return app, window
    yield make
    site._RUN.clear()


def pdfs(root):
    return sorted(p for p in Path(root).rglob("*.pdf") if p.is_file())


def test_login_says_success_only_after_the_lists_answered(run, capsys):
    app, window = run()
    app.cmd_login()
    assert "Success" in capsys.readouterr().out
    assert ("list", "RELEVE") in window.asked and ("list", "bourse") in window.asked


def test_login_never_says_success_when_signed_out(run, capsys):
    window = FakeWindow()
    window.signed_in = False
    app, _ = run(window)
    app.cmd_login()
    assert "Success" not in capsys.readouterr().out


def test_discover_lists_the_safe_and_the_broker_and_routes_each(run):
    app, _ = run()
    app.cmd_discover(quiet=True)
    docs = {d["document_id"]: d for d in app.discovery.data.values()}
    assert {k: d["category"] for k, d in docs.items()} == {
        "A10001": "Statement", "A10002": "Statement", "A10003": "Tax Document",
        "C20001": "Contract", "P0001": "Trade Notice", "P0002": "Trade Notice"}
    assert docs["A10001"]["title"] == "Relevé compte de chèques COMPTE CHEQUES"
    assert docs["P0001"]["title"] == "Avis d'opéré PEA"
    # The broker's dates are midnight in Paris, the evening before in UTC.
    assert docs["P0001"]["date"] == "2026-11-17" and docs["P0002"]["date"] == "2026-12-04"
    # The account number is never kept, only a digest of it.
    assert "12345678" not in json.dumps(app.discovery.data)


def test_without_the_broker_tab_the_run_opens_bourse_itself(run, capsys):
    window = FakeWindow(bourse=False)
    app, _ = run(window)
    app.cmd_discover(quiet=True)
    assert {d["document_id"] for d in app.discovery.data.values()} == {
        "A10001", "A10002", "A10003", "C20001", "P0001", "P0002"}
    opened = window.context.pages[-1]
    assert opened is not window.bank_tab and opened.opened == [site.BOURSE_RECEIVER + CYPHER]
    assert window.bank_tab.opened == []
    assert "Bourse" not in capsys.readouterr().out


def test_a_signed_out_broker_tab_is_opened_again_in_place(run, capsys):
    window = FakeWindow()
    window.bourse_signed_in = False
    app, _ = run(window)
    app.cmd_discover(quiet=True)
    assert len(app.discovery.data) == 6
    assert window.bourse_tab.opened == [site.BOURSE_RECEIVER + CYPHER]
    assert len(window.context.pages) == 2
    assert "Bourse" not in capsys.readouterr().out


@pytest.mark.parametrize("status", [403, 500])
def test_when_the_bank_gives_no_cypher_the_safe_is_still_listed_and_said(run, capsys, status):
    window = FakeWindow(bourse=False)
    window.cypher_status = status
    app, _ = run(window)
    app.cmd_discover(quiet=True)
    assert {d["document_id"] for d in app.discovery.data.values()} == {"A10001", "A10002", "A10003", "C20001"}
    assert len(window.context.pages) == 1 and window.bank_tab.opened == []
    assert "Bourse could not be opened" in capsys.readouterr().out


@pytest.mark.parametrize("cypher", ["", "short", "a&b=c#dddddd", "x" * 9000, None, 12345678])
def test_a_cypher_it_does_not_recognize_opens_nothing(run, monkeypatch, cypher):
    window = FakeWindow(bourse=False)
    monkeypatch.setattr(window, "bank", lambda path: ok({"cypher": cypher}) if path == site.BOURSE_CYPHER
                        else FakeWindow.bank(window, path))
    app, _ = run(window)
    app.cmd_discover(quiet=True)
    assert len(window.context.pages) == 1 and len(app.discovery.data) == 4


@pytest.mark.parametrize("spoil", [
    lambda w: w.safe["RELEVE"].append(safe_doc("A10009", "2026-02-31", "Relevé")),
    lambda w: w.safe["RELEVE"].append(safe_doc("A1/../x", "2026-02-01", "Relevé")),
    lambda w: w.safe["RELEVE"].append(safe_doc("A10009", "2026-02-01", "")),
    lambda w: w.safe["RELEVE"].append(safe_doc("A10009", "2026-02-01", "Relevé", database="a&b")),
    lambda w: w.broker.append({"id": "P0009", "typeCode": "AO", "date": "2026-01-01"}),
    lambda w: w.broker.append({"id": "../P9", "typeCode": "AO", "date": 1795388400000}),
    lambda w: w.broker.append({"id": "P0009", "typeCode": "a&b", "date": 1795388400000}),
])
def test_a_list_it_does_not_recognize_stops_discovery(run, spoil):
    window = FakeWindow()
    spoil(window)
    app, _ = run(window)
    with pytest.raises(SystemExit):
        app.cmd_discover(quiet=True)
    assert not app.discovery.data


def test_a_pilot_saves_each_pdf_in_its_kind_folder_and_a_second_skips_them(run, tmp_path):
    app, window = run()
    app.cmd_discover(quiet=True)
    app.process(app._select())
    saved = pdfs(tmp_path)
    assert len(saved) == 6
    assert {p.parent.name for p in saved} == {"Releves de compte", "Documents fiscaux",
                                             "Contrats et conseil", "Avis d opere et operations sur titres"}
    fetched = len([a for a in window.asked if a[0] == "file"])
    app2, _ = run(window)
    app2.cmd_discover(quiet=True)
    app2.process(app2._select())
    assert app2.stats["skipped_completed"] == 6
    assert len([a for a in window.asked if a[0] == "file"]) == fetched


def test_a_run_reaches_the_capture_with_arguments_it_accepts(run, monkeypatch):
    spy = StrictDelivery().install(monkeypatch)
    app, window = run()
    app.cmd_discover(quiet=True)
    docs = app._select()
    app.process(docs)
    assert [c.name for c in spy.calls] == ["place"] * len(docs)
    for call, d in zip(spy.calls, docs):
        assert call.arguments["data"] == window.files[d.document_id]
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
    window = FakeWindow()
    window.down["A10001"] = 1
    window.down["P0001"] = 1
    app, _ = run(window)
    app.cmd_discover(quiet=True)
    app.process(app._select())
    assert len(pdfs(tmp_path)) == 6 and app.stats["failed"] == 0


def test_a_refused_file_is_tried_again_next_run(run, tmp_path):
    window = FakeWindow()
    window.down["A10002"] = 2
    app, _ = run(window)
    app.cmd_discover(quiet=True)
    app.process(app._select())
    assert app.stats["failed"] == 1 and len(pdfs(tmp_path)) == 5
    app2, _ = run(window)
    app2.cmd_discover(quiet=True)
    app2.process(app2._select())
    assert len(pdfs(tmp_path)) == 6


def test_a_sign_out_while_downloading_stops_the_run(run, tmp_path):
    window = FakeWindow()
    app, _ = run(window)
    app.cmd_discover(quiet=True)
    window.signed_in = False
    with pytest.raises(SystemExit):
        app.process(app._select())
    assert not pdfs(tmp_path)


def test_bytes_that_are_not_a_pdf_are_refused(run):
    window = FakeWindow()
    window.files["P0001"] = b"<html>signed out</html>"
    app, _ = run(window)
    app.cmd_discover(quiet=True)
    raw = next(r for r in site._RUN["docs"].values() if r.document_id == "P0001")
    with pytest.raises(site.Refused):
        site.fetch_file(window.bank_tab, raw)
