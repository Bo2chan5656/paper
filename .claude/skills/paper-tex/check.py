#!/usr/bin/env python3
"""paper-tex 用の機械チェック（標準ライブラリのみ）。

使い方:
  python3 -I check.py <日本語版.tex> [<原論文.pdf>]

  FAIL : 規則違反。直すまで完了にしない（終了コード 1）。
  WARN : 要確認。原論文と見比べて、問題なければそのままでよい。
  INFO : 判断材料（件数など）。

確認内容は CLAUDE.md の規則に対応する。
  2. 体裁   色・囲み・絵文字・装飾記号・TODO の残り、章立て、脚注、参考文献
  5. 用語   \\term と \\glossitem の対応、初出順、用語解説が最後の節か
  3. 言葉   数値が原論文のテキスト層に存在するか（原論文 PDF を渡したとき）
"""
import re
import subprocess
import sys
from pathlib import Path

results = {"FAIL": [], "WARN": [], "INFO": []}


def report(level, msg, line=None):
    results[level].append(f"[{level}] " + (f"{line}行目: " if line else "") + msg)


def strip_comments(text):
    """% 以降のコメントを除く（行数は保つ）。"""
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", ln) for ln in text.split("\n"))


def blank_keep_newlines(m):
    return "\n" * m.group(0).count("\n")


def lineno(text, pos):
    return text.count("\n", 0, pos) + 1


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    tex_path = Path(sys.argv[1])
    pdf_path = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    raw = tex_path.read_text(encoding="utf-8")
    src = strip_comments(raw)
    m = re.search(r"\\begin\{document\}", src)
    body_start = m.end() if m else 0
    body = src[body_start:]
    body_line0 = lineno(src, body_start) - 1  # body 内の行番号 + これ = 元ファイルの行番号

    # ---------------- 2. 体裁 ----------------
    for mm in re.finditer(
        r"\\usepackage(?:\[[^\]]*\])?\{([^}]*)\}", src
    ):
        for pkg in (p.strip() for p in mm.group(1).split(",")):
            if pkg in {"xcolor", "color", "tcolorbox", "colortbl", "mdframed", "framed", "soul", "fancybox"}:
                report("FAIL", f"色・囲みのパッケージ {pkg} は使わない（CLAUDE.md 2）", lineno(src, mm.start()))
    for mm in re.finditer(
        r"\\(color|textcolor|colorbox|fcolorbox|rowcolor|cellcolor|columncolor|definecolor|pagecolor)\b", src
    ):
        report("FAIL", f"色の命令 \\{mm.group(1)} は使わない（CLAUDE.md 2）", lineno(src, mm.start()))
    color_words = r"(red|green|blue|cyan|magenta|yellow|orange|purple|violet|brown|teal|olive|pink|lime)(!\d+)?"
    for mm in re.finditer(r"\[[^\]\n]*\]", src):
        if re.search(rf"\b{color_words}\b", mm.group(0)):
            report("FAIL", f"オプション中に色名がある: {mm.group(0)[:60]}（白黒で書く）", lineno(src, mm.start()))
    emoji = re.compile("[\U0001F000-\U0001FFFF\u2190-\u21FF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
    for i, ln in enumerate(src.split("\n"), 1):
        hit = emoji.findall(ln)
        if hit:
            report("FAIL", f"絵文字・装飾記号・矢印文字 {''.join(sorted(set(hit)))} は使わない（矢印は数式の命令で）", i)
    for i, ln in enumerate(src.split("\n"), 1):
        if re.search(r"TODO|ここに|XXXX", ln):
            report("FAIL", "プレースホルダ（TODO 等）が残っている", i)

    sections = [(mm.group(1), mm.group(2), lineno(src, mm.start()))
                for mm in re.finditer(r"\\(section|subsection|subsubsection)\*?\{([^}]*)\}", src)]
    for kind, title, ln in sections:
        if re.search(r"TL;?DR|要点|ポイント|輪講|所感|感想|強み|長所|短所|まとめ", title):
            report("WARN", f"節見出し「{title}」: 原論文にある節のときだけ可（独自の節は作らない）", ln)
    top = [t for k, t, _ in sections if k == "section"]
    if not top or "用語解説" not in top[-1]:
        report("FAIL", "最後の節が「用語解説」になっていない（CLAUDE.md 5）")
    if not re.search(r"\\begin\{thebibliography\}", src):
        report("WARN", "参考文献（thebibliography）がない")
    if not re.search(r"日本語訳|和訳", src):
        report("WARN", "1ページ目の脚注に原論文の書誌と「日本語訳（抄訳）」の旨がない（CLAUDE.md 2）")
    if not re.search(r"\\documentclass\[[^\]]*twocolumn", src):
        report("FAIL", "2段組（twocolumn）になっていない")

    for mm in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]*)\}", src):
        report("INFO", f"原図を挿入: {mm.group(1)}（日本語ラベルを重ねたか確認。CLAUDE.md 4）", lineno(src, mm.start()))
    n_list = len(re.findall(r"\\begin\{(itemize|enumerate|description)\}", body))
    n_bold = len(re.findall(r"\\textbf\{|\\bfseries|\\bf\b", body))
    report("INFO", f"箇条書き環境 {n_list} 個 / 太字 {n_bold} 箇所（原論文にない列挙・強調を足していないか確認）")

    # ---------------- 5. 用語解説 ----------------
    used = [(mm.group(1), lineno(src, body_start + mm.start())) for mm in re.finditer(r"\\term\{([A-Za-z0-9_-]+)\}", body)]
    defined = [(mm.group(1), lineno(src, body_start + mm.start())) for mm in re.finditer(r"\\glossitem\{([A-Za-z0-9_-]+)\}", body)]
    def_keys = [k for k, _ in defined]
    seen_order = []
    for k, _ in used:
        if k not in seen_order:
            seen_order.append(k)
    for k, ln in used:
        if k not in def_keys:
            report("FAIL", f"\\term{{{k}}} に対応する \\glossitem がない", ln)
    for k, ln in defined:
        if k not in seen_order:
            report("WARN", f"\\glossitem{{{k}}} が本文で \\term されていない", ln)
    if len(set(def_keys)) != len(def_keys):
        report("FAIL", "同じ key の \\glossitem が重複している")
    expect = [k for k in seen_order if k in def_keys]
    actual = [k for k in def_keys if k in seen_order]
    if expect != actual:
        report("WARN", "用語解説の並びが本文での初出順と違う（CLAUDE.md 5）: 期待 " + " → ".join(expect))
    report("INFO", f"用語 {len(set(def_keys))} 件")

    # ---------------- 3. 数値の照合 ----------------
    if pdf_path is None:
        report("INFO", "原論文 PDF が未指定のため数値照合は省略")
    else:
        check_numbers(body, body_line0, pdf_path)

    for level in ("FAIL", "WARN", "INFO"):
        for line in results[level]:
            print(line)
    nf, nw = len(results["FAIL"]), len(results["WARN"])
    print(f"\n結果: FAIL {nf} 件 / WARN {nw} 件")
    return 1 if nf else 0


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


def check_numbers(body, body_line0, pdf_path):
    if not pdf_path.exists():
        report("WARN", f"原論文 PDF が見つからない: {pdf_path}")
        return
    texts = []
    for mode in (["-layout"], []):
        r = subprocess.run(["pdftotext", *mode, str(pdf_path.resolve()), "-"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            report("WARN", "pdftotext の実行に失敗: " + r.stderr.strip()[:80])
            return
        texts.append(r.stdout)
    orig = set().union(*(numbers_in(t, orig_side=True) for t in texts))
    if len(orig) < 5:
        report("WARN", "原論文にテキスト層がほとんどない（スキャン画像の可能性）。数値は目視で照合する")
        return

    s = re.sub(r"\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}", blank_keep_newlines, body, flags=re.S)
    s = re.sub(r"\\(?:label|ref|eqref|cite|bibitem|term|glossitem|includegraphics|hypersetup|"
               r"captionsetup|setlength|setcounter|vspace|hspace|pgfplotsset)\*?(?:\[[^\]]*\])?\{[^}]*\}", " ", s)
    s = re.sub(r"\\(?:begin|end)\{[^}]*\}(?:\[[^\]]*\])?(?:\{[^}]*\})?", " ", s)
    s = re.sub(r"-?\d*\.?\d+\s*(?:mm|pt|em|ex|cm|zw|bp|in)\b", " ", s)
    s = re.sub(r"\d*\.?\d+\s*\\(?:textwidth|linewidth|columnwidth|textheight|zw)\b", " ", s)
    s = re.sub(r"\\[A-Za-z]+", " ", s)
    missing = {}
    for i, ln in enumerate(s.split("\n"), 1):
        for tok in numbers_in(ln):
            if tok not in orig:
                missing.setdefault(tok, i + body_line0)
    for tok, ln in sorted(missing.items(), key=lambda kv: kv[1]):
        report("WARN", f"数値 {tok} が原論文のテキストに見つからない（転記ミスか計算値か確認）", ln)
    report("INFO", f"数値照合: 原論文側 {len(orig)} 種 / 日本語版で未一致 {len(missing)} 種")


if __name__ == "__main__":
    sys.exit(main())
