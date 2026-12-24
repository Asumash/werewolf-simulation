# 引き継ぎ：別の端末で研究の作業を続けるために

最終更新：2026-12-24　ブランチ：`model-prompt-eval`

この文書は、実験・資料・スライド・論文の作業一式を別の端末で再現するための手順と、今の状況をまとめたもの。
Claude Code で作業する場合の約束ごとは、リポジトリ直下の `CLAUDE.md` にある。

---

## 1. 何がどこにあるか

| 種類 | 場所 | 中身 |
|---|---|---|
| 実験結果の記録 | `RESULTS.md` | 全実験の設定と結果（§10〜§14 が最近の実験14〜20） |
| 論文の下書き | `docs/paper/main.tex`・`main.pdf` | 骨子 第3版にもとづく下書き（DEIM の体裁・2段組・付録を含め8ページ）。ビルドは `docs/paper/build.ps1` |
| 論文の骨子（最新） | `docs/paper_skeleton_v3_20261221.md`・`docs/pdf/paper_skeleton_v3_ja.pdf` | 主軸＝人間らしさと強さのトレードオフの原因（発話長）、補強＝LLM審判の測り方 |
| 論文の骨子（過去の版） | `docs/paper_skeleton_v2_20261221.md`、`docs/paper_skeleton_20261218.md`、`docs/paper_structure_20261218.md`、`docs/paper_outline_20261218.md` | 版ごとの経緯。`paper_structure` には追加実験の案（追加1〜7）がある |
| 研究のまとめ | `docs/research_summary_20261215*.md`、`docs/new_experiments_14-20_20261215*.md`、`docs/research_outline_slide_plan_20261215.md` | 全実験のまとめ・新規実験のまとめ・研究の骨子とスライド案 |
| PDF | `docs/pdf/` | 上の文書のPDF（日付と一部の節を除いた配布用） |
| スライド | `docs/slides/最終発表スライド案_20261215.pptx` | `make_figs.py`（図）→ `build_slides.py`（スライド）で作る |
| PDF作成ツール | `tools/docpdf/` | Markdown → PDF（`build_pdf.py`） |
| 実験のコード | `dev/batch_realtime.py` ほか | 標準の対戦方式（180秒・入札） |

## 2. 新しい端末での準備（Windows）

1. **リポジトリを取得する**
   ```powershell
   git clone git@github.com:Asumash/werewolf-simulation.git werewolf
   cd werewolf
   git checkout model-prompt-eval
   ```
   SSH の鍵を GitHub に登録していない端末では、`https://github.com/Asumash/werewolf-simulation.git` を使う。
2. **Python の依存を入れる**（今の端末は Python 3.8.10 で動いている）
   ```powershell
   pip install -r requirements.txt -r requirements-dev.txt
   pip install pypdf matplotlib python-pptx lxml
   ```
   `pypdf` は PDF のページ数確認、`matplotlib`・`python-pptx`・`lxml` はスライド作成に使う。
3. **APIキー**（LLM を使う実験をするときだけ）：`.env.example` を `.env` にコピーし、自分の OpenRouter のキーを書く。`.env` は git に入らない。
4. **TeX（論文の PDF を作るとき）**：MiKTeX を入れ、足りないパッケージを自動で取る設定にする。初回のコンパイルで日本語フォント（原ノ味）などを自動で取得する。
   ```powershell
   winget install --id MiKTeX.MiKTeX -e --scope user
   ```
   ```powershell
   & "$env:LOCALAPPDATA\Programs\MiKTeX\miktex\bin\x64\initexmf.exe" --set-config-value "[MPM]AutoInstall=1"
   ```
5. **Microsoft Edge**：Markdown の PDF 化に使う（Windows に標準で入っている）。

## 3. git に入っていないもの（別に移す必要があるもの）

| もの | 場所 | 扱い |
|---|---|---|
| 実験の記録一式 | `data/`（約100MB） | **参加者の発言を含む**（`data/human_examples/`、`data/analysis_20261209/`、`data/experiment/` など）。公開の場所には置かず、USBメモリや非公開のストレージなど安全な方法で移す。分析のやり直しと図の再作成に必要 |
| 対人実験の元データ | `werewolf_experiment_results_20261209/`・`.zip` | 参加者のデータ。`data/` と同じく安全な方法で移す |
| スライドの図のデータ | `docs/slides/data/len_gap.json` | `data` という名前のフォルダは git の対象外。`make_figs.py` の図の一部に必要（集計値のみ） |
| APIキー | `.env` | 移さず、新しい端末で作り直す |
| DEIM 論文集 | `deim2024〜2026_program_all.pdf`（各約700MB） | DEIM の Web サイトから取り直せる。関連研究の調査にだけ使った |
| 旧版の資料 | `docs/old/` | 古い版の退避先。必要なときだけ移す |
| 古いPDF | `werewolf_llm_experiments*.pdf` | 過去の報告書。必要なときだけ移す |

## 4. よく使うコマンド

**Markdown を PDF にする**（日付の行は自動で消える）
```powershell
python -X utf8 tools/docpdf/build_pdf.py docs/paper_skeleton_v3_20261221.md docs/pdf/paper_skeleton_v3_ja.pdf
```
後ろの節を PDF に含めないときは `--cut-from "見出しの文字列"` をつける（例：`--cut-from "# 第2部"`）。

**論文を PDF にする**
```powershell
.\docs\paper\build.ps1
```
図は `docs/slides/figs/` のものを参照している。

**スライドを作り直す**
```powershell
python -X utf8 docs/slides/make_figs.py
```
```powershell
python -X utf8 docs/slides/build_slides.py
```

**実験（例：標準方式で5試合。APIの費用がかかる）**
```powershell
python -X utf8 -m dev.batch_realtime --games 5 --out data/test_run/
```
APIを使わない動作確認は `--cpu-only` をつける。配札の固定は `--deal-seed`、字数の指示は `--length-modes`・`--length-target`、模倣の席は `--mimic-name`。

## 5. 今の状況（2026-12-22）

- **発表**：研究室内の最終発表（12/24ごろ、20〜30分）。スライドは `docs/slides/最終発表スライド案_20261215.pptx`（実験20まで反映済み）。
- **論文（DEIM2027 を想定）**：
  - 指導教員のコメント（主軸が定まっていない、など6点）を受けて、主題を「人狼AIの人間らしさと強さのトレードオフの原因の特定」に変えた（骨子 第3版）。
  - 先行研究：Harada & Kano（AIWolfDial 2025）がトレードオフを指摘済み。本研究はその原因（発話長）を特定し、それだけを動かして検証する点、人間と同卓して人間が判定する点、LLM審判では逆向きに見える点が新しい。
  - `docs/paper/main.tex` は骨子 第3版にもとづく下書きで、DEIM の過去の論文の体裁（あらまし・キーワード・7章構成・付録）に合わせてある。キーワードは「LLM，対話システム」。
  - 要確認の文献（人狼知能プロジェクトの解説記事）は書誌情報を原典で確かめられなかったため、引用から外した。判定者を増やした再判定は時間の都合で見送り、限界として記載。著者名・所属・住所・メールは空欄。
  - 参加者の同意は書面で取得済み、倫理審査は不要、助成なし（論文に反映済み）。
- **次にやること（優先度順）**：
  1. 追加1：判定者を増やして実験B・F（研究室内の番号では15・17）を判定し直す（新しい試合もAPIの費用も不要）。
  2. 追加5：10字・20字・通常の席を同じ試合に混ぜて人間らしさを判定する（トレードオフを曲線で示す）。
  3. 第2回の対人実験（字数を指示したLLMと人間を同卓させる）。
  4. 投稿規定（ページ上限・英語の表題やアブストラクト）を確認し、DEIM の公式テンプレートに移す。著者情報を入れる。
  - 済み（12/24）：1発言の情報量の分析（RESULTS.md §15、`dev/info_units.py`）、文献の確認（1件を除く）。

## 6. 論文での実験名と、研究室内の番号

| 論文 | 研究室内の番号 | 内容 |
|---|---|---|
| 実験A | 実験14 | 対人検出（人間1＋LLM4、30試合・270判定） |
| 実験B | 実験15 | 目的を同じ試合に混ぜる |
| 実験C | 実験16・16b・RESULTS §12.4 | 人間の発言例・モデル更新・長さの指示4種 |
| 実験D | 実験19 | 周りの4席を短くする |
| 実験E | 実験20 | 周りをまねる指示 |
| 実験F | 実験17 | 字数指示の人間らしさ |
| 実験G | 実験18 | 字数の指示と強さ |
