from __future__ import annotations
import asyncio
import json
import os
import random
import urllib.request
import urllib.error

from players.base import PlayerInterface
from engine.game_state import GameState, Role
from prompts.templates import (
    build_night_prompt, build_statement_prompt, build_vote_prompt,
    build_bid_prompt,
)

# 有効な intent（LLM 出力のサニタイズ用）
_VALID_INTENTS = {
    "seer_result", "robber_result", "suspect", "vote_suggest",
    "contradict", "vouch", "ask", "none",
}

# 発話ペルソナ（人間の個体差を出す。プレイヤーごとにランダムで割り当て）
_STYLES = [
    "フランクでタメ口気味。短くテンポよく。",
    "慎重で控えめ。断定を避けがち。",
    "強気ではっきり物を言う。",
    "のんびりマイペース。たまに雑。",
    "分析的だが short に。理屈っぽくなりすぎない。",
]

# .env があれば読み込む（python-dotenv 利用可能な場合）
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


class LLMPlayer(PlayerInterface):
    """OpenAI 互換 Chat Completions API（OpenRouter / OpenAI 直）で駆動するプレイヤー。

    - base_url と api_key_env を差し替えるだけで OpenRouter / OpenAI を切替可能。
    - 標準ライブラリ urllib のみで実装（追加依存なし・Python 3.8対応）。
    - API 失敗時は安全なフォールバック（発言スキップ・ランダム投票）で
      ゲームを止めない。
    - LLM が返した構造化タグ（intent/target/result/basis）は last_action /
      action_log に保持し、将来の非同期・belief 連携に使う。
    """

    DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
    DEFAULT_MODEL = "openai/gpt-4o-mini"

    def __init__(
        self,
        player_id: str,
        model: str | None = None,
        base_url: str | None = None,
        api_key_env: str = "OPENROUTER_API_KEY",
        temperature: float = 0.7,
        timeout: float = 30.0,
        few_shot: list[str] | None = None,
        rules_only: bool = False,
        asymmetric: bool = False,
        style_only: bool = False,
        strategy_only: bool = False,
        drop_co_nudge: bool = False,
        cond: str = "",
        past_logs: str = "",
        objective: str = "",
        examples_no_length: bool = False,
        length_modes: tuple[str, ...] = (),
        length_target: int | None = None,
    ):
        super().__init__(player_id)
        # 人間の発言例（few-shot）。口調の模倣に使う。
        self.few_shot = few_shot or None
        # True なら発言例を全件入れ、長さの数値指示を外す（実験16）
        self.examples_no_length = examples_no_length
        # 長さを直接おさえる指示（実験17）: numeric / chat / split の組み合わせ
        self.length_modes = tuple(length_modes)
        self.length_target = length_target
        # ルールのみ条件：発言プロンプトから直接的な戦略指示を外す
        self.rules_only = rules_only
        # 非対称条件：人狼のときだけ立ち回り指示を残す（他は指示なし）
        self.asymmetric = asymmetric
        # 話し方のみ条件：話し方コーチングは残し、戦略指示（強制CO・人狼立ち回り）を外す
        self.style_only = style_only
        # 行動指示のみ条件：戦略指示（強制CO・人狼立ち回り）は残し、話し方コーチングを外す
        self.strategy_only = strategy_only
        # 話し方コーチングの4番目（CO促し）を外す（純粋な話し方だけにする）
        self.drop_co_nudge = drop_co_nudge
        # この席のプロンプト条件ラベル（席ごとに別条件で同卓させる実験用。記録に残す）
        self.cond = cond
        # 過去ログ（インコンテキスト経験）。整形済みテキスト。空なら不使用。
        self.past_logs = past_logs or ""
        # 目的（objective）アブレーション用のラベル（win/hide/both）。記録に残す。
        self.objective = objective or ""
        self.base_url = (base_url or os.environ.get("OPENROUTER_BASE_URL")
                         or self.DEFAULT_BASE_URL).rstrip("/")
        self.model = (model or os.environ.get("OPENROUTER_MODEL")
                      or self.DEFAULT_MODEL)
        self.api_key_env = api_key_env
        self.temperature = temperature
        self.timeout = timeout
        self.last_action: dict = {}
        self.action_log: list[dict] = []   # 構造化出力の履歴（検証・学習データ用）
        self.errors: list[str] = []

    # ---------- HTTP ----------

    def _api_key(self) -> str:
        key = os.environ.get(self.api_key_env, "")
        if not key:
            raise RuntimeError(
                f"環境変数 {self.api_key_env} が未設定です（.env か export で設定してください）"
            )
        return key

    def _chat(self, prompt: str) -> str:
        body = json.dumps({
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.temperature,
            # 推論(reasoning)モデルは思考トークンを消費するため余裕を持たせる
            # （小さいと content が空で返り、フォールバックに落ちてしまう）
            "max_tokens": 2000,
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._api_key()}",
                "Content-Type": "application/json",
                # OpenRouter 推奨（任意）
                "HTTP-Referer": "http://localhost",
                "X-Title": "werewolf-cpu-study",
            },
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        msg = data["choices"][0]["message"]
        # 推論モデルは content が空で reasoning 側に本文が出ることがあるので両方見る
        return (msg.get("content") or msg.get("reasoning") or "")

    @staticmethod
    def _extract_json(text: str) -> dict:
        """LLM 出力から最初の JSON オブジェクトを取り出してパースする。"""
        t = text.strip()
        if t.startswith("```"):
            t = t.strip("`")
            if t.lower().startswith("json"):
                t = t[4:]
        i, j = t.find("{"), t.rfind("}")
        if i >= 0 and j > i:
            t = t[i:j + 1]
        return json.loads(t)

    def _call_json(self, prompt: str) -> dict:
        raw = self._chat(prompt)
        return self._extract_json(raw)

    # ---------- 夜行動 ----------

    def night_action(self, state: GameState) -> dict:
        role = state.original_role_map[self.player_id]
        if role not in (Role.SEER, Role.ROBBER):
            return {"action": "none"}
        others = [p for p in state.player_ids if p != self.player_id]
        try:
            data = self._call_json(build_night_prompt(self.player_id, state))
        except Exception as e:
            self.errors.append(f"night: {e}")
            # フォールバック：占い=誰か / 怪盗=交換
            if role == Role.SEER:
                return {"action": "see_player", "target": random.choice(others)}
            return {"action": "swap", "target": random.choice(others)}

        action = data.get("action", "none")
        target = data.get("target", "")
        if action in ("see_player", "swap") and target not in others:
            target = random.choice(others)
        if action == "see_player":
            return {"action": "see_player", "target": target}
        if action == "see_graveyard":
            return {"action": "see_graveyard"}
        if action == "swap":
            return {"action": "swap", "target": target}
        if action == "skip":
            return {"action": "skip"}
        return {"action": "none"}

    # ---------- 発言重要度（API を呼ばない軽量ヒューリスティック）----------

    def get_urgency_score(self, state: GameState) -> float:
        my = sum(1 for t in state.discussion_log if t.player_id == self.player_id)
        return 2.0 if my == 0 else max(0.3, 1.5 * (0.6 ** my))

    # ---------- 発話タイミング入札（LLM が自分で決める）----------

    def bid(self, state: GameState, since_my_last: float = 0.0,
            since_any: float = 0.0) -> tuple[float, str]:
        """『今この瞬間どれだけ発言したいか』を LLM 自身に 0〜10 で決めさせる。
        議論ログが変わらない限り直近の入札をキャッシュして無駄な API 呼び出しを避ける。"""
        log_len = len(state.discussion_log)
        cached = getattr(self, "_bid_cache", None)
        if cached is not None and cached[0] == log_len:
            return cached[1], cached[2]
        try:
            data = self._call_json(
                build_bid_prompt(self.player_id, state, since_my_last, since_any))
            urge = float(data.get("urge", 1.0))
            reason = str(data.get("reason", "")).strip()
        except Exception as e:
            self.errors.append(f"bid: {e}")
            urge, reason = self.get_urgency_score(state), "fallback"
        urge = max(0.0, min(10.0, urge))
        self._bid_cache = (log_len, urge, reason)
        return urge, reason

    # ---------- 発言生成 ----------

    def make_statement(self, state: GameState) -> tuple[str, str]:
        try:
            data = self._call_json(
                build_statement_prompt(self.player_id, state, examples=self.few_shot,
                                       rules_only=self.rules_only,
                                       asymmetric=self.asymmetric,
                                       style_only=self.style_only,
                                       strategy_only=self.strategy_only,
                                       drop_co_nudge=self.drop_co_nudge,
                                       past_logs=self.past_logs,
                                       objective=self.objective,
                                       examples_no_length=self.examples_no_length,
                                       length_modes=self.length_modes,
                                       length_target=self.length_target))
        except Exception as e:
            self.errors.append(f"statement: {e}")
            return "少し様子を見ます。", "API失敗のためフォールバック"
        # 構造化タグを保持（intent/target/result/basis）
        self.last_action = data
        self.action_log.append(data)
        statement = str(data.get("statement", "")).strip()
        reasoning = str(data.get("reasoning", "")).strip()
        if not statement:
            statement = "少し様子を見ます。"
        return statement, reasoning

    # ---------- 投票 ----------

    def vote(self, state: GameState) -> str:
        others = [p for p in state.player_ids if p != self.player_id]
        try:
            data = self._call_json(build_vote_prompt(self.player_id, state,
                                                     objective=self.objective))
        except Exception as e:
            self.errors.append(f"vote: {e}")
            return random.choice(others)
        target = str(data.get("vote_target", "")).strip()
        return target if target in others else random.choice(others)


class AsyncLLMPlayer(LLMPlayer):
    """非同期ランナー（リアルタイムweb対戦）向けの LLM プレイヤー。

    - ブロッキングな urllib 呼び出しを run_in_executor でスレッドに逃がし、
      イベントループ（他プレイヤーの発話ループ）を止めない。
    - night_queue を持たないため、ランナーは「自律発話プレイヤー」として扱う。
    - 発話タイミング(speak_urge)は API を呼ばない軽量ヒューリスティック。
    - 発話内容は LLM が返す構造化タグ {intent,target,result,basis} を
      last_tags に格納し、belief へ直結させる。
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_tags: tuple | None = None
        self.style = random.choice(_STYLES)  # 人間らしい個体差

    async def _chat_async(self, prompt: str) -> str:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._chat, prompt)

    async def _call_json_async(self, prompt: str) -> dict:
        return self._extract_json(await self._chat_async(prompt))

    # ── 夜行動（非同期）──
    async def night_action_async(self, state: GameState, send_private=None) -> dict:
        role = state.original_role_map[self.player_id]
        if role not in (Role.SEER, Role.ROBBER):
            return {"action": "none"}
        others = [p for p in state.player_ids if p != self.player_id]
        try:
            data = await self._call_json_async(build_night_prompt(self.player_id, state))
        except Exception as e:
            self.errors.append(f"night: {e}")
            if role == Role.SEER:
                return {"action": "see_player", "target": random.choice(others)}
            return {"action": "swap", "target": random.choice(others)}
        action = data.get("action", "none")
        target = data.get("target", "")
        if action in ("see_player", "swap") and target not in others:
            target = random.choice(others)
        if action == "see_player":
            return {"action": "see_player", "target": target}
        if action == "see_graveyard":
            return {"action": "see_graveyard"}
        if action == "swap":
            return {"action": "swap", "target": target}
        if action == "skip":
            return {"action": "skip"}
        return {"action": "none"}

    # ── 発話タイミング（API を呼ばない）──
    def speak_urge(self, state: GameState, since_my_last: float,
                   since_any_msg: float) -> tuple[float, str]:
        log = state.discussion_log
        me = self.player_id
        my_idxs = [i for i, t in enumerate(log) if t.player_id == me]
        recent = log[(my_idxs[-1] + 1) if my_idxs else 0:]
        for t in recent:
            if t.player_id == me:
                continue
            intent = getattr(t, "intent", "") or ""
            tgt = getattr(t, "target", "") or ""
            if intent in ("suspect", "vote_suggest", "contradict") and tgt == me:
                return 4.0, "defend"
            if intent == "ask" and tgt == me:
                return 3.0, "answer"
        my = len(my_idxs)
        role = state.original_role_map.get(me)
        if my == 0 and role in (Role.SEER, Role.ROBBER):
            return 2.5, "co"
        if my == 0:
            return 1.5, "open"
        if since_any_msg > 12.0:
            return 1.3, "fill"
        return max(0.4, 1.5 * (0.6 ** my)), "base"

    # ── 発話タイミング入札（非同期・LLM が決める）──
    async def bid_async(self, state: GameState, since_my_last: float = 0.0,
                        since_any: float = 0.0,
                        remaining: float | None = None) -> tuple[float, str]:
        """speak_urge の LLM 版。対人リアルタイムでは「新しい発言が出た時」だけ
        呼び、同じログに対する入札はキャッシュで使い回してコストを抑える。
        remaining（議論の残り秒数）を渡すと時間制の入札になり、目的文・残り時間・
        沈黙の長さをプロンプトに入れる。沈黙が続くと5秒刻みで聞き直す。"""
        log_len = len(state.discussion_log)
        key = log_len if remaining is None else (log_len, int(since_any // 5))
        cached = getattr(self, "_bid_cache", None)
        if cached is not None and cached[0] == key:
            return cached[1], cached[2]
        try:
            if remaining is None:
                prompt = build_bid_prompt(self.player_id, state, since_my_last, since_any)
            else:
                prompt = build_bid_prompt(self.player_id, state, since_my_last, since_any,
                                          objective=self.objective, remaining=remaining)
            data = await self._call_json_async(prompt)
            urge = float(data.get("urge", 1.0))
            reason = str(data.get("reason", "")).strip()
        except Exception as e:
            self.errors.append(f"bid: {e}")
            urge, reason = 1.0, "fallback"
        urge = max(0.0, min(10.0, urge))
        self._bid_cache = (key, urge, reason)
        return urge, reason

    def _sanitize_tags(self, state: GameState, data: dict) -> tuple:
        others = [p for p in state.player_ids if p != self.player_id]
        intent = data.get("intent", "none")
        if intent not in _VALID_INTENTS:
            intent = "none"
        target = str(data.get("target", "") or "")
        if target not in others:
            target = ""
        result = str(data.get("result", "") or "")
        if intent not in ("seer_result", "robber_result"):
            result = ""
        basis = [b for b in (data.get("basis") or []) if b in state.player_ids]
        return (intent, target, result, basis)

    # ── 発話内容（非同期・構造化タグ付き）──
    async def make_reactive_statement_async(
        self, state: GameState, trigger: str
    ) -> tuple[str, str]:
        hint = {
            "defend": "直前にあなたは疑われています。必要なら反論してください。",
            "answer": "直前にあなたは質問されています。答えてください。",
            "co": "あなたは情報役職です。結果をCOすると有利です。",
        }.get(trigger, "")
        try:
            data = await self._call_json_async(
                build_statement_prompt(self.player_id, state, hint=hint,
                                       style=self.style, examples=self.few_shot,
                                       rules_only=self.rules_only,
                                       asymmetric=self.asymmetric,
                                       style_only=self.style_only,
                                       strategy_only=self.strategy_only,
                                       drop_co_nudge=self.drop_co_nudge,
                                       past_logs=self.past_logs,
                                       objective=self.objective,
                                       examples_no_length=self.examples_no_length,
                                       length_modes=self.length_modes,
                                       length_target=self.length_target)
            )
        except Exception as e:
            self.errors.append(f"statement: {e}")
            self.last_tags = ("none", "", "", [])
            return "少し様子を見ます。", "API失敗のためフォールバック"
        self.last_action = data
        self.action_log.append(data)
        self.last_tags = self._sanitize_tags(state, data)
        statement = str(data.get("statement", "")).strip() or "少し様子を見ます。"
        reasoning = str(data.get("reasoning", "")).strip()
        return statement, reasoning

    # ── 投票（非同期）──
    async def vote_async(self, state: GameState) -> str:
        others = [p for p in state.player_ids if p != self.player_id]
        try:
            data = await self._call_json_async(build_vote_prompt(self.player_id, state,
                                                                 objective=self.objective))
        except Exception as e:
            self.errors.append(f"vote: {e}")
            return random.choice(others)
        target = str(data.get("vote_target", "")).strip()
        return target if target in others else random.choice(others)
