"""過去の対戦ログを『終了後レビュー用の記録』テキストに整形する。

LLM へ few-shot 的に注入する用途（インコンテキスト経験）。各試合を
  最終配役（全役職判明）＋議論（発言＋行動タグ）＋投票＋勝敗
の形にまとめる。席ID（LLM-1 等）は P1..P5 に匿名化し、モデル名は出さない。
"""
from __future__ import annotations
import glob
import json
import os

_INTENT_JP = {
    "seer_result": "占いCO",
    "robber_result": "怪盗CO",
    "suspect": "疑い",
    "vote_suggest": "投票誘導",
    "contradict": "矛盾指摘",
    "vouch": "擁護",
    "ask": "質問",
    "none": "通常",
}


def _load_game(fp: str):
    recs = [json.loads(l) for l in open(fp, encoding="utf-8") if l.strip()]
    meta = next((r for r in recs if r.get("type") == "meta"), None)
    stmts = [r for r in recs if r.get("type") == "statement"]
    votes = [r for r in recs if r.get("type") == "vote"]
    return meta, stmts, votes


def _fmt_game(idx: int, meta: dict, stmts: list, votes: list) -> str:
    seats = meta.get("players", [])
    # 席ID -> P1..P5 の匿名ラベル
    lab = {sid: f"P{i+1}" for i, sid in enumerate(seats)}
    orig = meta.get("original_role_map", {})
    final = meta.get("role_map", {})

    def role_str(sid: str) -> str:
        o, f = orig.get(sid, "?"), final.get(sid, "?")
        return f"{f}(元・{o})" if o != f else f

    cast = " / ".join(f"{lab[s]}={role_str(s)}" for s in seats)

    # 発言本文に残る席ID（例: LLM-3）も P ラベルへ置換して統一する。
    # 長いIDから先に置換して部分一致（LLM-1 が LLM-10 を壊す等）を防ぐ。
    sub = sorted(lab.items(), key=lambda kv: -len(kv[0]))

    def anon(txt: str) -> str:
        for sid, pl in sub:
            txt = txt.replace(sid, pl)
        return txt

    lines = []
    for r in stmts:
        who = lab.get(r.get("player_id"), "?")
        txt = anon((r.get("statement") or "").strip())
        intent = r.get("intent", "none")
        tag = _INTENT_JP.get(intent, intent)
        tgt = r.get("target", "")
        if tgt and tgt in lab:
            tag += f"→{lab[tgt]}"
        lines.append(f"  {who}: {txt} [{tag}]")
    disc = "\n".join(lines) or "  （発言なし）"

    vline = ", ".join(
        f"{lab.get(v.get('voter'), '?')}→{lab.get(v.get('target'), '?')}" for v in votes
    ) or "（記録なし）"

    res = meta.get("result") or {}
    executed = [lab.get(x, x) for x in (res.get("executed") or [])]
    winner = {"village": "村人陣営", "werewolf": "人狼陣営"}.get(res.get("winner"), "?")

    return (f"── 記録{idx}（終了後に全役職が判明したもの）──\n"
            f"最終配役: {cast}\n"
            f"議論:\n{disc}\n"
            f"投票: {vline}\n"
            f"結果: 処刑={'・'.join(executed) or 'なし'} / 勝者={winner}")


def render_past_logs(src_dir: str, n: int) -> str:
    """src_dir から直近 n 試合を選び、注入用テキストを作る。失敗時は空文字。"""
    files = sorted(glob.glob(os.path.join(src_dir, "game_*.jsonl")))
    if not files:
        return ""
    files = files[-n:]  # ファイル名にタイムスタンプ → 末尾が直近
    blocks = []
    for i, fp in enumerate(files, 1):
        try:
            meta, stmts, votes = _load_game(fp)
        except Exception:
            continue
        if not meta:
            continue
        blocks.append(_fmt_game(i, meta, stmts, votes))
    if not blocks:
        return ""
    body = "\n\n".join(blocks)
    return ("【過去の試合記録】以下は過去に行われた同じルールの対戦 "
            f"{len(blocks)} 試合の記録です。各試合は終了後に全員の役職が判明したもので、"
            "勝敗も分かっています。これらの過去ログから適切な行動を自分で考え、"
            "今回の試合での判断を決定すること。成功・失敗のパターンを踏まえ、"
            "自分の陣営が勝つ確率を上げてください。\n\n"
            f"{body}")


if __name__ == "__main__":
    import argparse
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data/modelcmp/llm_vs_llm")
    ap.add_argument("-n", type=int, default=3)
    a = ap.parse_args()
    print(render_past_logs(a.dir, a.n))
