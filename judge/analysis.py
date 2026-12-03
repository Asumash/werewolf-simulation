"""対人戦実験の分析：human judge と LLM judge の順位付けを集計・比較する。

主な指標（実験仕様 項目5）:
  - 実際の人間が1位に選ばれた割合（人間1位率）
  - 人間の平均順位（1=最も人間らしい … 5=最もAIらしい）
  - 目的（win/hide/both）別の人間1位率・平均順位
  - 各AIの平均順位（目的別）＝人間と間違われやすいAIの傾向
  - human judge と LLM judge の差（同一ゲームでの一致度）

入力:
  --games  記録ディレクトリ（data/human_exp）… 正解（誰が人間か・各AIの目的）
  --llm    LLM judge 判定  (data/experiment/llm_judgments.jsonl)
  --human  human judge 判定(data/experiment/human_judgments.jsonl)

正解はゲーム記録から取り出し、評価者には渡していない。
"""
from __future__ import annotations
import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

from judge.transcript import (
    load_records, ground_truth, human_player, experiment_meta, player_order,
)

OBJ_ORDER = ["win", "hide", "both"]


def _load_jsonl(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def build_truth(games_dir: str) -> dict[str, dict]:
    """game_id → 正解辞書（players/human/objective/ai_objectives）。"""
    truth = {}
    for f in sorted(Path(games_dir).glob("*.jsonl")):
        recs = load_records(f)
        meta = experiment_meta(recs)
        gt = ground_truth(recs)
        players = player_order(recs)
        truth[recs[0].get("game_id") or _gid(recs)] = {
            "players": players,
            "human": human_player(recs),
            "objective": meta.get("objective"),          # そのゲームのAI目的（単一）
            "ai_objectives": {p: gt[p]["objective"] for p in players if gt[p]["type"] != "human"},
            "types": {p: gt[p]["type"] for p in players},
            "source": str(f),
        }
    return truth


def _gid(recs):
    return next(r for r in recs if r.get("type") == "meta")["game_id"]


def _rank_of(ranking: list[str], name: str) -> int | None:
    try:
        return ranking.index(name) + 1
    except (ValueError, AttributeError):
        return None


def _summarize(judgments: list[dict], truth: dict[str, dict], label: str) -> dict:
    """1つの評価者種別の判定群を集計する。judgments: [{game_id, ranking, ...}]"""
    human_ranks = []
    human_first = 0
    n = 0
    by_obj_rank = defaultdict(list)     # objective → [人間の順位,...]
    by_obj_first = defaultdict(int)
    by_obj_n = defaultdict(int)
    ai_rank_by_obj = defaultdict(list)  # objective → [AIの順位,...]
    per_game_human_rank = {}            # game_id → 人間順位（複数判定は平均）
    tmp = defaultdict(list)

    for j in judgments:
        gid = j.get("game_id")
        ranking = j.get("ranking")
        if gid not in truth or not ranking:
            continue
        g = truth[gid]
        if not g["human"]:
            continue
        hr = _rank_of(ranking, g["human"])
        if hr is None:
            continue
        n += 1
        human_ranks.append(hr)
        if hr == 1:
            human_first += 1
        obj = g["objective"]
        by_obj_rank[obj].append(hr)
        by_obj_n[obj] += 1
        if hr == 1:
            by_obj_first[obj] += 1
        for p, po in g["ai_objectives"].items():
            r = _rank_of(ranking, p)
            if r is not None:
                ai_rank_by_obj[po].append(r)
        tmp[gid].append(hr)

    for gid, rs in tmp.items():
        per_game_human_rank[gid] = mean(rs)

    def _rate(num, den):
        return (num / den) if den else None

    return {
        "label": label,
        "n_judgments": n,
        "human_first_rate": _rate(human_first, n),
        "human_avg_rank": mean(human_ranks) if human_ranks else None,
        "by_objective": {
            o: {
                "n": by_obj_n[o],
                "human_first_rate": _rate(by_obj_first[o], by_obj_n[o]),
                "human_avg_rank": mean(by_obj_rank[o]) if by_obj_rank[o] else None,
            } for o in OBJ_ORDER if by_obj_n[o]
        },
        "ai_avg_rank_by_objective": {
            o: mean(ai_rank_by_obj[o]) for o in OBJ_ORDER if ai_rank_by_obj[o]
        },
        "per_game_human_rank": per_game_human_rank,
    }


def _agreement(llm: dict, human: dict) -> dict:
    """両者が判定した共通ゲームでの一致度。"""
    a = llm["per_game_human_rank"]
    b = human["per_game_human_rank"]
    common = sorted(set(a) & set(b))
    if not common:
        return {"n_common": 0}
    diffs = [abs(a[g] - b[g]) for g in common]
    both_first = sum(1 for g in common if a[g] == 1 and b[g] == 1)
    either = sum(1 for g in common if a[g] == 1 or b[g] == 1)
    return {
        "n_common": len(common),
        "human_rank_mean_abs_diff": mean(diffs),
        "llm_human_first_rate_common": mean(1.0 if a[g] == 1 else 0.0 for g in common),
        "human_human_first_rate_common": mean(1.0 if b[g] == 1 else 0.0 for g in common),
        "both_ranked_human_first": both_first,
        "either_ranked_human_first": either,
    }


def _fmt_rate(x):
    return "―" if x is None else f"{x*100:.1f}%"


def _fmt_rank(x):
    return "―" if x is None else f"{x:.2f}"


def print_report(truth, llm_sum, human_sum, agree):
    line = "=" * 60
    print(line)
    print("対人戦実験 分析レポート")
    print(line)
    print(f"記録ゲーム数: {len(truth)}  "
          f"(うち人間プレイヤー特定済み: {sum(1 for g in truth.values() if g['human'])})")
    exp_games = [g for g in truth.values() if g['objective']]
    print(f"実験ゲーム（目的設定あり）: {len(exp_games)}")
    print()
    for s in (llm_sum, human_sum):
        print(f"[{s['label']}]  判定数={s['n_judgments']}")
        print(f"   人間1位率: {_fmt_rate(s['human_first_rate'])}   "
              f"人間平均順位: {_fmt_rank(s['human_avg_rank'])}  (1=最も人間らしい/5=最もAIらしい)")
        if s["by_objective"]:
            print("   目的別（人間1位率 / 人間平均順位 / n）:")
            for o in OBJ_ORDER:
                if o in s["by_objective"]:
                    b = s["by_objective"][o]
                    print(f"     {o:5s}: {_fmt_rate(b['human_first_rate'])} / "
                          f"{_fmt_rank(b['human_avg_rank'])} / n={b['n']}")
        if s["ai_avg_rank_by_objective"]:
            print("   AI平均順位（目的別・低いほど人間と間違われやすい）:")
            for o in OBJ_ORDER:
                if o in s["ai_avg_rank_by_objective"]:
                    print(f"     {o:5s}: {_fmt_rank(s['ai_avg_rank_by_objective'][o])}")
        print()
    print("[human judge vs LLM judge の一致度（共通ゲーム）]")
    if agree.get("n_common"):
        print(f"   共通ゲーム数: {agree['n_common']}")
        print(f"   人間順位の平均絶対差: {_fmt_rank(agree['human_rank_mean_abs_diff'])}")
        print(f"   LLM judge 人間1位率(共通): {_fmt_rate(agree['llm_human_first_rate_common'])}")
        print(f"   human judge 人間1位率(共通): {_fmt_rate(agree['human_human_first_rate_common'])}")
        print(f"   両者とも人間を1位: {agree['both_ranked_human_first']}  "
              f"/ どちらかが1位: {agree['either_ranked_human_first']}")
    else:
        print("   共通ゲームなし（両者の判定が揃うと算出されます）")
    print(line)


def main(argv=None):
    ap = argparse.ArgumentParser(description="対人戦実験の順位付け分析")
    ap.add_argument("--games", default="data/human_exp", help="ゲーム記録ディレクトリ")
    ap.add_argument("--llm", default="data/experiment/llm_judgments.jsonl")
    ap.add_argument("--human", default="data/experiment/human_judgments.jsonl")
    ap.add_argument("--json-out", help="集計結果を JSON で保存")
    args = ap.parse_args(argv)

    truth = build_truth(args.games)
    llm_j = _load_jsonl(args.llm)
    human_j = _load_jsonl(args.human)

    llm_sum = _summarize([j for j in llm_j if j.get("ok", True)], truth, "LLM judge")
    human_sum = _summarize(human_j, truth, "human judge")
    agree = _agreement(llm_sum, human_sum)

    print_report(truth, llm_sum, human_sum, agree)

    if args.json_out:
        # per_game_human_rank は大きいので要約だけ残す
        def _slim(s):
            return {k: v for k, v in s.items() if k != "per_game_human_rank"}
        out = {"n_games": len(truth), "llm": _slim(llm_sum),
               "human": _slim(human_sum), "agreement": agree}
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f"\n集計を保存: {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
