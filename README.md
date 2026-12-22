# paper

論文を、専門外の人でも日本語で読めるようにまとめたリポジトリです。
英語などの論文は日本語に抄訳し、原論文と同じ 2 段組・数ページの体裁に組んでいます。図表の中の文字も日本語にし、最後に専門用語の解説を付けています。

## 収録論文

| 分類 | 略称 | 原題 | 日本語版 | 原論文 |
| --- | --- | --- | --- | --- |
| tbr | AIRoA-0 | AIRoA-0: Long-Horizon, Precise, Cross-Embodiment Manipulation from Handheld Data (2026) | [PDF](tbr/AIRoA-0/AIRoA-0_resume.pdf) / [HTML](tbr/AIRoA-0/AIRoA-0_resume.html) | [PDF](tbr/AIRoA-0/71a8a69d0b908273a945d23cda79e311691459920d179778500378daca46ecc2.pdf) |
| univ | TabularNet | TabularNet: A Neural Network Architecture for Understanding Semantic Structures of Tabular Data (2021) | [PDF](univ/TabularNet/TabularNet_resume.pdf) | [PDF](univ/TabularNet/2106.03096v2.pdf) |

TabularNet の日本語版は、現在の体裁の規則を決める前に作ったものです。

## 読み方

PDF は、GitHub 上でそのまま読めます。

HTML 版では、点線の付いた用語にカーソルを合わせると解説が出ます。GitHub 上では表示されないので、手元に clone してブラウザで開いてください。一覧ページから開くには、次のようにします。

```sh
python3 -m http.server 8000
```

ブラウザで http://localhost:8000/ を開くと、一覧（`index.html`）が表示されます。

## skill の使い方

日本語版は、[Claude Code](https://claude.com/claude-code) の skill（決まった手順をまとめたコマンド）で作ります。原論文の PDF を渡すと、読み取り、抄訳、図表の日本語化、用語解説、PDF の出力、検査までを行います。

### どちらを使うか

| コマンド | 作られるもの | 向いている場合 |
| --- | --- | --- |
| `/paper-html` | HTML と PDF | TeX を入れていない。ブラウザで用語の解説を出しながら読みたい |
| `/paper-tex` | LaTeX と PDF | TeX Live が入っている。LaTeX のソースを残したい |

訳し方と体裁の決まりは、どちらも同じです。

### 1. 準備（最初の 1 回だけ）

必要なソフトを入れます。次は Ubuntu の例です。

```sh
# 共通（Python 3 も必要）
sudo apt install poppler-utils

# /paper-html を使う場合（ほかに Google Chrome か Chromium が必要）
sudo apt install fonts-noto-cjk fonts-liberation
pip install pymupdf    # conda か venv の環境で実行する

# /paper-tex を使う場合
sudo apt install latexmk texlive-luatex texlive-lang-japanese \
  texlive-latex-extra texlive-fonts-extra texlive-pictures
```

PyMuPDF は、次のコマンドでエラーが出なければ使えます。

```sh
python3 -I -c "import fitz"
```

### 2. 原論文を置く

分類と略称のフォルダを作り、原論文の PDF を元のファイル名のまま置きます。略称は、できあがるファイルの名前になります。

```
univ/PaperName/original.pdf
```

### 3. 実行する

リポジトリの直下で Claude Code を起動し、コマンドに続けて PDF のパスを入力します。

```sh
cd paper
claude
```

```
/paper-html univ/PaperName/original.pdf
```

VS Code の拡張機能でも、このリポジトリを開いて同じコマンドを入力すれば使えます。

- skill は、コマンドを入力したときだけ動きます。「この論文を訳して」と文章で頼んでも動きません。
- 途中で、コマンドの実行やファイルの作成の許可を求められることがあります。
- 同じ論文の日本語版がすでにあるときは、上書きする前に確認されます。

### 4. 結果を確かめる

終わると、同じフォルダに次のファイルができ、`index.html` とこの README の一覧に行が足されます。

```
univ/PaperName/
├── original.pdf             原論文（そのまま）
├── PaperName_resume.html    日本語版（/paper-tex では .tex）
└── PaperName_resume.pdf     日本語版の PDF
```

最後に、省略した節、原語のまま残した語、読み取れなかった箇所などが報告されます。報告を読み、PDF を原論文と見比べてください。自動の検査で分かるのは、数値が原論文のどこかにあるかどうかまでです。次の点は人が確かめます。

- 表の行や列がずれていないか
- 訳の意味が合っているか
- 図の中の日本語が正しい位置にあるか

コミットは自動では行われません。問題がなければ、自分でコミットするか、Claude Code に頼んでください。

### 5. 手で直したとき

Claude Code に直してほしい点を伝えるか、ファイルを自分で編集します。自分で編集したら、PDF を作り直して検査します。

HTML 版:

```sh
cd <分類>/<略称>
python3 -I ../../.claude/skills/paper-html/build.py <略称>_resume.html
python3 -I ../../.claude/skills/paper-html/check.py <略称>_resume.html <原論文>.pdf
```

LaTeX 版:

```sh
cd <分類>/<略称>
latexmk -lualatex -interaction=nonstopmode <略称>_resume.tex
python3 -I ../../.claude/skills/paper-tex/check.py <略称>_resume.tex <原論文>.pdf
```

検査の結果は 3 種類です。

| 表示 | 意味 |
| --- | --- |
| `FAIL` | 決まりに反している。必ず直す |
| `WARN` | 原論文と見比べて、直すか、そのままでよいかを決める |
| `INFO` | 図や用語の件数などの参考情報 |

### うまくいかないとき

| 症状 | 対処 |
| --- | --- |
| `/paper-html` が候補に出ない | リポジトリの直下で起動しているか確かめ、Claude Code を起動し直す |
| `latexmk` や `lualatex` がないと言われる | TeX Live を入れるか、`/paper-html` を使う |
| 「PyMuPDF がない」と出る | conda か venv の環境で `pip install pymupdf` を実行する。`--user` で入れたものは読み込まれない |
| 「画像が見つからない」と出る | `build.py` の 2 つ目の引数に、切り抜いた画像のフォルダを指定する |
| 「脚注が途中で切れている」と出る | HTML の `@page :first` にある `margin-bottom` を増やす |
| 「PDF が HTML より古い」と出る | `build.py` を実行して PDF を作り直す |

### 決まりや手順を変えたいとき

| 変えたいもの | 編集するファイル |
| --- | --- |
| 訳し方、体裁、図表、用語解説の決まり | `CLAUDE.md` |
| 作業の手順、使うモデル（`model:` の行） | `.claude/skills/<skill 名>/SKILL.md` |
| 文字の大きさや余白などの見た目 | `.claude/skills/<skill 名>/template.html`（または `template.tex`）。これから作る論文にだけ反映される |

## フォルダ構成

```
├── index.html              収録論文の一覧ページ（ブラウザ用）
├── CLAUDE.md               体裁・訳語・図表・用語解説の規則
├── .claude/skills/
│   ├── paper-html/         HTML 版を作る手順、テンプレート、ビルド、検査
│   └── paper-tex/          LaTeX 版を作る手順、テンプレート、検査
└── <分類>/<略称>/
    ├── <原論文>.pdf        原論文（元のファイル名のまま）
    ├── <略称>_resume.html  日本語版（または .tex）
    └── <略称>_resume.pdf   日本語版の PDF
```

訳し方や体裁の決まりは [CLAUDE.md](CLAUDE.md) にまとめています。
