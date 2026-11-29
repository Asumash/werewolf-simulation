"""同期ランナーで1ゲームが完走し、妥当な勝敗を返すことのテスト。"""
import io
import contextlib

from tests._helpers import GameState, ROLE_LIST, IDS, run_all
from engine.game_runner import GameRunner
from players.rule_based import RuleBasedCP


class _NullRecorder:
    def save(self, *a, **k):
        pass


def test_cp_game_completes_with_valid_winner():
    for _ in range(10):
        st = GameState(player_ids=IDS)
        st.setup(ROLE_LIST)
        players = [RuleBasedCP(i) for i in IDS]
        runner = GameRunner(st, players, _NullRecorder(), total_statements=12)
        with contextlib.redirect_stdout(io.StringIO()):
            res = runner.run()
        assert res["winner"] in ("village", "werewolf")
        assert isinstance(res.get("executed"), list)
        # 全員が投票している
        assert len(st.votes) == len(IDS)


class _StubPlayer:
    """夜行動を固定で返すスタブ。"""
    def __init__(self, pid, action):
        self.player_id = pid
        self._a = action
        self.errors = []
    def night_action(self, state):
        return self._a
    def get_urgency_score(self, state):
        return 0.0
    def speak(self, state):
        return None
    def vote(self, state):
        return self.player_id


def test_seer_sees_role_before_robber_swap():
    """回帰テスト: 怪盗が占い師を奪っても、占い師の結果は交換前の役職で記録される。
    （夜の解決順は 占い師→人狼→怪盗。かつては role_map で行動者を選んでいたため、
    奪われた占い師が怪盗フェーズで再発火し結果を上書きしていた。）"""
    from engine.game_runner import GameRunner
    from engine.game_state import GameState, Role
    st = GameState(player_ids=["R", "S", "W", "V1", "V2"])
    st.role_map = {"R": Role.ROBBER, "S": Role.SEER, "W": Role.WEREWOLF,
                   "V1": Role.VILLAGER, "V2": Role.VILLAGER}
    st.original_role_map = dict(st.role_map)
    st.knowledge = {p: {} for p in st.role_map}
    st.graveyard = [Role.VILLAGER, Role.VILLAGER]
    players = [
        _StubPlayer("R", {"action": "swap", "target": "S"}),        # 怪盗が占い師を奪う
        _StubPlayer("S", {"action": "see_player", "target": "R"}),  # 占い師が怪盗を占う
        _StubPlayer("W", {"action": "none"}),
        _StubPlayer("V1", {"action": "none"}),
        _StubPlayer("V2", {"action": "none"}),
    ]
    runner = GameRunner(st, players, _NullRecorder())
    runner._night_phase()
    # 占い結果は交換前（怪盗）でなければならない。交換後（占い師）は論理破綻。
    assert st.knowledge["S"].get("saw_player") == {"R": "怪盗"}
    # 占い師は一度しか占わない（再発火していない）。
    assert st.original_role_map["S"] == Role.SEER


def test_every_vote_targets_another_player():
    st = GameState(player_ids=IDS)
    st.setup(ROLE_LIST)
    players = [RuleBasedCP(i) for i in IDS]
    runner = GameRunner(st, players, _NullRecorder(), total_statements=12)
    with contextlib.redirect_stdout(io.StringIO()):
        runner.run()
    for voter, target in st.votes.items():
        assert target in IDS
        assert target != voter


if __name__ == "__main__":
    run_all(globals())
