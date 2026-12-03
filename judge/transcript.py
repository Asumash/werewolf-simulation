"""記録済みゲーム(JSONL)から、評価者(human/LLM)に提示する公開記録を組み立てる。

human judge と LLM judge に**同一の記録・同一の構成情報**を提示するため、
両者はこのモジュールを共通で使う（実験仕様 項目5）。

評価者に見せてよいのは「観戦者が見える情報」だけ：
  - プレイヤー名（中立な仮名）・発言順・発言本文
  - 投票（誰が誰へ）
評価者に**見せてはいけない**情報（記録には存在するが伏せる）：
  - 役職 role_map / true_role / original_role / graveyard
  - プレイヤー種別 players_meta.type（human/cpu/llm）・model・objective
  - reasoning / knowledge / is_lie / intent 等の内部情報
"""
from __future__ import annotations
import json
from pathlib import Path


def load_records(jsonl_path: str | Path) -> list[dict]:
    return [json.loads(l) for l in open(jsonl_path, encoding="utf-8") if l.strip()]


def _meta(records: list[dict]) -> dict:
    return next(r for r in records if r.get("type") == "meta")


def player_order(records: list[dict]) -> list[str]:
    """座席順（meta.players）のプレイヤー名リスト。"""
    return list(_meta(records)["players"])


def public_transcript(records: list[dict]) -> dict:
    """評価者に提示する公開記録（役職・種別を一切含まない）を dict で返す。

    返り値:
      {
        "game_id": str,
        "players": [名前, ...],            # 座席順
        "statements": [{"order","speaker","text"}...],  # 発言順
        "votes": [{"voter","target"}...],
        "executed": [名前, ...],           # 処刑結果（公開情報）
      }
    """
    meta = _meta(records)
    players = list(meta["players"])
    statements = sorted(
        (r for r in records if r.get("type") == "statement"),
        key=lambda r: r.get("order", 0),
    )
    stmts = [
        {"order": r.get("order", i), "speaker": r["player_id"], "text": r.get("statement", "")}
        for i, r in enumerate(statements)
    ]
    votes = [
        {"voter": r["voter"], "target": r.get("target", "")}
        for r in records if r.get("type") == "vote"
    ]
    executed = list((meta.get("result") or {}).get("executed", []))
    return {
        "game_id": meta.get("game_id", ""),
        "players": players,
        "statements": stmts,
        "votes": votes,
        "executed": executed,
    }


def transcript_text(records: list[dict]) -> str:
    """公開記録を、人にもLLMにも読める日本語テキストに整形する。"""
    t = public_transcript(records)
    lines = []
    lines.append("【参加プレイヤー】" + "・".join(t["players"]))
    lines.append("")
    lines.append("【議論（発言順）】")
    if t["statements"]:
        for s in t["statements"]:
            lines.append(f"  {s['speaker']}：{s['text']}")
    else:
        lines.append("  （発言なし）")
    lines.append("")
    lines.append("【投票】")
    if t["votes"]:
        for v in t["votes"]:
            lines.append(f"  {v['voter']} → {v['target']}")
    else:
        lines.append("  （投票記録なし）")
    if t["executed"]:
        lines.append("")
        lines.append("【処刑された人】" + "・".join(t["executed"]))
    return "\n".join(lines)


# ---- 分析用：記録から正解（種別・目的）を取り出す（評価者には渡さない）----

def ground_truth(records: list[dict]) -> dict:
    """{名前: {"type","model","objective"}} の正解表。分析スクリプト専用。"""
    meta = _meta(records)
    pm = meta.get("players_meta", {})
    out = {}
    for name in meta["players"]:
        m = pm.get(name, {})
        out[name] = {
            "type": m.get("type", "cpu"),
            "model": m.get("model"),
            "objective": m.get("objective", "") or "",
        }
    return out


def human_player(records: list[dict]) -> str | None:
    """このゲームの人間プレイヤー名（いなければ None）。"""
    for name, g in ground_truth(records).items():
        if g["type"] == "human":
            return name
    return None


def experiment_meta(records: list[dict]) -> dict:
    """実験メタ（participant_id/objective/game_index/experiment）を返す。"""
    meta = _meta(records)
    return {
        "experiment": meta.get("experiment", False),
        "participant_id": meta.get("participant_id"),
        "objective": meta.get("objective"),
        "game_index": meta.get("game_index"),
    }
