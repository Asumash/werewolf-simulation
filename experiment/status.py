"""対人戦実験の進捗・データ健全性チェッカ（並列運用の監視用）。

並列（A方式：1人1試合）で回すとき、唯一の実データ上のリスクは
「レート制限→フォールバック混入でそのゲームが無効」になること。
このスクリプトは記録を走査して、各参加者の進捗と、フォールバック混入の
有無（＝使える試合か）を一覧する。API は呼ばない。

使い方（リポジトリ直下から）:
  python experiment/status.py
  python experiment/status.py --games data/human_exp --bad   # 混入ゲームの詳細も表示
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from judge.transcript import load_records, experiment_meta, human_player, ground_truth  # noqa: E402

OBJ_ORDER = ["win", "hide", "both"]
_FALLBACK_STMT = "少し様子を見ます。"
_FALLBACK_REASON = "API失敗のためフォールバック"


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def game_fallbacks(records: list[dict]) -> int:
    """LLM席のフォールバック発言数（>0 なら混入＝このゲームは無効）。"""
    gt = ground_truth(records)
    n = 0
    for r in records:
        if r.get("type") != "statement":
            continue
        pid = r.get("player_id")
        if gt.get(pid, {}).get("type") != "llm":
            continue
        if r.get("reasoning") == _FALLBACK_REASON or r.get("statement") == _FALLBACK_STMT:
            n += 1
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description="対人戦実験の進捗・健全性チェック")
    ap.add_argument("--games", default="data/human_exp")
    ap.add_argument("--assignments", default="experiment/assignments.json")
    ap.add_argument("--progress", default="data/experiment/progress.json")
    ap.add_argument("--judgments", default="data/experiment/human_judgments.jsonl")
    ap.add_argument("--bad", action="store_true", help="フォールバック混入ゲームの一覧を表示")
    args = ap.parse_args(argv)

    _assign = _load_json(ROOT / args.assignments, {})
    assignments = dict(_assign.get("participants", {}))
    groups = {g: list(m) for g, m in _assign.get("groups", {}).items()}
    # 実行時オートレジストの overlay（gitignore 下）をマージ
    _overlay = _load_json(ROOT / "data" / "experiment" / "roster_extra.json", {})
    assignments.update(_overlay.get("participants", {}))
    for g, members in _overlay.get("groups", {}).items():
        groups.setdefault(g, [])
        for pid in members:
            if pid not in groups[g]:
                groups[g].append(pid)
    progress = _load_json(ROOT / args.progress, {})

    def group_of(pid):
        for g, members in groups.items():
            if pid in members:
                return g
        return None

    # 記録ゲームの走査
    games = []
    gdir = ROOT / args.games
    if gdir.exists():
        for f in sorted(gdir.glob("*.jsonl")):
            try:
                recs = load_records(f)
            except Exception:
                continue
            em = experiment_meta(recs)
            if not em.get("experiment"):
                continue
            fb = game_fallbacks(recs)
            meta = next(r for r in recs if r.get("type") == "meta")
            games.append({
                "file": f.name,
                "game_id": meta.get("game_id"),
                "participant": em.get("participant_id"),
                "objective": em.get("objective"),
                "game_index": em.get("game_index"),
                "fallbacks": fb,
                "clean": fb == 0,
                "human": human_player(recs),
            })

    clean = [g for g in games if g["clean"]]
    bad = [g for g in games if not g["clean"]]

    line = "=" * 64
    print(line)
    print("対人戦実験 ステータス")
    print(line)
    print(f"記録済み実験ゲーム: {len(games)}  "
          f"（有効 {len(clean)} / フォールバック混入 {len(bad)}）")
    print()

    # クリーンな試合だけで参加者×目標の達成状況を集計（各目標 ≥1 が要件）
    done_clean: dict[str, dict[str, int]] = {}
    for g in clean:
        p, o = g["participant"], g["objective"]
        done_clean.setdefault(p, {}).setdefault(o, 0)
        done_clean[p][o] += 1

    print("[参加者ごとの進捗]（有効ゲームで集計。各目標 ≥1 で完了）")
    print(f"  {'ID':<5} {'G':<3} {'win':>4} {'hide':>5} {'both':>5}  次の目標/状態")
    all_ids = sorted(set(assignments) | set(done_clean) | set(progress))
    if not all_ids:
        print("  （まだ記録も割当もありません）")
    for pid in all_ids:
        d = done_clean.get(pid, {})
        w, h, b = d.get("win", 0), d.get("hide", 0), d.get("both", 0)
        has_all = all(d.get(o, 0) >= 1 for o in OBJ_ORDER)
        grp = group_of(pid) or "-"
        if pid in assignments:
            nxt = _next_objective(pid, assignments, progress)
            state = "✓ 3目標達成" if has_all else (f"次: {nxt}" if nxt else "割当消化済")
        else:
            state = "（割当表になし）"
        print(f"  {pid:<5} {grp:<3} {w:>4} {h:>5} {b:>5}  {state}")

    # 全体の目標別有効数
    print()
    tot = {o: sum(done_clean.get(p, {}).get(o, 0) for p in done_clean) for o in OBJ_ORDER}
    print("[目標別の有効ゲーム数] " + " / ".join(f"{o}={tot[o]}" for o in OBJ_ORDER))

    # 判定（human judge）カバレッジ：各有効試合が何件判定されたか（グループ別）
    judgments = []
    jpath = ROOT / args.judgments
    if jpath.exists():
        for l in jpath.read_text(encoding="utf-8").splitlines():
            if l.strip():
                try:
                    judgments.append(json.loads(l))
                except Exception:
                    pass
    jcount: dict[str, int] = {}
    for j in judgments:
        gid = j.get("game_id")
        if gid:
            jcount[gid] = jcount.get(gid, 0) + 1

    if groups:
        print()
        print("[判定カバレッジ]（有効試合が相手グループから何件判定されたか）")
        for grp in sorted(groups):
            members = set(groups.get(grp, []))
            grp_games = [g for g in clean if g["participant"] in members]
            counts = [jcount.get(g["game_id"], 0) for g in grp_games]
            n = len(grp_games)
            judged = sum(1 for c in counts if c > 0)
            total = sum(counts)
            avg = (total / n) if n else 0
            print(f"  {grp} がプレイした有効試合: {n} 件 ／ 判定済み {judged} 件 "
                  f"／ 判定延べ {total} 件（平均 {avg:.1f}/試合）")
        # まだ1件も判定されていない有効試合
        un = [g for g in clean if jcount.get(g["game_id"], 0) == 0]
        if un and judgments:
            print(f"  未判定の有効試合: {len(un)} 件（相手グループの判定待ち）")

    if bad:
        print()
        print(f"[注意] フォールバック混入ゲーム {len(bad)} 件（解析から除外されます）")
        if args.bad:
            for g in bad:
                print(f"  - {g['file']}  参加者={g['participant']} 目標={g['objective']} "
                      f"混入発言={g['fallbacks']}")
        else:
            print("  （--bad で詳細表示。混入が続く場合は同時試合数を減らしてください）")
    print(line)
    return 0


def _next_objective(pid, assignments, progress):
    seq = assignments.get(pid)
    if not seq:
        return None
    done = progress.get(pid, [])
    done_counts: dict[str, int] = {}
    for o in done:
        done_counts[o] = done_counts.get(o, 0) + 1
    seen: dict[str, int] = {}
    for o in seq:
        seen[o] = seen.get(o, 0) + 1
        if seen[o] > done_counts.get(o, 0):
            return o
    return None


if __name__ == "__main__":
    raise SystemExit(main())
