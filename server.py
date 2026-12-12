from __future__ import annotations
import asyncio
import json
import os
import itertools
import random
import re
import shutil
import string
import time
from datetime import datetime
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse

from engine.game_state import GameState, Role
from engine.game_runner_async import AsyncGameRunner
from players.rule_based import RuleBasedCP
from players.human_ws import HumanWSPlayer
from players.llm_player import AsyncLLMPlayer
from recorder.recorder import GameRecorder, player_type
from judge.transcript import load_records, public_transcript, experiment_meta

app = FastAPI()

ROLE_LIST = [
    Role.WEREWOLF, Role.WEREWOLF,
    Role.SEER, Role.ROBBER, Role.VILLAGER,
    Role.VILLAGER, Role.VILLAGER,
]

rooms: dict[str, "Room"] = {}

# 対人戦（検出実験）用の均一な中立名プール。人間席・AI席の全てにここから割り当てる。
_NEUTRAL_POOL = [
    "あおい", "はると", "ゆい", "そら", "みなと", "ひなた", "りく", "さくら",
    "かえで", "つむぎ", "あかり", "ゆうと", "いつき", "ののか", "はるき",
]

# 議論中の発話タイミング。True＝LLM入札（LLM全員に話したい度を同時に聞き、重み付きくじ引きで
# 話し手を決める。話し始めも LLM が決定。発言は話し方の指示＋目的のみ）。
# False＝12/9の対人実験（実験14）と同じ旧方式（ヒューリスティック＋状況のひと言）。
LLM_BID_TIMING = True

# ── 実験モード（参加者ID→目標の自動割当） ──────────────────────────────────
# experiment/assignments.json の participants を読み、進捗を data/experiment/progress.json に保存。
# 参加者ID（例 S03）で入室したホストには、割当表の未実施の目標を自動設定し、
# 相手を opus-4.5 × style_nonudge に固定して記録する（目標は学生に開示しない）。
_EXP_MODEL = "anthropic/claude-opus-4.5"
# 統合誘導フロー（/exp）の自動制御パラメータ
_EXP_MAX_CONCURRENT = int(os.environ.get("EXP_MAX_CONCURRENT", "3") or "3")  # 同時進行ゲーム上限
# 判定ノルマ：各参加者は「自分以外の全試合」を判定する（K上限は撤廃）。
_EXP_ASSIGN_PATH = Path(__file__).parent / "experiment" / "assignments.json"
_EXP_PROGRESS_PATH = Path(__file__).parent / "data" / "experiment" / "progress.json"
# 実行時に追加された参加者（オートレジスト）。コミット対象の assignments.json は汚さず、
# gitignore 下の overlay に追記して読み込み時にマージする（人数変化への耐性）。
_EXP_ROSTER_PATH = Path(__file__).parent / "data" / "experiment" / "roster_extra.json"
_OBJECTIVES_SET = ["win", "hide", "both"]
_PID_RE = re.compile(r"^S\d+$")
# 開始ゲート：参加者が揃うまで待機ロビーに留め、実施者が「全員開始」を押したら一斉開始。
_EXP_STATE_PATH = Path(__file__).parent / "data" / "experiment" / "exp_state.json"
_EXP_ADMIN_KEY = os.environ.get("EXP_ADMIN_KEY", "").strip()  # 設定時は管理操作に鍵を要求
_EXP_SEEN: dict[str, float] = {}       # pid → 最終アクセス時刻（接続人数の推定用・メモリ内）
_EXP_SEEN_WINDOW = 12.0                 # この秒数内にポーリングしたIDを「接続中」と数える
# プレイ枠の予約。next-task で「play」を返してから、実際にゲームが走り出して
# _active_exp_count に乗るまでには数秒のタイムラグがある。その間に別の参加者が
# ポーリングすると枠が空いて見えて同時上限を超えてしまう（特に全員一斉開始時）。
# 「play」を返した時点で pid を予約し、予約＋進行中を合わせて上限判定する。
_EXP_RESERVED: dict[str, float] = {}   # pid → play を案内した時刻
_EXP_RESERVE_TTL = 60.0                 # 予約の有効秒数（この間に開始しなければ失効）


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _exp_state() -> dict:
    """開始ゲートの状態 {started: bool, started_at: float, max_concurrent: int}。
    永続化し、再起動後も開始状態・同時上限を保つ。"""
    return _read_json(_EXP_STATE_PATH, {"started": False})


def _exp_save_state(st: dict):
    _EXP_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    _EXP_STATE_PATH.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def _exp_set_started(started: bool):
    st = _exp_state()
    st["started"] = bool(started)
    if started and not st.get("started_at"):
        st["started_at"] = time.time()
    if not started:
        st.pop("started_at", None)
    _exp_save_state(st)


def _exp_set_ended(ended: bool):
    """実施者が手動で「実験を終了」状態にする／解除する。
    終了中は next-task が全員に done を返し、完了画面へ切り替える。"""
    st = _exp_state()
    if ended:
        st["ended"] = True
    else:
        st.pop("ended", None)
    _exp_save_state(st)


def _exp_get_limit() -> int:
    """同時進行ゲーム上限。管理画面で変更していればその値、無ければ環境変数の既定。"""
    v = _exp_state().get("max_concurrent")
    try:
        v = int(v)
    except (TypeError, ValueError):
        return _EXP_MAX_CONCURRENT
    return max(1, v)


def _exp_set_limit(n: int):
    st = _exp_state()
    st["max_concurrent"] = max(1, int(n))
    _exp_save_state(st)


def _exp_pending_game_count() -> int:
    """現在 data/human_exp にある記録ファイル数（＝判定対象になりうる既存ゲーム数）。
    開始前にこれが多いなら、テスト等の過去ログが残っているサイン。"""
    if not _HUMAN_EXP_DIR.exists():
        return 0
    return sum(1 for _ in _HUMAN_EXP_DIR.glob("*.jsonl"))


def _exp_new_run() -> dict:
    """現在の回のデータ（記録・進捗・判定・追加割当）を data/archive/ へ退避し、まっさらにする。
    過去/テストのログを本番の判定対象から完全に外すための操作。削除ではなく移動（復元可能）。
    同時上限の設定は引き継ぐ。"""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    arc = _EXP_ARCHIVE_DIR / f"run_{ts}"
    moved_games = 0
    if _HUMAN_EXP_DIR.exists():
        dest = arc / "human_exp"
        for f in _HUMAN_EXP_DIR.glob("*.jsonl"):
            dest.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(dest / f.name))
            moved_games += 1
    moved_files = 0
    for p in (_EXP_PROGRESS_PATH, _HUMAN_JUDGE_PATH, _EXP_ROSTER_PATH):
        if p.exists():
            arc.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(arc / p.name))
            moved_files += 1
    # ゲートは開始前へ。同時上限だけ引き継ぐ。
    keep_limit = _exp_state().get("max_concurrent")
    new_st: dict = {"started": False}
    if keep_limit is not None:
        new_st["max_concurrent"] = keep_limit
    _exp_save_state(new_st)
    _EXP_SEEN.clear()
    return {"archived_to": str(arc) if (moved_games or moved_files) else None,
            "games": moved_games, "files": moved_files}


def _exp_touch(pid: str):
    """参加者のアクセスを記録（接続人数の推定に使う）。"""
    if pid:
        _EXP_SEEN[pid] = time.time()


def _exp_connected() -> list[str]:
    """直近 _EXP_SEEN_WINDOW 秒以内にアクセスした参加者ID（＝接続中とみなす）を返す。"""
    now = time.time()
    return sorted(pid for pid, t in _EXP_SEEN.items() if now - t <= _EXP_SEEN_WINDOW)


def _admin_key_ok(key: str) -> bool:
    """管理操作の鍵チェック。EXP_ADMIN_KEY 未設定なら常に許可（LAN運用の既定）。"""
    return (not _EXP_ADMIN_KEY) or (str(key or "") == _EXP_ADMIN_KEY)

# フォールバック（API失敗）検出キー。混入したゲームは実験として無効扱いにする。
_FALLBACK_STMT = "少し様子を見ます。"
_FALLBACK_REASON = "API失敗のためフォールバック"


def _count_llm_fallbacks(state, players: dict) -> int:
    """LLM席の発言のうち、API失敗フォールバックに落ちた数を数える（>0 で無効）。"""
    n = 0
    for turn in state.discussion_log:
        p = players.get(turn.player_id)
        if p is None or player_type(p) != "llm":
            continue
        if (getattr(turn, "reasoning", "") == _FALLBACK_REASON
                or getattr(turn, "statement", "") == _FALLBACK_STMT):
            n += 1
    return n


def _load_assignments() -> dict:
    """参加者→目標順。committed の assignments.json に、実行時追加分(overlay)をマージ。"""
    base = _read_json(_EXP_ASSIGN_PATH, {}).get("participants", {})
    extra = _read_json(_EXP_ROSTER_PATH, {}).get("participants", {})
    return {**base, **extra}


def _load_groups() -> dict:
    """{グループ名: [参加者ID,...]}。交代制の相互評価（異グループのみ判定）に使う。
    committed のグループに overlay 分を追記マージする。"""
    merged: dict = {g: list(m) for g, m in _read_json(_EXP_ASSIGN_PATH, {}).get("groups", {}).items()}
    for g, members in _read_json(_EXP_ROSTER_PATH, {}).get("groups", {}).items():
        merged.setdefault(g, [])
        for pid in members:
            if pid not in merged[g]:
                merged[g].append(pid)
    return merged


def _group_of(pid: str) -> str | None:
    for g, members in _load_groups().items():
        if pid in members:
            return g
    return None


def _autoregister_enabled() -> bool:
    return os.environ.get("EXP_AUTOREGISTER", "").strip().lower() in ("1", "true", "yes", "on")


def _exp_register(pid: str) -> bool:
    """pid を決定的な割当（目標6順列の巡回・グループはラウンドロビン）で overlay に登録する。
    形式・環境変数を問わず、空でない pid なら無条件に登録する（/exp は接続した人数でそのまま回す）。
    既に登録済みなら何もせず True。空文字は False。"""
    pid = (pid or "").strip()
    if not pid:
        return False
    if pid in _load_assignments():
        return True
    idx = len(_load_assignments())                      # 既存人数＝新しいindex
    groups = _load_groups()
    num_groups = len(groups) or 2
    perms = [list(p) for p in itertools.permutations(_OBJECTIVES_SET)]
    seq = perms[idx % len(perms)]
    grp = f"G{(idx % num_groups) + 1}"
    overlay = _read_json(_EXP_ROSTER_PATH, {})
    overlay.setdefault("participants", {})[pid] = seq
    overlay.setdefault("groups", {}).setdefault(grp, [])
    if pid not in overlay["groups"][grp]:
        overlay["groups"][grp].append(pid)
    _EXP_ROSTER_PATH.parent.mkdir(parents=True, exist_ok=True)
    _EXP_ROSTER_PATH.write_text(json.dumps(overlay, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[experiment] 登録: {pid} → 目標{seq} / {grp}")
    return True


def _ensure_participant(pid: str) -> bool:
    """pid が参加者なら True。未登録でも、オートレジストが有効かつ ID 形式(S+数字)なら
    決定的な割当で overlay に追加して True。（手動運用 `/` 用のガード付き版）"""
    if pid in _load_assignments():
        return True
    if not (_autoregister_enabled() and _PID_RE.match(pid or "")):
        return False
    return _exp_register(pid)


def _load_progress() -> dict:
    try:
        return json.loads(_EXP_PROGRESS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_progress(prog: dict):
    _EXP_PROGRESS_PATH.parent.mkdir(parents=True, exist_ok=True)
    _EXP_PROGRESS_PATH.write_text(json.dumps(prog, ensure_ascii=False, indent=2), encoding="utf-8")


def _next_objective(pid: str) -> str | None:
    """参加者の割当順の中で、未実施の次の目標を返す。全て実施済みなら None。"""
    seq = _load_assignments().get(pid)
    if not seq:
        return None
    done = _load_progress().get(pid, [])
    done_counts: dict[str, int] = {}
    for o in done:
        done_counts[o] = done_counts.get(o, 0) + 1
    # 割当順に、まだ消化していない最初の目標を選ぶ（同目標の重複にも対応）
    seen: dict[str, int] = {}
    for o in seq:
        seen[o] = seen.get(o, 0) + 1
        if seen[o] > done_counts.get(o, 0):
            return o
    return None  # 全て実施済み


def gen_code() -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=4))


# ホストがロビーで選べるプレイヤーLLMのモデル（OpenRouter ID）。先頭が既定。
# ※ web/static/index.html の LLM_MODELS と内容を一致させること。
LLM_MODEL_CHOICES: list[dict] = [
    {"id": "openai/gpt-4o-mini",         "label": "GPT-4o mini（既定・最安）"},
    {"id": "openai/gpt-4o",              "label": "GPT-4o"},
    {"id": "anthropic/claude-haiku-4.5", "label": "Claude Haiku 4.5"},
    {"id": "openai/gpt-5.6-luna",        "label": "GPT-5.6 luna"},
    {"id": "anthropic/claude-opus-4.5",  "label": "Claude Opus 4.5（最強・高コスト）"},
]
_ALLOWED_LLM_MODELS = {m["id"] for m in LLM_MODEL_CHOICES}
_DEFAULT_LLM_MODEL = LLM_MODEL_CHOICES[0]["id"]


class Room:
    def __init__(self, code: str, host: str):
        self.code = code
        self.host = host
        self.connections: dict[str, WebSocket] = {}
        self.spectators: dict[str, WebSocket] = {}  # 観戦者（ゲームに参加しない）
        self.human_players: dict[str, HumanWSPlayer] = {}
        self.runner: AsyncGameRunner | None = None
        self.started = False
        self.llm_count = 0  # AI席のうち LLM にする人数（ホストが設定）
        self.llm_model = _DEFAULT_LLM_MODEL  # LLM席に使うモデル（ホストが設定）
        # 対人戦（検出実験）用：全席を均一の中立名にするための対応表（ゲーム中のみ有効）
        self.seat_of: dict[str, str] = {}       # 接続名(入力名) → ゲーム内の中立席名
        self.conn_of_seat: dict[str, str] = {}  # 中立席名 → 接続名（人間席のみ）
        # ゲーム終了後の記録保留とAI当て判定の収集
        self.pending: dict | None = None        # {state, result, players, human_seats}
        self.ai_guesses: dict[str, dict] = {}   # 中立席名(人間) → {相手席: "ai"/"human"}
        self._exp: dict | None = None           # 実験モード時 {pid, objective}
        self.practice = False                    # 練習モード（CPU相手・記録/進捗なし）

    async def broadcast(self, msg: dict):
        data = json.dumps(msg, ensure_ascii=False)
        dead: list[str] = []
        for name, ws in self.connections.items():
            try:
                await ws.send_text(data)
            except Exception:
                dead.append(name)
        for name in dead:
            self.connections.pop(name, None)
        # 観戦者にも同じメッセージを送る（役職情報は含まない公開情報のみ）
        PUBLIC_TYPES = {"player_joined", "player_left", "lobby_config", "system",
                        "game_starting", "phase", "statement", "typing",
                        "vote_cast", "game_over"}
        if msg.get("type") in PUBLIC_TYPES:
            spec_dead: list[str] = []
            for name, ws in self.spectators.items():
                try:
                    await ws.send_text(data)
                except Exception:
                    spec_dead.append(name)
            for name in spec_dead:
                self.spectators.pop(name, None)

    async def send_private(self, player_id: str, msg: dict):
        # player_id は接続名（入力名）または中立席名のどちらでも受理する。
        # 中立席名で来た場合は人間席の接続名に変換して送る（対人戦の均一命名対応）。
        ws = self.connections.get(player_id)
        if ws is None:
            conn = self.conn_of_seat.get(player_id)
            if conn:
                ws = self.connections.get(conn)
        if ws:
            try:
                await ws.send_text(json.dumps(msg, ensure_ascii=False))
            except Exception:
                pass

    def player_list(self) -> list[str]:
        return list(self.connections.keys())


# ── エンドポイント ──────────────────────────────────────────────────────────

static_dir = Path(__file__).parent / "web" / "static"


@app.get("/")
async def index():
    return HTMLResponse((static_dir / "index.html").read_text(encoding="utf-8"))


@app.get("/room/create")
async def create_room(host: str, practice: int = 0):
    code = gen_code()
    while code in rooms:
        code = gen_code()
    room = Room(code, host)
    room.practice = bool(practice)   # 練習モード（CPU相手・記録/進捗なし）
    rooms[code] = room
    return {"code": code}


# ── human judge（相互評価）エンドポイント ──────────────────────────────────
# 参加学生が、自分がプレイしていない実験ゲームの記録を読み、5名を「人間らしい順」に
# 1〜5位へ順位付けする。LLM judge と同一の公開記録・同一の構成情報を提示する。
_HUMAN_EXP_DIR = Path(__file__).parent / "data" / "human_exp"
_HUMAN_JUDGE_PATH = Path(__file__).parent / "data" / "experiment" / "human_judgments.jsonl"
_EXP_ARCHIVE_DIR = Path(__file__).parent / "data" / "archive"


def _experiment_games() -> list[dict]:
    """実験ゲーム（experiment=True かつ人間プレイヤーあり）の一覧。
    返り値: [{game_id, participant_id, file, records}]（タイムスタンプ順）。"""
    out = []
    if not _HUMAN_EXP_DIR.exists():
        return out
    for f in sorted(_HUMAN_EXP_DIR.glob("*.jsonl")):
        try:
            recs = load_records(f)
        except Exception:
            continue
        em = experiment_meta(recs)
        if not em.get("experiment"):
            continue
        meta = next((r for r in recs if r.get("type") == "meta"), None)
        if not meta:
            continue
        out.append({
            "game_id": meta.get("game_id"),
            "participant_id": em.get("participant_id"),
            "file": str(f),
            "records": recs,
        })
    return out


def _load_human_judgments() -> list[dict]:
    if not _HUMAN_JUDGE_PATH.exists():
        return []
    res = []
    for l in _HUMAN_JUDGE_PATH.read_text(encoding="utf-8").splitlines():
        if l.strip():
            try:
                res.append(json.loads(l))
            except Exception:
                pass
    return res


@app.get("/judge")
async def judge_page():
    return HTMLResponse((static_dir / "judge.html").read_text(encoding="utf-8"))


@app.get("/judge/api/next")
async def judge_next(judge_id: str):
    """この評価者が次に判定すべき実験ゲームを1件返す（自分のゲーム・判定済みは除く）。
    負荷分散のため、既存の human 判定が最も少ないゲームを優先する。"""
    judge_id = (judge_id or "").strip()
    games = _experiment_games()
    judgments = _load_human_judgments()
    judged_counts: dict[str, int] = {}
    my_judged: set[str] = set()
    for j in judgments:
        gid = j.get("game_id")
        judged_counts[gid] = judged_counts.get(gid, 0) + 1
        if j.get("judge_id") == judge_id:
            my_judged.add(gid)
    groups_defined = bool(_load_groups())
    judge_group = _group_of(judge_id)

    def _assignable(g):
        if g["participant_id"] == judge_id:          # 自分がプレイしたゲームは除外
            return False
        if groups_defined and judge_group is not None:
            # 交代制：異グループの試合だけ判定する（相手が未分類なら配信しない）
            pg = _group_of(g["participant_id"])
            if pg is None or pg == judge_group:
                return False
        return True

    total_assignable = [g for g in games if _assignable(g)]
    remaining = [g for g in total_assignable if g["game_id"] not in my_judged]
    done_by_me = len(my_judged)
    if not remaining:
        return JSONResponse({
            "done": True,
            "done_by_me": done_by_me,
            "assignable_total": len(total_assignable),
        })
    # 既存判定が最少 → タイムスタンプ順（ファイル名順）で安定選択
    remaining.sort(key=lambda g: (judged_counts.get(g["game_id"], 0), g["file"]))
    g = remaining[0]
    pub = public_transcript(g["records"])
    return JSONResponse({
        "done": False,
        "game_id": g["game_id"],
        "players": pub["players"],
        "statements": pub["statements"],
        "votes": pub["votes"],
        "executed": pub["executed"],
        "composition": "5名のうち、ちょうど1名が人間・4名がAI（LLM）です。",
        "done_by_me": done_by_me,
        "assignable_total": len(total_assignable),
    })


@app.post("/judge/api/submit")
async def judge_submit(req: Request):
    """順位付けを1件保存する。body: {judge_id, game_id, ranking:[名前×5]}。"""
    try:
        body = await req.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "不正なリクエストです"}, status_code=400)
    judge_id = str(body.get("judge_id", "")).strip()
    game_id = str(body.get("game_id", "")).strip()
    ranking = body.get("ranking")
    if not judge_id or not game_id or not isinstance(ranking, list):
        return JSONResponse({"ok": False, "error": "judge_id / game_id / ranking が必要です"},
                            status_code=400)
    # 妥当性：対象ゲームのプレイヤー5名の並べ替えであること
    g = next((x for x in _experiment_games() if x["game_id"] == game_id), None)
    if not g:
        return JSONResponse({"ok": False, "error": "対象ゲームが見つかりません"}, status_code=404)
    if g["participant_id"] == judge_id:
        return JSONResponse({"ok": False, "error": "自分がプレイしたゲームは判定できません"},
                            status_code=400)
    # 交代制：グループ定義があるなら異グループの試合のみ判定可
    if _load_groups() and _group_of(judge_id) is not None:
        if _group_of(g["participant_id"]) == _group_of(judge_id):
            return JSONResponse({"ok": False, "error": "同じグループの試合は判定できません"},
                                status_code=400)
    players = public_transcript(g["records"])["players"]
    clean = [str(x).strip() for x in ranking]
    if sorted(clean) != sorted(players) or len(set(clean)) != len(players):
        return JSONResponse({"ok": False, "error": "5名すべてを重複なく順位付けしてください"},
                            status_code=400)
    # 同じ評価者が同じゲームを二重判定していないか
    for j in _load_human_judgments():
        if j.get("judge_id") == judge_id and j.get("game_id") == game_id:
            return JSONResponse({"ok": False, "error": "このゲームは既に判定済みです"},
                                status_code=409)
    _HUMAN_JUDGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "judge_id": judge_id, "game_id": game_id, "ranking": clean,
        "judged_at": datetime.now().strftime("%Y%m%d_%H%M%S"),
    }
    with open(_HUMAN_JUDGE_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return JSONResponse({"ok": True})


# ── 統合誘導フロー（/exp）：プレイと判定を自動で入れ替える ──────────────────
# 参加者はIDでログインするだけ。サーバが「次にやること」を判断して返し、画面が
# 自動で プレイ / 判定 / 待機 / 完了 を切り替える。グループは判定に使わず（自動
# スロットルで同時プレイを抑制）、各試合が K 人に判定されたら打ち切る。

def _active_exp_count() -> int:
    """実験モードで実際に進行中（API 呼び出し中）のゲーム数。"""
    return sum(1 for r in rooms.values()
               if getattr(r, "_exp", None) and getattr(r, "runner", None) is not None)


def _exp_inuse_pids(exclude: str = "") -> set[str]:
    """同時上限の判定に使う「枠を使っている参加者」の集合。
    ＝進行中ゲームのホスト pid ∪ 失効していない予約 pid（pid 単位で重複排除）。
    exclude（自分）は除く。ついでに失効した予約を掃除する。"""
    now = time.time()
    pids = {r._exp["pid"] for r in rooms.values()
            if getattr(r, "_exp", None) and getattr(r, "runner", None) is not None}
    for p, t in list(_EXP_RESERVED.items()):
        if now - t > _EXP_RESERVE_TTL:
            del _EXP_RESERVED[p]
        else:
            pids.add(p)
    pids.discard(exclude)
    return pids


def _exp_reserve_play(pid: str):
    """pid にプレイを案内した。実ゲーム開始まで枠を予約で埋める。"""
    _EXP_RESERVED[pid] = time.time()


def _exp_judgeable_for(pid: str) -> list[dict]:
    """pid が判定すべき試合（自分がプレイしていない・自分未判定）を、
    判定数の少ない順（＝カバレッジ均等化）に返す。各参加者は自分以外の全試合を判定する。"""
    games = _experiment_games()
    judgments = _load_human_judgments()
    jcount: dict[str, int] = {}
    my_judged: set[str] = set()
    for j in judgments:
        gid = j.get("game_id")
        jcount[gid] = jcount.get(gid, 0) + 1
        if j.get("judge_id") == pid:
            my_judged.add(gid)
    cand = [g for g in games
            if g["participant_id"] != pid
            and g["game_id"] not in my_judged]
    cand.sort(key=lambda g: (jcount.get(g["game_id"], 0), g["file"]))
    return cand


def _exp_has_play_priority(pid: str, played: int) -> bool:
    """枠が空いたとき pid にプレイ優先権があるか。
    接続中で「いますぐプレイに回れる（＝判定に追いつき済み・現在プレイ中でない・
    まだプレイ枠がある）」待機者のうち、自分よりプレイ回数の少ない人がいれば False を返す
    （その人に順番を譲る）。＝プレイ回数の少ない“暇な人”を先にプレイへ送るための判定。
    同率最少なら True（従来どおり先着で枠を取れる）。"""
    others = [p for p in _exp_connected() if p != pid]
    if not others:
        return True
    # 現在プレイ中（進行中の実験ゲームのホスト）は「プレイ待ち」ではないので競合から除く
    playing = {getattr(r, "_exp", {}).get("pid")
               for r in rooms.values()
               if getattr(r, "_exp", None) and getattr(r, "runner", None) is not None}
    prog = _load_progress()
    games = _experiment_games()
    judged_by: dict[str, set] = {}
    for j in _load_human_judgments():
        judged_by.setdefault(j.get("judge_id"), set()).add(j.get("game_id"))
    for other in others:
        if other in playing:
            continue
        if _next_objective(other) is None:        # もうプレイ枠がない人は競合しない
            continue
        o_played = len(prog.get(other, []))
        if o_played >= played:                     # 自分より少ない人だけが対象
            continue
        # その人が「いまプレイに回れる」＝判定がプレイに追いついているか
        o_judged = judged_by.get(other, set())
        o_judge_available = any(
            g["participant_id"] != other and g["game_id"] not in o_judged for g in games)
        o_caught_up = (not o_judge_available) or (len(o_judged) >= o_played)
        if o_caught_up:
            return False   # 自分よりプレイ数が少なく、いまプレイ待ちの人がいる → 譲る
    return True


def _exp_more_games_coming() -> bool:
    """まだプレイ余地のある参加者がいる（＝判定対象が今後増える）か。
    欠席・離脱したIDが全員を待機に縛らないよう、「いま会場にいる人」だけを数える：
      接続中（直近ハートビート） ∪ 進行中ゲーム ∪ 開始予約中。
    対戦中は /exp 親ページがポーリングを止める（接続判定から外れる）ため、
    進行中・予約中も必ず「まだ来る人」に含める。"""
    active = set(_exp_connected()) | _exp_inuse_pids()
    return any(_next_objective(pid) is not None for pid in active)


@app.get("/exp")
async def exp_page():
    return HTMLResponse((static_dir / "exp.html").read_text(encoding="utf-8"))


@app.get("/exp/api/next-task")
async def exp_next_task(pid: str):
    """参加者が次にやること（play/judge/wait/done）を判断して返す。"""
    pid = (pid or "").strip()
    if not _exp_register(pid):
        return JSONResponse({"task": "error",
                             "message": "IDが空です。配布された参加者IDを入力してください。"})
    _exp_touch(pid)   # 接続人数の推定用ハートビート
    st = _exp_state()
    # 実施者が手動で「実験を終了」した → 全員を完了画面へ
    if st.get("ended"):
        played = len(_load_progress().get(pid, []))
        judged = sum(1 for j in _load_human_judgments() if j.get("judge_id") == pid)
        return JSONResponse({"task": "done", "played": played, "judged": judged})
    # 開始ゲート：実施者が「全員開始」を押すまで待機ロビーに留める
    if not st.get("started"):
        return JSONResponse({"task": "lobby",
                             "connected": len(_exp_connected()),
                             "message": "実施者の開始をお待ちください。参加者が揃うまでお待ちいただきます。"})
    next_obj = _next_objective(pid)
    play_available = next_obj is not None
    # 進行中＋予約を合わせて上限判定（自分の予約は除く）。予約があるので、
    # play を返してから実ゲームが走り出すまでの間も枠が二重取りされない。
    cap_ok = len(_exp_inuse_pids(exclude=pid)) < _exp_get_limit()
    played = len(_load_progress().get(pid, []))
    judged = sum(1 for j in _load_human_judgments() if j.get("judge_id") == pid)
    judge_list = _exp_judgeable_for(pid)
    judge_available = bool(judge_list)

    caught_up = (not judge_available) or (judged >= played)
    # 枠が空いたときは、プレイ回数の少ない人（＝暇な人）を優先してプレイへ送る。
    priority_ok = _exp_has_play_priority(pid, played)
    # 1) プレイ優先（枠あり & 判定に追いついている & プレイ優先権あり）→ 交互制御
    if play_available and cap_ok and caught_up and priority_ok:
        _exp_reserve_play(pid)
        return JSONResponse({"task": "play", "played": played, "judged": judged})
    # 2) 判定できる → 判定（判定数が最少の試合）
    if judge_available:
        g = judge_list[0]
        pub = public_transcript(g["records"])
        return JSONResponse({"task": "judge", "game_id": g["game_id"],
                             "players": pub["players"], "statements": pub["statements"],
                             "votes": pub["votes"], "executed": pub["executed"],
                             "composition": "5名のうち、ちょうど1名が人間・4名がAI（LLM）です。",
                             "played": played, "judged": judged})
    # 3) プレイしたいが枠が埋まっている → 待機（混雑）
    if play_available and not cap_ok:
        return JSONResponse({"task": "wait", "reason": "busy", "played": played,
                             "message": "ほかの対戦が進行中です。空き次第あなたのゲームを開始します。"})
    # 4) 枠はあるが、プレイ回数の少ない人に順番を譲る → 短く待機（すぐ再確認）
    if play_available and cap_ok and not priority_ok:
        return JSONResponse({"task": "wait", "reason": "yield", "played": played,
                             "message": "プレイ回数の少ない方を先にご案内しています。まもなくあなたの番です。"})
    # 6) プレイ可能（枠あり・優先権あり・判定なし）→ プレイ
    if play_available and cap_ok:
        _exp_reserve_play(pid)
        return JSONResponse({"task": "play", "played": played, "judged": judged})
    # 7) プレイ完了・今は判定対象なし → まだ試合が増えるなら待機
    if _exp_more_games_coming():
        return JSONResponse({"task": "wait", "reason": "await_games", "played": played,
                             "message": "ほかの参加者のプレイを待っています。判定できる記録が増え次第ご案内します。"})
    # 8) すべて完了
    return JSONResponse({"task": "done", "played": played, "judged": judged})


# ── 実施者用：開始ゲートの管理（/exp/admin） ──────────────────────────────
@app.get("/exp/admin")
async def exp_admin_page():
    return HTMLResponse((static_dir / "exp_admin.html").read_text(encoding="utf-8"))


@app.get("/exp/api/admin/status")
async def exp_admin_status():
    """待機ロビーの状況（開始済みか・接続人数・参加者ID・進行中ゲーム数）。"""
    st = _exp_state()
    conn = _exp_connected()
    return JSONResponse({
        "started": bool(st.get("started")),
        "ended": bool(st.get("ended")),
        "connected": len(conn),
        "participants": conn,
        "active_games": _active_exp_count(),
        "max_concurrent": _exp_get_limit(),
        "pending_games": _exp_pending_game_count(),
        "admin_key_required": bool(_EXP_ADMIN_KEY),
    })


@app.post("/exp/api/admin/start")
async def exp_admin_start(req: Request):
    """実施者が「全員開始」を押す→待機ロビーの全員が一斉にプレイ/判定へ進む。"""
    body = await _req_json_safe(req)
    if not _admin_key_ok(body.get("key")):
        return JSONResponse({"ok": False, "error": "管理キーが違います"}, status_code=403)
    _exp_set_started(True)
    return JSONResponse({"ok": True, "started": True})


@app.post("/exp/api/admin/set-limit")
async def exp_admin_set_limit(req: Request):
    """同時進行ゲーム数の上限を変更する（即時反映・永続化）。"""
    body = await _req_json_safe(req)
    if not _admin_key_ok(body.get("key")):
        return JSONResponse({"ok": False, "error": "管理キーが違います"}, status_code=403)
    try:
        n = int(body.get("value"))
    except (TypeError, ValueError):
        return JSONResponse({"ok": False, "error": "数値を指定してください"}, status_code=400)
    if n < 1 or n > 50:
        return JSONResponse({"ok": False, "error": "上限は1〜50の範囲で指定してください"}, status_code=400)
    _exp_set_limit(n)
    return JSONResponse({"ok": True, "max_concurrent": _exp_get_limit()})


@app.post("/exp/api/admin/reset")
async def exp_admin_reset(req: Request):
    """開始前の待機状態に戻す（全員を待機ロビーへ）。記録や進捗は消さない。"""
    body = await _req_json_safe(req)
    if not _admin_key_ok(body.get("key")):
        return JSONResponse({"ok": False, "error": "管理キーが違います"}, status_code=403)
    _exp_set_started(False)
    _exp_set_ended(False)
    _EXP_SEEN.clear()
    return JSONResponse({"ok": True, "started": False})


@app.post("/exp/api/admin/finish")
async def exp_admin_finish(req: Request):
    """実施者が「実験を終了」する／終了を解除する。終了中は全員に完了画面を出す。
    body.ended が False のときは終了を解除（通常進行へ戻す）。"""
    body = await _req_json_safe(req)
    if not _admin_key_ok(body.get("key")):
        return JSONResponse({"ok": False, "error": "管理キーが違います"}, status_code=403)
    ended = body.get("ended", True)
    _exp_set_ended(bool(ended))
    return JSONResponse({"ok": True, "ended": bool(ended)})


@app.post("/exp/api/admin/new-run")
async def exp_admin_new_run(req: Request):
    """新しい回を始める：現在の記録・進捗・判定・追加割当を archive へ退避し、まっさらにする。
    テスト等の過去ログを本番の判定対象から外すために使う（削除ではなく移動）。"""
    body = await _req_json_safe(req)
    if not _admin_key_ok(body.get("key")):
        return JSONResponse({"ok": False, "error": "管理キーが違います"}, status_code=403)
    info = _exp_new_run()
    return JSONResponse({"ok": True, **info})


async def _req_json_safe(req: Request) -> dict:
    try:
        b = await req.json()
        return b if isinstance(b, dict) else {}
    except Exception:
        return {}


@app.post("/exp/api/judge-submit")
async def exp_judge_submit(req: Request):
    """統合フローの判定保存（グループ不使用・自分の試合のみ除外・判定数Kは配信側で制御）。"""
    try:
        body = await req.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "不正なリクエストです"}, status_code=400)
    pid = str(body.get("pid", "")).strip()
    game_id = str(body.get("game_id", "")).strip()
    ranking = body.get("ranking")
    if not pid or not game_id or not isinstance(ranking, list):
        return JSONResponse({"ok": False, "error": "pid / game_id / ranking が必要です"},
                            status_code=400)
    g = next((x for x in _experiment_games() if x["game_id"] == game_id), None)
    if not g:
        return JSONResponse({"ok": False, "error": "対象ゲームが見つかりません"}, status_code=404)
    if g["participant_id"] == pid:
        return JSONResponse({"ok": False, "error": "自分がプレイしたゲームは判定できません"},
                            status_code=400)
    players = public_transcript(g["records"])["players"]
    clean = [str(x).strip() for x in ranking]
    if sorted(clean) != sorted(players) or len(set(clean)) != len(players):
        return JSONResponse({"ok": False, "error": "5名すべてを重複なく順位付けしてください"},
                            status_code=400)
    for j in _load_human_judgments():
        if j.get("judge_id") == pid and j.get("game_id") == game_id:
            return JSONResponse({"ok": False, "error": "このゲームは既に判定済みです"},
                                status_code=409)
    _HUMAN_JUDGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    rec = {"judge_id": pid, "game_id": game_id, "ranking": clean,
           "judged_at": datetime.now().strftime("%Y%m%d_%H%M%S")}
    with open(_HUMAN_JUDGE_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return JSONResponse({"ok": True})


async def _broadcast_postgame_lobby(room: "Room"):
    """ゲーム終了後・役割切替後にロビー状態を全員に通知する。"""
    await room.broadcast({
        "type": "post_game_lobby",
        "players": room.player_list(),
        "spectators": list(room.spectators.keys()),
        "host": room.host,
    })


@app.websocket("/ws/spectate/{room_code}/{spectator_name}")
async def ws_spectate(ws: WebSocket, room_code: str, spectator_name: str):
    await ws.accept()
    if room_code not in rooms:
        await ws.send_text(json.dumps({"type": "error", "message": "ルームが存在しません"}))
        await ws.close()
        return
    room = rooms[room_code]

    room.spectators[spectator_name] = ws
    await ws.send_text(json.dumps({
        "type": "spectate_joined",
        "players": room.player_list(),
        "spectators": list(room.spectators.keys()),
        "started": room.started,
    }, ensure_ascii=False))
    await room.broadcast({"type": "system", "message": f"{spectator_name} が観戦しています"})
    await _broadcast_postgame_lobby(room)

    role = "spectator"
    try:
        while True:
            raw = await ws.receive_text()
            msg = json.loads(raw)
            mtype = msg.get("type")

            if mtype == "request_join" and role == "spectator" and not room.started:
                if len(room.connections) >= 5:
                    await ws.send_text(json.dumps({"type": "error", "message": "満員です（最大5人）"}, ensure_ascii=False))
                    continue
                room.spectators.pop(spectator_name, None)
                room.connections[spectator_name] = ws
                role = "player"
                await room.broadcast({"type": "player_joined", "name": spectator_name, "players": room.player_list(), "host": room.host})
                await ws.send_text(json.dumps({"type": "role_changed", "new_role": "player"}, ensure_ascii=False))
                await _broadcast_postgame_lobby(room)

            elif mtype == "request_spectate" and role == "player" and not room.started:
                room.connections.pop(spectator_name, None)
                room.spectators[spectator_name] = ws
                role = "spectator"
                await room.broadcast({"type": "player_left", "name": spectator_name, "players": room.player_list(), "host": room.host})
                await ws.send_text(json.dumps({"type": "role_changed", "new_role": "spectator"}, ensure_ascii=False))
                await _broadcast_postgame_lobby(room)

            elif role == "player":
                await _handle_message(room, spectator_name, msg)

    except WebSocketDisconnect:
        if role == "player":
            room.connections.pop(spectator_name, None)
            if room.started:
                _release_disconnected_player(room, spectator_name)
                await room.broadcast({"type": "system", "message": f"{spectator_name} が切断しました（以降は自動進行）"})
            else:
                await room.broadcast({"type": "player_left", "name": spectator_name, "players": room.player_list(), "host": room.host})
                await _broadcast_postgame_lobby(room)
        else:
            room.spectators.pop(spectator_name, None)


@app.websocket("/ws/{room_code}/{player_name}")
async def ws_endpoint(ws: WebSocket, room_code: str, player_name: str):
    await ws.accept()

    if room_code not in rooms:
        await ws.send_text(json.dumps({"type": "error", "message": "ルームが存在しません"}))
        await ws.close()
        return

    room = rooms[room_code]

    if room.started:
        await ws.send_text(json.dumps({"type": "error", "message": "ゲームはすでに開始されています"}))
        await ws.close()
        return

    if len(room.connections) >= 5:
        await ws.send_text(json.dumps({"type": "error", "message": "ルームが満員です（最大5人）"}))
        await ws.close()
        return

    room.connections[player_name] = ws
    await room.broadcast({
        "type": "player_joined",
        "name": player_name,
        "players": room.player_list(),
        "host": room.host,
    })

    role = "player"
    try:
        while True:
            raw = await ws.receive_text()
            msg = json.loads(raw)
            mtype = msg.get("type")

            if mtype == "request_spectate" and role == "player" and not room.started:
                room.connections.pop(player_name, None)
                room.spectators[player_name] = ws
                role = "spectator"
                await room.broadcast({"type": "player_left", "name": player_name, "players": room.player_list(), "host": room.host})
                await ws.send_text(json.dumps({"type": "role_changed", "new_role": "spectator"}, ensure_ascii=False))
                await _broadcast_postgame_lobby(room)

            elif mtype == "request_join" and role == "spectator" and not room.started:
                if len(room.connections) >= 5:
                    await ws.send_text(json.dumps({"type": "error", "message": "満員です（最大5人）"}, ensure_ascii=False))
                    continue
                room.spectators.pop(player_name, None)
                room.connections[player_name] = ws
                role = "player"
                await room.broadcast({"type": "player_joined", "name": player_name, "players": room.player_list(), "host": room.host})
                await ws.send_text(json.dumps({"type": "role_changed", "new_role": "player"}, ensure_ascii=False))
                await _broadcast_postgame_lobby(room)

            elif role == "player":
                await _handle_message(room, player_name, msg)

    except WebSocketDisconnect:
        if role == "player":
            room.connections.pop(player_name, None)
            if room.started:
                _release_disconnected_player(room, player_name)
                await room.broadcast({
                    "type": "system",
                    "message": f"{player_name} が切断しました（以降は自動進行）",
                })
            else:
                await room.broadcast({
                    "type": "player_left",
                    "name": player_name,
                    "players": room.player_list(),
                    "host": room.host,
                })
                await _broadcast_postgame_lobby(room)
        else:
            room.spectators.pop(player_name, None)
        if not room.connections and not room.started:
            rooms.pop(room_code, None)


# ── メッセージハンドラ ──────────────────────────────────────────────────────

async def _handle_message(room: Room, player_name: str, msg: dict):
    mtype = msg.get("type")

    if mtype == "start_game":
        if player_name != room.host or room.started:
            return
        asyncio.create_task(_run_game(room))

    elif mtype == "set_llm_count":
        # ホストのみ・開始前。AI席のうち LLM にする人数を設定
        if player_name == room.host and not room.started:
            try:
                n = int(msg.get("count", 0))
            except (TypeError, ValueError):
                n = 0
            room.llm_count = max(0, min(4, n))
            await room.broadcast({
                "type": "lobby_config",
                "llm_count": room.llm_count,
                "llm_model": room.llm_model,
                "host": room.host,
            })

    elif mtype == "set_llm_model":
        # ホストのみ・開始前。LLM席に使うモデルを設定（許可リストのみ受理）
        if player_name == room.host and not room.started:
            m = msg.get("model", "")
            if m in _ALLOWED_LLM_MODELS:
                room.llm_model = m
                await room.broadcast({
                    "type": "lobby_config",
                    "llm_count": room.llm_count,
                    "llm_model": room.llm_model,
                    "host": room.host,
                })

    elif mtype == "night_action":
        player = room.human_players.get(player_name)
        if player:
            await player.night_queue.put(msg.get("action", {"action": "none"}))

    elif mtype == "statement":
        # 議論中なら即座に処理（チャット形式）
        if room.runner and room.runner.discussion_active:
            text = msg.get("text", "").strip()
            if not text:
                return
            intent = msg.get("intent", "none") or "none"
            target = msg.get("target", "") or ""
            # target が配列で来た場合（複数選択）は "・" 区切りの文字列に変換
            if isinstance(target, list):
                target = "・".join(target)
            result = msg.get("result", "") or ""
            basis = msg.get("basis", []) or []
            if not isinstance(basis, list):
                basis = []
            reply_to = msg.get("reply_to") or None
            if reply_to and not isinstance(reply_to, dict):
                reply_to = None
            # ランナー経由で追加（CPUの反応・沈黙判定の基準時刻も更新される）
            # ゲーム内の席IDは中立名なので、接続名→中立席名に変換して渡す
            seat = room.seat_of.get(player_name, player_name)
            await room.runner.submit_human_statement(
                seat, text, intent=intent, target=target,
                result=result, basis=basis, reply_to=reply_to,
            )

    elif mtype == "vote":
        player = room.human_players.get(player_name)
        if player:
            await player.vote_queue.put(msg.get("target"))

    elif mtype == "ai_guess":
        # 対人戦：ゲーム後に人間が各席を人間/AI判定した結果を収集する
        seat = room.seat_of.get(player_name)
        if seat and room.pending is not None:
            guesses = msg.get("guesses", {})
            if isinstance(guesses, dict):
                room.ai_guesses[seat] = guesses
            # 全ての人間が提出したら確定（記録＋開示）
            if len(room.ai_guesses) >= len(room.conn_of_seat):
                await _finalize_game(room)

    elif mtype == "finish_guess":
        # ホストが未提出者を待たずに確定させる
        if player_name == room.host and room.pending is not None:
            await _finalize_game(room)


def _release_disconnected_player(room: "Room", player_name: str):
    """ゲーム中に切断された人間の待機フェーズ（夜・投票）を止めないよう、
    デフォルト行動をキューに投入して進行を継続させる。"""
    player = room.human_players.get(player_name)
    if not player:
        return
    seat = room.seat_of.get(player_name, player_name)   # 中立席名に変換
    others = [p for p in (room.runner.state.player_ids if room.runner else [])
              if p != seat]
    # 夜行動＝なし、投票＝ランダムな他プレイヤー（未行動なら消費され、行動済みなら無害）
    try:
        player.night_queue.put_nowait({"action": "none"})
    except Exception:
        pass
    try:
        player.vote_queue.put_nowait(random.choice(others) if others else player_name)
    except Exception:
        pass


# ── ゲーム実行 ──────────────────────────────────────────────────────────────

async def _run_game(room: Room):
    room.started = True
    await room.broadcast({"type": "game_starting"})
    await asyncio.sleep(1)

    human_ids = room.player_list()
    ai_slots = max(0, 5 - len(human_ids))

    # 実験モード判定：ホスト名が参加者ID（割当表にあり、未実施の目標が残る）なら自動設定。
    # オートレジストが有効なら、未登録の S+数字 ID もこの時点で参加者化する。
    room._exp = None
    exp_pid = (room.host if (not room.practice and _ensure_participant(room.host)) else None)
    exp_obj = _next_objective(exp_pid) if exp_pid else None
    llm_objective = "hide"          # 通常対人戦の既定（従来動作）
    llm_model = room.llm_model

    if exp_pid and not exp_obj:
        # 参加者だが3ゲーム実施済み → 開始せず終了を通知
        await room.broadcast({"type": "system",
                              "message": "全3ゲーム実施済みです。ご協力ありがとうございました。"})
        room.started = False
        await _broadcast_postgame_lobby(room)
        return

    if exp_pid and exp_obj:
        # 実験モード：全AI席を opus-4.5 × style_nonudge × 割当目標に固定
        if not os.environ.get("OPENROUTER_API_KEY"):
            await room.broadcast({"type": "system",
                                  "message": "OPENROUTER_API_KEY が未設定のため実験モードを開始できません。"})
            room.started = False
            await _broadcast_postgame_lobby(room)
            return
        llm_n = ai_slots
        llm_model = _EXP_MODEL
        llm_objective = exp_obj
        room._exp = {"pid": exp_pid, "objective": exp_obj}
    elif room.practice:
        # 練習モード：LLMを一切使わず全AI席をルールベースCPにする（課金なし）
        llm_n = 0
    else:
        # 通常モード：AI席を LLM と ルールベースCP に振り分ける
        llm_n = min(room.llm_count, ai_slots)
        if llm_n > 0 and not os.environ.get("OPENROUTER_API_KEY"):
            await room.broadcast({
                "type": "system",
                "message": "OPENROUTER_API_KEY が未設定のため、LLMをCPUに置き換えました。",
            })
            llm_n = 0

    # 検出実験の妥当性のため、全席を均一の中立名にする（人間/AIを名前で見分けられないように）。
    # 内部ロスターを席種別で作り、席順もシャッフルしてから中立名をランダム付与する。
    roster: list[tuple[str, str | None]] = []
    for conn in human_ids:
        roster.append(("human", conn))
    for _ in range(llm_n):
        roster.append(("llm", None))
    for _ in range(ai_slots - llm_n):
        roster.append(("cpu", None))
    roster = roster[:5]
    random.shuffle(roster)
    neutral_names = random.sample(_NEUTRAL_POOL, len(roster))
    all_ids = neutral_names

    players = []
    room.human_players = {}
    room.seat_of = {}
    room.conn_of_seat = {}
    for seat, (typ, conn) in zip(neutral_names, roster):
        if typ == "human":
            p = HumanWSPlayer(seat)
            room.human_players[conn] = p          # 接続名で引けるよう接続名をキーにする
            room.seat_of[conn] = seat
            room.conn_of_seat[seat] = conn
        elif typ == "llm":
            # 推奨構成：話し方のみ(style_nonudge) + 目標(既定hide／実験モードは割当目標)
            p = AsyncLLMPlayer(seat, model=llm_model,
                               style_only=True, drop_co_nudge=True,
                               objective=llm_objective, cond="style_nonudge")
        else:
            p = RuleBasedCP(seat)
        players.append(p)

    state = GameState(player_ids=all_ids)
    # プレイヤー全員が村人陣営になるケースを排除（人狼が墓地に2枚入った場合）
    for _ in range(100):
        state.setup(ROLE_LIST)
        if any(r == Role.WEREWOLF for r in state.role_map.values()):
            break
    else:
        # 理論上あり得ないが念のため
        await room.broadcast({"type": "system", "message": "役職配布に失敗しました。もう一度お試しください。"})
        room.started = False
        room.human_players = {}
        room.seat_of = {}
        room.conn_of_seat = {}
        await _broadcast_postgame_lobby(room)
        return

    # 各人間に、自分の役職と自分の中立席名（you）を private で伝える
    for conn, seat in room.seat_of.items():
        await room.send_private(conn, {
            "type": "role_assigned",
            "role": state.original_role_map[seat].value,
            "all_players": all_ids,
            "you": seat,
        })

    runner = AsyncGameRunner(
        state=state,
        players=players,
        broadcast=room.broadcast,
        send_private=room.send_private,
        llm_timing=LLM_BID_TIMING,
    )
    room.runner = runner
    # ゲームが走り出した＝ここから _active_exp_count に乗るので、開始予約は解除する
    # （進行中カウントへ引き継ぐ。pid 単位の重複排除があるので隙間は生じない）。
    if room._exp:
        _EXP_RESERVED.pop(room._exp["pid"], None)
    result = await runner.run()
    room.runner = None
    room.started = False

    # 役職は公開するが「人間/AIの別」はまだ伏せる（検出判定を汚さないため）
    await room.broadcast({
        "type": "game_over",
        "winner": result["winner"],
        "executed": result.get("executed", []),
        "roles": {pid: state.role_map[pid].value for pid in all_ids},
        "original_roles": {pid: state.original_role_map[pid].value for pid in all_ids},
        "votes": state.votes,
    })

    if room.practice:
        # 練習モード：記録も進捗もAI当ても無し。全席の正体をすぐ開示して終了。
        type_map = {p.player_id: player_type(p) for p in players}
        await room.broadcast({
            "type": "ai_reveal",
            "types": type_map,
            "practice": True,
        })
        room.seat_of = {}
        room.conn_of_seat = {}
        room.human_players = {}
        await _broadcast_postgame_lobby(room)
        return

    # 記録を保留し、人間プレイヤーに「AI当て」判定を要求する
    room.pending = {
        "state": state,
        "result": result,
        "players": {p.player_id: p for p in players},
    }
    room.ai_guesses = {}
    # 実験モードでは対戦相手が全員LLM確定なので、試合後の「AI当て」(ai_guess)は行わず
    # そのまま確定する（自分の相手の判定は不要。メインの他試合判定は別途 /exp で行う）。
    exp_mode = getattr(room, "_exp", None) is not None
    if room.conn_of_seat and not exp_mode:  # 人間がいて、AI当てを行うモード
        for conn, seat in room.seat_of.items():
            others = [s for s in all_ids if s != seat]
            await room.send_private(conn, {"type": "ai_guess_request", "seats": others})
    else:  # 実験モード（AI当て不要）／人間不在（観戦のみ等）→ そのまま確定
        await _finalize_game(room)


async def _finalize_game(room: "Room"):
    """AI当て判定の収集後にゲームを記録し、真の種別を開示してロビーに戻す。"""
    pend = room.pending
    if not pend:
        return
    extra = [
        {"type": "ai_guess", "guesser": seat, "guesser_type": "human", "guesses": guesses}
        for seat, guesses in room.ai_guesses.items()
    ]
    # 実験モードのメタ情報（参加者ID・目標・ゲーム番号）
    exp = getattr(room, "_exp", None)
    extra_meta = None
    if exp:
        done = _load_progress().get(exp["pid"], [])
        extra_meta = {"experiment": True, "participant_id": exp["pid"],
                      "objective": exp["objective"], "game_index": len(done) + 1}
    saved = False
    try:
        rec = GameRecorder(output_dir="data/human_exp")
        rec.save(pend["state"], pend["result"], pend["players"],
                 extra_records=extra, extra_meta=extra_meta)
        saved = True
    except Exception as e:
        print(f"[human_exp] 記録に失敗: {type(e).__name__}: {e}")
    # フォールバック混入なら実験として無効：進捗を進めず、同じ目標を再提供する
    fb = _count_llm_fallbacks(pend["state"], pend["players"]) if exp else 0
    # 実験の進捗を更新（保存成功 かつ フォールバック無しのときのみ・1ゲーム1回）
    if exp and saved and fb == 0:
        prog = _load_progress()
        prog.setdefault(exp["pid"], []).append(exp["objective"])
        _save_progress(prog)
        room._exp = None
    elif exp and fb > 0:
        # 記録は残す（監査用）が進捗は進めない。学生には目標を伏せたまま再プレイを促す。
        await room.broadcast({
            "type": "system",
            "message": "通信が不安定で一部のAIが応答できませんでした。"
                       "この試合は無効です。お手数ですが、もう一度プレイしてください。",
        })
    # 真の種別（human/llm/cpu）を開示。クライアント側で各自の正解率を表示する。
    # 実験モードでは観戦者に正体を漏らさない（ライブ観戦してもブラインド維持）ため、
    # プレイした本人（人間席）にだけ送る。通常モードは従来どおり全体に開示。
    types = {pid: player_type(p) for pid, p in pend["players"].items()}
    reveal = {"type": "ai_reveal", "types": types}
    if exp:
        for conn in list(room.seat_of.keys()):
            await room.send_private(conn, reveal)
    else:
        await room.broadcast(reveal)

    room.pending = None
    room.ai_guesses = {}
    room.seat_of = {}
    room.conn_of_seat = {}
    room.human_players = {}
    await _broadcast_postgame_lobby(room)


if __name__ == "__main__":
    import uvicorn
    import socket
    host_ip = socket.gethostbyname(socket.gethostname())
    print(f"\n同じ Wi-Fi 内の端末は http://{host_ip}:8000 でアクセスできます\n")
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False)
