from __future__ import annotations
import random
from engine.game_state import GameState, Phase, Role, Turn
from players.base import PlayerInterface
from recorder.recorder import GameRecorder

NIGHT_ORDER = [Role.SEER, Role.WEREWOLF, Role.ROBBER]

class GameRunner:
    def __init__(
        self,
        state: GameState,
        players: list[PlayerInterface],
        recorder: GameRecorder,
        total_statements: int = 15,
        llm_timing: bool = False,
        min_urge_end: float = 0.5,
    ):
        self.state = state
        self.players = {p.player_id: p for p in players}
        self.recorder = recorder
        self.total_statements = total_statements
        # 発話タイミングを LLM 自身に決めさせる（各ラウンド入札→最も話したい人が発言）
        self.llm_timing = llm_timing
        # 全員の入札がこの値未満なら「言うことがない」として議論を早期終了
        self.min_urge_end = min_urge_end

    def run(self) -> dict:
        self._night_phase()
        if self.llm_timing:
            self._discussion_phase_auction()
        else:
            self._discussion_phase()
        self._vote_phase()
        result = self.state.judge_result()
        self.recorder.save(self.state, result, self.players)
        return result

    def _night_phase(self):
        self.state.phase = Phase.NIGHT
        for role in NIGHT_ORDER:
            for pid, player in self.players.items():
                # 行動者は「夜の開始時点（スワップ前）の役職」で決める。
                # role_map は怪盗の交換で変動するため、original_role_map を参照する。
                # これを role_map で判定すると、怪盗に占い師を奪われたプレイヤーが
                # 怪盗フェーズで再発火し、占い結果を交換後の値で上書きしてしまう。
                if self.state.original_role_map[pid] == role:
                    action = player.night_action(self.state)
                    self._apply_night_action(pid, action)

    def _apply_night_action(self, pid: str, action: dict):
        a = action.get("action")
        if a == "see_player":
            self.state.apply_seer_action(pid, action.get("target"))
        elif a == "see_graveyard":
            self.state.apply_seer_action(pid, None)
        elif a == "swap":
            self.state.apply_robber_action(pid, action.get("target"))
        elif a == "skip":
            self.state.apply_robber_action(pid, None)

    def _discussion_phase(self):
        """
        重要度スコアを重みとして確率的に話者を選ぶ。
        合計 total_statements 回の発言が行われるまで続ける。
        """
        self.state.phase = Phase.DISCUSSION
        for _ in range(self.total_statements):
            scores = {
                pid: player.get_urgency_score(self.state)
                for pid, player in self.players.items()
            }
            speaker_id = _weighted_choice(scores)
            player = self.players[speaker_id]
            statement, reasoning = player.make_statement(self.state)
            # 反復回避のため発言を記録（RuleBasedCP のみ）
            if hasattr(player, "remember_statement"):
                player.remember_statement(statement)
            # 構造化タグを付与（実時間ゲームと同じ形式に統一）
            from players.rule_based import infer_tags
            intent, target, result = infer_tags(
                statement, self.state.player_ids, speaker_id
            )
            turn = Turn(
                player_id=speaker_id,
                statement=statement,
                reasoning=reasoning,
                is_lie=self._detect_lie(speaker_id, statement),
                intent=intent,
                target=target,
                result=result,
            )
            self.state.add_statement(turn)
            print(f"  {speaker_id}: {statement}")

    def _discussion_phase_auction(self):
        """LLM がタイミングを決める議論フェーズ（中央オークション方式）。

        各ラウンドで全プレイヤーが「話したい度(urge)」を入札し（LLMは bid()、
        CPUは get_urgency_score()）、urge を重みに1人を選んで発言させる。
        全員が低 urge なら「言うことがない」として議論を早期終了する
        （＝会話の長さも LLM が実質的に決める）。
        """
        self.state.phase = Phase.DISCUSSION
        for _ in range(self.total_statements):
            bids: dict[str, float] = {}
            for pid, player in self.players.items():
                if hasattr(player, "bid"):          # LLM：自分で入札
                    urge, _reason = player.bid(self.state)
                else:                                # CPU：従来の重要度式
                    urge, _reason = player.get_urgency_score(self.state), "cpu"
                bids[pid] = max(0.0, float(urge))
            # 全員が低 urge → 議論終了
            if max(bids.values(), default=0.0) < self.min_urge_end:
                break
            speaker_id = _weighted_choice(bids)
            player = self.players[speaker_id]
            statement, reasoning = player.make_statement(self.state)
            if hasattr(player, "remember_statement"):
                player.remember_statement(statement)
            from players.rule_based import infer_tags
            intent, target, result = infer_tags(
                statement, self.state.player_ids, speaker_id
            )
            turn = Turn(
                player_id=speaker_id,
                statement=statement,
                reasoning=reasoning,
                is_lie=self._detect_lie(speaker_id, statement),
                intent=intent,
                target=target,
                result=result,
                bids={k: round(v, 2) for k, v in bids.items()},
            )
            self.state.add_statement(turn)
            print(f"  {speaker_id}: {statement}")

    def _detect_lie(self, pid: str, statement: str) -> bool:
        """
        嘘発言の判定。信じている役職（believed_role）と発言内容を照合する。
        """
        from recorder.recorder import _believed_role
        believed = _believed_role(pid, self.state)

        # 「私は〇〇です」形式
        for role_name in ["人狼", "占い師", "怪盗", "村人"]:
            if f"私は{role_name}" in statement and role_name != believed:
                return True

        # 「〇〇です。〇〇を占いました」→ 占い師CO
        if ("占い師です" in statement) and "占い師" != believed:
            return True

        # 「怪盗です。〇〇と交換しました」→ 怪盗CO
        if ("怪盗です" in statement and "交換しました" in statement) and "怪盗" != believed:
            return True

        return False

    def _vote_phase(self):
        self.state.phase = Phase.VOTE
        for pid, player in self.players.items():
            target = player.vote(self.state)
            self.state.votes[pid] = target
            print(f"  {pid} → {target} に投票")


def _weighted_choice(scores: dict[str, float]) -> str:
    """スコアを重みとした確率的選択。"""
    total = sum(scores.values())
    if total <= 0:
        return random.choice(list(scores.keys()))
    r = random.random() * total
    cumsum = 0.0
    for pid, score in scores.items():
        cumsum += score
        if r <= cumsum:
            return pid
    return list(scores.keys())[-1]
