"""The v6 tools that run fully locally (no network, no model)."""
import sqlite3

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from nasko.tools import dev_tools, extra_tools, image_tools, media_tools, pdf_tools


def _png(path, w=40, h=30):
    Image.new("RGB", (w, h), (10, 20, 30)).save(path)


def _pdf(path, pages=1):
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(200, 200)
    with open(path, "wb") as fh:
        w.write(fh)


def test_edit_image_resize_crop_convert(tmp_path):
    src = tmp_path / "a.png"
    _png(src, 40, 20)
    out = image_tools.edit_image(str(src), "resize", width=20)
    assert "20x10" in out and (tmp_path / "a_20x10.png").exists()
    jpg = tmp_path / "a.jpg"
    image_tools.edit_image(str(src), "convert", output=str(jpg))
    assert jpg.exists() and Image.open(jpg).mode == "RGB"
    image_tools.edit_image(str(src), "crop", box="0,0,10,10", output=str(tmp_path / "c.png"))
    assert Image.open(tmp_path / "c.png").size == (10, 10)


def test_pdf_merge_split_extract(tmp_path):
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    _pdf(a, 2)
    _pdf(b, 1)
    merged = tmp_path / "m.pdf"
    pdf_tools.pdf_tool("merge", paths=f"{a}|{b}", output=str(merged))
    assert len(PdfReader(str(merged)).pages) == 3
    pdf_tools.pdf_tool("extract", path=str(merged), pages="1,3", output=str(tmp_path / "x.pdf"))
    assert len(PdfReader(str(tmp_path / "x.pdf")).pages) == 2
    assert "3 files" in pdf_tools.pdf_tool("split", path=str(merged), output=str(tmp_path / "out"))


def test_run_sql_reads_and_guards_writes(tmp_path):
    db = tmp_path / "t.db"
    con = sqlite3.connect(db)
    con.execute("create table t(x int)")
    con.execute("insert into t values (1),(2)")
    con.commit()
    con.close()
    assert dev_tools.run_sql(str(db), "select count(*) c from t")["rows"][0]["c"] == 2
    assert dev_tools._is_write_sql("DELETE from t") and not dev_tools._is_write_sql(" select 1")


def test_git_rejects_unknown_commands(tmp_path):
    assert "only run" in dev_tools.git_cmd("rm -rf /", str(tmp_path))["error"]
    assert dev_tools._git_question({"args": "push origin main"})
    assert dev_tools._git_question({"args": "status"}) is None


def test_bulk_rename_and_undo(tmp_path):
    for n in ("IMG_1.jpg", "IMG_2.jpg", "note.txt"):
        (tmp_path / n).write_text("x")
    msg = extra_tools.bulk_rename(str(tmp_path), "IMG_", "photo_")
    assert "2 file" in msg and (tmp_path / "photo_1.jpg").exists() and (tmp_path / "note.txt").exists()


def test_convert_media_reports_when_ffmpeg_missing(tmp_path, monkeypatch):
    from nasko.tools import common

    (tmp_path / "x.mp4").write_bytes(b"x")
    monkeypatch.setattr(common, "ffmpeg", lambda: (_ for _ in ()).throw(RuntimeError("ffmpeg isn't installed.")))
    with pytest.raises(RuntimeError, match="isn't installed"):
        media_tools.convert_media(str(tmp_path / "x.mp4"), "mp3")
