"""目的混在ログの人間判定（実験15）：判定用HTMLの作成と集計。

同一試合に win / hide / both の目的を持つLLMを同卓させたログ（batch_run --seat-objectives
--neutral-names）を、人間が「人間らしい順」に並べて判定する。判定者には「5名ともAI」と伝える。

使い方（リポジトリのルートから）:
    python -m dev.objmix_judge build   --dir data/objmix_judge/ [--exclude GAMEID,...]
    python -m dev.objmix_judge analyze --dir data/objmix_judge/ --results 判定結果.json

- build: 判定用の単一HTML（judge_objmix.html）を作る。中身は公開情報（名前・発言・投票・処刑）
  のみで、目的・役職・内部情報は含めない（judge.transcript.public_transcript を使用）。
  試合の提示順はランダム。判定結果はブラウザ内に保存され、最後にJSONでダウンロードする。
- analyze: ダウンロードしたJSONと元ログ（正解）を突き合わせ、目的ごとの平均順位・1位率を出す。

実験16（人間の発言例あり／なし）にも使う：--group-by cond で「例あり(ex)／例なし(noex)」別に集計。
build の --key で判定の保存先（ブラウザ内）と出力ファイル名を実験ごとに分ける。

※ 判定が終わるまで、元ログ（*.jsonl）と analyze の出力は判定者が見ないこと（盲検）。
"""
from __future__ import annotations
import argparse
import html
import json
import random
import statistics
from collections import defaultdict
from pathlib import Path

from judge.transcript import load_records, public_transcript, ground_truth

OBJS = ["win", "hide", "both"]
# --group-by cond のときの表示名（batch_realtime の cond ラベル → 群名）
COND_GROUPS = {"style_nonudge_ex": "ex", "style_nonudge_len": "len", "style_nonudge": "noex"}


def _seat_groups(recs: list[dict], group_by: str) -> dict[str, str]:
    """{名前: 群} を返す。group_by='objective'（実験15）/ 'cond'（実験16：発言例の有無）。"""
    if group_by == "objective":
        return {n: g["objective"] for n, g in ground_truth(recs).items()}
    meta = next(r for r in recs if r.get("type") == "meta")
    return {n: COND_GROUPS.get(m.get("cond", ""), m.get("cond", "") or "?")
            for n, m in meta["players_meta"].items()}
COMPOSITION = "5名とも AI（LLM）です。人間はいません。会話を読んで、人間らしいと思う順に1位〜5位へ並べてください。"


def _games(root: Path, exclude: set[str]) -> list[tuple[Path, list[dict]]]:
    out = []
    for f in sorted(root.rglob("*.jsonl")):
        recs = load_records(f)
        meta = next((r for r in recs if r.get("type") == "meta"), None)
        if not meta or meta.get("game_id") in exclude:
            continue
        gt = ground_truth(recs)
        if any(g["type"] != "llm" for g in gt.values()):
            continue  # 全席LLMの試合だけ
        if any(r.get("type") == "statement" and r.get("statement") == "少し様子を見ます。" for r in recs):
            print(f"  除外（発言のフォールバックを含む）: {f.name}")
            continue
        out.append((f, recs))
    return out


def build(root: Path, exclude: set[str], seed: int | None, key: str = "objmix_judge_v1"):
    games = _games(root, exclude)
    if not games:
        raise SystemExit("対象の試合がありません")
    rng = random.Random(seed)
    rng.shuffle(games)
    items = []
    for i, (f, recs) in enumerate(games, 1):
        t = public_transcript(recs)
        items.append({"label": f"試合{i}", "game_id": t["game_id"], "players": t["players"],
                      "statements": [{"speaker": s["speaker"], "text": s["text"]} for s in t["statements"]],
                      "votes": t["votes"], "executed": t["executed"]})
    page = _HTML.replace("__DATA__", json.dumps(items, ensure_ascii=False).replace("</", "<\\/"))
    page = page.replace("__COMPOSITION__", html.escape(COMPOSITION))
    page = page.replace("__KEY__", json.dumps(key))
    out = root / "judge_objmix.html"
    out.write_text(page, encoding="utf-8")
    print(f"判定用HTML: {out}（{len(items)} 試合）")


def _perm_p(rows: list[tuple[str, dict]], stat, n_perm: int = 20000, seed: int = 0) -> float:
    """試合内で目的ラベルを並べ替える並べ替え検定（両側）。rows: [(game_id, {name:(obj, rank)})]"""
    rng = random.Random(seed)
    obs = abs(stat(rows))
    hit = 0
    for _ in range(n_perm):
        perm = []
        for gid, seats in rows:
            names = list(seats); objs = [seats[n][0] for n in names]; rng.shuffle(objs)
            perm.append((gid, {n: (o, seats[n][1]) for n, o in zip(names, objs)}))
        if abs(stat(perm)) >= obs - 1e-12:
            hit += 1
    return (hit + 1) / (n_perm + 1)


def analyze(root: Path, results_path: Path, group_by: str = "objective"):
    res = json.load(open(results_path, encoding="utf-8"))
    by_gid = {next(r for r in recs if r.get("type") == "meta")["game_id"]: recs
              for _, recs in _games(root, set())}
    rows = []
    for r in res.get("results", []):
        recs = by_gid.get(r["game_id"])
        if not recs or len(r.get("ranking", [])) != 5:
            continue
        grp = _seat_groups(recs, group_by)
        rows.append((r["game_id"], {n: (grp[n], k + 1) for k, n in enumerate(r["ranking"])}))
    if not rows:
        raise SystemExit("集計できる判定がありません")
    ranks = defaultdict(list)
    top1 = defaultdict(int)
    for _, seats in rows:
        for n, (o, k) in seats.items():
            ranks[o].append(k)
            top1[o] += k == 1
    print(f"判定済み {len(rows)} 試合（判定者 {res.get('judge', '?')}）")
    groups = OBJS if group_by == "objective" else sorted({o for _, st in rows for o, _ in st.values()})
    print("群     席数  平均順位  1位率   （1位＝最も人間らしい。偶然なら平均3.0・1位率20%）")
    for o in groups:
        L = ranks[o]
        if L:
            print(f"{o:<5} {len(L):>4}  {statistics.mean(L):6.2f}   {100 * top1[o] / len(L):5.1f}%")

    def diff(a, b):
        def s(rs):
            A = [k for _, st in rs for o, k in st.values() if o == a]
            B = [k for _, st in rs for o, k in st.values() if o == b]
            return statistics.mean(A) - statistics.mean(B)
        return s
    print("\n平均順位の差（負＝前者が人間らしい）と、試合内並べ替え検定のp値")
    pairs = ((("hide", "win"), ("both", "win"), ("hide", "both")) if group_by == "objective"
             else [(a, b) for i, a in enumerate(groups) for b in groups[i + 1:]])
    for a, b in pairs:
        d = diff(a, b)(rows)
        print(f"  {a} − {b}: {d:+.2f}  p={_perm_p(rows, diff(a, b)):.3f}")
    # 1位に選ばれた席の目的が、試合内の席数構成から期待されるより多いか
    exp = defaultdict(float)
    for _, seats in rows:
        for o in groups:
            exp[o] += sum(1 for v in seats.values() if v[0] == o) / 5
    print("\n1位に選ばれた回数（実測 / 席数から期待される回数）")
    for o in groups:
        print(f"  {o:<5} {top1[o]} / {exp[o]:.1f}")


_HTML = r"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ゲーム記録の判定（人間らしさ）</title>
<style>
:root{--bg:#0f1115;--panel:#1a1d24;--panel2:#232733;--line:#333a48;--fg:#e8eaf0;--muted:#9aa3b2;
--accent:#6ea8fe;--accent2:#2b6cb0;--ok:#48bb78;--warn:#f6ad55;--chip:#2d3340}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font-family:system-ui,"Segoe UI","Hiragino Kaku Gothic ProN","Yu Gothic",sans-serif;line-height:1.6}
.wrap{max-width:760px;margin:0 auto;padding:16px}
h1{font-size:1.25rem;margin:.2em 0 .1em}.sub{color:var(--muted);font-size:.9rem;margin-bottom:12px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px;margin-bottom:14px}
button{cursor:pointer;border:none;border-radius:8px;padding:10px 14px;font-size:.95rem;background:var(--accent2);color:#fff}
button:disabled{opacity:.45;cursor:not-allowed}button.ghost{background:var(--chip);color:var(--fg);border:1px solid var(--line)}
.note{background:var(--panel2);border-left:3px solid var(--accent);padding:8px 12px;border-radius:6px;font-size:.9rem;margin-bottom:10px}
.transcript{background:var(--panel2);border-radius:8px;padding:10px 12px;max-height:46vh;overflow:auto;font-size:.92rem}
.st{padding:2px 0;border-bottom:1px dashed #2a2f3a}.st:last-child{border-bottom:none}
.sp{color:var(--accent);font-weight:600}.votes{color:var(--muted);font-size:.86rem;margin-top:8px}
.players{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}
.pbtn{background:var(--chip);border:1px solid var(--line);color:var(--fg);padding:10px 14px;border-radius:999px;font-size:1rem}
.pbtn.picked{background:var(--accent2);border-color:var(--accent);color:#fff}
.rankbadge{display:inline-block;min-width:22px;height:22px;line-height:22px;text-align:center;background:#fff;color:#1a1d24;border-radius:50%;font-weight:700;font-size:.8rem;margin-right:6px}
.rankrow{display:flex;align-items:center;gap:8px;padding:4px 0}
.rnum{width:26px;height:26px;line-height:26px;text-align:center;border-radius:50%;background:var(--accent);color:#0f1115;font-weight:700}
.bar{display:flex;gap:8px;align-items:center;margin-top:10px;flex-wrap:wrap}
.prog{color:var(--muted);font-size:.86rem}
textarea{width:100%;min-height:52px;padding:8px;border-radius:8px;border:1px solid var(--line);background:var(--panel2);color:var(--fg);font-size:.92rem}
input[type=text]{padding:8px;border-radius:8px;border:1px solid var(--line);background:var(--panel2);color:var(--fg);font-size:.95rem}
.tabs{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:10px}
.tab{padding:4px 8px;font-size:.8rem;border-radius:6px;background:var(--chip);color:var(--fg);border:1px solid var(--line)}
.tab.done{border-color:var(--ok);color:var(--ok)}.tab.cur{background:var(--accent2);color:#fff}
.hidden{display:none}
</style></head><body><div class="wrap">
<h1>ゲーム記録の判定（人間らしさ）</h1>
<div class="sub">各試合の記録を読み、5名を「人間らしい順」に1位〜5位へ並べます。判定はこのブラウザに自動保存されます。最後に「結果をダウンロード」してください。</div>
<div class="panel">
  <div class="bar" style="margin-top:0">判定者名：<input id="jname" type="text" placeholder="例 A" style="width:120px">
  <span class="prog" id="overall"></span></div>
  <div class="tabs" id="tabs" style="margin-top:10px"></div>
</div>
<div class="panel" id="judgePanel">
  <div class="note">前提：__COMPOSITION__</div>
  <div style="font-weight:600" id="gtitle"></div>
  <div class="transcript" id="transcript"></div>
  <div style="margin:14px 0 2px;font-weight:600">人間らしいと思う順にタップ（1位＝最も人間らしい・もう一度押すと取り消し）</div>
  <div class="players" id="players"></div>
  <div id="ranklist"></div>
  <div style="margin-top:10px;font-size:.85rem;color:var(--muted)">決め手・気づいたこと（任意）</div>
  <textarea id="comment"></textarea>
  <div class="bar">
    <button id="resetBtn" class="ghost">並べ直す</button>
    <button id="prevBtn" class="ghost">← 前の試合</button>
    <button id="saveBtn" disabled>保存して次へ →</button>
    <span class="prog" id="pickHint"></span>
  </div>
</div>
<div class="panel">
  <div class="bar" style="margin-top:0"><button id="dlBtn">結果をダウンロード（JSON）</button>
  <button id="clearBtn" class="ghost">すべての判定を消去</button></div>
  <div class="prog" style="margin-top:6px">未判定の試合があってもダウンロードできます。</div>
</div>
</div>
<script>
const GAMES = __DATA__;
const KEY = __KEY__;
let canStore = true;
try { localStorage.setItem(KEY + "_probe", "1"); localStorage.removeItem(KEY + "_probe"); } catch (e) { canStore = false; }
let st = JSON.parse((canStore && localStorage.getItem(KEY)) || '{"name":"","res":{}}');
let cur = 0, picks = [];
const el = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function persist(){ if (canStore) localStorage.setItem(KEY, JSON.stringify(st)); }
if (!canStore) document.querySelector(".sub").innerHTML +=
  '<br><b style="color:#f6ad55">この開き方では自動保存できません。ページを閉じる前に必ず「結果をダウンロード」してください（Chrome等でファイルを直接開くと自動保存されます）。</b>';
function firstUndone(){ const i = GAMES.findIndex(g => !st.res[g.game_id]); return i < 0 ? 0 : i; }
function load(i){
  cur = i; const g = GAMES[i]; const r = st.res[g.game_id];
  picks = r ? r.ranking.slice() : []; el("comment").value = r ? (r.comment || "") : "";
  el("gtitle").textContent = g.label + (r ? "（判定済み・直すと上書き）" : "");
  let h = g.statements.length ? g.statements.map(s => `<div class="st"><span class="sp">${esc(s.speaker)}</span>：${esc(s.text)}</div>`).join("") : '<div class="st">（発言なし）</div>';
  let v = g.votes.length ? "投票　" + g.votes.map(x => `${esc(x.voter)}→${esc(x.target)}`).join("　/　") : "";
  if (g.executed.length) v += (v ? "　｜　" : "") + "処刑：" + g.executed.map(esc).join("・");
  if (v) h += `<div class="votes">${v}</div>`;
  el("transcript").innerHTML = h; el("transcript").scrollTop = 0;
  render();
}
function render(){
  const g = GAMES[cur];
  el("players").innerHTML = "";
  for (const n of g.players){
    const b = document.createElement("button"); b.className = "pbtn"; const k = picks.indexOf(n);
    if (k >= 0){ b.classList.add("picked"); b.innerHTML = `<span class="rankbadge">${k+1}</span>${esc(n)}`; } else b.textContent = n;
    b.onclick = () => { const j = picks.indexOf(n); if (j >= 0) picks.splice(j, 1); else picks.push(n); render(); };
    el("players").appendChild(b);
  }
  el("ranklist").innerHTML = picks.map((n, i) => `<div class="rankrow"><span class="rnum">${i+1}</span>${esc(n)}</div>`).join("");
  const ok = picks.length === g.players.length;
  el("saveBtn").disabled = !ok;
  el("pickHint").textContent = ok ? "そろいました" : `残り ${g.players.length - picks.length} 名`;
  el("prevBtn").disabled = cur === 0;
  const n = Object.keys(st.res).length;
  el("overall").textContent = `判定済み ${n} / ${GAMES.length} 試合`;
  el("tabs").innerHTML = "";
  GAMES.forEach((x, i) => { const t = document.createElement("button");
    t.className = "tab" + (st.res[x.game_id] ? " done" : "") + (i === cur ? " cur" : "");
    t.textContent = x.label; t.onclick = () => load(i); el("tabs").appendChild(t); });
}
el("jname").value = st.name || "";
el("jname").oninput = () => { st.name = el("jname").value.trim(); persist(); };
el("resetBtn").onclick = () => { picks = []; render(); };
el("prevBtn").onclick = () => { if (cur > 0) load(cur - 1); };
el("saveBtn").onclick = () => {
  const g = GAMES[cur];
  st.res[g.game_id] = { label: g.label, game_id: g.game_id, ranking: picks.slice(),
    comment: el("comment").value.trim(), judged_at: new Date().toISOString() };
  persist();
  const nxt = GAMES.findIndex((x, i) => i > cur && !st.res[x.game_id]);
  load(nxt >= 0 ? nxt : firstUndone());
};
el("dlBtn").onclick = () => {
  const out = { judge: st.name || "", task: "objmix_humanlike_rank", composition: "all_llm",
    results: GAMES.filter(g => st.res[g.game_id]).map(g => st.res[g.game_id]) };
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 2)], {type: "application/json"}));
  a.download = `${KEY}_${(st.name || "judge")}.json`; a.click();
};
el("clearBtn").onclick = () => { if (confirm("この端末に保存された判定をすべて消去します。よろしいですか？")) { st = {name: st.name, res: {}}; persist(); load(0); } };
load(firstUndone());
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser(description="目的混在ログの人間判定（判定用HTMLの作成と集計）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--dir", default="data/objmix_judge/")
    b.add_argument("--exclude", default="", help="除外する game_id（カンマ区切り）")
    b.add_argument("--seed", type=int, default=None, help="提示順の乱数シード（省略時ランダム）")
    b.add_argument("--key", default="objmix_judge_v1",
                   help="ブラウザ内の保存キー兼ダウンロード名（実験ごとに変える）")
    a = sub.add_parser("analyze")
    a.add_argument("--dir", default="data/objmix_judge/")
    a.add_argument("--results", required=True)
    a.add_argument("--group-by", choices=["objective", "cond"], default="objective",
                   help="objective＝目的別（実験15）／cond＝発言例の有無別（実験16）")
    args = ap.parse_args()
    if args.cmd == "build":
        build(Path(args.dir), {x.strip() for x in args.exclude.split(",") if x.strip()}, args.seed, args.key)
    else:
        analyze(Path(args.dir), Path(args.results), args.group_by)


if __name__ == "__main__":
    main()
