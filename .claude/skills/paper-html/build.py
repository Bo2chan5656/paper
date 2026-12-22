#!/usr/bin/env python3
"""paper-html 用のビルド（Chrome と PyMuPDF を使う）。

使い方:
  python3 -I build.py <略称>_resume.html [<切り抜き画像のフォルダ>]

行うこと:
  1. HTML 中のローカル画像（<image href="fig2.jpg"> や <img src="...">）を base64 で
     埋め込み、HTML を書き換える。画像は、指定したフォルダ（省略時は HTML と同じ場所）から探す。
  2. Chrome で PDF に出力する（HTML と同じ場所、同じ名前の .pdf）。
  3. PDF のメタデータを、題名（<title>）と原論文の著者（<meta name="author">）だけにする。
"""
import base64
import html
import mimetypes
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CHROMES = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
IMAGE_REF = re.compile(r'(<(?:image|img)\b[^>]*?\s(?:xlink:href|href|src)=")([^"]+)(")')


def embed_images(text, image_dir):
    """ローカル画像の参照を data URI に置き換える。見つからない画像は一覧で返す。"""
    missing, count = [], 0

    def repl(m):
        nonlocal count
        ref = m.group(2)
        if re.match(r"(data|https?):", ref):
            return m.group(0)
        path = image_dir / ref
        if not path.is_file():
            missing.append(ref)
            return m.group(0)
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        count += 1
        return f"{m.group(1)}data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}{m.group(3)}"

    # コメントの中の例は対象にしない
    parts = re.split(r"(<!--.*?-->)", text, flags=re.S)
    out = "".join(p if p.startswith("<!--") else IMAGE_REF.sub(repl, p) for p in parts)
    return out, count, missing


def main():
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        return 2
    src = Path(sys.argv[1]).resolve()
    image_dir = Path(sys.argv[2]).resolve() if len(sys.argv) == 3 else src.parent
    chrome = next((c for c in CHROMES if shutil.which(c)), None)
    if chrome is None:
        print("エラー: Chrome / Chromium が見つからない（" + ", ".join(CHROMES) + "）")
        return 1
    try:
        import fitz  # PyMuPDF
    except ImportError:
        print("エラー: PyMuPDF がない（pip install pymupdf）。PDF のメタデータの設定に使う")
        return 1

    text = src.read_text(encoding="utf-8")
    new, count, missing = embed_images(text, image_dir)
    if missing:
        print(f"エラー: 画像が見つからない（探した場所: {image_dir}）: " + ", ".join(missing))
        return 1
    if new != text:
        src.write_text(new, encoding="utf-8")
        print(f"画像を {count} 枚埋め込んだ: {src.name}")

    title = re.search(r"<title>(.*?)</title>", new, re.S)
    author = re.search(r'<meta\s+name="author"\s+content="([^"]*)"', new)
    if not title or not author:
        print('エラー: <title> と <meta name="author"> の両方が必要')
        return 1

    out = src.with_suffix(".pdf")
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.pdf"
        r = subprocess.run(
            [chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
             f"--user-data-dir={tmp}/profile", f"--print-to-pdf={raw}", src.as_uri()],
            capture_output=True, text=True, timeout=180)
        if not raw.is_file():
            print("エラー: Chrome が PDF を出力しなかった\n" + r.stderr[-800:])
            return 1
        with fitz.open(raw) as doc:
            pages = doc.page_count
            doc.set_metadata({"title": html.unescape(title.group(1)).strip(),
                              "author": html.unescape(author.group(1)).strip(),
                              "creator": "", "producer": ""})
            doc.del_xml_metadata()
            doc.save(out, garbage=1, deflate=True)
    print(f"出力: {out}（{pages} ページ）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
