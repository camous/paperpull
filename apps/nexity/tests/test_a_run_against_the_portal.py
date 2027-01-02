"""Login, Discover, Pilot and the download path against a stand-in Mon
espace immo tab. Invented contracts, documents and PDFs only
(fake_nexity.FakePage)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import storage  # noqa: F401  binds this provider's AppSpec
import nexity_docs as app_mod
import nexity_site as site
from fake_nexity import CONTRACT, OTHER_CONTRACT, FakePage, row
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


def files(root, pattern="*.pdf"):
    return sorted(p for p in Path(root).rglob(pattern) if p.is_file())


def test_login_says_success_only_after_the_contracts_list_answered(run, capsys):
    app, page = run()
    app.cmd_login()
    assert "Success" in capsys.readouterr().out
    assert page.asked == [("contracts", None)]


@pytest.mark.parametrize("spoil", [
    lambda p: setattr(p, "token", False),
    lambda p: (setattr(p, "expired", True), setattr(p, "renews", False)),
])
def test_login_never_says_success_when_signed_out(run, capsys, monkeypatch, spoil):
    monkeypatch.setattr(site, "RENEW_SECONDS", 1)
    page = FakePage()
    spoil(page)
    app, _ = run(page)
    app.cmd_login()
    out = capsys.readouterr().out
    assert "Success" not in out and "signed out" in out


def test_discover_lists_every_document_once_and_routes_it(run):
    app, page = run()
    app.cmd_discover(quiet=True)
    docs = {d["document_id"]: d for d in app.discovery.data.values()}
    assert set(docs) == {"ORA0001", "ORA0002", "500001", "ORA0003", "XGE0004"}
    assert docs["ORA0001"]["category"] == "Management Report"
    assert docs["500001"]["category"] == "Rent Notice"
    assert docs["ORA0003"]["category"] == "Lease"
    assert docs["XGE0004"]["category"] == "Diagnostic"
    assert docs["500001"]["date"] == "2026-12-01"
    assert docs["500001"]["title"] == "Avis d'échéance du 01-12-2026 au 31-12-2026"
    assert docs["ORA0001"]["account"] == "Gestion-ab1"
    # The iframe the app added to open the owner space is gone again.
    assert page.frames == [page]
    assert CONTRACT not in json.dumps(app.discovery.data)


def test_a_contract_outside_the_owner_space_is_counted_not_read(run):
    page = FakePage()
    page.contracts[OTHER_CONTRACT] = "RENT"
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    assert len(app.discovery.data) == 5
    assert site.last_listing()["not_read"] == 1
    assert ("open", OTHER_CONTRACT) not in page.asked


@pytest.mark.parametrize("spoil", [
    lambda p: p.documents[CONTRACT].extend(row("link", "ORA0009", "Sans date", "Compte rendu")),
    lambda p: p.documents[CONTRACT].append(dict(p.documents[CONTRACT][0], call="GetDocument")),
    lambda p: p.documents[CONTRACT].append(dict(p.documents[CONTRACT][0], ref=OTHER_CONTRACT)),
    lambda p: p.documents[CONTRACT].append(dict(p.documents[CONTRACT][0], name="Autre nom du 01/01/2026")),
])
def test_a_document_list_it_does_not_recognize_stops_discovery(run, spoil):
    page = FakePage()
    spoil(page)
    app, _ = run(page)
    with pytest.raises(SystemExit):
        app.cmd_discover(quiet=True)
    assert not app.discovery.data


def test_an_owner_space_that_answers_signed_out_stops_discovery(run):
    page = FakePage()
    page.signed_out_epc = True
    app, _ = run(page)
    with pytest.raises(SystemExit):
        app.cmd_discover(quiet=True)
    assert not app.discovery.data


def test_a_pilot_saves_each_pdf_in_its_kind_folder_and_splits_the_lease_archive(run, tmp_path):
    app, page = run()
    app.cmd_discover(quiet=True)
    app.process(app._select())
    saved = files(tmp_path)
    assert {p.parent.name for p in saved} == {"Comptes rendus de gerance", "Avis d echeance",
                                             "Diagnostics immobiliers", "Baux et etats des lieux"}
    # Two PDFs in one archive: each is saved, named after its file in the archive.
    lease = [p.name for p in saved if p.parent.name == "Baux et etats des lieux"]
    assert len(saved) == 6 and len(lease) == 2
    assert all("Piece" in n or "piece" in n for n in lease)
    assert not files(tmp_path, "*.zip")
    assert app.stats["failed"] == 0 and app.stats["manual_review"] == 0
    assert len(app.stats["new_files"]) == 6
    fetched = len([a for a in page.asked if a == ("get", site.FILE_HOST)])
    app2, _ = run(page)
    app2.cmd_discover(quiet=True)
    app2.process(app2._select())
    assert app2.stats["skipped_completed"] == 5
    assert len([a for a in page.asked if a == ("get", site.FILE_HOST)]) == fetched


def test_a_lease_archive_with_more_than_pdfs_is_kept_whole(run, tmp_path):
    import io
    import zipfile
    from fake_nexity import pdf_for
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("bail.pdf", pdf_for("Bail"))
        z.writestr("annexe.pdf", pdf_for("Annexe"))
        z.writestr("notes.txt", b"not a pdf")
    page = FakePage()
    page.files["ORA0003"] = out.getvalue()
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    app.process([d for d in app._select() if d.category == "Lease"])
    assert not files(tmp_path)
    assert [p.parent.name for p in files(tmp_path, "*.zip")] == ["Manual Review"]
    assert app.stats["manual_review"] == 1


def test_a_lease_archive_of_one_pdf_is_filed_as_that_pdf(run, tmp_path):
    from fake_nexity import pdf_for, zip_of
    page = FakePage()
    page.files["ORA0003"] = zip_of(pdf_for("Bail seul"))
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    app.process([d for d in app._select() if d.category == "Lease"])
    assert [p.parent.name for p in files(tmp_path)] == ["Baux et etats des lieux"]
    assert not files(tmp_path, "*.zip")


def test_a_run_reaches_the_capture_with_arguments_it_accepts(run, monkeypatch):
    spy = StrictDelivery().install(monkeypatch)
    app, page = run()
    app.cmd_discover(quiet=True)
    docs = [d for d in app._select() if d.category != "Lease"]
    app.process(docs)
    assert [c.name for c in spy.calls] == ["place"] * 4
    for call, doc in zip(spy.calls, docs):
        assert call.arguments["data"] == page.files[doc.document_id]
        assert call.arguments["expect"] == site.identity_for(doc)
        assert not call.arguments["expect"].date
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
    page.status["ORA0002"] = 500
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    app.process(app._select())
    # Three PDFs, and the lease's archive as two.
    assert app.stats["failed"] == 1 and len(files(tmp_path)) == 5
    del page.status["ORA0002"]
    app2, _ = run(page)
    app2.cmd_discover(quiet=True)
    app2.process(app2._select())
    assert len(files(tmp_path)) == 6


@pytest.mark.parametrize("link", [
    "https://evil.test/std/PDF/ORA/ORA0001.pdf",
    "http://document-ged.prd.evoriel.fr/std/PDF/ORA/ORA0001.pdf",
    "https://document-ged.prd.evoriel.fr:8443/std/PDF/ORA/ORA0001.pdf",
    "https://x@document-ged.prd.evoriel.fr/std/PDF/ORA/ORA0001.pdf",
])
def test_a_link_off_the_file_host_is_never_fetched(run, link):
    page = FakePage()
    page.links["ORA0001"] = link
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    raw = next(r for r in site._RUN["docs"].values() if r.document_id == "ORA0001")
    with pytest.raises(site.Refused):
        site.fetch_file(page, raw)
    assert ("get", "evil.test") not in page.asked


def test_bytes_that_are_neither_a_pdf_nor_an_archive_are_refused(run):
    page = FakePage()
    page.files["ORA0001"] = b"<html>signed out</html>"
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    raw = next(r for r in site._RUN["docs"].values() if r.document_id == "ORA0001")
    with pytest.raises(site.Refused):
        site.fetch_file(page, raw)


def test_a_sign_out_while_downloading_stops_the_run(run, monkeypatch):
    monkeypatch.setattr(site, "RENEW_SECONDS", 1)
    page = FakePage()
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    for doc_id in list(page.files):
        page.status[doc_id] = 302
    page.token = False
    with pytest.raises(SystemExit):
        app.process(app._select())
    assert not app.stats["new_files"]


def test_an_expired_token_is_renewed_by_opening_the_portal_again(run, monkeypatch):
    monkeypatch.setattr(site, "RENEW_SECONDS", 1)
    page = FakePage()
    page.expired = True
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    assert len(app.discovery.data) == 5
    assert page.opened == [site.PAGE]
