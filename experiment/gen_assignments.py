"""任意の人数Nで experiment/assignments.json を生成する（人数変化に耐える）。

設計の肝：**決定的・インデックスベース**なので、Nを増やしても既存IDの割当は
変わらない（S01..S10 を作った後に --n 12 で作り直しても S01..S10 は不変、S11/S12
だけ増える）。目標の順序は3要素の全6順列を巡回させ、席順効果を均等化する。
グループは参加者indexの剰余で割り当てる（ラウンドロビン）。これもNに対して安定。

使い方（リポジトリ直下から）:
  python experiment/gen_assignments.py --n 12                # 12名・2グループ
  python experiment/gen_assignments.py --n 8 --groups 2      # 8名
  python experiment/gen_assignments.py --n 20 --groups 3     # 20名・3グループ
  python experiment/gen_assignments.py --n 12 --force        # 既存を上書き

注意：
- 実験の途中（data/experiment/progress.json がある）で**グループ数を変える**と
  既存IDの所属が変わり得る。人数を増やすだけ（同じ--groups）なら既存は不変。
- 実行時に未登録IDを自動登録する運用（サーバの EXP_AUTOREGISTER）とも両立する。
  自動登録分は data/experiment/roster_extra.json に入り、本ファイルは変更しない。
"""
from __future__ import annotations
import argparse
import itertools
import json
from pathlib import Path

OBJECTIVES = ["win", "hide", "both"]
PERMS = [list(p) for p in itertools.permutations(OBJECTIVES)]  # 6通り（固定順）


def build(n: int, groups: int) -> dict:
    if n < 1:
        raise ValueError("n は1以上")
    if groups < 1:
        raise ValueError("groups は1以上")
    width = max(2, len(str(n)))
    participants: dict[str, list[str]] = {}
    grp: dict[str, list[str]] = {f"G{i + 1}": [] for i in range(groups)}
    for k in range(1, n + 1):
        pid = f"S{k:0{width}d}"
        participants[pid] = list(PERMS[(k - 1) % len(PERMS)])   # 6順列を巡回
        g = f"G{((k - 1) % groups) + 1}"                         # ラウンドロビン
        grp[g].append(pid)
    return {
        "participants": participants,
        "groups": grp,
        "note": ("各参加者は3ゲームを上から順に実施。目標は学生に開示しない"
                 "（サーバが自動設定）。交代制：一方のグループがプレイ、もう一方が "
                 "/judge で相手グループの記録を判定し、役割を交代する。判定は異グループの"
                 "試合のみ。実験モードは終了時に人間/AIの別を観戦者へ開示しない"
                 "（ライブ観戦してもブラインド維持）。この割当は "
                 "experiment/gen_assignments.py で生成（決定的・人数変化に安定）。"),
    }


def _position_balance(participants: dict) -> list[dict]:
    """各位置(1手目/2手目/3手目)に各目標が何回来たかを集計（席順効果の均等性確認）。"""
    pos = [{o: 0 for o in OBJECTIVES} for _ in range(3)]
    for seq in participants.values():
        for i, o in enumerate(seq[:3]):
            pos[i][o] += 1
    return pos


def main(argv=None):
    ap = argparse.ArgumentParser(description="任意人数で assignments.json を生成")
    ap.add_argument("--n", type=int, required=True, help="参加者数")
    ap.add_argument("--groups", type=int, default=2, help="グループ数（既定2）")
    ap.add_argument("--out", default=str(Path(__file__).parent / "assignments.json"))
    ap.add_argument("--force", action="store_true", help="既存ファイルを上書き")
    ap.add_argument("--dry-run", action="store_true", help="書き込まず内容だけ表示")
    args = ap.parse_args(argv)

    data = build(args.n, args.groups)
    out = Path(args.out)

    print(f"参加者 {args.n} 名 / グループ {args.groups}")
    for g, members in data["groups"].items():
        print(f"  {g} ({len(members)}名): {', '.join(members)}")
    print("席順バランス（位置ごとの目標回数）:")
    for i, d in enumerate(_position_balance(data["participants"]), 1):
        print(f"  {i}手目: " + " / ".join(f"{o}={d[o]}" for o in OBJECTIVES))

    if args.dry_run:
        print("\n(--dry-run: 書き込みません)")
        return 0
    if out.exists() and not args.force:
        print(f"\n[中止] {out} は既に存在します。上書きするには --force を付けてください。")
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n書き出し: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
