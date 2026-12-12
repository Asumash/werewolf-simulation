"""無人バッチ対戦ランナー（研究用のデータ生成・比較実験の土台）。

CPU / LLM の席構成を指定して多数の対戦を回し、各ゲームを data/ に記録しつつ、
プレイヤー種別ごとの勝率などを集計する。

使い方（リポジトリのルートから）:
    python -m dev.batch_run --games 200                 # 全CPU（無料）
    python -m dev.batch_run --games 50 --llm 1          # 1席をLLMに（要APIキー）
    python -m dev.batch_run --games 50 --llm 2 --model openai/gpt-4o-mini

- LLM席を使う場合は .env の OPENROUTER_API_KEY が必要（無い場合は中止）。
- 各ゲームは recorder により data/ に保存される（種別・モデル・行動タグ付き）。
"""
from __future__ import annotations
import argparse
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
from engine.game_runner import GameRunner
from players.rule_based import RuleBasedCP
from players.llm_player import LLMPlayer
from recorder.recorder import GameRecorder, player_type

ROLE_LIST = [
    Role.WEREWOLF, Role.WEREWOLF,
    Role.SEER, Role.ROBBER, Role.VILLAGER,
    Role.VILLAGER, Role.VILLAGER,
]
VILLAGE = {Role.VILLAGER, Role.SEER, Role.ROBBER}

# 中立名（--neutral-names）。対人実験（server._NEUTRAL_POOL）と同じプール。
# 人間判定用のログで「LLM-1」等の席名から正体が分からないようにする。
NEUTRAL_POOL = [
    "あおい", "はると", "ゆい", "そら", "みなと", "ひなた", "りく", "さくら",
    "かえで", "つむぎ", "あかり", "ゆうと", "いつき", "ののか", "はるき",
]


# プロンプト条件ラベル → LLMPlayer に渡すフラグ（席ごとに別条件で同卓させる実験用）
_COND_FLAGS = {
    "all":           dict(),                                  # すべての指示あり（既定）
    "directive":     dict(),                                  # 同上（別名）
    "style":         dict(style_only=True),                   # 話し方のみ
    "strategy":      dict(strategy_only=True),                # 行動指示のみ
    "rules":         dict(rules_only=True),                   # 完全に指示なし
    "style_nonudge": dict(style_only=True, drop_co_nudge=True),  # 話し方のみ(4番目無し)
}


def build_players(n_llm: int, models: list[str], few_shot: list[str] | None = None,
                  rules_only: bool = False, asymmetric: bool = False,
                  style_only: bool = False, strategy_only: bool = False,
                  drop_co_nudge: bool = False,
                  seat_conditions: list[str] | None = None,
                  seat_objectives: list[str] | None = None,
                  past_logs: str = "", past_logs_for: str = "",
                  past_logs_seats: int = 0,
                  neutral_names: bool = False):
    """先頭 n_llm 席を LLM に。models のモデルを席ごとに循環割り当て
    （モデル比較用）。models が1つなら全LLM席が同一モデル。
    few_shot を渡すと LLM の口調模倣用の人間発言例として注入する。
    rules_only=True で戦略指示を外す。asymmetric=True で人狼だけ立ち回り指示を残す。
    過去ログ注入の対象席の決め方（past_logs が非空のときのみ有効）:
      - past_logs_seats>0 … 毎回ランダムに past_logs_seats 席を選んで注入
        （全席同一モデルでの『同一試合内 ログ有/無』比較用。席順の交絡を除く）
      - それ以外は past_logs_for（モデル名一致の席。空なら全LLM席）。"""
    chosen = set()
    if past_logs and past_logs_seats > 0 and n_llm > 0:
        k = min(past_logs_seats, n_llm)
        chosen = set(random.sample(range(n_llm), k))  # LLM席の 0-based index
    # 席ごとに別条件で同卓させる場合：毎回ランダムに席へ割り当て（席順の交絡を除く）
    seat_assign = None
    if seat_conditions:
        seat_assign = list(seat_conditions)
        random.shuffle(seat_assign)
    # 目的（objective）を席ごとに割り当てる場合も同様にランダム配置（席順の交絡を除く）。
    # 3目的×5席なら idx%3 で全目的が毎ゲーム出現する。
    obj_assign = None
    if seat_objectives:
        obj_assign = list(seat_objectives)
        random.shuffle(obj_assign)
    names = random.sample(NEUTRAL_POOL, 5) if neutral_names else None
    players = []
    li = ci = 0
    for i in range(5):
        if i < n_llm:
            model = models[li % len(models)]
            idx = li  # この席のLLM内インデックス（0-based）
            li += 1
            if not past_logs:
                pl = ""
            elif past_logs_seats > 0:
                pl = past_logs if idx in chosen else ""
            else:
                pl = past_logs if (not past_logs_for or model == past_logs_for) else ""
            if seat_assign:
                cond = seat_assign[idx % len(seat_assign)]
                flags = dict(_COND_FLAGS[cond])
            else:
                cond = ""
                flags = dict(rules_only=rules_only, asymmetric=asymmetric,
                             style_only=style_only, strategy_only=strategy_only,
                             drop_co_nudge=drop_co_nudge)
            objective = obj_assign[idx % len(obj_assign)] if obj_assign else ""
            players.append(LLMPlayer(names[i] if names else f"LLM-{li}", model=model, few_shot=few_shot,
                                     cond=cond, past_logs=pl, objective=objective, **flags))
        else:
            ci += 1
            players.append(RuleBasedCP(names[i] if names else f"CPU-{ci}"))
    return players


def _load_fewshot(path: str) -> list[str]:
    """few-shot バンク(JSON)から発言テキストのリストを読み込む。"""
    import json
    if not path:
        return []
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception as e:
        print(f"few-shot の読み込みに失敗: {e}")
        return []
    out = []
    for item in data:
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict) and item.get("statement"):
            out.append(item["statement"])
    return out


def main():
    ap = argparse.ArgumentParser(description="無人バッチ対戦ランナー")
    ap.add_argument("--games", type=int, default=20, help="対戦数")
    ap.add_argument("--llm", type=int, default=0, help="LLM席の数（0〜5）")
    ap.add_argument("--model", default=os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o-mini"))
    ap.add_argument("--models", default="",
                    help="モデル比較用。カンマ区切りで席ごとに割当（例: a,b）。指定時は --model より優先")
    ap.add_argument("--statements", type=int, default=15, help="1ゲームの総発言数")
    ap.add_argument("--out", default="data/", help="記録の出力先")
    ap.add_argument("--fewshot", default="",
                    help="few-shotバンク(JSON)のパス。LLMに人間の発言例を注入する")
    ap.add_argument("--rules-only", action="store_true",
                    help="発言プロンプトから直接的な戦略指示を外し、ルールのみで対戦させる")
    ap.add_argument("--asymmetric", action="store_true",
                    help="非対称プロンプト：人狼だけ立ち回り指示を残し、他は指示なし")
    ap.add_argument("--style-only", action="store_true",
                    help="話し方のみ：話し方コーチングは残し、戦略指示（強制CO・人狼立ち回り）を外す")
    ap.add_argument("--strategy-only", action="store_true",
                    help="行動指示のみ：戦略指示（強制CO・人狼立ち回り）は残し、話し方コーチングを外す")
    ap.add_argument("--drop-co-nudge", action="store_true",
                    help="話し方コーチングの4番目（情報役職へのCO促し）を外す（純粋な話し方だけにする）")
    ap.add_argument("--seat-conditions", default="",
                    help="席ごとに別のプロンプト条件で同卓させる（カンマ区切り）。"
                         "毎試合ランダムに席へ割当。例: style,all,strategy,rules,style_nonudge。"
                         f"使える条件: {','.join(_COND_FLAGS)}")
    ap.add_argument("--past-logs-dir", default="",
                    help="過去ログ注入：この dir の直近N試合を発言プロンプトに挿入する")
    ap.add_argument("--past-logs-n", type=int, default=3,
                    help="注入する過去試合数（直近から）")
    ap.add_argument("--past-logs-for", default="",
                    help="過去ログを注入するモデル（このモデルの席だけ注入。空なら全LLM席）")
    ap.add_argument("--past-logs-seats", type=int, default=0,
                    help="過去ログを毎回ランダムに注入するLLM席数（>0でモデル指定より優先。"
                         "全席同一モデルでの『同一試合内 ログ有/無』比較用）")
    ap.add_argument("--seat-objectives", default="",
                    help="席ごとに別の目的(objective)で同卓させる（カンマ区切り）。"
                         "毎試合ランダムに席へ割当。例: win,hide,both。"
                         "ベースのプロンプト条件（--rules-only 等）と併用でき、目的文だけを上乗せする。"
                         "使える目的: win,hide,both")
    ap.add_argument("--neutral-names", action="store_true",
                    help="席名を中立名（対人実験と同じプール）にする。人間判定用ログの作成向け")
    ap.add_argument("--llm-timing", action="store_true",
                    help="発話タイミングをLLM自身に決めさせる（各ラウンド入札→最も話したい人が発言）。"
                         "LLM席ごとに発言の他に入札APIコールが発生する（コスト増）")
    args = ap.parse_args()

    seat_conditions = [c.strip() for c in args.seat_conditions.split(",") if c.strip()]
    bad = [c for c in seat_conditions if c not in _COND_FLAGS]
    if bad:
        print(f"✗ 不明な条件: {bad}。使えるのは: {list(_COND_FLAGS)}")
        sys.exit(1)
    seat_objectives = [o.strip() for o in args.seat_objectives.split(",") if o.strip()]
    _OBJ_OK = {"win", "hide", "both"}
    bad_obj = [o for o in seat_objectives if o not in _OBJ_OK]
    if bad_obj:
        print(f"✗ 不明な目的: {bad_obj}。使えるのは: {sorted(_OBJ_OK)}")
        sys.exit(1)

    n_llm = max(0, min(5, args.llm))
    models = [m.strip() for m in args.models.split(",") if m.strip()] or [args.model]
    few_shot = _load_fewshot(args.fewshot)
    if few_shot:
        print(f"few-shot例を {len(few_shot)} 件 注入します。\n")
    past_logs = ""
    if args.past_logs_dir:
        from dev.past_logs import render_past_logs
        past_logs = render_past_logs(args.past_logs_dir, args.past_logs_n)
        if args.past_logs_seats > 0:
            tgt = f"毎試合ランダム {args.past_logs_seats} 席"
        else:
            tgt = args.past_logs_for or "全LLM席"
        print(f"過去ログ注入: {args.past_logs_dir} の直近 {args.past_logs_n} 試合 "
              f"→ {tgt}（{len(past_logs)} 文字）\n")
    if n_llm > 0 and not os.environ.get("OPENROUTER_API_KEY"):
        print("✗ LLM席を使うには OPENROUTER_API_KEY が必要です（.env に設定）。")
        sys.exit(1)
    if n_llm > 0:
        if args.asymmetric:
            mode = "非対称（人狼のみ立ち回り指示）"
        elif args.rules_only:
            mode = "ルールのみ（戦略指示なし）"
        elif args.style_only:
            mode = "話し方のみ（話し方コーチングのみ・戦略指示なし）"
        elif args.strategy_only:
            mode = "行動指示のみ（戦略指示のみ・話し方コーチングなし）"
        else:
            mode = "通常（戦略指示あり）"
        if seat_conditions:
            mode = f"席ごとに別条件で同卓: {seat_conditions}"
        print(f"⚠ LLM {n_llm}席 × {args.games}ゲーム = API呼び出しが発生します（コスト注意）。")
        print(f"  プロンプト条件: {mode}")
        if seat_objectives:
            print(f"  目的(objective)アブレーション: 席ごとに {seat_objectives} を同卓配置")
        if args.llm_timing:
            print("  発話タイミング: LLM自身が決定（各ラウンド入札方式・入札APIコール増）")
        print()

    recorder = GameRecorder(output_dir=args.out)

    village_win = 0
    type_win = Counter()
    type_total = Counter()
    llm_errors = 0
    games_played = 0
    aborted = False
    # APIが落ち続けている（予算上限・障害）のに回し続けて無駄撃ちしないためのガード。
    # 1ゲームで ABORT_THRESHOLD 件以上のLLMエラーが出たら、そのランを即中断する。
    ABORT_THRESHOLD = 8

    for g in range(args.games):
        players = build_players(n_llm, models, few_shot=few_shot,
                                rules_only=args.rules_only, asymmetric=args.asymmetric,
                                style_only=args.style_only, strategy_only=args.strategy_only,
                                drop_co_nudge=args.drop_co_nudge,
                                seat_conditions=seat_conditions,
                                seat_objectives=seat_objectives,
                                past_logs=past_logs, past_logs_for=args.past_logs_for,
                                past_logs_seats=args.past_logs_seats,
                                neutral_names=args.neutral_names)
        ids = [p.player_id for p in players]
        state = GameState(player_ids=ids)
        state.setup(ROLE_LIST)
        with contextlib.redirect_stdout(io.StringIO()):
            res = GameRunner(state, players, recorder,
                             total_statements=args.statements,
                             llm_timing=args.llm_timing).run()
        winner = res["winner"]
        if winner == "village":
            village_win += 1
        # プレイヤー種別ごとに「自分の陣営が勝ったか」を集計
        game_errors = 0
        for p in players:
            side = "village" if state.role_map[p.player_id] in VILLAGE else "werewolf"
            t = player_type(p)
            type_total[t] += 1
            if side == winner:
                type_win[t] += 1
            e = len(getattr(p, "errors", []) or [])
            llm_errors += e
            game_errors += e
        games_played += 1
        if game_errors:
            # どの種類の呼び出しが失敗したか（種類だけ。本文は出さない）。
            # 発言・投票・夜行動の失敗はログの中身に影響するので、判定用ログでは差し替えの目安にする。
            kinds = Counter(str(e).split(":", 1)[0]
                            for p in players for e in (getattr(p, "errors", []) or []))
            print(f"  game {g + 1}: LLMエラー {dict(kinds)}  ids={ids}")
        # ガード：このゲームでLLMエラーが多発＝APIが落ちている → 以降を回さず中断
        if n_llm > 0 and game_errors >= ABORT_THRESHOLD:
            print(f"\n⚠ 中断：ゲーム {g + 1} でLLMエラー {game_errors} 件（APIの予算上限/障害の疑い）。"
                  f"フォールバック汚染を避けるため残り {args.games - (g + 1)} ゲームを実行しません。")
            aborted = True
            break
        if (g + 1) % 20 == 0:
            print(f"  ... {g + 1}/{args.games}")

    print("\n=== 集計 ===")
    comp = f"LLM×{n_llm} + CPU×{5 - n_llm}" + (f" / models={models}" if n_llm else "")
    gp = max(1, games_played)
    print(f"構成: {comp}　対戦数: {games_played}/{args.games}" + ("（中断）" if aborted else ""))
    print(f"村人陣営 勝率: {village_win / gp * 100:.1f}%")
    print("プレイヤー種別ごとの『自陣営が勝った割合』:")
    for t in sorted(type_total):
        w, n = type_win[t], type_total[t]
        print(f"  {t:6s}: {w}/{n} = {w / n * 100:.1f}%")
    if n_llm > 0:
        print(f"LLM APIエラー総数: {llm_errors}")
    if aborted:
        print("※ APIエラー多発により途中中断。この出力は不完全です（再実行推奨）。")
    print(f"\n記録: {args.out} に {games_played} ゲーム分を保存しました。")


if __name__ == "__main__":
    main()
