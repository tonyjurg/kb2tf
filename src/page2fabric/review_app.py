"""Streamlit review UI: correct the transcription line by line against the page image.

Start it with   page2fabric review PROJECT
or              streamlit run src/page2fabric/review_app.py -- --project PROJECT

Workflow: each line shows its image and an editable transcription. Typing changes
the text; adding or removing spaces merges or splits words (their boxes are then
recomputed and flagged approximate). Set the region type (head, margin, catchword,
signature, foliation), script and language per line, split a line after word N,
delete noise lines, and tick *Reviewed* when the line is right. Words with
abbreviation marks get an optional hand-set normalised form.

Imports are absolute because Streamlit runs this file as a script.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from page2fabric import edit
from page2fabric.crops import crop_box, prune_crops, write_word_crops
from page2fabric.normalize import NormRules, has_abbreviation, normalize
from page2fabric.schema import REGION_TYPES, SCRIPTS, Project

COLORS = {
    "body": (0, 120, 255), "head": (160, 0, 200), "foliation": (160, 0, 200),
    "margin": (255, 140, 0), "catchword": (0, 160, 90), "signature": (0, 160, 90),
}


def _args(argv):
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--project", default=os.environ.get("PAGE2FABRIC_PROJECT", ""))
    return p.parse_known_args(argv)[0]


def _index(options, value) -> int:
    return list(options).index(value) if value in options else 0


def overview_image(page, img, active_ids, max_w: int = 900):
    im = img.convert("RGB")
    d = ImageDraw.Draw(im)
    for region, line in page.iter_lines():
        color = (150, 150, 150) if line.reviewed else COLORS.get(region.type, (255, 0, 0))
        d.rectangle(line.bbox, outline=color, width=7 if line.id in active_ids else 2)
    scale = min(1.0, max_w / im.width)
    return im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))))


def line_image(img, line, pad: int = 8, max_w: int = 1400):
    crop = crop_box(img, line.bbox, pad)
    if crop.width > max_w:
        crop = crop.resize((max_w, max(1, int(crop.height * max_w / crop.width))))
    return crop


def _word_row(st, project, line, per_row: int = 8):
    for i in range(0, len(line.words), per_row):
        cols = st.columns(per_row)
        for col, w in zip(cols, line.words[i:i + per_row]):
            path = project.root / w.img if w.img else None
            if path is not None and path.exists():
                col.image(Image.open(path))
            col.caption(w.text)


def main(st=None, argv=None):
    if st is None:
        import streamlit as st
    st.set_page_config(page_title="page2fabric review", layout="wide")
    args = _args(sys.argv[1:] if argv is None else argv)
    root = st.sidebar.text_input("Project folder", value=args.project)
    if not root or not (Path(root) / "project.json").exists():
        st.info("Enter the folder of a page2fabric project (created by `page2fabric ocr`).")
        return
    project = Project.load(root)
    if not project.pages:
        st.warning("This project has no pages yet.")
        return
    rules = NormRules()
    ss = st.session_state
    rev = ss.get("rev", 0)

    page_id = st.sidebar.selectbox("Page", project.pages)
    page = project.load_page(page_id)
    img = Image.open(project.root / page.image)
    img.load()

    only_todo = st.sidebar.checkbox("Only lines not yet reviewed", value=True)
    per_view = int(st.sidebar.number_input("Lines per screen", min_value=3, max_value=40, value=10, step=1))
    show_words = st.sidebar.checkbox("Show word images", value=False)
    with st.sidebar.expander("Characters to copy"):
        st.code("ſ ꝛ ẽ ã õ ũ ĩ ā ē ī ō ū ꝑ ꝓ ⁊ & ⸗ æ œ ÿ", language=None)

    all_lines = list(page.iter_lines())
    n_reviewed = sum(1 for _, ln in all_lines if ln.reviewed)
    st.sidebar.write(f"{n_reviewed} of {len(all_lines)} lines reviewed on this page")
    st.sidebar.progress(n_reviewed / len(all_lines) if all_lines else 0.0)
    if st.sidebar.button("Mark all lines on this page reviewed"):
        for _, ln in all_lines:
            ln.reviewed = 1
        project.save_page(page)
        ss["rev"] = rev + 1
        st.rerun()

    items = [(r, ln) for r, ln in all_lines if not (only_todo and ln.reviewed)]
    chunks = [items[i:i + per_view] for i in range(0, len(items), per_view)]
    if not chunks:
        st.success("All lines on this page are reviewed. Untick the filter in the sidebar to see them.")
        st.image(overview_image(page, img, set()))
        return
    ci = st.sidebar.selectbox(
        "Lines", list(range(len(chunks))),
        format_func=lambda i: f"{i * per_view + 1}-{i * per_view + len(chunks[i])}",
    )
    chunk = chunks[ci]

    left, right = st.columns([2, 3])
    with left:
        st.image(overview_image(page, img, {ln.id for _, ln in chunk}))
        st.caption("Blue/purple/orange/green = region types, grey = reviewed, thick = on screen")

    edits = []
    with right:
        with st.form(f"form_{page.id}_{rev}"):
            for region, line in chunk:
                k = f"{rev}_{line.id}"
                st.caption(f"{line.id} · {region.type} · {len(line.words)} words")
                st.image(line_image(img, line))
                text = st.text_input("Transcription", value=line.text, key=f"{k}_t",
                                     label_visibility="collapsed")
                c = st.columns(6)
                rtype = c[0].selectbox("Region", REGION_TYPES, index=_index(REGION_TYPES, region.type),
                                       key=f"{k}_r")
                script = c[1].selectbox("Script", SCRIPTS, index=_index(SCRIPTS, line.script), key=f"{k}_s")
                lang = c[2].text_input("Language", value=line.lang, key=f"{k}_g")
                split = c[3].number_input("Split after word", min_value=0,
                                          max_value=max(1, len(line.words)), value=0, step=1,
                                          key=f"{k}_p")
                reviewed = c[4].checkbox("Reviewed", value=bool(line.reviewed), key=f"{k}_v")
                delete = c[5].checkbox("Delete", value=False, key=f"{k}_d")
                overrides = {}
                for w in line.words:
                    if has_abbreviation(w.text):
                        overrides[w.id] = st.text_input(
                            f"Normalised form of {w.text}", value=w.norm_override,
                            placeholder=normalize(w.text, rules, line.lang), key=f"{k}_o_{w.id}")
                if show_words:
                    _word_row(st, project, line)
                edits.append((line, {
                    "text": text, "rtype": rtype, "script": script, "lang": lang, "split": split,
                    "reviewed": reviewed, "delete": delete, "overrides": overrides,
                }))
                st.divider()
            submitted = st.form_submit_button("Save")

    if submitted:
        types = {}
        for line, e in edits:
            if e["delete"]:
                edit.delete_line(page, line.id)
                continue
            before = {w.id: w.text for w in line.words}
            edit.apply_line_edit(line, e["text"])
            if not line.words:
                edit.delete_line(page, line.id)
                continue
            line.script = e["script"]
            line.lang = e["lang"].strip() or line.lang
            line.reviewed = int(bool(e["reviewed"]))
            for w in line.words:
                if w.id in e["overrides"] and before.get(w.id) == w.text:
                    w.norm_override = e["overrides"][w.id].strip()
                elif before.get(w.id) != w.text:
                    w.norm_override = ""
            types[line.id] = e["rtype"]
            if e["split"]:
                new = edit.split_line(page, line.id, int(e["split"]))
                if new is not None:
                    types[new.id] = e["rtype"]
        edit.regroup(page, types)
        write_word_crops(project, page, image=img)
        prune_crops(project, page)
        project.save_page(page)
        ss["rev"] = rev + 1
        st.rerun()


if __name__ == "__main__":
    main()
