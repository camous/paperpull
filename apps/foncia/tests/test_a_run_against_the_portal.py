"""Login, Discover, Pilot and the download path against a stand-in MyFoncia
tab. Invented accounts, documents and PDFs only (fake_foncia.FakePage)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import storage  # noqa: F401  binds this provider's AppSpec
import foncia_docs as app_mod
import foncia_site as site
from fake_foncia import CO_OWNER, LANDLORD, TOKEN, FakePage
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


def test_login_says_success_only_after_the_accounts_list_answered(run, capsys):
    app, page = run()
    app.cmd_login()
    assert "Success" in capsys.readouterr().out
    assert [a[0] for a in page.asked] == ["accounts"]


@pytest.mark.parametrize("spoil", [
    lambda p: setattr(p, "cookie", ""),
    lambda p: p.status.update(accounts=401),
    lambda p: p.errors.update(accounts=[{"message": "Unauthorized",
                                         "extensions": {"code": "UNAUTHENTICATED"}}]),
])
def test_login_never_says_success_when_signed_out(run, capsys, spoil):
    page = FakePage()
    spoil(page)
    app, _ = run(page)
    app.cmd_login()
    out = capsys.readouterr().out
    assert "Success" not in out and "signed out" in out


def test_discover_lists_every_pdf_of_every_account_and_routes_it(run):
    app, page = run()
    app.cmd_discover(quiet=True)
    docs = {d["document_id"]: d for d in app.discovery.data.values()}
    assert set(docs) == {"d0001", "d0002", "d0003", "d0004"}   # the .xlsx is left out
    assert site.last_listing()["not_pdf"] == 1
    assert docs["d0001"]["category"] == "Fund Call"
    assert docs["d0002"]["category"] == "General Assembly"
    assert docs["d0003"]["category"] == "Management Report"
    # createdAt is read in Paris, so late on March 31 UTC is April 1.
    assert docs["d0001"]["date"] == "2026-04-01"
    assert docs["d0001"]["account"] == "Coproprietaire-a1b"
    assert docs["d0003"]["account"] == "Bailleur-c2d"
    assert docs["d0001"]["summary"] == "Appel de provisions charges courantes du 01-04-26"
    # Nothing an account's uuid or the token could be read back from.
    written = json.dumps(app.discovery.data)
    assert CO_OWNER not in written and LANDLORD not in written and TOKEN not in written
    # An empty category is never asked for.
    assert ("documents", {"a": CO_OWNER, "c": "maintenanceBook", "first": site.PAGE_SIZE}) \
        not in page.asked


def test_a_category_is_read_page_by_page(run):
    page = FakePage()
    page.page_size = 1
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    assert len(app.discovery.data) == 4
    assert sum(1 for a in page.asked if a[0] == "documents"
               and a[1]["c"] == "operatingLeaseReport") == 3


def test_a_list_shorter_than_its_count_stops_discovery(run):
    page = FakePage()
    page.counts[(LANDLORD, "operatingLeaseReport")] = 9
    app, _ = run(page)
    with pytest.raises(SystemExit):
        app.cmd_discover(quiet=True)
    assert not app.discovery.data


def test_one_document_under_two_categories_is_filed_once(run):
    page = FakePage()
    page.documents[(LANDLORD, "invoices")] = list(page.documents[(LANDLORD, "operatingLeaseReport")][:1])
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    assert len(app.discovery.data) == 4


def test_a_pilot_saves_each_pdf_in_its_kind_folder_and_a_second_skips_them(run, tmp_path):
    app, page = run()
    app.cmd_discover(quiet=True)
    app.process(app._select())
    saved = pdfs(tmp_path)
    assert len(saved) == 4 and app.stats["failed"] == 0
    assert {p.parent.name for p in saved} == {"Appels de fonds", "Assemblees generales",
                                             "Comptes rendus de gerance"}
    assert any(p.name.startswith("2026-04-01 Foncia Appel De Provisions") for p in saved)
    fetched = len([a for a in page.asked if a[0] == "file"])
    app2, _ = run(page)
    app2.cmd_discover(quiet=True)
    app2.process(app2._select())
    assert app2.stats["skipped_completed"] == 4
    assert len([a for a in page.asked if a[0] == "file"]) == fetched


def test_a_run_reaches_the_capture_with_arguments_it_accepts(run, monkeypatch):
    spy = StrictDelivery().install(monkeypatch)
    app, page = run()
    app.cmd_discover(quiet=True)
    docs = app._select()
    app.process(docs)
    assert [c.name for c in spy.calls] == ["place"] * 4
    assert app.stats["failed"] == 0
    for call, doc in zip(spy.calls, docs):
        args = call.arguments
        assert args["data"] == page.files["h" + doc.document_id]
        assert args["expect"] == site.identity_for(doc)
        # createdAt is when it went online, never handed over as its date.
        assert not args["expect"].date
        assert args["strict"] is True


def test_the_core_refusing_it_is_a_wrong_document_not_a_save(run, monkeypatch):
    StrictDelivery(outcome=delivery.WRONG).install(monkeypatch)
    app, _ = run()
    app.cmd_discover(quiet=True)
    app.process(app._select()[:1])
    assert app.stats["failed"] == 1 and app.stats["wrong_document"] == 1
    assert not app.stats["new_files"]


def test_nothing_placed_is_a_capture_failure_not_a_crash(run, monkeypatch):
    StrictDelivery(outcome=delivery.NOT_PLACED).install(monkeypatch)
    app, _ = run()
    app.cmd_discover(quiet=True)
    app.process(app._select()[:1])
    assert app.stats["failed"] == 1 and not app.stats["new_files"]


def test_a_refused_file_is_tried_again_next_run(run, tmp_path):
    page = FakePage()
    page.status["hd0004"] = 403
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    app.process(app._select())
    assert app.stats["failed"] == 1 and len(pdfs(tmp_path)) == 3
    del page.status["hd0004"]
    app2, _ = run(page)
    app2.cmd_discover(quiet=True)
    app2.process(app2._select())
    assert len(pdfs(tmp_path)) == 4


def test_a_sign_out_while_downloading_stops_the_run(run):
    page = FakePage()
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    page.cookie = ""
    with pytest.raises(SystemExit):
        app.process(app._select())
    assert not app.stats["new_files"]


def test_a_bytes_answer_that_is_not_a_pdf_is_refused(run):
    page = FakePage()
    page.files["hd0004"] = b"<html>not a pdf</html>"
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    raw = site.listed_now(page, app.discovery.data[next(
        k for k, v in app.discovery.data.items() if v["document_id"] == "d0004")]["account_tag"],
        "d0004")
    with pytest.raises(site.Refused):
        site.fetch_file(page, raw)


def test_titles_lose_their_extension_underscores_and_slashes():
    assert site.clean_title("Appel_de_provisions_travaux_du_01/04/26.pdf") == \
        "Appel de provisions travaux du 01-04-26"
    assert site.clean_title("Dossier promesse de vente V2\n.pdf") == "Dossier promesse de vente V2"
    assert site.clean_title("CARNET D'ENTRETIEN") == "CARNET D'ENTRETIEN"


def test_created_at_is_the_day_in_paris():
    assert site.created_date("2026-03-31T22:30:00.000Z") == "2026-04-01"   # summer time, +2
    assert site.created_date("2026-01-31T22:30:00.000Z") == "2026-01-31"   # winter time, +1
    assert site.created_date("2026-01-31T23:30:00.000Z") == "2026-02-01"
    assert site.created_date("2026-02-30T10:00:00Z") == ""
    assert site.created_date(None) == ""


def test_only_the_four_queries_are_ever_sent(run):
    with pytest.raises(ValueError):
        site._gql(FakePage(), "link", {}, "x")
    with pytest.raises(ValueError):
        site._gql(FakePage(), "mutation", {}, "x")
    assert all(q.startswith("query ") for q in site.QUERIES.values())


def test_an_expired_token_is_renewed_by_opening_the_portal_again(run, tmp_path, monkeypatch):
    monkeypatch.setattr(site, "RENEW_SECONDS", 1)
    page = FakePage()
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    page.expired = True
    app.process(app._select())
    assert len(pdfs(tmp_path)) == 4
    assert page.opened == [site.PAGE]


def test_a_token_that_will_not_renew_stops_the_run_as_signed_out(run, tmp_path, monkeypatch):
    monkeypatch.setattr(site, "RENEW_SECONDS", 1)
    page = FakePage()
    app, _ = run(page)
    app.cmd_discover(quiet=True)
    page.expired, page.renews = True, False
    with pytest.raises(SystemExit):
        app.process(app._select())
    assert not pdfs(tmp_path)


def test_a_network_error_is_asked_again_and_three_in_a_row_stop_the_list(run, monkeypatch):
    page = FakePage()
    app, _ = run(page)
    page.flaky = 2
    app.cmd_discover(quiet=True)
    assert len(app.discovery.data) == 4
    site._RUN.clear()
    page.flaky = len(site.NETWORK_RETRY_MS) + 1
    with pytest.raises(site.ListStopped):
        site.collect_documents(page)
