"""End to end with the real Tesseract (skipped when it is not installed)."""

import make_sample_page

from page2fabric import cli
from page2fabric.ocr import get_backend
from page2fabric.pipeline import build_page
from page2fabric.schema import Project
from page2fabric.validate import check_catchwords
from helpers import needs_tesseract


@needs_tesseract
def test_ocr_a_skewed_page(tmp_path, sample_png):
    project = Project.create(tmp_path / "p", doc="demo")
    page = build_page(project, sample_png, get_backend("tesseract", lang="nld"))

    assert abs(page.engine["preprocess"]["skew_deg"] + 1.5) <= 0.3
    assert page.engine["name"] == "tesseract" and page.engine["model"] == "nld"
    assert [r.type for r in page.regions] == ["head", "body", "signature", "catchword"]

    ocr_words = [w.text.lower().strip(".,") for _, _, w in page.iter_words()]
    truth = [t.lower().strip(".,") for ln in make_sample_page.LINES for t in ln.split()]
    found = sum(1 for t in truth if t in ocr_words)
    assert found / len(truth) >= 0.9, f"word recall {found}/{len(truth)}"

    body = [ln for r, ln in page.iter_lines() if r.type == "body"]
    assert len(body) == len(make_sample_page.LINES)
    assert body[0].words[-1].text.endswith("-")
    for _, _, w in page.iter_words():  # every word has a crop that matches its box
        assert (project.root / w.img).exists() and w.ocr == w.text
    assert project.load_page(page.id).to_dict() == page.to_dict()  # lossless round trip


@needs_tesseract
def test_cli_flow_and_checks(tmp_path, sample_png, capsys, monkeypatch):
    proj = str(tmp_path / "proj")
    assert cli.main(["ocr", proj, str(sample_png), "--doc", "demo"]) == 0
    assert cli.main(["ocr", proj, str(sample_png)]) == 0  # second run skips, keeps corrections
    assert "skipped" in capsys.readouterr().out
    assert cli.main(["status", proj]) == 0

    project = Project.load(proj)
    assert cli.main(["export-gt", proj]) == 0 and not list((project.root / "gt").glob("*.png"))  # nothing reviewed
    page = project.load_page("sample")
    for _, ln in page.iter_lines():
        ln.reviewed = 1
    project.save_page(page)
    assert cli.main(["export-gt", proj]) == 0
    pngs = sorted((project.root / "gt").glob("*.png"))
    assert len(pngs) == 15  # head + 14 body lines; furniture is not exported
    assert (project.root / "gt" / "sample_l02.gt.txt").read_text().startswith("Dese saecke")


def test_catchword_check(project, capsys):
    assert check_catchwords(project) == []  # 'gae' is the start of 'gaen'
    page = project.load_page("p001")
    page.regions[-1].lines[0].words[0].text = "xyz"
    project.save_page(page)
    problems = check_catchwords(project)
    assert len(problems) == 1 and "p001 -> p002" in problems[0]
    assert cli.main(["check", str(project.root)]) == 1


def test_export_tf_reports_missing_dependency(project, capsys):
    try:
        import tf  # noqa: F401
        return  # text-fabric is installed: the real export is covered by the smoke test in the README
    except ImportError:
        pass
    assert cli.main(["export-tf", str(project.root)]) == 2
    assert "text-fabric" in capsys.readouterr().err
