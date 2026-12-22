# -*- coding: utf-8 -*-
"""docs/ の Markdown を PDF にする（Markdown → HTML → Edge のヘッドレス印刷）。

使い方（リポジトリの直下で実行）:
    python -X utf8 tools/docpdf/build_pdf.py docs/paper_skeleton_v3_20261221.md docs/pdf/paper_skeleton_v3_ja.pdf
    python -X utf8 tools/docpdf/build_pdf.py docs/paper_skeleton_v2_20261221.md docs/pdf/paper_skeleton_v2_ja.pdf \
        --cut-from "## 指導教員のコメントへの対応"
    python -X utf8 tools/docpdf/build_pdf.py docs/research_summary_20261215.md out.pdf --cut-from "# 第2部"

オプション:
    --keep-date      「作成：」で始まる行を残す（既定では PDF から日付の行を消す）
    --cut-from TEXT  TEXT で始まる行から後ろを PDF に含めない（直前の --- も消す）
    --lang en        英語の文書のとき
    --edge PATH      Edge の場所（既定は標準のインストール先を探す）
必要なもの: Microsoft Edge。ページ数の表示には pypdf（任意）。
"""
import argparse
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from md2html import convert  # noqa: E402

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def find_edge(given):
    if given:
        return given
    for p in EDGE_CANDIDATES:
        if os.path.exists(p):
            return p
    sys.exit("Edge が見つかりません。--edge で msedge.exe の場所を指定してください。")


def prepare(md, keep_date, cut_from):
    lines = md.split("\n")
    if not keep_date:
        lines = [l for l in lines if not l.startswith("作成：")]
    if cut_from:
        idx = next((i for i, l in enumerate(lines) if l.startswith(cut_from)), None)
        if idx is None:
            sys.exit(f"--cut-from の見出しが見つかりません: {cut_from}")
        lines = lines[:idx]
        while lines and lines[-1].strip() in ("", "---"):
            lines.pop()
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--keep-date", action="store_true")
    ap.add_argument("--cut-from")
    ap.add_argument("--lang", default="ja")
    ap.add_argument("--edge")
    a = ap.parse_args()

    md = prepare(pathlib.Path(a.src).read_text(encoding="utf-8"), a.keep_date, a.cut_from)
    title = md.split("\n", 1)[0].lstrip("# ").strip()
    html = convert(md, title).replace("<html>", f"<html lang='{a.lang}'>", 1)

    with tempfile.TemporaryDirectory() as tmp:
        h = pathlib.Path(tmp) / "doc.html"
        h.write_text(html, encoding="utf-8")
        dst = pathlib.Path(a.dst).resolve()
        dst.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([find_edge(a.edge), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={pathlib.Path(tmp) / 'edgeprof'}",
                        f"--print-to-pdf={dst}", h.as_uri()],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import pypdf
        print(f"{dst}（{len(pypdf.PdfReader(str(dst)).pages)}ページ）")
    except ImportError:
        print(dst)


if __name__ == "__main__":
    main()
