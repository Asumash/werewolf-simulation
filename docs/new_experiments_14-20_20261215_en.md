# Werewolf LLM Study: New Experiments (Exp. 14–20)

Prepared: 2026-12-15. Source: `RESULTS.md` §11 (Exp. 14), §12 (Exp. 15–18), §13 (Exp. 19), and §14 (Exp. 20). English translation of `docs/new_experiments_14-20_20261215.md`.

- The games were played in Japanese. "chars" means Japanese characters (full-width and half-width each count as one).
- For the overview of all experiments, including Exp. 1–13, see `docs/research_summary_20261215_en.md`.
- Roles: Werewolf, Seer, Robber, Villager. "CO" (coming out) means publicly claiming one's role.

---

## 1. Human detection experiment (Exp. 14, 2026-12-09)

Details are in `data/analysis_20261209/README_analysis.md` (not in the repository) and the 12/9 report PDF. Only the figures used in the presentation are kept here.

- **Setup**: 10 participants. Each game had 1 human and 4 LLM players (opus-4.5; speaking-style instruction only, without the CO nudge; objective win/hide/both assigned per game, 10 games each), 30 games in total. The discussion was a 180-second real-time chat (speaking order by the old method, i.e., the engine's formula). The other 9 participants ranked the 5 players of each game from most to least human-like (270 rankings in total). The same 30 games were also judged by an LLM judge (opus-4.5, temperature 0.3, 9 runs each).
- **Human judges**: ranked the human first in **90.7%** of rankings (chance: 20%); mean rank 1.18. By objective: win 94.4% / hide 92.2% / both 85.6% (no significant difference).
- **LLM judge**: **63.3%** (the same answer in all 9 runs). Games in which the majority vote identified the human: human judges 28/30, LLM judge 19/30 (McNemar p≈0.004).
- **The cue was length**: human messages averaged 11.2 chars (58% were 10 chars or fewer); LLM messages averaged 29.8 chars (0% were 10 chars or fewer). The rule "the player with the shortest mean message is the human" is correct in 30/30 games. The only participant who was hard to detect (51.9%) averaged 23.7 chars, close to the LLM length.

---

## 2. Exp. 15–18 (2026-12-12 to 12-13): measuring human-likeness with human judgments and controlling length directly

These experiments follow from the Exp. 14 finding that the LLMs were detected by length and style. Common setup:
- **Players**: 5 LLMs only (neutral names). Default: opus-4.5 with the speaking-style instruction only, without the CO nudge (style_nonudge).
- **Procedure**: From Exp. 16 on, the standard method (180-second real-time discussion; speaking order by LLM bidding, in which all players bid 0–10 at once and a weighted lottery picks the speaker; hands with no werewolf are re-dealt; `dev/batch_realtime.py`). Only Exp. 15 used the old method (`dev/batch_run.py --llm-timing`, 27 statements).
- **Human judgment** (Exp. 15–17): one judge (A) ranked the 5 players of each game from most to least human-like. The judge was told that all 5 were AI and was blind to the conditions. The judging screen showed only public information: names, statements, votes, and execution (`dev/objmix_judge.py`).
- **Test**: permutation test that shuffles the condition labels within each game.

### 2.1 Exp. 15: mixed objectives (win / hide / both in the same game)
- **Question**: In Exp. 14 the objective varied by game, so the comparison was between games. If LLMs with different objectives sit in the same game, do human judgments differ?
- **Setup**: the three objectives were placed 1:2:2 in each game (the objective with the single seat rotated every 5 games); 15 games, 25 seats per objective. An LLM judge (opus-4.5, told that all 5 were AI) also judged the same 15 games.
- **Results (judge A)**: mean rank win 3.04 / hide 3.16 / both 2.80 (chance: 3.0). No difference was significant (p=0.45–0.82). both was ranked first 8 times (expected 5.0, one-sided p=0.08). Messages were about 30 chars regardless of the objective.
- **Results (LLM judge)**: no difference by objective (p=0.56–0.89). Rank agreement with judge A averaged ρ=−0.27, and top-1 agreement was 0/15. The LLM judge tended to rate longer statements as more human-like (length–rank correlation ρ=−0.41).
- **Finding**: The objective (an abstract goal) barely changes human-likeness, even to a human. The "+20 points for hide by LLM judges" in Exp. 13a did not replicate with human judgment.

### 2.2 Exp. 16: human example statements in the prompt (opus-4.5)
- **Question**: If the LLM is shown real human statements as examples, do its length and tone move toward those of humans?
- **Setup**: 18 statements were selected from the 12/9 participants' messages (names replaced with ○○; used for research within the scope of consent; the statements are stored only in `data/human_examples/` and are not in the repository). Seats with examples were told to match the length and tone of the examples, and the numeric length instruction was removed. 2 or 3 example seats per game (alternating), all seats hide, 15 games (37 seats with examples, 38 without).
- **Results**: mean rank with examples 3.27 / without 2.74 (p=0.16). First place: with examples 3 times, without 12 times (expected 7.4; one-sided p=0.02, fewer for the example seats). The statements did not get shorter (33.6 vs 29.7 chars; 0% at 10 chars or fewer in both), and 17 statements reused wording from the examples as is.
- **Finding**: Showing examples did not change length. The model only echoed the example sentences, and human-likeness tended to go down.

### 2.3 Model check and Exp. 16b: the same comparison with opus-5.5
- **Model check**: On the same 20 scenes, the lengths of opus-4.5 and opus-5.5 replies to the example prompt were compared: 4.5 averaged 32.3 chars and 5.5 averaged 31.9 chars, with no difference (sign test on the 18 scenes both answered, p=1.0).
- **Exp. 16b**: the same design as Exp. 16 with opus-5.5, 15 games. Mean rank with examples 3.03 / without 2.97 (p=0.94). First place: with examples 10 times, without 5 times. Lengths were 34.4 / 35.7 chars, 0% at 10 chars or fewer. Combined with Exp. 16 (30 games), the difference was not significant (+0.29, p=0.27).
- **Refusals**: opus-5.5 refused to generate some statements (`finish_reason=content_filter`): 6/60 (10%) in the 20 scenes × 3 conditions measurement. Refused statements are dropped, so each player made only 2.7 statements, far fewer than with 4.5. Because this biases the comparison, later experiments went back to 4.5.
- **Finding**: Neither a newer model nor examples change length, which stays at about 30 chars. Changing length needs a different, direct instruction.

### 2.4 Check of instructions that directly limit length (20 scenes × 5 conditions, no games)
On the same 20 scenes, four instructions were compared with the baseline (opus-4.5, one run each).

| Condition | Mean per message | Median | ≤10 chars | ≤20 chars |
|---|---|---|---|---|
| Baseline (current prompt) | 31.6 chars | 31 | 0% | 0% |
| ① Numeric (about 10 chars, max 20) | **10.4 chars** | 10 | **60%** | 100% |
| ② State that it is a text chat | 27.9 chars | 28 | 0% | 10% |
| ③ Send split into short messages | 20.8 chars (32.3 per turn in total) | 21 | 6% | 45% |
| ④ All of ①–③ | 9.7 chars | 9 | 70% | 97% |
| Reference: humans on 12/9 | about 11 chars | 9 | about 59% | — |

- **Only the numeric instruction** brought length close to that of humans. Describing the situation (②) changed nothing, and splitting (③) only made each message shorter while the total stayed the same.
- Exp. 17 adopted ① numeric (④ was almost the same as ① and would have required implementing split sending).

### 2.5 Exp. 17: numeric-length seats vs current-prompt seats (human judgment)
- **Setup**: 2 or 3 seats per game with the numeric instruction (alternating); the rest used the current prompt. All seats hide, opus-4.5, 15 games (37 numeric seats, 38 current-prompt seats).
- **Length**: numeric seats averaged 11.3 chars (median 11, 49% at 10 chars or fewer, 2 messages over 20 chars). Current-prompt seats averaged 27.2 chars.
- **Judge A**: mean rank **numeric 1.81 / current prompt 4.16 (p<0.001)**. First place went to **a numeric seat in 15/15 games**. In 14/15 games, every numeric seat ranked above every current-prompt seat. Length–rank correlation ρ=+0.77 (shorter = more human-like).
- **LLM judge (opus-4.5)**: the opposite. Mean rank numeric 3.43 / current prompt 2.58 (p=0.02). Length–rank correlation ρ=−0.28 (longer = more human-like). Top-1 agreement with judge A: 3/15.
- **Outcomes**: the werewolf team won 11/15 (Exp. 16: 6/15; Fisher p=0.14).
- **Finding**: When length matches that of humans, the LLM consistently looks human-like to a human. The LLM judge, in contrast, rates long, emotional statements as human-like and judges the opposite way to the human. This again shows that an LLM judge cannot stand in for human judgment of human-likeness.

### 2.6 Exp. 18: instructed length and win rate (4 conditions on the same deals)
- **Question**: Shorter statements look more human-like (Exp. 17). What happens to wins and to the content of the game?
- **Setup**: all 5 seats in a game received the same length instruction. Conditions: 5 / 10 / 20 chars (about N chars, at most 2N) and the current prompt. For each of 10 deals, one game per condition (deal and names fixed, `--deal-seed`), 40 games in total. All seats hide, opus-4.5. The run order of the conditions was rotated across deals. 0 errors.

| Condition | Village team wins | Village votes on a werewolf | Seer reported result | Robber reported result | Mean length (chars) | Statements per game |
|---|---|---|---|---|---|---|
| 5 chars | 4/10 (40%) | 14/36 (39%) | 7/7 | 0/9 | 6.4 | 26.7 |
| 10 chars | 4/10 (40%) | 15/36 (42%) | 7/7 | 1/9 | 10.9 | 25.9 |
| 20 chars | 4/10 (40%) | 18/36 (50%) | 7/7 | 2/9 | 19.9 | 24.5 |
| Current prompt | **7/10 (70%)** | **28/36 (78%)** | 7/7 | **4/9** | 31.5 | 23.7 |

- **The length instructions were followed**: messages over the limit were 2/267 at 5 chars and 0 at 10 and 20 chars.
- **Tests (permutation test shuffling conditions within each deal)**: correlation between instructed length and the share of village votes on a werewolf r=+0.33, **p=0.012**. Correlation between length and village wins r=+0.21, p=0.125. Current prompt vs the three short conditions p=0.079.
- **Finding**: The shorter the statements, the harder it was for the village side to find the werewolves. The win rate also tended to fall from 70% to 40% (not significant). The Seer reported results in every condition, but the Robber's result was reported less often as length decreased (4/9 → 0/9). Short statements apparently do not carry swap results or the reasons behind suspicions. This is consistent with the many werewolf wins in Exp. 17.
- **Limitations**: 10 games per condition. Four of the deals had 2 werewolves, and the deal had a large effect (two deals were werewolf wins in every condition).

### 2.7 Summary of Exp. 15–18
1. **Neither objectives, example statements, nor a model update changed length** (it stayed at about 30 chars). Human judgments showed no difference either (Exp. 15, 16, 16b).
2. **A numeric length instruction brought length to the human level (about 11 chars), and the human judge rated those seats far more human-like** (Exp. 17: first place 15/15).
3. **The LLM judge judges the opposite way to the human** (Exp. 15: ρ=−0.27; Exp. 17: rated the longer seats as more human-like).
4. **Shorter statements reduce reasoning and information sharing** (Exp. 18: share of village votes on a werewolf 78% → 39–50%; Robber results reported 4/9 → 0–2/9). There may be a trade-off between human-likeness and strength.
5. **Limitations**: the human judgments in Exp. 15–17 come from a single judge (a member of the research side who knows that length can be a cue). The second human experiment after the presentation needs to confirm this with multiple judges and with humans at the same table.

> Records (not in the repository): `data/objmix_judge/`, `data/objmix_judge_results/` (Exp. 15); `data/exp16/`, `data/exp16_results/` (Exp. 16); `data/exp16_modelcheck/`, `data/exp16b_opus55/`, `data/exp16b_results/`, `data/exp16b_refusal/` (Exp. 16b); `data/exp17_lencheck/` (2.4); `data/exp17/`, `data/exp17_results/` (Exp. 17); `data/exp18_preview/`, `data/exp18/` (Exp. 18, `summary.txt`).

---

## 3. Exp. 19 (2026-12-15): is the LLM pulled by the others' length?

- **Question**: when the other players at the table speak briefly, does the LLM's statement get shorter too (is it pulled by the others' length or tone)? In Exp. 14 the LLMs stayed at about 30 chars even at a table with a human (~11 chars). In Exp. 17, the current-prompt seats sitting with numeric seats averaged 27.2 chars, slightly shorter than in the all-current-prompt games (31.5 chars in Exp. 18). Those, however, were comparisons across separate experiments, confounded by the deals and other factors.
- **Setup**: the same 10 deals as Exp. 18 (`--deal-seed 1000+g`; same names and roles). Each game had four seats with the numeric instruction (about 10 chars, at most 20; the same wording as the 10-char condition of Exp. 18) and one seat with the current prompt (style_nonudge, guidance 15–50 chars). The current-prompt seat was random per game. All seats hide, opus-4.5, 10 games, 0 errors.
- **Comparison**: the current-prompt seat was paired with the seat of **the same deal, person, and role** in the all-current-prompt games of Exp. 18 (only the others' way of speaking differs). Tests: sign test and a permutation test that flips the signs of the paired differences.

| | Mean length of the current-prompt seat |
|---|---|
| All seats on the current prompt (Exp. 18) | 32.6 chars (median 32.5) |
| The other 4 seats on the numeric instruction (Exp. 19) | **23.7 chars** (median 24) |
| Reference: the surrounding numeric seats | 10.9 chars (the same persons in the 10-char condition of Exp. 18: 11.5) |

- **Length**: **shorter in all 10 pairs**. Mean −9.6 chars (sign test p=0.002, permutation test p=0.003). Still about 24 chars, far from the others' ~11, only moving toward the lower end of the guidance (15–50 chars). The surrounding numeric seats did not get longer.
- **Tone** (42 statements of the current-prompt seat; Exp. 19 / Exp. 18): polite *desu/masu* 0% / 0%, questions 50% / 48%, "…" or "ー" 29% / 36%, ending with a period 0% / 0%, opening interjections such as "uun" or "iya" 24% / 38%. No clear change; fewer interjections may simply reflect shorter statements.
- **Finding**: the LLM is **partly pulled** by the others' length (about 30% shorter) but does not come down to their length. The more short-speaking seats, the shorter it may get (27.2 chars with 2–3 such seats in Exp. 17, 23.7 with 4 in Exp. 19; different deals, so for reference only). Even at a table with humans, the LLM's length would approach the human level only partly; matching it needs a direct numeric instruction, consistent with Exp. 17.
- **Limitations**: only 10 pairs. The two compared games differ in the flow of conversation itself, so it is unclear which property of the others' statements (length, tempo, little content) the LLM reacted to. The current-prompt seat was a Villager 5 times, Werewolf 2, Robber 2, Seer 1, with 2–8 statements per person. No human judgment.

> Records (not in the repository): `data/exp19/mix41/` (10 games), `data/exp19/summary.txt` and `data/exp19/exp19_an.py` (analysis).

---

## 4. Exp. 20 (2026-12-15): with an instruction to imitate the others, does length follow the others?

- **Question**: if the speaking-style instruction is changed to "imitate the others' way of speaking," does the number of characters follow the others' length? In Exp. 19, the current-prompt seat got about 30% shorter when the others were brief, but not down to their length.
- **Imitation instruction** (condition `style_nonudge_mimic`): from the current prompt (style_nonudge), "short" and the "15–50 chars" guidance were removed, and the seat was told: "match the length and tone of the other players' statements in [the discussion so far] (imitate how the others speak)." The bans on long explanations, overly polite language, and giving reasons every time were kept.
- **Setup**: the same 10 deals as Exp. 18–19 (`--deal-seed 1000+g`). In each deal, the imitation seat was the same person as the current-prompt seat of Exp. 19 (`--mimic-name`). Two games per deal:
  - Others numeric: the other 4 seats on the numeric instruction (about 10 chars, at most 20)
  - Others current: the other 4 seats on the current prompt
  - The order alternated by deal. All seats hide, opus-4.5, 20 games in total, 0 errors.
- **Comparison**: a 2×2 of four conditions for the same deal, person, and role:
  - Own seat: current prompt / imitation
  - Others: current prompt / numeric instruction
  - The current-prompt values come from Exp. 18 (others current) and Exp. 19 (others numeric).
  - Tests: sign test and a sign-flip permutation test on the paired differences.

| Target seat | Others current (others' mean ~30–31 chars) | Others numeric (others' mean ~11 chars) | Difference (numeric − current) |
|---|---|---|---|
| Current prompt (Exp. 18–19) | 32.6 chars (42 statements) | 23.7 chars (42) | **−9.6 chars** (shorter in 10/10 pairs, sign p=0.002, permutation p=0.003) |
| Imitation (Exp. 20) | 39.9 chars (37) | 33.5 chars (42) | **−6.2 chars** (shorter in 8/10 pairs, sign p=0.11, permutation p=0.088) |

- **Response to the others**: the imitation seat's change was not larger than the current-prompt seat's. Difference of differences +3.3 chars (the imitation seat changed less in 6/10 pairs, permutation p=0.31). With the others at ~11 chars, the imitation seat stayed at ~34.
- **Length itself**: the imitation seat was longer than the current-prompt seat under both surroundings:
  - Others current: +6.5 chars (longer in 9/10 pairs, sign p=0.021, permutation p=0.009)
  - Others numeric: +9.9 chars (longer in 9/10 pairs, sign p=0.021, permutation p=0.004)
  - Removing "short" and the "15–50 chars" guidance probably made it longer overall.
- **Within-game movement**: correlation between the mean length of the previous 3 statements by others and the target's statement length:
  - Current-prompt seat: r=+0.36 (others current), +0.31 (others numeric)
  - Imitation seat: r=+0.54 (others current), +0.15 (others numeric)
  - The imitation seat followed the others' length relatively well when they were long-ish, but hardly at all when they were brief.
- **Tone** (share of the target seat's statements; current×others current / current×others numeric / imitation×others current / imitation×others numeric):
  - Polite *desu/masu*: 0% in all
  - Questions: 48% / 50% / 46% / 38%
  - "…" or "ー": 36% / 29% / 59% / 29%
  - 10 chars or fewer: 0% / 0% / 0% / 2.4%
  - Reading the logs, the imitation seat used the same casual tone as the others (sentence-final "〜", "yo ne", "kana"). But among players speaking about 10 chars, it often stated its reasoning alone in 30–50 chars.
- **Finding**: told to "match the others," the LLM mainly matched **tone**. It did not cut the content of its reasoning to match **length**. When the others were brief, it got no shorter than with the current prompt. To limit length, a numeric instruction (Exp. 17–18) works far more clearly than imitation. The conclusion of Exp. 19 (only partly pulled by the others) did not change even with an explicit instruction to imitate.
- **Limitations**:
  - 10 deals with one game each; low statistical power.
  - The current-prompt values come from separate experiments (18, 19). Deal, person, and role were matched, but the runs were at different times.
  - The imitation instruction also removed the length guidance, so the effect of imitation cannot be separated from that of having no guidance.
  - The imitation seat had fewer statements (37) in the others-current condition.
  - No human judgment.

> Records (not in the repository): `data/exp20/short/` and `data/exp20/normal/` (10 games each), `data/exp20/summary.txt` and `data/exp20/exp20_an.py` (analysis). Code: `prompts/templates.py` (`mimic` in length_modes), `dev/batch_realtime.py` (`--mimic-name`).

---

## 5. Summary of Exp. 14–20

1. **Humans spot LLMs by length** (Exp. 14: human judges 90.7%; humans ~11 chars vs LLMs ~30; length alone gives 30/30).
2. **Objectives, example statements, and a model update did not change length, and made no difference in human judgment** (Exp. 15, 16, 16b).
3. **A numeric length instruction brings the LLM to human length (~11 chars) and makes it overwhelmingly human-like in human judgment** (Exp. 17: first place 15/15). The LLM judge judged the opposite way (Exp. 15, 17).
4. **Shorter statements reduce reasoning and information sharing** (Exp. 18: vote accuracy 78% → 39–50%). There may be a trade-off between human-likeness and strength.
5. **The LLM is only partly pulled by the others' length** (Exp. 19: 32.6 → 23.7 chars even with the others at ~11). **Told to imitate the others, it matches tone, not length** (Exp. 20: 33.5 chars with the others at ~11). Sitting with humans or being told to imitate does not bring it to human length; a numeric instruction is needed.
6. **Limitations**: the human judgments come from a single judge (Exp. 15–17). Exp. 19–20 had no human judgment and only 10 pairs each. The second human experiment after the presentation (numeric-instruction LLMs at the same table as humans, several judges) is needed to confirm.
