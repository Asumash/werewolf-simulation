"""リアルタイム方式（3分議論）の無人バッチ。12/9の対人実験（実験14）と同じ進行でLLMだけの試合を作る。

dev/batch_run.py（同期ランナー）との違い:
  - 議論は engine/game_runner_async.AsyncGameRunner で 180 秒の時間制（実験14と同じ）。
  - 発話タイミングは既定で「LLM入札」：LLM全員に話したい度(0〜10)を同時に聞き、その値を重みに
    したくじ引きで話し手を決める（話し始めも含む）。発言プロンプトは話し方の指示＋目的のみ。
    --legacy-timing で実験14の方式（コード内のヒューリスティック＋状況のひと言）に戻せる。
  - 席の作り方は server.py の対人戦と同じ：中立名・LLMは話し方のみ(style_nonudge)＋目的、
    場に人狼が1枚もいない配札は配り直す。
  - 1試合 約3〜4分。試合は1つずつ順番に回す（並列にすると予算を一気に使うため）。

使い方（リポジトリのルートから）:
    python -m dev.batch_realtime --games 15 --seat-objectives win,hide,both --out data/xxx/
    python -m dev.batch_realtime --games 2 --cpu-only --seconds 10 --out <dir>   # 無料の動作確認

- --seat-objectives に5個並べると、その構成（例 win,win,hide,both,both）を毎試合ランダムな席に配置。
  3個なら毎試合ランダムに 2/2/1 で配置。1個なら全席同じ目的。
- --examples-file を渡すと、一部の席に「実際の人間の発言例（全件）＋長さの数値指示なし」の
  プロンプトを使う（実験16）。席数は --examples-seats（例 2,3 なら試合ごとに2席→3席→…と交互）。
  例ありの席は cond=style_nonudge_ex として記録される。
- --length-modes を渡すと、一部の席だけ長さを直接おさえる指示を使う（実験17）。
  例 numeric（数値の目安）。席数は --length-seats（例 2,3 で交互）。cond=style_nonudge_len で記録。
  split（分割送信）は試合ではまだ使えない（複数投稿の仕組みが未実装）。
- --length-target N で数値の目安を「N字前後（最大2N字）」に変える（実験18。cond=style_nonudge_lenN）。
  --length-seats 5 と組み合わせれば全席同じ字数の試合になる。
- --deal-seed S を渡すと、試合 g の名前と配役を S+g から決める（条件間で同じ配札を使い回す）。
- --mimic-name NAME で、その名前の席だけ「周りの話し方（長さ・口調）をまねる」指示にする
  （実験20。数値の目安と「短く」を外す。cond=style_nonudge_mimic）。長さ指示の席はほかの4席から選ぶ。
- --model2 を渡すと、一部の席だけ別モデルにする（モデル比較）。席数は --model2-seats
  （例 2,3 なら試合ごとに交互）。例ありの席の選び方とは独立にランダム。
- 1試合でLLMエラーが ABORT_THRESHOLD 件以上出たら中断（予算上限・障害の疑い）。
"""
from __future__ import annotations
import argparse
import asyncio
import contextlib
import io
import os
import random
import sys
from collections import Counter

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

from engine.game_state import GameState, Role
from engine.game_runner_async import AsyncGameRunner
from players.llm_player import AsyncLLMPlayer
from players.rule_based import RuleBasedCP
from recorder.recorder import GameRecorder
from dev.batch_run import ROLE_LIST, NEUTRAL_POOL

OBJ_OK = {"win", "hide", "both"}
ABORT_THRESHOLD = 8


async def _noop_broadcast(msg: dict):
    return None


async def _noop_private(pid: str, msg: dict):
    return None


def _objectives_for_game(spec: list[str]) -> list[str]:
    if len(spec) == 5:
        objs = list(spec)
    elif len(spec) == 3:
        single = random.choice(spec)
        objs = [o for o in spec if o != single] * 2 + [single]
    elif len(spec) == 1:
        objs = spec * 5
    else:
        raise SystemExit("--seat-objectives は 1・3・5 個で指定してください")
    random.shuffle(objs)
    return objs


def load_examples(path: str) -> list[str]:
    """発言例ファイル（1行1例、# で始まる行は注記）を読む。"""
    with open(path, encoding="utf-8") as f:
        return [l.strip() for l in f if l.strip() and not l.lstrip().startswith("#")]


def build_players(model: str, objectives: list[str], cpu_only: bool,
                  examples: list[str] | None = None, n_example_seats: int = 0,
                  model2: str | None = None, n_model2_seats: int = 0,
                  length_modes: tuple[str, ...] = (), n_length_seats: int = 0,
                  length_target: int | None = None, names: list[str] | None = None,
                  mimic_name: str | None = None):
    names = names or random.sample(NEUTRAL_POOL, 5)
    mimic_i = names.index(mimic_name) if mimic_name else None
    others = [i for i in range(5) if i != mimic_i]   # まねる席は長さ指示の席から外す
    ex_seats = set(random.sample(range(5), n_example_seats)) if examples else set()
    m2_seats = set(random.sample(range(5), n_model2_seats)) if model2 else set()
    len_seats = set(random.sample(others, n_length_seats)) if length_modes else set()
    base_model = model
    players = []
    for i, (name, obj) in enumerate(zip(names, objectives)):
        model = model2 if i in m2_seats else base_model
        if cpu_only:
            players.append(RuleBasedCP(name))
        elif i == mimic_i:
            # 実験20：数値の目安なしで、周りの話し方（長さ・口調）をまねる指示
            players.append(AsyncLLMPlayer(name, model=model, style_only=True, drop_co_nudge=True,
                                          objective=obj, cond="style_nonudge_mimic",
                                          length_modes=("mimic",)))
        elif i in len_seats:
            # 実験17：長さを直接おさえる指示（それ以外は対人戦と同じ）
            players.append(AsyncLLMPlayer(name, model=model, style_only=True, drop_co_nudge=True,
                                          objective=obj,
                                          cond=f"style_nonudge_len{length_target or ''}",
                                          length_modes=length_modes, length_target=length_target))
        elif i in ex_seats:
            # 実験16：人間の発言例（全件）＋長さの数値指示なし。それ以外は対人戦と同じ。
            players.append(AsyncLLMPlayer(name, model=model, style_only=True, drop_co_nudge=True,
                                          objective=obj, cond="style_nonudge_ex",
                                          few_shot=examples, examples_no_length=True))
        else:
            # server.py の対人戦と同じ構成（style_nonudge ＋ 目的）
            players.append(AsyncLLMPlayer(name, model=model, style_only=True, drop_co_nudge=True,
                                          objective=obj, cond="style_nonudge"))
    return players


def deal(names: list[str], seed: int | None = None) -> GameState:
    """seed を渡すと配役を再現できる（他の乱数の流れには影響しない）。"""
    state = GameState(player_ids=names)
    saved = None
    if seed is not None:
        saved = random.getstate()
        random.seed(seed)
    try:
        for _ in range(100):  # server.py と同じ：場に人狼が1枚もない配札は配り直す
            state.setup(ROLE_LIST)
            if any(r == Role.WEREWOLF for r in state.role_map.values()):
                return state
    finally:
        if saved is not None:
            random.setstate(saved)
    raise RuntimeError("役職配布に失敗しました")


async def run_one(players, seconds: int, out: str, llm_timing: bool,
                  deal_seed: int | None = None) -> dict:
    state = deal([p.player_id for p in players], deal_seed)
    runner = AsyncGameRunner(state=state, players=players, broadcast=_noop_broadcast,
                             send_private=_noop_private, discussion_seconds=seconds,
                             llm_timing=llm_timing)
    runner.recorder = GameRecorder(output_dir=out)
    with contextlib.redirect_stdout(io.StringIO()):
        res = await runner.run()
    res["_n_statements"] = len(state.discussion_log)
    return res


def main():
    ap = argparse.ArgumentParser(description="リアルタイム方式（3分議論）の無人バッチ")
    ap.add_argument("--games", type=int, default=5)
    ap.add_argument("--model", default="anthropic/claude-opus-4.5")
    ap.add_argument("--seat-objectives", default="hide",
                    help="目的の構成（1・3・5個、カンマ区切り）。例 win,hide,both")
    ap.add_argument("--seconds", type=int, default=180, help="議論の秒数（実験14は180）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--cpu-only", action="store_true", help="全席CPU（APIを使わない動作確認用）")
    ap.add_argument("--legacy-timing", action="store_true",
                    help="実験14と同じ旧方式（ヒューリスティックで発話・状況のひと言あり）で回す")
    ap.add_argument("--examples-file", help="人間の発言例ファイル（実験16）。指定時のみ例ありの席を作る")
    ap.add_argument("--examples-seats", default="2,3",
                    help="例ありの席数。カンマ区切りなら試合ごとに順番に使う（既定 2,3＝交互）")
    ap.add_argument("--model2", help="一部の席だけ使う別モデル（モデル比較用）")
    ap.add_argument("--model2-seats", default="2,3",
                    help="別モデルの席数。カンマ区切りなら試合ごとに順番に使う（既定 2,3＝交互）")
    ap.add_argument("--length-modes", default="",
                    help="長さをおさえる指示（カンマ区切り: numeric,chat）。指定時のみ一部の席に使う")
    ap.add_argument("--length-seats", default="2,3",
                    help="長さ指示ありの席数。カンマ区切りなら試合ごとに順番に使う（既定 2,3＝交互）")
    ap.add_argument("--length-target", type=int, default=None,
                    help="数値の目安の字数N（N字前後・最大2N字）。--length-modes numeric と併用")
    ap.add_argument("--mimic-name", default=None,
                    help="この名前の席だけ『周りの話し方をまねる』指示にする（実験20。--deal-seed と併用）")
    ap.add_argument("--deal-seed", type=int, default=None,
                    help="名前と配役の乱数シード（試合gは seed+g）。条件間で同じ配札を使うため")
    args = ap.parse_args()
    length_modes = tuple(x.strip() for x in args.length_modes.split(",") if x.strip())
    if args.mimic_name and args.deal_seed is None:
        raise SystemExit("--mimic-name は --deal-seed と一緒に使ってください（名前を固定するため）")
    if "split" in length_modes:
        raise SystemExit("split は試合ではまだ使えません（複数投稿の仕組みが未実装）")
    len_counts = [int(x) for x in args.length_seats.split(",") if x.strip()]
    if args.examples_file and length_modes:
        raise SystemExit("--examples-file と --length-modes は同時に使えません")
    m2_counts = [int(x) for x in args.model2_seats.split(",") if x.strip()]
    examples = load_examples(args.examples_file) if args.examples_file else None
    ex_counts = [int(x) for x in args.examples_seats.split(",") if x.strip()]
    if examples and not all(0 <= c <= 5 for c in ex_counts):
        raise SystemExit("--examples-seats は 0〜5 で指定してください")

    spec = [o.strip() for o in args.seat_objectives.split(",") if o.strip()]
    if any(o not in OBJ_OK for o in spec):
        raise SystemExit(f"不明な目的があります: {spec}")
    if not args.cpu_only and not os.environ.get("OPENROUTER_API_KEY"):
        raise SystemExit("LLM席には OPENROUTER_API_KEY が必要です（.env に設定）")
    print(f"リアルタイム方式: 議論{args.seconds}秒 × {args.games}試合 / 目的 {spec} / "
          + ("全席CPU（無料）" if args.cpu_only else f"LLM {args.model}（API呼び出しあり）")
          + (" / 旧方式（実験14）" if args.legacy_timing else " / LLM入札")
          + (f" / 発言例{len(examples)}件を {ex_counts} 席に" if examples else "")
          + (f" / {args.model2} を {m2_counts} 席に" if args.model2 else "")
          + (f" / 長さ指示 {'+'.join(length_modes)} を {len_counts} 席に" if length_modes else "")
          + (f" / まねる席 {args.mimic_name}" if args.mimic_name else ""))

    played = 0
    for g in range(args.games):
        objectives = _objectives_for_game(spec)
        n_ex = ex_counts[g % len(ex_counts)] if examples else 0
        n_m2 = m2_counts[g % len(m2_counts)] if args.model2 else 0
        n_len = len_counts[g % len(len_counts)] if length_modes else 0
        names = (random.Random(args.deal_seed + g).sample(NEUTRAL_POOL, 5)
                 if args.deal_seed is not None else None)
        players = build_players(args.model, objectives, args.cpu_only, examples, n_ex,
                                args.model2, n_m2, length_modes, n_len, args.length_target, names,
                                args.mimic_name)
        res = asyncio.run(run_one(players, args.seconds, args.out, not args.legacy_timing,
                                  None if args.deal_seed is None else 10_000 + args.deal_seed + g))
        played += 1
        kinds = Counter(str(e).split(":", 1)[0]
                        for p in players for e in (getattr(p, "errors", []) or []))
        n_err = sum(kinds.values())
        print(f"  game {g + 1}/{args.games}: 勝者 {res.get('winner')}  発言 {res.get('_n_statements', '?')}"
              + (f"  例あり {n_ex}席" if examples else "")
              + (f"  長さ指示 {n_len}席" if length_modes else "")
              + (f"  {args.model2.split('/')[-1]} {n_m2}席" if args.model2 else "")
              + (f"  LLMエラー {dict(kinds)}" if n_err else ""))
        if n_err >= ABORT_THRESHOLD:
            print(f"⚠ 中断：LLMエラー {n_err} 件（APIの予算上限/障害の疑い）。残り {args.games - g - 1} 試合は実行しません。")
            break
    print(f"記録: {args.out} に {played} 試合分を保存しました。")


if __name__ == "__main__":
    main()
