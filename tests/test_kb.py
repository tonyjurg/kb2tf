"""Archive client, importer and batch runner against a mock archive.org on localhost."""

import json

import pytest

from archive_mock import MockArchive, jp2_supported
from helpers import FakeCV, check_like_tf
from page2fabric import archive, cli, kb
from page2fabric.export_tf import build_walk
from page2fabric.schema import Project

pytestmark = pytest.mark.skipif(not jp2_supported(), reason="Pillow has no JPEG 2000 support")

ITEMS = {"ned-kbn-test-001": {"pages": 3}, "ned-kbn-test-002": {"pages": 2},
         "ned-kbn-test-noabbyy": {"pages": 1, "abbyy": False}}
GOOD = ["ned-kbn-test-001", "ned-kbn-test-002"]


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(k, "127.0.0.1,localhost")


@pytest.fixture
def mock():
    with MockArchive(ITEMS) as m:
        yield m


def quiet(*a, **k):
    pass


def test_search_paginates(mock):
    assert archive.search_identifiers(base=mock.url, rows=1) == sorted(ITEMS)
    assert archive.search_identifiers(base=mock.url, limit=2) == sorted(ITEMS)[:2]


def test_download_resumes_and_verifies(mock, tmp_path):
    ident = "ned-kbn-test-001"
    md = archive.item_metadata(ident, mock.url)
    f = archive.pick_files(md, ident)["abbyy"]
    url = f"{mock.url}/download/{ident}/{f['name']}"
    data = mock.files[ident][f["name"]]
    dest = tmp_path / f["name"]
    (tmp_path / (f["name"] + ".part")).write_bytes(data[:100])  # an interrupted earlier download
    archive.download(url, dest, size=int(f["size"]), md5=f["md5"])
    assert dest.read_bytes() == data and not (tmp_path / (f["name"] + ".part")).exists()
    assert (f"/download/{ident}/{f['name']}", "bytes=100-") in mock.requests
    n = len(mock.requests)
    archive.download(url, dest, size=int(f["size"]), md5=f["md5"])  # already there: no request
    assert len(mock.requests) == n
    bad = tmp_path / "bad.gz"
    with pytest.raises(archive.ArchiveError, match="md5"):
        archive.download(url, bad, size=int(f["size"]), md5="0" * 32, retries=0)
    assert not bad.exists()


def test_fetch_item_reports_missing_files(mock, tmp_path):
    got = archive.fetch_item("ned-kbn-test-noabbyy", tmp_path / "raw", base=mock.url)
    assert got["abbyy"] is None and got["jp2"].exists() and got["metadata"].exists()


def test_batch_run_end_to_end(mock, tmp_path):
    ws = tmp_path / "ws"
    status = kb.run_batch(ws, GOOD + ["ned-kbn-test-noabbyy"], kb.ImportOptions(), base=mock.url, log=quiet)
    assert [status[i]["state"] for i in GOOD] == ["done", "done"]
    assert status["ned-kbn-test-noabbyy"]["state"] == "failed" and "abbyy" in status["ned-kbn-test-noabbyy"]["error"]
    assert json.loads((ws / "status.json").read_text()) == status

    p1 = Project.load(ws / "items" / "ned-kbn-test-001")
    assert p1.pages == ["p0000", "p0001", "p0002"] and p1.title == "Title of ned-kbn-test-001"
    assert p1.meta["author"] == "Coornhert, D.V." and p1.lang == "nld"
    page = p1.load_page("p0000")
    assert page.engine["name"] == "abbyy" and page.engine["scale"] == [2.0, 2.0]  # ABBYY file is half size
    assert (page.width, page.height) == (1000, 1400) and page.image == "pages/p0000.jpg"
    by_type = {}
    for r, ln in page.iter_lines():
        by_type.setdefault(r.type, []).append(ln.text)
    assert by_type["foliation"] == ["12"]
    assert by_type["scanmeta"] and "ProQuest" in by_type["scanmeta"][0]  # banner below the paper
    assert len(by_type["body"]) == 8
    w = page.regions[1].lines[0].words[0]
    assert w.bbox == [100, 300, 200, 340] and w.conf == 88.0 and (p1.root / w.img).exists()
    from PIL import Image
    crop = Image.open(p1.root / w.img)
    assert crop.getextrema()[0] < 60  # the crop shows the dark word box, not paper

    # a second run does nothing: no new downloads, no reprocessing
    n = len(mock.requests)
    status2 = kb.run_batch(ws, GOOD, kb.ImportOptions(), base=mock.url, log=quiet)
    assert len(mock.requests) == n and status2["ned-kbn-test-001"]["state"] == "done"

    # the whole library as one Text-Fabric walk: one document per book
    projects = kb.load_projects(ws)
    assert [p.doc for p in projects] == GOOD
    walk = build_walk(projects, rel_to=ws / "items")
    cv = FakeCV()
    walk.director(cv)
    assert cv.active == [] and walk.stats["documents"] == 2 and walk.stats["pages"] == 5
    check_like_tf(walk, cv)  # as imported: no corrections, no abbreviations -> those features must not be declared
    docs = cv.of_type("document")
    assert [cv.feats[d]["doc"] for d in docs] == GOOD
    assert cv.feats[docs[0]]["author"] == "Coornhert, D.V." and cv.feats[docs[0]]["date"] == "1617"
    assert cv.feats[cv.of_type("page")[0]]["folio"] == "12"
    start = [s for s in cv.slots if cv.feats[s].get("hyph") == "start"]
    assert [cv.feats[s]["text"] for s in start] == ["ghe-", "ghe-"]  # one per book; "voort-" ends a book
    assert all(cv.feats[s]["norm"] == "ghe" and cv.feats[s]["joined"] == "ghemeyne" for s in start)
    voort = [s for s in cv.slots if cv.feats[s]["text"] == "voort-"]
    assert len(voort) == 2 and all("hyph" not in cv.feats[s] for s in voort)  # end of a book: nothing to join
    assert cv.feats[cv.slots[0]]["img"].startswith("ned-kbn-test-001/crops/p0000/")
    assert not [s for s in cv.slots if "ProQuest" in cv.feats[s]["text"] or cv.feats[s]["text"] == "Early"]


def test_two_workers_give_the_same_result(mock, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    kb.run_batch(a, ["ned-kbn-test-001"], kb.ImportOptions(workers=1), base=mock.url, log=quiet)
    kb.run_batch(b, ["ned-kbn-test-001"], kb.ImportOptions(workers=2), base=mock.url, log=quiet)
    pa, pb = (Project.load(x / "items" / "ned-kbn-test-001") for x in (a, b))
    assert pa.pages == pb.pages == ["p0000", "p0001", "p0002"]
    for pid in pa.pages:
        da, db = pa.load_page(pid).to_dict(), pb.load_page(pid).to_dict()
        da["engine"].pop("date"), db["engine"].pop("date")
        assert da == db


def test_page_mismatch_is_an_error_unless_allowed(mock, tmp_path):
    ws = tmp_path / "ws"
    archive.fetch_item("ned-kbn-test-001", ws / "raw" / "ned-kbn-test-001", base=mock.url)
    z = ws / "raw" / "ned-kbn-test-001" / "ned-kbn-test-001_jp2.zip"
    import zipfile
    with zipfile.ZipFile(z) as src, zipfile.ZipFile(tmp_path / "short.zip", "w") as dst:
        for n in src.namelist()[:2]:
            dst.writestr(n, src.read(n))
    (tmp_path / "short.zip").replace(z)
    with pytest.raises(ValueError, match="3 ABBYY pages but 2 images"):
        kb.import_item("ned-kbn-test-001", ws, kb.ImportOptions(), log=quiet)
    stats = kb.import_item("ned-kbn-test-001", ws, kb.ImportOptions(allow_mismatch=True), log=quiet)
    assert stats["imported"] == 2


def test_cli_run_list_and_delete_raw(mock, tmp_path, capsys):
    out = tmp_path / "ids.txt"
    assert cli.main(["kb", "list", "--base-url", mock.url, "--out", str(out)]) == 0
    assert out.read_text().split() == sorted(ITEMS)
    ws = tmp_path / "ws"
    rc = cli.main(["kb", "run", str(ws), "--base-url", mock.url, "--no-tf", "--delete-raw",
                   "--from-list", str(out), "--limit", "2", "--limit-pages", "2"])
    assert rc == 0
    assert sorted(p.name for p in (ws / "items").iterdir()) == GOOD
    assert len(Project.load(ws / "items" / GOOD[0]).pages) == 2  # --limit-pages
    raw = ws / "raw" / GOOD[0]
    assert (raw / "metadata.json").exists() and not list(raw.glob("*_jp2.zip")) and not list(raw.glob("*_abbyy.gz"))
    # skipping the download works from files that are already in raw/
    rc = cli.main(["kb", "run", str(tmp_path / "ws2"), "--skip-download", "--no-tf"])
    assert rc == 2 and "no items" in capsys.readouterr().err


def test_cli_without_text_fabric_installed(mock, tmp_path, capsys):
    try:
        import tf  # noqa: F401
        pytest.skip("text-fabric is installed")
    except ImportError:
        pass
    rc = cli.main(["kb", "run", str(tmp_path / "ws"), "ned-kbn-test-002", "--base-url", mock.url])
    assert rc == 2 and "text-fabric" in capsys.readouterr().err
    assert (tmp_path / "ws" / "items" / "ned-kbn-test-002" / "project.json").exists()  # import was kept


def test_real_text_fabric_dataset(mock, tmp_path):
    """Runs only where text-fabric is installed (e.g. CI): the whole batch through the real CV walker."""
    pytest.importorskip("tf.fabric")
    from tf.fabric import Fabric

    ws = tmp_path / "ws"
    assert cli.main(["kb", "run", str(ws), "--base-url", mock.url, *GOOD]) == 0
    api = Fabric(locations=str(ws / "tf"), silent="deep").loadAll(silent="deep")
    F = api.F
    assert F.otype.slotType == "word"
    assert len(F.otype.s("document")) == 2 and len(F.otype.s("page")) == 5
    assert {F.doc.v(n) for n in F.otype.s("document")} == set(GOOD)
    first = F.otype.s("word")[0]
    assert F.text.v(first) == "Dese" and F.img.v(first).startswith("ned-kbn-test-001/crops/")
