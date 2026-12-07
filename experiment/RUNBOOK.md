# 実施マニュアル（当日の進め方）

対人人狼実験（人間 vs LLM 検出実験）を実際に回すための手順書。
設計の背景は [`PROTOCOL.md`](PROTOCOL.md)、学生向けは [`instructions_player.md`](instructions_player.md) /
[`instructions_judge.md`](instructions_judge.md) を参照。コマンドはすべて**リポジトリ直下**で実行する
（PowerShell）。

---

## 0. 全体像（交代制・2グループ）

同時プレイ負荷を避けるため、参加者を2グループ（G1/G2）に分け、役割を交代する。

| フェーズ | G1 | G2 |
|---|---|---|
| 第1ラウンド・プレイ | **プレイ**（各自3ゲーム） | 待機／観戦（任意） |
| 第1ラウンド・判定 | 待機 | **判定**（G1の記録を `/judge`） |
| 第2ラウンド・プレイ | 待機／観戦（任意） | **プレイ**（各自3ゲーム） |
| 第2ラウンド・判定 | **判定**（G2の記録を `/judge`） | 待機 |

- 1ゲーム＝人間1名＋AI4名（AIは opus-4.5・推奨構成 style_nonudge）。
- AIの目標（win/hide/both）は毎ゲーム自動設定・**学生には非開示**。各学生が3目標を1回ずつ経験。
- 判定は**相手グループの試合だけ**。システムが自動で振り分ける。
- 観戦しても**試合終了時に人間/AIの正体は観戦者に出ない**ので、後の判定はブラインドのまま。

---

## 1. 事前準備（実施者）

### 1-1. APIキー
`.env` に `OPENROUTER_API_KEY` を設定（このファイルはコミットしない）。未設定だと実験モードは起動しない。

### 1-2. 配布物の空欄を埋める
`consent.md` / `recruitment.md` / `instructions_player.md` / `instructions_judge.md` の `[ ]`
（所属・研究責任者・連絡先・倫理審査番号・URL など）を記入して配布する。同意書は実施前に回収。

### 1-3. 参加者の割当を生成（人数は任意）
10名は目安。実際の人数 N で割当表を作る：
```powershell
python experiment/gen_assignments.py --n 12          # 12名・2グループ
python experiment/gen_assignments.py --n 20 --groups 3   # 20名・3グループ
python experiment/gen_assignments.py --n 10 --force  # 既存を上書き
```
- 決定的生成なので、後で人数を増やしても既存IDの割当は変わらない（同じ `--groups` のとき）。
- 当日まで人数が流動的なら、生成を省いて **1-4 のオートレジスト**でもよい。

### 1-4.（任意）当日に人が増減する場合：オートレジスト
サーバ起動時に環境変数を付けると、未登録の `Sxx` で入室した学生を自動で参加者化する
（割当は gen と同じ決定的ルール。追加分は gitignore 下の `data/experiment/roster_extra.json`）。
```powershell
$env:EXP_AUTOREGISTER = "1"
```

### 1-5. サーバ起動
```powershell
python server.py
```
起動時に `http://(このPCのIP):8000` が表示される。**学生の端末は同じ Wi-Fi/LAN** からこのURLへ。
（Windows ファイアウォールでポート 8000 の受信を許可。ルータやセグメントで通らない場合はホットスポット等で同一ネットに。）

### 1-6. グループ確認
```powershell
python experiment/status.py
```
各参加者のグループ（G列）と次の目標を確認。学生にIDとグループを伝える。

---

## 2. 第1ラウンド：G1 がプレイ

各 G1 学生の操作（[`instructions_player.md`](instructions_player.md)）：
1. ブラウザで `http://(IP):8000` を開く。
2. 名前欄に**参加者ID**（例 S01）を入力。**ルームコードは空欄**のまま「参加／作成」。
3. 「ゲーム開始」。相手AI4名・目標は自動設定（非開示）。
4. 普通に会話してプレイ → 投票。終了後の「AI当て」（任意・副次データ）に回答。
5. 「次のゲームへ」で**3ゲーム**繰り返す。3つ終えると「全3ゲーム実施済み」と表示。

**同時実行のコツ（重要）**：
- まず **2〜3名同時**から。1〜2試合ごとに健全性を確認：
  ```powershell
  python experiment/status.py --bad
  ```
- 「フォールバック混入 0 件」なら同時数を増やす。混入が出たらレート上限のサインなので同時数を減らす。
- 混入した試合は**自動的に無効化**され進捗は進まない（学生に「通信不安定で無効・再プレイを」と表示され、同じ目標が再提供される）。データに穴は空かない。

G2 は待機。観戦したい場合は「👁 観戦する」でルームに入る（正体は出ない）。

---

## 3. 第1ラウンド：G2 が判定（G1の記録）

G1 のプレイが一段落したら、各 G2 学生の操作（[`instructions_judge.md`](instructions_judge.md)）：
1. ブラウザで `http://(IP):8000/judge` を開く。
2. 判定者ID（＝自分の参加者ID）を入力。
3. 表示された記録（発言・投票）を読み、**人間らしい順に1〜5位**をタップで並べて送信。
4. 割り当てが尽きるまで繰り返す（相手グループ＝G1の試合だけが配信される）。

カバレッジ確認：
```powershell
python experiment/status.py --bad
```
「判定カバレッジ」で、G1 の各有効試合が G2 から何件判定されたか・未判定件数を確認。

---

## 4. 第2ラウンド：役割交代

- **G2 がプレイ**（手順は §2 と同じ。G2 学生がIDで入室 → 3ゲーム）。
- 済んだら **G1 が `/judge` で G2 の記録を判定**（手順は §3 と同じ）。

---

## 5. 完了判定

```powershell
python experiment/status.py --bad
```
- 参加者ごとに `✓ 3目標達成`（win/hide/both 各1の**有効**試合）。
- フォールバック混入 0 件（残っていれば該当学生に再プレイを依頼）。
- 判定カバレッジ：各有効試合が相手グループから**1件以上**判定済み。

---

## 6. LLM judge と分析（全プレイ・全判定の後）

> ここは **OpenRouter の API 課金が発生**する。実行前に残budgetを確認し、少量で試してから。

### 6-1. LLM judge（opus-4.5 が記録を人間らしい順に順位付け）
まず課金なしで整形確認：
```powershell
python -m judge.llm_judge --dir data/human_exp --dry-run
```
本番（判定済みはスキップして追記）：
```powershell
python -m judge.llm_judge --dir data/human_exp --out data/experiment/llm_judgments.jsonl --skip-judged
```
（402/403 は「クレジット/予算上限に到達」とだけ出て停止。キー・残高・課金額は扱わない。）

### 6-2. 分析
```powershell
python -m judge.analysis --json-out data/experiment/summary.json
```
出力される主な指標：
- **人間1位率**（実際の人間が1位に選ばれた割合）・**人間平均順位**
- **目標別**（win/hide/both）の上記指標
- **AI平均順位（目標別）**＝人間と間違われやすいAIの傾向
- **human judge vs LLM judge の一致度**（共通ゲームでの差）

---

## 7. データの場所

| 内容 | パス | 備考 |
|---|---|---|
| ゲーム記録（匿名） | `data/human_exp/*.jsonl` | 1試合1ファイル |
| プレイ進捗 | `data/experiment/progress.json` | 実行時生成 |
| 自動登録の追加割当 | `data/experiment/roster_extra.json` | オートレジスト時のみ |
| human judge 判定 | `data/experiment/human_judgments.jsonl` | `/judge` が追記 |
| LLM judge 判定 | `data/experiment/llm_judgments.jsonl` | §6-1 |
| 集計結果 | `data/experiment/summary.json` | §6-2 |

いずれも `data/` 配下で gitignore 済み（コミットされない）。実名は記録に含めず、匿名ID（Sxx）のみ。

---

## 8. トラブル時

| 症状 | 対処 |
|---|---|
| 実験モードにならない（通常対戦になる） | IDが割当表にない。`status.py` で確認、または gen で生成／`EXP_AUTOREGISTER=1`。 |
| 「OPENROUTER_API_KEY 未設定」で開始できない | `.env` にキーを設定して再起動。 |
| フォールバック混入が続く | 同時試合数を減らす。時間をおく（レート上限）。混入試合は自動無効・再提供。 |
| 学生の端末からURLに繋がらない | 同一ネットワークか／ポート8000の許可／表示IPが正しいか確認。 |
| 判定で「同じグループ…」エラー | 正常な制御（相手グループの試合のみ判定可）。 |
| 人数を途中で増やす | 同じ `--groups` で `gen_assignments.py --n <新N>`（既存不変）か、オートレジスト。班数変更は既存の所属が変わるので途中では避ける。 |
