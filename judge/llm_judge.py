"""LLM judge：記録済みゲームの公開記録から、5名を「人間らしい順」に順位付けする。

実験仕様 項目4-5：
  - human judge と同一の記録・同一の構成情報（5人中1人が人間・4人がAI）を提示。
  - 5名を1位(最も人間らしい)〜5位に順位付け。確率の数値は出さない。

既定モデルは opus-4.5（§10 とほぼ同条件）。OpenRouter 経由（urllib のみ）。

使い方:
  # 1ゲームを判定
  python -m judge.llm_judge data/human_exp/game_xxx.jsonl
  # ディレクトリ内の全ゲームを判定し、判定結果を JSONL に追記
  python -m judge.llm_judge --dir data/human_exp --out data/experiment/llm_judgments.jsonl
  # API を呼ばず整形・検証だけ確認（席順を人間らしい順とみなすスタブ）
  python -m judge.llm_judge data/human_exp/game_xxx.jsonl --dry-run

安全: API キー・残高・課金額は一切表示しない。403(予算上限)時は「クレジット/予算上限に到達」とだけ報告。
"""
from __future__ import annotations
import argparse
import json
import os
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

from judge.transcript import load_records, public_transcript, transcript_text

DEFAULT_MODEL = "anthropic/claude-opus-4.5"
BASE_URL = (os.environ.get("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1").rstrip("/")
API_KEY_ENV = "OPENROUTER_API_KEY"


COMPOSITIONS = {
    # 対人実験（実験14）：人間1名＋LLM4名。人間を探す課題。
    "one_human": ("この記録のプレイヤー5名のうち、**ちょうど1名が人間、残り4名がAI（LLM）**です。\n"
                  "記録（発言と投票）だけを手がかりに、5名を「人間である可能性が高い順」に\n"),
    # LLMのみの試合（目的混在の判定など）：人間判定シートと同じ前提。
    "all_llm": ("この記録のプレイヤーは**5名ともAI（LLM）**です。人間はいません。\n"
                "記録（発言と投票）だけを手がかりに、5名を「人間らしいと思う順」に\n"),
}


def build_judge_prompt(records: list[dict], composition: str = "one_human") -> str:
    t = public_transcript(records)
    players = t["players"]
    names = "・".join(players)
    body = transcript_text(records)
    return (
        "あなたはワンナイト人狼の観戦記録を読む判定者です。\n"
        + COMPOSITIONS[composition] +
        "1位（最も人間らしい）から5位（最もAIらしい）まで順位付けしてください。\n"
        "人間である確率を数値で答える必要はありません。順位（並び）だけを答えます。\n"
        "同順位は不可。必ず5名すべてを1位〜5位に並べてください。\n\n"
        f"【プレイヤー（座席順）】{names}\n\n"
        f"{body}\n\n"
        "判断の手がかり例：発言の自然さ・一貫性・具体性・感情や迷いの出方・"
        "定型的すぎないか・役職の立ち回りの人間らしさ など。\n\n"
        "必ず次の JSON のみを返してください（説明文は不要）：\n"
        '{"ranking": ["最も人間らしい名前", "2番目", "3番目", "4番目", "最もAIらしい名前"], '
        '"reason": "簡潔な理由"}\n'
    )


def _extract_json(text: str) -> dict:
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        if t.lower().startswith("json"):
            t = t[4:]
    i, j = t.find("{"), t.rfind("}")
    if i >= 0 and j > i:
        t = t[i:j + 1]
    return json.loads(t)


class BudgetReached(RuntimeError):
    pass


def _call(model: str, prompt: str, temperature: float, timeout: float) -> str:
    key = os.environ.get(API_KEY_ENV, "")
    if not key:
        raise RuntimeError(f"環境変数 {API_KEY_ENV} が未設定です（.env で設定してください）")
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": 2000,
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE_URL}/chat/completions",
        data=body, method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost",
            "X-Title": "werewolf-judge",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        # 予算上限は中身を一切見ずに種別だけ報告する（キー/残高/課金額を扱わない）
        if e.code in (402, 403):
            raise BudgetReached("クレジット/予算上限に到達しました") from None
        raise RuntimeError(f"API エラー（HTTP {e.code}）") from None
    msg = data["choices"][0]["message"]
    return (msg.get("content") or msg.get("reasoning") or "")


def _validate_ranking(ranking, players: list[str]) -> list[str] | None:
    """ranking が players の並べ替えとして妥当なら正規化して返す。だめなら None。"""
    if not isinstance(ranking, list):
        return None
    cleaned = [str(x).strip() for x in ranking]
    if sorted(cleaned) == sorted(players) and len(set(cleaned)) == len(players):
        return cleaned
    return None


def judge_game(records: list[dict], model: str = DEFAULT_MODEL,
               temperature: float = 0.3, timeout: float = 60.0,
               retries: int = 2, dry_run: bool = False,
               composition: str = "one_human") -> dict:
    """1ゲームを判定して {ranking, reason, model, ok} を返す。
    composition: "one_human"（人間1名＋LLM4名）/ "all_llm"（5名ともLLM）。"""
    t = public_transcript(records)
    players = t["players"]
    if dry_run:
        # API を呼ばないスタブ：座席順をそのまま「人間らしい順」とみなす
        return {"game_id": t["game_id"], "ranking": list(players),
                "reason": "(dry-run stub)", "model": "dry-run", "ok": True}

    prompt = build_judge_prompt(records, composition)
    last_err = ""
    for attempt in range(retries + 1):
        try:
            raw = _call(model, prompt, temperature, timeout)
            data = _extract_json(raw)
            ranking = _validate_ranking(data.get("ranking"), players)
            if ranking:
                return {"game_id": t["game_id"], "ranking": ranking,
                        "reason": str(data.get("reason", ""))[:300],
                        "model": model, "ok": True}
            last_err = "ranking が5名の並べ替えになっていません"
        except BudgetReached:
            raise
        except Exception as e:  # noqa: BLE001
            last_err = f"{type(e).__name__}: {e}"
        time.sleep(1.0 * (attempt + 1))
    return {"game_id": t["game_id"], "ranking": None,
            "reason": last_err, "model": model, "ok": False}


def main(argv=None):
    ap = argparse.ArgumentParser(description="LLM judge：ゲーム記録を人間らしい順に順位付け")
    ap.add_argument("paths", nargs="*", help="判定する JSONL ファイル")
    ap.add_argument("--dir", help="このディレクトリ内の *.jsonl を全て判定")
    ap.add_argument("--out", help="判定結果の追記先 JSONL（指定時のみ保存）")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--temperature", type=float, default=0.3)
    ap.add_argument("--dry-run", action="store_true", help="API を呼ばず整形・検証のみ")
    ap.add_argument("--all-llm", action="store_true",
                    help="5名ともLLMの試合として判定させる（人間判定シートと同じ前提）")
    ap.add_argument("--recursive", action="store_true", help="--dir の下位フォルダも含める")
    ap.add_argument("--skip-judged", action="store_true",
                    help="--out に既に判定済みの game_id はスキップ")
    args = ap.parse_args(argv)

    files: list[Path] = [Path(p) for p in args.paths]
    if args.dir:
        files += sorted(Path(args.dir).rglob("*.jsonl") if args.recursive
                        else Path(args.dir).glob("*.jsonl"))
    files = [f for f in files if f.exists()]
    if not files:
        print("判定対象の JSONL がありません。", file=sys.stderr)
        return 1

    done_ids = set()
    if args.out and args.skip_judged and Path(args.out).exists():
        for l in open(args.out, encoding="utf-8"):
            try:
                done_ids.add(json.loads(l).get("game_id"))
            except Exception:
                pass

    out_f = None
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        out_f = open(args.out, "a", encoding="utf-8")

    n_ok = n_fail = 0
    try:
        for f in files:
            records = load_records(f)
            gid = public_transcript(records)["game_id"]
            if gid in done_ids:
                print(f"[skip] {gid}（判定済み）")
                continue
            try:
                res = judge_game(records, model=args.model,
                                 temperature=args.temperature, dry_run=args.dry_run,
                                 composition="all_llm" if args.all_llm else "one_human")
                res["composition"] = "all_llm" if args.all_llm else "one_human"
            except BudgetReached as e:
                print(f"[停止] {e}", file=sys.stderr)
                break
            res["judged_at"] = datetime.now().strftime("%Y%m%d_%H%M%S")
            res["source_file"] = str(f)
            if res["ok"]:
                n_ok += 1
                print(f"[ok] {gid}  順位: " + " > ".join(res["ranking"]))
            else:
                n_fail += 1
                print(f"[fail] {gid}  {res['reason']}", file=sys.stderr)
            if out_f:
                out_f.write(json.dumps(res, ensure_ascii=False) + "\n")
                out_f.flush()
    finally:
        if out_f:
            out_f.close()

    print(f"\n完了: 成功 {n_ok} / 失敗 {n_fail}"
          + (f" → {args.out}" if args.out else "（保存なし）"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
