#!/usr/bin/env python3
"""paper-html 用の機械チェック（標準ライブラリと pdftotext・pdfinfo のみ）。

使い方:
  python3 -I check.py <日本語版.html> [<原論文.pdf>]

  FAIL : 規則違反。直すまで完了にしない（終了コード 1）。
  WARN : 要確認。原論文と見比べて、問題なければそのままでよい。
  INFO : 判断材料（件数など）。

確認内容は CLAUDE.md の規則に対応する。
  1. 成果物 PDF が HTML より新しいか、ページ数、一覧（index.html と README.md）への追加
  2. 体裁   色・囲み・背景色・絵文字・装飾記号・TODO の残り、2段組、脚注、メタデータ
  3. 言葉   数値が原論文のテキスト層に存在するか（原論文 PDF を渡したとき）
  4. 図表   キャプションの番号と出典、画像の埋め込み、原論文の図表の抜け
  5. 用語   gloss-ref と gloss-item の対応、† の位置、初出順、用語解説が最後の節か

数値の照合方法は paper-tex/check.py と同じ。片方を直したら、もう片方も直す。
"""
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

results = {"FAIL": [], "WARN": [], "INFO": []}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
EMOJI = re.compile("[\U0001F000-\U0001FFFF\u2190-\u21FF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
JAPANESE = re.compile("[\u3040-\u30FF\u4E00-\u9FFF]")
COLOR_NAMES = re.compile(
    r"\b(red|green|blue|cyan|magenta|yellow|orange|purple|violet|brown|teal|olive|pink|lime|navy|"
    r"maroon|aqua|fuchsia|indigo|gold|crimson|salmon|coral|tomato|turquoise|beige|khaki|"
    r"(?:dark|light|medium|deep|steel|royal|sky)(?:red|green|blue|cyan|orange|pink|yellow|violet))\b", re.I)


def report(level, msg, line=None):
    results[level].append(f"[{level}] " + (f"{line}行目: " if line else "") + msg)


def norm(text):
    return re.sub(r"\s+", " ", text).strip()


def colored(value):
    """値の中にある、無彩色（白・黒・灰）以外の色を返す。"""
    for h in re.findall(r"#([0-9a-fA-F]{3,8})\b", value):
        if len(h) in (3, 4):
            rgb = h[:3]
        elif len(h) in (6, 8):
            rgb = [h[:2], h[2:4], h[4:6]]
        else:
            continue
        if len({c.lower() for c in rgb}) != 1:
            return "#" + h
    for args in re.findall(r"rgba?\(([^)]*)\)", value):
        if len(set(re.findall(r"[\d.]+%?", args)[:3])) != 1:
            return f"rgb({args})"
    m = re.search(r"hsla?\([^)]*\)", value) or COLOR_NAMES.search(value)
    return m.group(0) if m else None


class Doc(HTMLParser):
    """1 回の走査で、検査に使う要素を集める。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []        # (タグ, クラスの集合)
        self.css = []          # (行, 文字列)
        self.meta = {}
        self.title = ""
        self.headings = []     # [レベル, 行, 文字列]
        self.captions = []     # [図|表, 行, 文字列]
        self.svgs = []         # {line, images, texts}
        self.images = []       # (行, 参照先)
        self.externals = []    # (行, 参照先)
        self.attr_values = []  # (行, 属性名, 値)
        self.variants = []     # (行, mathvariant の値)
        self.text = []         # (行, 文字列)。本文・表・キャプション。数値照合に使う
        self.visible = []      # (行, 文字列)。記号の検査に使う（数式を除く）
        self.stream = ""       # 用語の初出を調べるための本文の連結（見出しと用語解説を除く）
        self.refs = []         # [key, 行, stream 上の開始, 終了]
        self.items = []        # [key, id, 行, 用語の文字列]
        self.footnote = ""
        self.tables = self.figures = 0
        self.lists = self.strongs = 0

    def inside(self, tag=None, cls=None):
        return any((tag is None or t == tag) and (cls is None or cls in c) for t, c in self.stack)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        cls = set(a.get("class", "").split())
        line = self.getpos()[0]
        if tag == "meta" and "name" in a:
            self.meta[a["name"]] = a.get("content", "")
        if tag in ("h1", "h2", "h3", "h4"):
            self.headings.append([tag, line, ""])
        elif tag == "figure":
            self.figures += 1
        elif tag == "figcaption":
            self.captions.append(["図", line, ""])
        elif tag == "table":
            self.tables += 1
        elif tag == "svg":
            self.svgs.append({"line": line, "images": 0, "texts": []})
        elif tag == "text" and self.svgs:
            self.svgs[-1]["texts"].append("")
        elif tag in ("ul", "ol") and "refs" not in cls:
            self.lists += 1
        elif tag in ("strong", "b"):
            self.strongs += 1
        if "table-caption" in cls:
            self.captions.append(["表", line, ""])
        if tag in ("image", "img"):
            ref = a.get("href") or a.get("xlink:href") or a.get("src", "")
            self.images.append((line, ref))
            if tag == "image" and self.svgs:
                self.svgs[-1]["images"] += 1
        if (tag == "link" and a.get("href")) or (tag in ("script", "iframe") and a.get("src")):
            self.externals.append((line, a.get("href") or a.get("src")))
        if a.get("mathvariant", "normal") != "normal":
            self.variants.append((line, a["mathvariant"]))
        for k in ("style", "fill", "stroke", "color", "bgcolor", "stop-color"):
            if k in a:
                self.attr_values.append((line, k, a[k]))
        if "gloss-ref" in cls and not self.inside(cls="gloss-item"):
            self.refs.append([a.get("data-gloss", ""), line, len(self.stream), None])
        if "gloss-item" in cls:
            self.items.append([a.get("data-gloss-key", ""), a.get("id", ""), line, ""])
        if tag not in VOID:
            self.stack.append((tag, cls))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                if "gloss-ref" in self.stack[i][1]:
                    for r in reversed(self.refs):
                        if r[3] is None:
                            r[3] = len(self.stream)
                            break
                del self.stack[i:]
                return

    def handle_data(self, data):
        line = self.getpos()[0]
        top = self.stack[-1][0] if self.stack else ""
        if top == "style":
            self.css.append((line, data))
            return
        if top == "script":
            return
        if self.inside("title") and not self.inside("svg"):
            self.title += data
            return
        if not self.inside("body") or self.inside(cls="web-toolbar"):
            return
        if not self.inside("math"):
            self.visible.append((line, data))
        if self.inside("svg"):
            if self.inside("text") and self.svgs[-1]["texts"]:
                self.svgs[-1]["texts"][-1] += data
            return
        if self.inside(cls="screen-footnote"):
            self.footnote += data
            return
        self.text.append((line, data))
        if self.headings and any(t == self.headings[-1][0] for t, _ in self.stack):
            self.headings[-1][2] += data
        if self.captions and (self.inside("figcaption") or self.inside(cls="table-caption")):
            self.captions[-1][2] += data
        if self.inside(cls="gloss-item"):
            if self.inside(cls="gloss-term"):
                self.items[-1][3] += data
        elif not (self.inside("header") or self.inside(cls="gloss-intro") or self.inside(cls="refs")
                  or self.inside("h2") or self.inside("h3") or self.inside("h4")):
            self.stream += re.sub(r"\s+", " ", data)


def split_screen_css(css):
    """@media screen { ... } を除いた（＝印刷に効く）CSS を返す。行数は保つ。"""
    css = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), css, flags=re.S)
    while True:
        m = re.search(r"@media\s+screen[^{]*\{", css)
        if not m:
            return css
        depth, i = 1, m.end()
        while i < len(css) and depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        css = css[:m.start()] + "\n" * css.count("\n", m.start(), i) + css[i:]


def check_layout(doc, raw):
    if not doc.css:
        report("FAIL", "<style> がない")
        return ""
    line0 = doc.css[0][0]
    css = split_screen_css("".join(t for _, t in doc.css))
    for m in re.finditer(r"([\w-]+)\s*:\s*([^;{}]+)", css):
        prop, value = m.group(1).lower(), m.group(2).strip()
        line = line0 + css.count("\n", 0, m.start())
        if prop == "content":
            continue
        c = colored(value) if re.search(r"color|background|border|outline|shadow|fill|stroke|rule|decoration", prop) else None
        if c:
            report("FAIL", f"印刷用の CSS に色がある: {prop}: {value[:50]}（白黒で書く。CLAUDE.md 2）", line)
        plain = re.sub(r"\s*!important", "", value).lower()
        if prop in ("background", "background-color") and plain not in ("#fff", "#ffffff", "white", "transparent", "none"):
            report("FAIL", f"背景色は使わない: {prop}: {value[:50]}（CLAUDE.md 2）", line)
        if (prop == "border" and plain not in ("none", "0")) or (prop == "box-shadow" and plain != "none"):
            report("FAIL", f"囲み枠は使わない: {prop}: {value[:50]}（CLAUDE.md 2）", line)
    for line, k, v in doc.attr_values:
        if colored(v):
            report("FAIL", f"{k}=\"{v[:50]}\" に色がある（白黒で書く。CLAUDE.md 2）", line)
        if k == "style" and re.search(r"background|border\s*:|box-shadow", v):
            report("FAIL", f"style=\"{v[:50]}\": 背景色・囲み枠は使わない（CLAUDE.md 2）", line)

    if not re.search(r"column-count\s*:\s*2\b", css):
        report("FAIL", "2段組（column-count: 2）になっていない")
    if not re.search(r"size\s*:\s*A4", css):
        report("FAIL", "@page の size が A4 になっていない")
    for line, v in doc.variants:
        report("FAIL", f"mathvariant=\"{v}\" は Chrome で効かない（数学用の文字 𝐱 𝓛 などで書く）", line)
    for line, data in doc.visible:
        hit = EMOJI.findall(data)
        if hit:
            report("FAIL", f"絵文字・装飾記号・矢印文字 {''.join(sorted(set(hit)))} は使わない（矢印は MathML か SVG の線で）", line)
    for i, ln in enumerate(raw.split("\n"), 1):
        if len(ln) < 20000 and re.search(r"TODO|XXXX", ln):
            report("FAIL", "プレースホルダ（TODO 等）が残っている", i)

    for level, line, text in doc.headings:
        if re.search(r"TL;?DR|要点|ポイント|輪講|所感|感想|強み|長所|短所|まとめ", text):
            report("WARN", f"節見出し「{norm(text)}」: 原論文にある節のときだけ可（独自の節は作らない）", line)
    h2 = [norm(t) for lv, _, t in doc.headings if lv == "h2"]
    if not h2 or "用語解説" not in h2[-1]:
        report("FAIL", "最後の節が「用語解説」になっていない（CLAUDE.md 5）")
    if not any("参考文献" in t for t in h2):
        report("WARN", "「参考文献」の節がない")

    m = re.search(r"@page\s*:first\s*\{.*?content\s*:\s*\"((?:[^\"\\]|\\.)*)\"", css, re.S)
    note = re.sub(r'\\(["\\])', r"\1", m.group(1)) if m else ""
    for name, text in (("印刷用（@page :first）", note), ("Web 用（.screen-footnote）", doc.footnote)):
        if not re.search(r"日本語訳|和訳|再構成", text):
            report("FAIL", f"{name}の脚注に、原論文の書誌と「日本語訳（抄訳）」の旨がない（CLAUDE.md 2）")
    if not norm(doc.title):
        report("FAIL", "<title> がない")
    if not doc.meta.get("author"):
        report("FAIL", '<meta name="author"> に原論文の著者がない（CLAUDE.md 2）')
    report("INFO", f"箇条書き {doc.lists} 個 / 太字 {doc.strongs} 箇所（原論文にない列挙・強調を足していないか確認）")
    return note


def check_figures(doc, orig_text):
    for line, ref in doc.images:
        if not ref.startswith("data:"):
            report("FAIL", f"画像 {ref[:60]} が埋め込まれていない（build.py で埋め込む）", line)
    for line, ref in doc.externals:
        report("FAIL", f"外部ファイルを参照している: {ref[:60]}（1 ファイルで完結させる）", line)
    n_img = 0
    for svg in doc.svgs:
        if svg["images"]:
            n_img += 1
            if not svg["texts"]:
                report("WARN", "原図に日本語ラベルが 1 つも重なっていない（図中に文字がないか確認。CLAUDE.md 4）", svg["line"])
    foreign = sorted({norm(t) for s in doc.svgs for t in s["texts"]
                      if re.search(r"[A-Za-z]{3,}", t) and not JAPANESE.search(t)})
    if foreign:
        report("INFO", "図中の原語の文字（手法名・データ名・指標名・定訳のない語だけか確認）: " + " / ".join(foreign))

    n = {"図": 0, "表": 0}
    cited = {"図": set(), "表": set()}
    for kind, line, text in doc.captions:
        text = norm(text)
        n[kind] += 1
        m = re.match(rf"{kind}\s*(\d+)", text)
        if not m or int(m.group(1)) != n[kind]:
            report("WARN", f"図表番号が連番でない: 「{text[:24]}」（{kind} {n[kind]} のはず）", line)
        src = "".join(re.findall(r"原論文([^）]*)", text))
        if not src:
            report("WARN", f"キャプションに「（原論文 {kind} N に基づく）」がない: 「{text[:24]}」（CLAUDE.md 2）", line)
        for k, num in re.findall(r"(図|表)\s*([A-Z]?\.?\d+)", src):
            cited[k].add(num)
    if doc.figures != n["図"]:
        report("WARN", f"figure が {doc.figures} 個、図のキャプションが {n['図']} 個で合わない")
    if doc.tables != n["表"]:
        report("WARN", f"table が {doc.tables} 個、表のキャプションが {n['表']} 個で合わない")
    report("INFO", f"図 {n['図']} 個（うち原図の切り抜き {n_img} 個） / 表 {n['表']} 個")

    if orig_text:
        for kind, words in (("図", r"Figure|Fig\.|FIGURE|図"), ("表", r"Table|TABLE|表")):
            found = set(re.findall(rf"^\s*(?:{words})\s*([A-Z]?\.?\d+)\s*[.:|：]", orig_text, re.M))
            lack = sorted(found - cited[kind], key=lambda x: (len(x), x))
            if lack:
                report("WARN", f"原論文の{kind} {', '.join(lack)} に対応するキャプションがない（図・画像・グラフは省略しない。CLAUDE.md 1）")


def check_glossary(doc):
    keys = [i[0] for i in doc.items]
    first = {}
    for key, line, start, end in doc.refs:
        first.setdefault(key, (line, start, end if end is not None else start))
        if key not in keys:
            report("FAIL", f"data-gloss=\"{key}\" に対応する gloss-item がない", line)
    if len(set(keys)) != len(keys):
        report("FAIL", "同じ data-gloss-key の gloss-item が重複している")
    for key, id_, line, term in doc.items:
        if id_ != f"gloss-{key}":
            report("FAIL", f"gloss-item の id は gloss-{key} にする（今は「{id_}」）", line)
        if key not in first:
            report("WARN", f"用語「{norm(term)}」が本文で gloss-ref になっていない", line)
            continue
        ref_line, start, end = first[key]
        if "†" not in doc.stream[end:end + 14]:
            report("WARN", f"用語「{norm(term)}」の初出に † がない", ref_line)
        if norm(term) and norm(term) in doc.stream[:start]:
            report("WARN", f"用語「{norm(term)}」が、† を付けた箇所より前に出ている（初出に付ける。複合語の一部なら問題ない）", ref_line)
    marks = doc.stream.count("†")
    if marks != len(first):
        report("WARN", f"† が {marks} 個、本文で使った用語が {len(first)} 件で合わない（初出にだけ 1 つ付ける）")
    expect = [k for k in first if k in keys]
    actual = [k for k in keys if k in first]
    if expect != actual:
        i = next(i for i, (a, b) in enumerate(zip(expect, actual)) if a != b)
        report("WARN", f"用語解説の並びが本文での初出順と違う（CLAUDE.md 5）: {i + 1} 件目は {expect[i]} のはずが {actual[i]}")
    report("INFO", f"用語 {len(set(keys))} 件")


def numbers_in(text, orig_side=False):
    """数値トークンの集合。桁区切りのカンマは除き、「.012」は「0.012」にそろえる。
    orig_side: PDF 抽出で「3, 410」のようにカンマ後へ空白が入るのを許す。"""
    text = text.replace("\u2212", "-")
    group = r"\d{1,3}(?:,\s?\d{3})+(?:\.\d+)?" if orig_side else r"\d{1,3}(?:,\d{3})+(?:\.\d+)?"
    out = set()
    for t in re.findall(group + r"|\d*\.\d+|\d{3,}", text):
        t = re.sub(r",\s?", "", t)
        out.add("0" + t if t.startswith(".") else t)
    return out


def check_numbers(doc, orig_texts):
    orig = set().union(*(numbers_in(t, orig_side=True) for t in orig_texts))
    if len(orig) < 5:
        report("WARN", "原論文にテキスト層がほとんどない（スキャン画像の可能性）。数値は目視で照合する")
        return
    missing = {}
    for line, data in doc.text:
        for tok in numbers_in(data):
            if tok not in orig:
                missing.setdefault(tok, line + data[:data.find(tok)].count("\n") if tok in data else line)
    for tok, line in sorted(missing.items(), key=lambda kv: kv[1]):
        report("WARN", f"数値 {tok} が原論文のテキストに見つからない（転記ミスか計算値か確認）", line)
    report("INFO", f"数値照合: 原論文側 {len(orig)} 種 / 日本語版で未一致 {len(missing)} 種")


def run(*cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def pdf_pages(path):
    m = re.search(r"^Pages:\s*(\d+)", run("pdfinfo", str(path)), re.M)
    return int(m.group(1)) if m else 0


def check_output(html_path, orig_pdf, note):
    pdf = html_path.with_suffix(".pdf")
    if not pdf.exists():
        report("FAIL", f"{pdf.name} がない（build.py で作る）")
    else:
        if pdf.stat().st_mtime < html_path.stat().st_mtime:
            report("FAIL", f"{pdf.name} が HTML より古い（build.py で作り直す）")
        info = run("pdfinfo", str(pdf))
        if not re.search(r"^Author:\s*\S", info, re.M) or re.search(r"^Creator:\s*\S", info, re.M):
            report("FAIL", "PDF のメタデータが題名と著者だけになっていない（build.py で作り直す。CLAUDE.md 2）")
        pages, limit = pdf_pages(pdf), pdf_pages(orig_pdf) if orig_pdf else 0
        if limit and pages > limit:
            report("WARN", f"{pages} ページで、原論文の {limit} ページを超えている（CLAUDE.md 1）")
        report("INFO", f"ページ数: 日本語版 {pages}" + (f" / 原論文 {limit}" if limit else "") + "（目安 4〜8。図が多い論文は増えてよい）")
        tail = re.sub(r"\s", "", note)[-16:]
        if tail and tail not in re.sub(r"\s", "", run("pdftotext", "-l", "1", str(pdf), "-")):
            report("FAIL", "1 ページ目の脚注が途中で切れている（@page :first の margin-bottom を増やす）")

    root = next((p for p in html_path.parents if (p / "CLAUDE.md").is_file()), None)
    if root:
        rel = html_path.relative_to(root)
        for name in ("index.html", "README.md"):
            f = root / name
            if not f.is_file() or rel.as_posix() not in f.read_text(encoding="utf-8"):
                report("WARN", f"{name} の一覧に {rel.as_posix()} へのリンクがない（CLAUDE.md 1）")


def main():
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        return 2
    html_path = Path(sys.argv[1]).resolve()
    orig_pdf = Path(sys.argv[2]).resolve() if len(sys.argv) == 3 else None
    raw = html_path.read_text(encoding="utf-8")
    doc = Doc()
    doc.feed(raw)
    doc.close()

    orig_texts = []
    if orig_pdf is None:
        report("INFO", "原論文 PDF が未指定のため、数値と図表の抜けの照合は省略")
    else:
        orig_texts = [t for t in (run("pdftotext", "-layout", str(orig_pdf), "-"), run("pdftotext", str(orig_pdf), "-")) if t]
        if not orig_texts:
            report("FAIL", f"原論文 PDF からテキストを取り出せない: {orig_pdf}")

    note = check_layout(doc, raw)
    check_figures(doc, "\n".join(orig_texts))
    check_glossary(doc)
    if orig_texts:
        check_numbers(doc, orig_texts)
    check_output(html_path, orig_pdf, note)

    for level in ("FAIL", "WARN", "INFO"):
        for line in results[level]:
            print(line)
    nf, nw = len(results["FAIL"]), len(results["WARN"])
    print(f"\n結果: FAIL {nf} 件 / WARN {nw} 件")
    return 1 if nf else 0


if __name__ == "__main__":
    sys.exit(main())
