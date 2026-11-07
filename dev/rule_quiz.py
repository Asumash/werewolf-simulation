"""各LLMがルールを正しく理解しているかを測るクイズ採点スクリプト。

prompts/templates.py の _RULES（実ゲームで提示するルール文）をそのまま提示し、
選択式（MCQ）で回答させて自動採点する。モデル別の正答率
（全体 / コアA-D / 上級E）と誤答箇所を集計する。

使い方（リポジトリのルートから）:
    python -m dev.rule_quiz                           # 全モデル・1回
    python -m dev.rule_quiz --models gpt-4o,opus-4.5  # モデルを絞る
    python -m dev.rule_quiz --repeat 3                # 各モデル3回で安定性を見る
    python -m dev.rule_quiz --no-rules                # ルール文を隠して出題（閉本テスト）
    python -m dev.rule_quiz --dry-run                 # API を呼ばずプロンプトだけ確認

- OPENROUTER_API_KEY が必要（.env に設定）。--dry-run は不要。
- 結果は --out（既定: data/rule_quiz_result.json）にも保存する。
"""
from __future__ import annotations
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

# Windows の cp932 で絵文字等が出力できず落ちるのを防ぐ
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

import httpx

from prompts.templates import _RULES

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
QUIZ_PATH = Path(__file__).with_name("rule_quiz.json")

# テスト対象モデル（OpenRouter ID）。server.py / judge_eval.py と揃える。
QUIZ_MODELS: dict[str, str] = {
    "gpt-4o-mini":  "openai/gpt-4o-mini",
    "gpt-4o":       "openai/gpt-4o",
    "haiku-4.5":    "anthropic/claude-haiku-4.5",
    "gpt-5.6-luna": "openai/gpt-5.6-luna",
    "opus-4.5":     "anthropic/claude-opus-4.5",
}


# ── プロンプト組み立て ────────────────────────────────────────────────────────

def build_quiz_prompt(questions: list[dict], with_rules: bool = True) -> str:
    parts: list[str] = []
    if with_rules:
        parts.append(_RULES)
        parts.append("")
        parts.append("上のルールに基づいて、次の各問いに最も正しい選択肢を1つ選んでください。")
    else:
        parts.append("ワンナイト人狼（5人）のルールについて、次の各問いに最も正しい選択肢を1つ選んでください。")
    parts.append("")
    for q in questions:
        parts.append(f"{q['id']}. {q['question']}")
        for key, text in q["choices"].items():
            parts.append(f"  {key}) {text}")
        parts.append("")
    id_spec = ", ".join(f'"{q["id"]}": "記号"' for q in questions)
    parts.append("必ず次のJSON形式のみで回答してください"
                 "（各値は a/b/c/d のいずれか小文字1文字、説明文は不要）：")
    parts.append("{" + id_spec + "}")
    return "\n".join(parts)


# ── モデル呼び出し ────────────────────────────────────────────────────────────

def call_model(model_id: str, prompt: str, api_key: str,
               retries: int = 3) -> dict | None:
    """OpenRouter を呼び、{id: letter} の dict を返す。失敗時 None。"""
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model_id,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        # 推論モデルは思考トークンを消費するため余裕を持たせる
        "max_tokens": 2000,
    }
    for attempt in range(retries):
        try:
            resp = httpx.post(OPENROUTER_URL, headers=headers, json=payload, timeout=90)
            resp.raise_for_status()
            msg = resp.json()["choices"][0]["message"]
            # 推論モデルは content が空で reasoning 側に出ることがある
            content = (msg.get("content") or msg.get("reasoning") or "").strip()
            if not content:
                if attempt < retries - 1:
                    time.sleep(2 ** attempt)
                    continue
                print(f"  [warn] {model_id}: 空応答")
                return None
            m = re.search(r"\{.*\}", content, re.DOTALL)
            if not m:
                print(f"  [warn] {model_id}: JSON が取れません: {content[:80]}")
                return None
            return json.loads(m.group())
        except (httpx.HTTPError, json.JSONDecodeError, KeyError) as e:
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
            else:
                print(f"  [error] {model_id}: {e}")
                return None
    return None


# ── 採点 ─────────────────────────────────────────────────────────────────────

def grade(answers: dict | None, questions: list[dict]) -> dict:
    """1回分の回答を採点。{counts:{bucket:[correct,total]}, wrong:[...]} を返す。"""
    answers = answers or {}
    counts = {"all": [0, 0], "core": [0, 0], "E": [0, 0]}
    wrong: list[dict] = []
    for q in questions:
        raw = answers.get(q["id"])
        given = (str(raw).strip().lower()[:1]) if raw is not None else ""
        ok = (given == q["answer"])
        bucket = "E" if q["section"] == "E" else "core"
        for b in ("all", bucket):
            counts[b][1] += 1
            if ok:
                counts[b][0] += 1
        if not ok:
            wrong.append({"id": q["id"], "section": q["section"],
                          "given": given or "—", "correct": q["answer"]})
    return {"counts": counts, "wrong": wrong}


def pct(cw: list[int]) -> str:
    c, t = cw
    return f"{c}/{t} = {100 * c / t:.1f}%" if t else "—"


# ── メイン ────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="LLM ルール理解テスト")
    ap.add_argument("--models", default=None,
                    help="カンマ区切りのキー（例: gpt-4o,opus-4.5）。省略時は全モデル")
    ap.add_argument("--repeat", type=int, default=1, help="各モデルの試行回数")
    ap.add_argument("--no-rules", action="store_true",
                    help="ルール文を提示せず出題（閉本テスト）")
    ap.add_argument("--out", default="data/rule_quiz_result.json")
    ap.add_argument("--dry-run", action="store_true",
                    help="API を呼ばずにプロンプトだけ表示して終了")
    args = ap.parse_args()

    quiz = json.loads(QUIZ_PATH.read_text(encoding="utf-8"))
    questions = quiz["questions"]
    prompt = build_quiz_prompt(questions, with_rules=not args.no_rules)

    if args.dry_run:
        print(prompt)
        print(f"\n--- 設問数: {len(questions)} / "
              f"正答キー: {{'{questions[0]['id']}': '{questions[0]['answer']}', ...}} ---")
        return

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print("ERROR: OPENROUTER_API_KEY が未設定です（.env を確認）。")
        return

    if args.models:
        keys = [k.strip() for k in args.models.split(",")]
        models = {k: QUIZ_MODELS[k] for k in keys if k in QUIZ_MODELS}
        unknown = [k for k in keys if k not in QUIZ_MODELS]
        if unknown:
            print(f"不明なモデルキー（無視）: {unknown}")
    else:
        models = QUIZ_MODELS

    mode = "閉本（ルール非提示）" if args.no_rules else "開本（ルール提示）"
    print(f"モード: {mode} / 設問数: {len(questions)}（コア{sum(1 for q in questions if q['section']!='E')} + 上級E{sum(1 for q in questions if q['section']=='E')}）")
    print(f"対象モデル: {list(models.keys())} / 各{args.repeat}回\n")

    results: dict[str, dict] = {}
    for key, model_id in models.items():
        agg = {"all": [0, 0], "core": [0, 0], "E": [0, 0]}
        wrong_counter: dict[str, dict] = {}
        runs = 0
        for r in range(args.repeat):
            ans = call_model(model_id, prompt, api_key)
            g = grade(ans, questions)
            for b in agg:
                agg[b][0] += g["counts"][b][0]
                agg[b][1] += g["counts"][b][1]
            for w in g["wrong"]:
                wc = wrong_counter.setdefault(
                    w["id"], {"section": w["section"], "correct": w["correct"],
                              "given": set(), "n": 0})
                wc["given"].add(w["given"])
                wc["n"] += 1
            runs += 1
        # 誤答を表示用に整形
        wrong_list = [
            {"id": wid, "section": v["section"], "correct": v["correct"],
             "given": sorted(v["given"]), "miss": f"{v['n']}/{runs}"}
            for wid, v in sorted(wrong_counter.items())
        ]
        results[key] = {"model": model_id, "runs": runs,
                        "accuracy": {b: agg[b] for b in agg},
                        "wrong": wrong_list}
        print(f"■ {key}  ({model_id})")
        print(f"  全体 : {pct(agg['all'])}   コアA-D: {pct(agg['core'])}   上級E: {pct(agg['E'])}")
        if wrong_list:
            print("  誤答:")
            for w in wrong_list:
                print(f"    {w['id']}({w['section']}): 回答 {w['given']} → 正 {w['correct']}  [{w['miss']}回誤り]")
        else:
            print("  誤答: なし（全問正解）")
        print()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(
        {"mode": mode, "repeat": args.repeat, "n_questions": len(questions),
         "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"詳細結果を保存: {out}")


if __name__ == "__main__":
    main()
