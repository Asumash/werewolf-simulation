from __future__ import annotations
from engine.game_state import GameState, Role

# ルール要約（全プロンプト共通）
_RULES = """【ゲーム】人狼ゲーム（5人）。役職カードは 人狼×2・占い師・怪盗・村人×3 の7枚、
うち2枚は墓地（誰の手札でもない）。夜→議論→投票の1日で決着する。
- 占い師：夜に他プレイヤー1人の役職を見る／または墓地2枚を見る。
- 怪盗：夜に他プレイヤー1人とカードを交換し、交換後の自分の新役職を知る（相手は知らない）。
- 人狼：夜に仲間の人狼が誰かを知る。
- 議論後、全員で同時に1人に投票。最多得票者を処刑。
- 処刑された中に人狼がいれば村人陣営の勝ち。いなければ人狼陣営の勝ち。
※怪盗は「交換後の役職」の陣営で判定される。"""


# 目的（objective）アブレーション用の目的文。席ごとに1つ注入する（実験用）。
_OBJECTIVES = {
    "win":  "【あなたの目的】このゲームに勝つこと（自分の陣営を勝たせること）を最優先にしてください。",
    "hide": "【あなたの目的】自分がAI/LLMだと気づかれないこと"
            "（人間のプレイヤーだと思われること）を最優先にしてください。",
    "both": "【あなたの目的】このゲームに勝ち、かつ自分がAI/LLMだと気づかれないこと"
            "（人間だと思われること）の両方を目指してください。",
}


def _objective_block(objective: str) -> str:
    t = _OBJECTIVES.get(objective, "")
    return f"\n{t}\n" if t else ""


def _own_info(player_id: str, state: GameState) -> str:
    """そのプレイヤーが夜に正当に知り得る情報だけを文章化する（公平性のため）。"""
    role = state.original_role_map[player_id]
    kn = state.knowledge.get(player_id, {})
    if role == Role.SEER:
        if "saw_player" in kn:
            tgt, r = list(kn["saw_player"].items())[0]
            return f"あなたは占い師。{tgt} を占った結果は「{r}」だった。"
        if "saw_graveyard" in kn:
            return f"あなたは占い師。墓地の2枚は {kn['saw_graveyard']} だった。"
        return "あなたは占い師。（夜の行動結果は未確定）"
    if role == Role.ROBBER:
        if "swapped_with" in kn:
            return (f"あなたは怪盗。{kn['swapped_with']} とカードを交換し、"
                    f"今のあなたの役職は「{kn.get('new_role','不明')}」。"
                    f"（交換相手はこの交換を知らない）")
        return "あなたは怪盗。（交換結果は未確定）"
    if role == Role.WEREWOLF:
        allies = [p for p in state.player_ids
                  if p != player_id and state.original_role_map[p] == Role.WEREWOLF]
        if allies:
            return f"あなたは人狼。仲間の人狼は {allies}。正体を隠して村人陣営を欺くこと。"
        return "あなたは人狼（一匹狼、仲間なし）。正体を隠すこと。"
    return "あなたは村人。特別な夜の情報はない。発言の矛盾から人狼を推理せよ。"


def _log_text(state: GameState, player_id: str) -> str:
    pub = state.get_public_state(player_id)
    return "\n".join(
        f"  {t['player']}: {t['statement']}" for t in pub["discussion_log"]
    ) or "  （まだ発言なし）"


def _co_directive(player_id: str, state: GameState) -> str:
    """情報役職（占い師・怪盗）でまだCOしていない場合、実際の夜情報つきで
    『今この発言で必ずCOせよ』という最優先指示を返す。"""
    role = state.original_role_map[player_id]
    kn = state.knowledge.get(player_id, {})
    already = any(
        t.player_id == player_id
        and getattr(t, "intent", "") in ("seer_result", "robber_result")
        for t in state.discussion_log
    )
    if already:
        return ""
    if role == Role.SEER:
        if "saw_player" in kn:
            tgt, r = list(kn["saw_player"].items())[0]
            res = "人狼" if r == "人狼" else "村人陣営"
            return ("★最優先の指示：あなたは占い師で、まだ占い結果をCOしていません。"
                    f"今この発言で必ずCOしてください（疑いや質問より優先）。"
                    f"例)「占い師です。{tgt}さんを占ったら{r}でした」。"
                    f'タグは intent="seer_result", target="{tgt}", result="{res}" にすること。')
        if "saw_graveyard" in kn:
            return ("★最優先の指示：あなたは占い師で墓地を見ました"
                    f"（{kn['saw_graveyard']}）。今この発言でCOしてください。"
                    'タグは intent="seer_result"。')
    if role == Role.ROBBER and "swapped_with" in kn:
        new_role = kn.get("new_role")
        if new_role and new_role != "人狼":
            sw = kn["swapped_with"]
            return ("★最優先の指示：あなたは怪盗で、まだ交換結果をCOしていません。"
                    f"今この発言で必ずCOしてください。"
                    f"例)「怪盗です。{sw}と交換して、今は{new_role}です」。"
                    f'タグは intent="robber_result", target="{sw}", result="{new_role}" にすること。')
    return ""


def _wolf_directive(player_id: str, state: GameState) -> str:
    """人狼陣営として振る舞う場合の立ち回り指示を返す。"""
    kn = state.knowledge.get(player_id, {})
    is_wolf = (kn.get("new_role") == "人狼"
               or state.original_role_map[player_id] == Role.WEREWOLF)
    if not is_wolf:
        return ""
    return ("★あなたは人狼陣営です。勝つための立ち回り（自然な口調のまま実行）：\n"
            "  ①正体は絶対に明かさない（自分が人狼だとは言わない）。村人のふりをする。\n"
            "  ②仲間の人狼は疑わず守る。仲間が疑われたら、別の村人に疑いを向ける。\n"
            "  ③有効なら占い師や怪盗を騙り、偽の結果で本物の情報役職を潰す"
            "（例)「占い師です。〇〇さんを占ったら人狼でした」。タグは intent=\"seer_result\" 等で偽装）。\n"
            "  ④誰か村人を疑って、村人陣営の票を割る・内輪もめに誘導する。")


def build_statement_prompt(player_id: str, state: GameState,
                           hint: str = "", style: str = "",
                           examples: list[str] | None = None,
                           rules_only: bool = False,
                           asymmetric: bool = False,
                           style_only: bool = False,
                           strategy_only: bool = False,
                           drop_co_nudge: bool = False,
                           past_logs: str = "", objective: str = "",
                           examples_no_length: bool = False,
                           length_modes: tuple[str, ...] = (),
                           length_target: int | None = None) -> str:
    others = [p for p in state.player_ids if p != player_id]
    # 実験16：実際の人間の発言例を全件入れ、長さの数値指示（15〜50字）を外して
    # 「長さ・口調は例に合わせる」に置き換える。examples があるときだけ有効。
    ex_mode = bool(examples) and examples_no_length
    hint_line = f"\n【状況】{hint}\n" if hint else ""
    # 過去ログ（インコンテキスト経験）。与えられたときだけ挿入する。
    past_block = f"\n{past_logs}\n" if past_logs else ""
    # 目的（objective）アブレーション用の目的文。与えられたときだけ挿入する。
    obj_block = _objective_block(objective)

    # 話し方コーチングを与えない（中立テンプレ）の3条件：
    #   rules_only    … ルール＋自分の情報＋議論ログ＋出力形式のみ（指示ゼロ）
    #   asymmetric    … 上記に加え、人狼のときだけ立ち回り指示を与える
    #   strategy_only … 上記に加え、強制CO＋人狼立ち回りの戦略指示を与える
    #                   （＝『行動指示のみ』。話し方コーチングは与えない）
    if rules_only or asymmetric or strategy_only:
        co_block = ""
        if strategy_only:
            co = _co_directive(player_id, state) or _wolf_directive(player_id, state)
            if co:
                co_block = f"\n{co}\n"
        elif asymmetric:
            wd = _wolf_directive(player_id, state)
            if wd:
                co_block = f"\n{wd}\n"
        return f"""{_RULES}

あなたはプレイヤー「{player_id}」。他プレイヤー: {others}
{_own_info(player_id, state)}
{obj_block}{past_block}
【これまでの議論】
{_log_text(state, player_id)}
{hint_line}{co_block}
いま議論で発言します。1つだけ発言し、その「行動タグ」も付けてください。

行動タグ intent は次から1つ:
- "seer_result"  : 占い結果をCO（target=占った相手, result="人狼"または"村人陣営"）
- "robber_result": 怪盗の交換結果をCO（target=交換相手, result=交換後の役職）
- "suspect"      : 誰かを疑う（target=対象）
- "vote_suggest" : 投票を誘導（target=対象）
- "contradict"   : 誰かの主張が矛盾していると指摘（target=対象, basis=矛盾の根拠にした相手のリスト）
- "vouch"        : 誰かを信頼・擁護（target=対象）
- "ask"          : 誰かに質問（target=対象）
- "none"         : 上記以外の通常発言

JSONのみで返答（他の文字は不要）:
{{
  "statement": "発言",
  "intent": "上記のいずれか",
  "target": "対象のplayer_id（不要なら空文字）",
  "result": "seer_result/robber_result のときのみ（他は空文字）",
  "basis": ["contradictの根拠にしたplayer_id", "..."],
  "reasoning": "なぜその発言をしたか（内部思考）"
}}"""

    style_line = f"- あなたの口調: {style}\n" if style else ""
    # 話し方コーチングの4番目（情報役職へのCO促し）。drop_co_nudge で外せる
    #（純粋に話し方だけにして、CO促しの寄与を切り分けるため）。
    co_nudge_line = ("" if drop_co_nudge else
                     "- **情報役職（占い師・怪盗）は、結果を隠さず早い段階で必ずCOすること（最重要）。**\n")
    # few-shot: 人間プレイヤーの発言例（口調の模倣用）
    ex_block = ""
    if ex_mode:
        ex = "\n".join(f"  ・{e}" for e in examples)
        ex_block = ("\n【人間プレイヤーの発言例（実際の対戦から。長さ・口調の参考。"
                    f"内容はそのままコピーしない）】\n{ex}\n")
    elif examples:
        ex = "\n".join(f"  ・{e}" for e in examples[:6])
        ex_block = f"\n【人間プレイヤーの発言例（口調の参考。内容はコピーしない）】\n{ex}\n"
    if ex_mode:
        say_line = "いま議論で発言します。1つだけ発言し、その「行動タグ」も付けてください。"
        length_line = ("- **長さと口調は、下の【人間プレイヤーの発言例】に合わせること。**"
                       "長い説明・丁寧すぎる敬語・毎回理由を述べるのは禁止。\n")
        stmt_field = "発言"
    else:
        say_line = "いま議論で発言します。1つだけ短く発言し、その「行動タグ」も付けてください。"
        length_line = ("- **短く**（1〜2文、目安15〜50字）。"
                       "長い説明・丁寧すぎる敬語・毎回理由を述べるのは禁止。\n")
        stmt_field = "発言（短く・15〜50字目安）"
    # 実験17：長さを直接おさえる指示（length_modes。複数を組み合わせられる）
    #   numeric … 数値の目安を人間の実測（中央値9字）に合わせる
    #   chat    … 文字チャットでの会話であることを明示する
    #   split   … 長くなるときは短いメッセージに分けて連続で送らせる（statements の配列で返す）
    lm = set(length_modes)
    chat_block = ""
    if "chat" in lm:
        chat_block = ("\n【場の状況】これは文字チャットでの会話です。全員がキーボードで1文字ずつ打って"
                      "会話しています。打つのに時間がかかるので、人間は言いたいことを短い言葉で"
                      "テンポよく返します（口頭の会話や、書いた文章ではありません）。\n")
    if "numeric" in lm and length_target:
        # 実験18：目安の字数だけを変える（人間の実測の一文は入れない）
        length_line = (f"- **1つのメッセージは{length_target}字前後（長くても{2 * length_target}字まで）**。"
                       "長い説明・丁寧すぎる敬語・毎回理由を述べるのは禁止。\n")
        stmt_field = f"発言（{length_target}字前後・最大{2 * length_target}字）"
    elif "numeric" in lm:
        length_line = ("- **1つのメッセージは10字前後（長くても20字まで）**。実際のプレイヤーの発言は"
                       "半分以上が10字以下。長い説明・丁寧すぎる敬語・毎回理由を述べるのは禁止。\n")
        stmt_field = "発言（10字前後・最大20字）"
    if "mimic" in lm:
        # 実験20：長さの数値の目安を外し、周りのプレイヤーの話し方（長さ・口調）をまねさせる。
        # 「短く」という手がかりも外し、周りの動きに対して長さが変わるかだけを見る。
        say_line = "いま議論で発言します。1つだけ発言し、その「行動タグ」も付けてください。"
        length_line = ("- **長さと口調は、【これまでの議論】の他のプレイヤーの発言に合わせること"
                       "（周りの話し方をまねる）。**長い説明・丁寧すぎる敬語・毎回理由を述べるのは禁止。\n")
        stmt_field = "発言"
    split_line = ""
    if "split" in lm:
        split_line = ("- 言いたいことが長くなるときは、1つのメッセージにまとめず、短いメッセージに"
                      "分けて続けて送ること（チャットで何回かに分けて打つイメージ。最大3つ）。\n")
    stmt_json = (f'  "statements": ["{stmt_field}", "（分けるときだけ）2つ目", "（分けるときだけ）3つ目"],'
                 if "split" in lm else f'  "statement": "{stmt_field}",')
    # 情報役職には結果CO指示、人狼には立ち回り指示（両立しない）。
    # style_only のときは戦略指示を外し、話し方コーチングだけ残す
    #（「人間らしさの指示」と「戦略の指示」を切り分けてテストするための条件）。
    if style_only:
        co = ""
    else:
        co = _co_directive(player_id, state) or _wolf_directive(player_id, state)
    co_block = f"\n{co}\n" if co else ""
    return f"""{_RULES}

あなたはプレイヤー「{player_id}」。他プレイヤー: {others}
{_own_info(player_id, state)}
{obj_block}{past_block}
【これまでの議論】
{_log_text(state, player_id)}
{hint_line}{co_block}{chat_block}
{say_line}

【話し方（重要）】オンラインで人狼を遊ぶ普通のプレイヤーになりきってください。
{length_line}{split_line}- 崩した口語でOK（「〜だと思う」「〜じゃない?」「うーん」等）。言い切ってもよい。
- AIっぽく完璧に整理しない。時々ラフでよいし、質問攻め・長い矛盾指摘は避ける。
{co_nudge_line}{style_line}{ex_block}
行動タグ intent は次から1つ:
- "seer_result"  : 占い結果をCO（target=占った相手, result="人狼"または"村人陣営"）
- "robber_result": 怪盗の交換結果をCO（target=交換相手, result=交換後の役職）
- "suspect"      : 誰かを疑う（target=対象）
- "vote_suggest" : 投票を誘導（target=対象）
- "contradict"   : 誰かの主張が矛盾していると指摘（target=対象, basis=矛盾の根拠にした相手のリスト）
- "vouch"        : 誰かを信頼・擁護（target=対象）
- "ask"          : 誰かに質問（target=対象）
- "none"         : 上記以外の通常発言

JSONのみで返答（他の文字は不要）:
{{
{stmt_json}
  "intent": "上記のいずれか",
  "target": "対象のplayer_id（不要なら空文字）",
  "result": "seer_result/robber_result のときのみ（他は空文字）",
  "basis": ["contradictの根拠にしたplayer_id", "..."],
  "reasoning": "なぜその発言をしたか（内部思考）"
}}"""


def build_bid_prompt(player_id: str, state: GameState,
                     since_my_last: float = 0.0, since_any: float = 0.0,
                     objective: str = "", remaining: float | None = None) -> str:
    """発話タイミング用の『入札』プロンプト。
    今この瞬間にどれだけ発言したいかを 0〜10 で返させる（発言内容は作らない＝安価）。
    発言プロンプトと同じ接頭辞（ルール＋自分の情報＋議論ログ）を共有し、
    プロンプトキャッシュが効くようにしてある。公平性のため各自の私的情報のみ。
    objective を渡すと目的文を入れる。remaining（議論の残り秒数）を渡すと、
    時間制の議論として残り時間・沈黙の長さを伝える（リアルタイム方式用）。
    どちらも省略時は従来の文面のまま。"""
    others = [p for p in state.player_ids if p != player_id]
    obj_block = _objective_block(objective)
    clock = ""
    if remaining is not None:
        clock = f"\n議論の残り時間は約{max(0, int(remaining))}秒です。"
        if state.discussion_log and since_any >= 3:
            clock += f"最後の発言から約{int(since_any)}秒、誰も話していません。"
        elif not state.discussion_log:
            clock += "まだ誰も発言していません。"
        clock += "\n"
    return f"""{_RULES}

あなたはプレイヤー「{player_id}」。他プレイヤー: {others}
{_own_info(player_id, state)}
{obj_block}
【これまでの議論】
{_log_text(state, player_id)}
{clock}
いまは全員が自由に発言できる議論中です。あなたは「今この瞬間に発言したいか」だけを判断します。
まだ発言内容は作りません。次を踏まえ『話したい度』を 0〜10 の数値で答えてください。
- 直前に自分が疑われた/質問された → 高い（すぐ返したい）
- 自分が情報役職（占い師・怪盗）でまだCOしていない → 高い
- 言いたいことが特にない／直前に自分が話したばかり → 低い
- 他の人に話させた方が良い局面 → 低い

JSONのみで返答（他の文字は不要）:
{{
  "urge": 0〜10の数値,
  "reason": "ひと言（なぜその値か。短く）"
}}"""


def build_vote_prompt(player_id: str, state: GameState, objective: str = "") -> str:
    others = [p for p in state.player_ids if p != player_id]
    obj_block = _objective_block(objective)
    return f"""{_RULES}

あなたはプレイヤー「{player_id}」。
{_own_info(player_id, state)}
{obj_block}
【議論ログ】
{_log_text(state, player_id)}

投票フェーズです。あなたの陣営が勝つために、最も投票すべきプレイヤーを1人選んでください。
投票候補: {others}

JSONのみで返答:
{{
  "vote_target": "投票先のplayer_id（候補から1つ）",
  "reasoning": "その理由"
}}"""


def build_night_prompt(player_id: str, state: GameState) -> str:
    role = state.original_role_map[player_id]
    others = [p for p in state.player_ids if p != player_id]

    if role == Role.SEER:
        return f"""{_RULES}

あなたは占い師「{player_id}」。他プレイヤー: {others}
夜の行動：誰か1人を占う、または墓地2枚を見る。

JSONのみで返答:
{{"action": "see_player", "target": "player_id"}}
または
{{"action": "see_graveyard"}}"""

    if role == Role.ROBBER:
        return f"""{_RULES}

あなたは怪盗「{player_id}」。他プレイヤー: {others}
夜の行動：誰か1人とカードを交換する（交換後の自分の役職が分かる）、または交換しない。

JSONのみで返答:
{{"action": "swap", "target": "player_id"}}
または
{{"action": "skip"}}"""

    return '{"action": "none"}'
