# -*- coding: utf-8 -*-
"""1発言の情報量（規則で数える手がかりの数）を条件ごとに比べる（RESULTS.md §15）。

手がかり = 名前の言及人数 + 役職の語（狼・占・怪盗・村人・墓）の種類数 + 理由の表現の有無。
規則による近似で、内容の正しさは見ない。集計値だけを出力する（発言そのものは出さない）。
使い方（リポジトリの直下で）: python -I -X utf8 dev/info_units.py .
対象: data/exp18/（実験18）、data/exp17/（実験17）、werewolf_experiment_results_20261209/（実験14、あれば）
"""
import json, glob, re, random, statistics as st, sys, pathlib, collections
root = pathlib.Path(sys.argv[1])
ROLE = {"狼": r"狼", "占": r"占", "怪盗": r"怪盗", "村人": r"村人", "墓地": r"墓"}
REASON = re.compile(r"から|ので|なら|ってことは|ということは|だって|はず|つまり|理由|根拠|矛盾|ってこと")

def units(text, names):
    n = sum(1 for p in names if p in text)
    r = sum(1 for k, pat in ROLE.items() if re.search(pat, text))
    why = 1 if REASON.search(text) else 0
    return n, r, why

def load(f):
    rs = [json.loads(l) for l in open(f, encoding="utf-8")]
    meta = rs[0]
    names = list(meta["players_meta"].keys()) if "players_meta" in meta else meta.get("players", [])
    if isinstance(names, str): names = eval(names)
    seen, sts = set(), []
    for r in rs:
        if r.get("type") == "statement" and r.get("statement"):
            key = (r.get("order"), r.get("player_id"), r["statement"])
            if key in seen: continue
            seen.add(key); sts.append(r)
    return meta, names, sts

def stat_rows(sts, names):
    out = []
    for r in sts:
        n, ro, why = units(r["statement"], names)
        out.append(dict(pid=r["player_id"], L=len(r["statement"]), n=n, ro=ro, why=why, u=n+ro+why,
                        intent=r.get("intent", "")))
    return out

def summ(rows):
    k = len(rows)
    return dict(k=k, L=st.mean(x["L"] for x in rows), u=st.mean(x["u"] for x in rows),
                n=st.mean(x["n"] for x in rows), ro=st.mean(x["ro"] for x in rows),
                why=100*st.mean(x["why"] for x in rows),
                zero=100*sum(1 for x in rows if x["u"]==0)/k,
                dens=1000*sum(x["u"] for x in rows)/sum(x["L"] for x in rows))

def pr(lbl, s, extra=""):
    print(f"{lbl:10s} 発言{s['k']:4d} 字{s['L']:5.1f} 手がかり/発言{s['u']:5.2f} (名{s['n']:.2f} 役{s['ro']:.2f} 理由{s['why']:4.0f}%) 手がかり0の発言{s['zero']:4.0f}% 1000字あたり{s['dens']:5.0f} {extra}")

# ---- 実験G（exp18）：全席同じ条件。配札ごとに4条件
print("== 実験G（exp18）")
conds = ["5", "10", "20", "base"]
per = {c: {} for c in conds}
allrows = {c: [] for c in conds}
for c in conds:
    for f in sorted(glob.glob(str(root / f"data/exp18/{c}/*.jsonl"))):
        meta, names, sts = load(f)
        rows = stat_rows(sts, names)
        allrows[c] += rows
        # 配札の識別：役職の割り当て（original_role_map）
        key = str(meta.get("original_role_map")) + str(meta.get("graveyard"))
        per[c][key] = dict(tot=sum(x["u"] for x in rows), why=sum(x["why"] for x in rows),
                           k=len(rows), L=sum(x["L"] for x in rows))
for c in conds:
    s = summ(allrows[c])
    tots = [v["tot"] for v in per[c].values()]
    pr(c, s, f"1試合の手がかり合計 {st.mean(tots):.1f}  1試合の理由つき発言 {st.mean(v['why'] for v in per[c].values()):.1f}")
deals = [k for k in per["base"] if all(k in per[c] for c in conds)]
print("4条件そろった配札", len(deals))
X = {"5": 5, "10": 10, "20": 20, "base": 31.5}
def corr(xs, ys):
    mx, my = st.mean(xs), st.mean(ys)
    a = sum((x-mx)*(y-my) for x, y in zip(xs, ys)); b = (sum((x-mx)**2 for x in xs)*sum((y-my)**2 for y in ys))**.5
    return a/b if b else 0
def perm_test(metric):
    obs_x, obs_y = [], []
    for d in deals:
        for c in conds: obs_x.append(X[c]); obs_y.append(per[c][d][metric])
    r0 = corr(obs_x, obs_y)
    rnd = random.Random(0); cnt = 0; N = 10000
    for _ in range(N):
        xs, ys = [], []
        for d in deals:
            lab = conds[:]; rnd.shuffle(lab)
            for c, l in zip(conds, lab): xs.append(X[l]); ys.append(per[c][d][metric])
        if abs(corr(xs, ys)) >= abs(r0) - 1e-12: cnt += 1
    return r0, (cnt+1)/(N+1)
for m in ["tot", "why"]:
    r, p = perm_test(m); print(f"字数と1試合の{m}の相関 r={r:+.2f} p={p:.4f}（配札内の並べ替え，両側）")
# 結果公開の発言の長さ
for c in conds:
    res = [x for x in allrows[c] if x["intent"] in ("seer_result", "robber_result")]
    print(c, "結果公開タグの発言", len(res), "平均字", round(st.mean(x["L"] for x in res),1) if res else "-")

# ---- 実験F（exp17）：同じ試合に数値の席と通常の席
print("== 実験F（exp17）")
seat = []  # (game, cond, mean u, n statements, total u)
rowsF = {"num": [], "base": []}
for f in sorted(glob.glob(str(root / "data/exp17/*.jsonl"))):
    meta, names, sts = load(f)
    rows = stat_rows(sts, names)
    cond = {p: ("num" if v["cond"].endswith("_len") else "base") for p, v in meta["players_meta"].items()}
    for p in names:
        rr = [x for x in rows if x["pid"] == p]
        rowsF[cond[p]] += rr
        seat.append((f, cond[p], sum(x["u"] for x in rr), len(rr)))
for c in ["num", "base"]:
    tots = [t for g, cc, t, k in seat if cc == c]
    pr(c, summ(rowsF[c]), f"1席の手がかり合計 {st.mean(tots):.1f}  1席の発言数 {st.mean(k for g,cc,t,k in seat if cc==c):.1f}")
games = sorted(set(g for g, *_ in seat))
def diff(lbls):
    a = [t for (g, c, t, k), l in zip(seat, lbls) if l == "num"]; b = [t for (g, c, t, k), l in zip(seat, lbls) if l == "base"]
    return st.mean(a) - st.mean(b)
obs = diff([c for g, c, t, k in seat])
rnd = random.Random(0); cnt = 0; N = 10000
for _ in range(N):
    lbls = []
    for g in games:
        cs = [c for gg, c, t, k in seat if gg == g]; rnd.shuffle(cs); lbls += cs
    if abs(diff(lbls)) >= abs(obs) - 1e-12: cnt += 1
print(f"1席の手がかり合計の差（数値−通常）{obs:+.2f}  p={(cnt+1)/(N+1):.4f}（試合内の並べ替え，両側）")

# ---- 実験A：人間とLLM（集計値のみ）
print("== 実験A（人間とLLM，集計値のみ）")
H, Lr = [], []
for f in glob.glob(str(root / "werewolf_experiment_results_20261209/**/*.jsonl"), recursive=True):
    try: meta, names, sts = load(f)
    except Exception: continue
    if not names: continue
    rows = stat_rows(sts, names)
    for r, x in zip(sts, rows):
        (H if r.get("player_type") == "human" else Lr).append(x)
if H: pr("人間", summ(H)); pr("LLM", summ(Lr))
