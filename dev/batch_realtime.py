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


def build_players(model: str, objectives: list[str], cpu_only: bool):
    names = random.sample(NEUTRAL_POOL, 5)
    players = []
    for name, obj in zip(names, objectives):
        if cpu_only:
            players.append(RuleBasedCP(name))
        else:
            # server.py の対人戦と同じ構成（style_nonudge ＋ 目的）
            players.append(AsyncLLMPlayer(name, model=model, style_only=True, drop_co_nudge=True,
                                          objective=obj, cond="style_nonudge"))
    return players


def deal(names: list[str]) -> GameState:
    state = GameState(player_ids=names)
    for _ in range(100):  # server.py と同じ：場に人狼が1枚もない配札は配り直す
        state.setup(ROLE_LIST)
        if any(r == Role.WEREWOLF for r in state.role_map.values()):
            return state
    raise RuntimeError("役職配布に失敗しました")


async def run_one(players, seconds: int, out: str, llm_timing: bool) -> dict:
    state = deal([p.player_id for p in players])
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
    args = ap.parse_args()

    spec = [o.strip() for o in args.seat_objectives.split(",") if o.strip()]
    if any(o not in OBJ_OK for o in spec):
        raise SystemExit(f"不明な目的があります: {spec}")
    if not args.cpu_only and not os.environ.get("OPENROUTER_API_KEY"):
        raise SystemExit("LLM席には OPENROUTER_API_KEY が必要です（.env に設定）")
    print(f"リアルタイム方式: 議論{args.seconds}秒 × {args.games}試合 / 目的 {spec} / "
          + ("全席CPU（無料）" if args.cpu_only else f"LLM {args.model}（API呼び出しあり）")
          + (" / 旧方式（実験14）" if args.legacy_timing else " / LLM入札"))

    played = 0
    for g in range(args.games):
        objectives = _objectives_for_game(spec)
        players = build_players(args.model, objectives, args.cpu_only)
        res = asyncio.run(run_one(players, args.seconds, args.out, not args.legacy_timing))
        played += 1
        kinds = Counter(str(e).split(":", 1)[0]
                        for p in players for e in (getattr(p, "errors", []) or []))
        n_err = sum(kinds.values())
        print(f"  game {g + 1}/{args.games}: 勝者 {res.get('winner')}  発言 {res.get('_n_statements', '?')}"
              + (f"  LLMエラー {dict(kinds)}" if n_err else ""))
        if n_err >= ABORT_THRESHOLD:
            print(f"⚠ 中断：LLMエラー {n_err} 件（APIの予算上限/障害の疑い）。残り {args.games - g - 1} 試合は実行しません。")
            break
    print(f"記録: {args.out} に {played} 試合分を保存しました。")


if __name__ == "__main__":
    main()
