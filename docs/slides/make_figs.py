# -*- coding: utf-8 -*-
"""最終発表スライド用の図を作る（数値は RESULTS.md §3〜§14 と各 summary.txt から転記。APIは使わない）。

使い方（リポジトリのルートから）: python docs/slides/make_figs.py
出力: docs/slides/figs/*.png（前回スライドの配色・フォントに合わせる）
"""
import json, math, glob
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
FIG = HERE / "figs"; FIG.mkdir(exist_ok=True)

FONT = "C:/Windows/Fonts/YuGothM.ttc"  # Noto Sans JP（可変フォント）は細く出るため、図は游ゴシック Medium
fm.fontManager.addfont(FONT)
plt.rcParams["font.family"] = fm.FontProperties(fname=FONT).get_name()
plt.rcParams["axes.unicode_minus"] = False

# 前回スライドのテーマ色
BG, NAVY, RED, BEIGE, GRAY, LBLUE, AMBER = "#FBFBF8", "#1A2238", "#C25B3F", "#B9A98C", "#3E4653", "#BFD0DE", "#E8B06A"
GRID = "#E4E1D8"


def base(figsize):
    fig, ax = plt.subplots(figsize=figsize, dpi=200)
    fig.patch.set_facecolor(BG); ax.set_facecolor(BG)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRAY)
    ax.tick_params(colors=GRAY, labelsize=11)
    ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True)
    return fig, ax


def save(fig, name):
    fig.tight_layout(); p = FIG / name; fig.savefig(p, facecolor=BG); plt.close(fig); print("saved", p)


# ── 強さ①：対戦相手で順位が逆転（実験4→7） ──────────────
def fig_rank_flip():
    vs_cpu = {"gpt-4o": 53.3, "haiku-4.5": 43.3, "gpt-5.6-luna": 36.7, "opus-4.5": 33.3, "gpt-4o-mini": 30.0}
    vs_llm = {"opus-4.5": 50.0, "haiku-4.5": 49.0, "gpt-4o-mini": 44.0, "gpt-5.6-luna": 37.0, "gpt-4o": 32.0}
    fig, ax = base((6.4, 4.6)); ax.grid(False)
    for m in vs_cpu:
        a, b = vs_cpu[m], vs_llm[m]
        c = RED if m == "gpt-4o" else (NAVY if m == "opus-4.5" else BEIGE)
        lw = 3 if c != BEIGE else 1.8
        ax.plot([0, 1], [a, b], color=c, lw=lw, marker="o", ms=7)
        ax.text(-0.04, a, f"{m}  {a:.0f}%", ha="right", va="center", fontsize=11, color=c if c != BEIGE else GRAY)
        ax.text(1.04, b, f"{b:.0f}%  {m}", ha="left", va="center", fontsize=11, color=c if c != BEIGE else GRAY)
    ax.set_xlim(-0.75, 1.75); ax.set_ylim(27, 57)
    ax.set_xticks([0, 1]); ax.set_xticklabels(["対CPU（実験4・各30戦）", "LLM同士（実験7・100戦）"], fontsize=12, color=NAVY)
    ax.set_yticks([]); ax.spines["left"].set_visible(False); ax.spines["bottom"].set_visible(False)
    save(fig, "f_rank_flip.png")


# ── 強さ②：条件間の勝率差（概算95%信頼区間） ──────────────
def ci(p1, n1, p2, n2):
    d = 100 * (p1 - p2); se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2); return d, 196 * se


def fig_forest():
    rows = [
        ("実験5　ルールのみ − 指示あり（各150戦）", *ci(.460, 150, .393, 150)),
        ("実験8A　過去ログ注入（各100戦）", *ci(.570, 100, .500, 100)),
        ("実験8B　過去ログ注入・同卓", *ci(.420, 50, .495, 200)),
        ("実験9　指示なし − 指示あり（各500席）", *ci(.442, 500, .424, 500)),
        ("実験11　話し方のみ − 指示なし（同卓）", *ci(.48, 50, .46, 50)),
        ("実験12　過去ログ有 − 無（同卓）", *ci(.480, 100, .450, 400)),
        ("実験13a　目的 hide − win", *ci(.390, 85, .407, 85)),
    ]
    fig, ax = base((8.0, 5.4)); ax.grid(axis="x", color=GRID); ax.grid(axis="y", visible=False)
    ys = list(range(len(rows)))[::-1]
    for y, (lab, d, h) in zip(ys, rows):
        ax.plot([d - h, d + h], [y, y], color=BEIGE, lw=3, solid_capstyle="round")
        ax.scatter(d, y, color=NAVY, s=60, zorder=3)
        ax.text(d + h + 1.2, y, f"{d:+.1f}pt", va="center", fontsize=11, color=GRAY)
    ax.axvline(0, color=RED, lw=1.5)
    ax.set_yticks(ys); ax.set_yticklabels([r[0] for r in rows], fontsize=12, color=NAVY)
    ax.set_xlim(-30, 34); ax.set_xlabel("勝率の差（ポイント）と概算95%信頼区間", fontsize=12, color=GRAY)
    save(fig, "f_forest.png")


# ── 人間らしさ②：LLM judge の選び方で80pt変わる（実験11） ──────
def fig_judge_dep():
    judges = ["gpt-4o-mini", "gpt-4o", "claude-haiku-4.5"]
    vals = [87, 80, 11]
    fig, ax = base((6.2, 4.2))
    bars = ax.bar(judges, vals, color=[BEIGE, BEIGE, NAVY], width=0.55)
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 2, f"{v}%", ha="center", fontsize=15, color=NAVY, fontweight="bold")
    ax.set_ylim(0, 100); ax.set_ylabel("「人間」と判定した割合", fontsize=12, color=GRAY)
    ax.set_xticks(range(3)); ax.set_xticklabels(judges, fontsize=12, color=NAVY)
    save(fig, "f_judge_dep.png")


# ── 実験14：人間judge vs LLM judge ─────────────────────
def fig_exp14():
    groups = ["全体", "win", "hide", "both"]
    human = [90.7, 94.4, 92.2, 85.6]; llm = [63.3, 60.0, 70.0, 60.0]
    fig, ax = base((7.2, 4.4)); x = range(len(groups)); w = 0.36
    b1 = ax.bar([i - w / 2 for i in x], human, w, color=RED, label="人間judge（270判定）")
    b2 = ax.bar([i + w / 2 for i in x], llm, w, color=NAVY, label="LLM judge（opus-4.5）")
    for bs in (b1, b2):
        for b in bs:
            ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 1.5, f"{b.get_height():.0f}", ha="center", fontsize=11, color=GRAY)
    ax.axhline(20, color=BEIGE, lw=1.5, ls="--"); ax.text(3.45, 21.5, "偶然 20%", fontsize=10, color=BEIGE, ha="right")
    ax.set_xticks(list(x)); ax.set_xticklabels(groups, fontsize=12, color=NAVY)
    ax.set_ylim(0, 105); ax.set_ylabel("人間を1位にした割合（%）", fontsize=12, color=GRAY)
    ax.legend(frameon=False, fontsize=11, loc="upper right", bbox_to_anchor=(1, 1.12), ncol=2)
    save(fig, "f_exp14.png")


# ── 実験14：発言の長さの分布（人間 vs LLM） ──────────────
def fig_len_hist():
    rows = {r["label"]: r for r in json.load(open(HERE / "data" / "len_gap.json", encoding="utf-8"))}
    H = rows["本番の人間（実験14）"]["L"]; L = rows["本番のLLM（実験14）"]["L"]
    bins = list(range(0, 62, 2))
    fig, ax = base((7.6, 4.0))
    ax.hist(L, bins=bins, color=NAVY, alpha=0.85, weights=[100 / len(L)] * len(L), label=f"LLM（平均{sum(L)/len(L):.1f}字）")
    ax.hist(H, bins=bins, color=RED, alpha=0.75, weights=[100 / len(H)] * len(H), label=f"人間（平均{sum(H)/len(H):.1f}字）")
    ax.set_xlabel("1発言の文字数", fontsize=12, color=GRAY); ax.set_ylabel("割合（%）", fontsize=12, color=GRAY)
    ax.legend(frameon=False, fontsize=12)
    save(fig, "f_len_hist.png")


# ── 長さをおさえる指示4種（20場面） ───────────────────
def fig_lencheck():
    labs = ["基準\n（今の指示）", "①数値\n10字前後", "②チャット\nの明示", "③分割\n送信", "④全部"]
    vals = [31.6, 10.4, 27.9, 20.8, 9.7]
    cols = [GRAY, RED, BEIGE, BEIGE, AMBER]
    fig, ax = base((7.6, 4.2))
    bars = ax.bar(labs, vals, color=cols, width=0.58)
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.8, f"{v:.1f}字", ha="center", fontsize=13, color=NAVY, fontweight="bold")
    ax.text(3, 33.5, "1回の合計は32.3字", ha="center", fontsize=10, color=GRAY)
    ax.axhline(11, color=RED, ls="--", lw=1.5); ax.text(4.4, 36.2, "--- 人間 約11字", ha="right", fontsize=11, color=RED)
    ax.set_ylim(0, 38); ax.set_ylabel("1通あたりの平均文字数", fontsize=12, color=GRAY)
    ax.tick_params(axis="x", labelsize=11, colors=NAVY)
    save(fig, "f_lencheck.png")


# ── 実験17：順位の分布（人間judge・LLM judge） ──────────
def fig_exp17(kind):
    data = {"human": ([15, 14, 8, 0, 0], [0, 1, 7, 15, 15], "人間の判定（平均順位 1.81 vs 4.16）"),
            "llm": ([4, 7, 7, 7, 12], [11, 8, 8, 8, 3], "LLM judge（平均順位 3.43 vs 2.58）")}[kind]
    a, b, title = data
    fig, ax = base((6.0, 4.6)); x = range(1, 6); w = 0.38
    ax.bar([i - w / 2 for i in x], a, w, color=RED, label="字数を指示した席（11字）")
    ax.bar([i + w / 2 for i in x], b, w, color=NAVY, label="今のプロンプトの席（27字）")
    ax.set_xticks(list(x)); ax.set_xticklabels([f"{i}位" for i in x], fontsize=12, color=NAVY)
    ax.set_ylim(0, 20); ax.set_ylabel("席の数", fontsize=12, color=GRAY)
    ax.set_title(title, fontsize=13, color=NAVY, loc="left")
    ax.text(0.5, -0.2, "← 人間らしい　　　　　　　　　　AIらしい →", transform=ax.transAxes, ha="center", fontsize=10, color=GRAY)
    ax.legend(frameon=False, fontsize=10.5, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.0))
    save(fig, f"f_exp17_{kind}.png")


# ── 平均字数：人間とLLMの各条件 ────────────────────
def fig_len_bars():
    items = [("話し方の指示あり（実験11）", 35.7, 0), ("推奨構成（実験13b）", 27.8, 0), ("言い回しの試作（12/7）", 26.9, 0),
             ("対人実験のLLM（実験14）", 29.8, 0), ("目的を混在（実験15）", 30.5, 0), ("発言例・4.5（実験16）", 33.6, 0),
             ("発言例・5.5（実験16b）", 34.4, 0), ("周りが短い卓の席（実験19）", 23.7, 0),
             ("まねる指示・周りが短い（実験20）", 33.5, 0), ("字数を数値で指示（実験17）", 11.3, 2),
             ("人間（10月・実験3）", 10.4, 1), ("人間（12/9・実験14）", 11.2, 1)]
    fig, ax = base((7.6, 5.6)); ax.grid(axis="x", color=GRID); ax.grid(axis="y", visible=False)
    ys = list(range(len(items)))[::-1]
    for y, (lab, v, k) in zip(ys, items):
        ax.barh(y, v, color={0: NAVY, 1: RED, 2: AMBER}[k], height=0.62)
        ax.text(v + 0.6, y, f"{v:.1f}字", va="center", fontsize=11, color=GRAY)
    ax.set_yticks(ys); ax.set_yticklabels([i[0] for i in items], fontsize=11.5, color=NAVY)
    ax.set_xlim(0, 42); ax.set_xlabel("1発言の平均文字数（指示なしの条件は約140字のため省略）", fontsize=11, color=GRAY)
    save(fig, "f_len_bars.png")


# ── 実験18：字数と投票の正解率・勝率 ──────────────────
def fig_exp18():
    labs = ["5字\n（実測6.4字）", "10字\n（10.9字）", "20字\n（19.9字）", "今のプロンプト\n（31.5字）"]
    vote = [39, 42, 50, 78]; win = [40, 40, 40, 70]; rob = [0, 11, 22, 44]
    fig, ax = base((7.0, 4.9)); x = list(range(4))
    ax.plot(x, vote, color=RED, lw=3, marker="o", ms=9, label="村人側の投票が人狼に入った割合")
    ax.plot(x, win, color=NAVY, lw=3, marker="s", ms=8, label="村人陣営の勝率")
    ax.plot(x, rob, color=BEIGE, lw=2.2, marker="^", ms=8, ls="--", label="怪盗が交換結果を言えた割合")
    for xi, v in zip(x, vote):
        ax.text(xi, v + 4, f"{v}%", ha="center", fontsize=12, color=RED, fontweight="bold")
    for xi, v in zip(x, win):
        ax.text(xi + 0.12, v - 6, f"{v}%", ha="center", fontsize=11, color=NAVY)
    ax.set_xticks(x); ax.set_xticklabels(labs, fontsize=11.5, color=NAVY)
    ax.set_ylim(-5, 95); ax.set_ylabel("%", fontsize=12, color=GRAY)
    ax.legend(frameon=False, fontsize=10.5, loc="upper left")
    save(fig, "f_exp18.png")


# ── 実験19・20：周りの長さ × 自分の指示（2×2） ─────────────
def fig_exp1920():
    groups = ["周りが今のプロンプト\n（周りの平均 約31字）", "周りが数値の指示\n（周りの平均 約11字）"]
    cur = [32.6, 23.7]; mim = [39.9, 33.5]; others = [30.8, 11.0]
    fig, ax = base((7.0, 4.9)); w = 0.32
    for i in range(2):
        b1 = ax.bar(i - w / 2 - 0.02, cur[i], w, color=NAVY, label="今のプロンプトの席（実験18・19）" if i == 0 else None)
        b2 = ax.bar(i + w / 2 + 0.02, mim[i], w, color=AMBER, label="「周りをまねる」指示の席（実験20）" if i == 0 else None)
        ax.text(i - w / 2 - 0.02, cur[i] + 0.8, f"{cur[i]:.1f}字", ha="center", fontsize=12, color=NAVY, fontweight="bold")
        ax.text(i + w / 2 + 0.02, mim[i] + 0.8, f"{mim[i]:.1f}字", ha="center", fontsize=12, color=GRAY, fontweight="bold")
        ax.plot([i - 0.42, i + 0.42], [others[i]] * 2, color=RED, lw=2.2, ls="--",
                label="周り4席の平均" if i == 0 else None)
    ax.set_xticks([0, 1]); ax.set_xticklabels(groups, fontsize=11.5, color=NAVY)
    ax.set_ylim(0, 50); ax.set_ylabel("対象の席の1発言の平均文字数", fontsize=11, color=GRAY)
    ax.legend(frameon=False, fontsize=10.5, loc="upper right")
    save(fig, "f_exp1920.png")


if __name__ == "__main__":
    fig_rank_flip(); fig_forest(); fig_judge_dep(); fig_exp14(); fig_len_hist()
    fig_lencheck(); fig_exp17("human"); fig_exp17("llm"); fig_len_bars(); fig_exp18(); fig_exp1920()
