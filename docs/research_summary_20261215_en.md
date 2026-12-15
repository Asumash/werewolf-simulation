# Werewolf LLM Study: Summary of All Experiments and Outline of the Research (Draft)

Prepared: 2026-12-15. Scope: Exp. 1–20, the log audit, and the prompt trial (June–December 2026). English translation of `docs/research_summary_20261215.md`.

- Sources of the figures: `RESULTS.md` (§3–§14), the experiment PDFs (Exp. 1–13), the 12/10 overview PDF (`werewolf_llm_experiments_overview.pdf`), and the analysis of the 12/9 human experiment (`data/analysis_20261209/`).
- Experiment numbers follow the existing PDFs. Exp. 15–18 were run on 12/12–13 and Exp. 19–20 on 12/15 (details in `RESULTS.md` §12–§14 and `docs/new_experiments_14-20_20261215_en.md`).
- Part 1 (sections 1–4) organizes all experiments. Part 2 (sections 5–8) is a **draft** of the research outline and the presentation.
- The games were played in Japanese. "chars" means Japanese characters. Roles: Werewolf, Seer, Robber, Villager. "CO" (coming out) means publicly claiming one's role. "CPU" is the rule-based computer player.

---

# Part 1: All experiments

## 1. Overview of the research

The platform is One Night Werewolf (5 players; 5 of 8 cards — 2 Werewolves, Seer, Robber, 3 Villagers — are dealt and the remaining 2 go to the center; one night, then one discussion and one vote decide the game). The research has followed two axes:

- **Strength**: How well can an LLM win? What changes its win rate?
- **Human-likeness**: Can an LLM pass as human? What changes its human-likeness? How should human-likeness be measured?

By period, the work falls into four stages.

| Stage | Period | Experiments | Main question |
|---|---|---|---|
| A Foundation | Jun–Oct | 1, 2, 3 | Build baselines. Fix the weaknesses of a small LLM. Can an LLM judge tell humans apart? |
| B Strength | Nov | 4–9, 12 | Do the model or the prompt change the win rate? |
| C Human-likeness (rated by LLM judges) | Nov | 10, 11, 13a, 13b | What determines human-likeness (as rated by LLM judges)? |
| D Checking with real humans | Dec | 14–20 | How does it look to humans? What happens when length is changed directly? Is the LLM pulled by the others' length? |

## 2. List of all experiments

| No | Date | Question | Scale | Main result |
|---|---|---|---|---|
| 1 | Jun–Sep | Baseline of the rule-based CPU | CPU vs CPU | Village team win rate about 37%. Outcomes are decided by voting dynamics |
| 2 | 9/25 | Can prompts fix the weaknesses of gpt-4o-mini? | 14–35 games each | CO rate 0→100%, as Werewolf 0→22%, overall 25→48.6% |
| 3 | 10/18 | Can an LLM judge tell human / CPU / LLM apart? | 11 games, 55 players | Up to 61.8% for 3 classes; up to 96.4% for human vs AI |
| 4 | 11/7 | Strength by model (vs CPU) | 5 models × 30 games | Only gpt-4o (53.3%) beat the CPU |
| 5 | 11/7 | With instructions / rules only / asymmetric | 150 games each | "Rules only" looked best, but it was noise |
| 6 | 11/7 | Do LLMs understand the rules? | 19 questions | 89.5–100%. Weakness is not caused by rule understanding |
| 7 | 11/7 | LLM vs LLM, 5 models at one table | 100 games | opus first at 50%, gpt-4o last (reversed from vs CPU) |
| 8 | 11/11 | Do past game logs in the context make it stronger? | 100 + 50 games | +7 pt / −7.5 pt with opposite signs. No effect |
| 9 | 11/13 | With vs without instructions (LLM vs LLM) | 100 games each | +1.8 pt (p=0.57). Same win rate, very different style |
| 10 | 11/13 | Bidding for speaking turns + 2×2 instructions | 10–20 games each | Length is set by the speaking-style instruction (35 vs over 200 chars) |
| 11 | 11/17–20 | 5 conditions at one table + judge dependence + 4 models | 50 + 30 games each | Human-likeness ratings depend on judge ≫ model ≫ condition |
| 12 | 11/19 | Past logs × 5 conditions (with explicit instructions) | 20 games each | Win rate difference +3 pt (not significant) |
| 13a | 11/29 | Do objectives (win / hide / both) change human-likeness? | over 50 games per base | hide +20 pt on the neutral base (LLM judges); vanishes on the instructed base |
| 13b | 11/29 | Recommended configuration combining the effective elements | 30 games | Mean of 3 LLM judges 62%. No further gain |
| Audit | 12/2 | Consistency check of the logs | all 7,621 games | Fixed a bug that fired the Seer's night action twice. No effect on outcomes |
| Trial | 12/7 | Revised speaking-style instruction | 15 games | 25–29 chars on average. Did not reach humans (about 11 chars) |
| 14 | 12/9 | Human detection experiment (1 human + 4 LLMs) | 30 games, 270 rankings | Human judges 90.7%, LLM judge 63.3%. Length alone identifies the human in 30/30 |
| 15 | 12/12 | Objectives mixed in the same game, judged by a human | 15 games | No difference by objective. LLM judge and human ranks disagree (ρ=−0.27) |
| 16 | 12/12 | Human example statements in the prompt (4.5) | 15 games | Length unchanged (33.6 chars). Human-likeness tended to go down |
| 16b | 12/12 | The same comparison with opus-5.5 | 15 games | No difference (p=0.94). 5.5 refused about 10% of statements |
| 17 | 12/12 | Numeric length instruction (about 10 chars) | 20 scenes + 15 games | 11.3 chars. First in human judgment 15/15. The LLM judge judged the opposite way |
| 18 | 12/12 | Instructed length and win rate (5 / 10 / 20 chars / current) | 40 games | The shorter, the lower the vote accuracy (78%→39%, p=0.012) |
| 19 | 12/15 | Does the LLM get shorter when the others speak briefly? | 10 games | 32.6 → 23.7 chars (shorter in 10/10 pairs, p=0.002), still far from the others' ~11 |
| 20 | 12/15 | With an instruction to imitate the others' way of speaking, does length follow the others? | 20 games | Tone follows, length does not (33.5 chars next to ~11-char players). Change −6.2 chars, no larger than with the current prompt (−9.6) |

## 3. Purpose, results, and findings of each experiment

### Stage A: Foundation

**Exp. 1 Baseline of the rule-based CPU**
- Purpose: know the strength and tendencies of the CPU used as the baseline.
- Results: village team win rate about 37%; CO rate of information roles 96–100%. Changing the inference weights barely moves the win rate.
- Finding: outcomes are decided more by voting dynamics (coordination of the two Werewolves, split votes on the village side) than by the accuracy of inference.

**Exp. 2 Two-step prompt intervention for gpt-4o-mini**
- Purpose: find a small LLM's weaknesses role by role and see whether prompts can fix them.
- Results: forcing CO raised the CO rate 0→100%; instructions for playing Werewolf raised wins as Werewolf 0→22%; overall 25→48.6% (on par with the CPU).
- Finding: weaknesses can be identified with numbers. However, the number of games was small, and later large-scale experiments showed that the effect of prompts is smaller than the game-to-game variance.

**Exp. 3 Player-type classification by LLM judges**
- Purpose: can an LLM judge tell humans apart from game logs?
- Results: opus reached 96.4% for human vs AI. Human messages averaged 10.4 chars (59% were 10 chars or fewer); LLM messages averaged 32.2 chars.
- Finding: the length gap between humans and LLMs was already visible at this point (recognized only in hindsight).

### Stage B: Strength

**Exp. 4 and 7 Model comparison (vs CPU → LLM vs LLM)**
- Purpose: which model is strongest? Does the ranking change with the opponents?
- Results: vs the CPU, gpt-4o was first (53.3%); in 100 LLM-vs-LLM games it was last (32%) and opus was first (50%). Strength comes mainly from wins as Werewolf.
- Finding: the evaluation depends on the opponents. Evaluations against the CPU are not reliable.

**Exp. 5 and 9 Prompt conditions (with / without instructions)**
- Purpose: do strategy instructions raise the win rate?
- Results: at 30 games each, "rules only" looked stronger (+6.7 pt), but in 100 LLM-vs-LLM games the difference was +1.8 pt (p=0.57). The style, however, differs greatly (with instructions: short and colloquial; without: long and analytical).
- Finding: the difference seen in a small sample disappeared with more games. What wins and what looks human are different things.

**Exp. 6 Rule-understanding test**
- Results: 89.5–100% for all models. Finding: the weakness comes not from rule understanding but from tactics and how they are used.

**Exp. 8 and 12 Injecting past logs**
- Purpose: does reading logs of past games make the model stronger?
- Results: +7 pt / −7.5 pt, with an unstable sign. With explicit instructions, +3 pt (not significant). Behavior becomes slightly more active.
- Finding: raw logs do not make the model stronger.

### Stage C: Human-likeness (rated by LLM judges)

**Exp. 10 Bidding for speaking turns and 2×2 instructions**
- Purpose: which determines human-likeness, the speaking-style instruction or the strategy instruction?
- Results: length split in two by the presence of the speaking-style instruction (34–35 vs 199–217 chars). The CO rate moves with the strategy instruction. Removing the one-sentence CO nudge lowered the CO rate from 29% to 6%.
- Finding: human-likeness (length) is governed by the speaking-style instruction and information disclosure by the CO instruction; the two axes are separate.

**Exp. 11 5 conditions at one table, judge dependence, replication on 4 models**
- Purpose: do the Exp. 10 results hold within the same game and for other models? Are LLM-judge ratings reliable?
- Results: the length split replicated on all 4 models. The rate at which LLM judges answered "human" varied greatly by judge: 87% / 80% / 11%.
- Finding: human-likeness rated by LLM judges is largely determined by the choice of judge.

**Exp. 13a and 13b Objectives and the recommended configuration**
- Purpose: do objectives such as "win" or "don't get caught" change human-likeness? Does combining the effective elements raise it?
- Results: on the neutral base, hide gained +20 pt (LLM judges); on the instructed base, the effect vanished. The recommended configuration (speaking-style only + hide + bidding) averaged 62% with no further gain. The win rate did not change in any condition.
- Finding: abstract objectives are overridden by concrete speaking-style instructions. This recommended configuration became the main condition of Exp. 14.

**Audit and trial**
- Audit: an LLM checker audited 30 games and found an engine bug (the Seer's night action fired twice, 1.0% of all games), which was fixed. No effect on outcomes. Issues an LLM points out cannot be confirmed without checking against the code.
- Trial: five rewordings of the speaking-style instruction all produced 25–29 chars and did not reach the human level.

### Stage D: Checking with real humans

**Exp. 14 Human detection experiment (12/9)**
- Purpose: when humans and LLMs are mixed, can human judges and LLM judges spot the human?
- Results: human judges 90.7% (mean rank 1.18), LLM judge 63.3% (majority vote 28/30 vs 19/30, p≈0.004). Humans averaged 11.2 chars and LLMs 29.8 chars. "The shortest player is the human" is correct in 30/30.
- Finding: even the configuration rated "human-like" by LLM judges was almost always spotted by humans. The cue was length. The biggest lesson is that the standard for human-likeness had been set by LLM-vs-LLM comparisons and LLM judges.

**Exp. 15 Mixed objectives**
- Purpose: if LLMs with different objectives sit in the same game, do human judgments differ?
- Results: no difference (mean rank win 3.04 / hide 3.16 / both 2.80). LLM-judge and human ranks do not agree (ρ=−0.27, top-1 agreement 0/15).
- Finding: objectives barely change human-likeness, even to a human.

**Exp. 16 and 16b Human example statements**
- Purpose: does showing real human statements as examples bring the LLM closer to humans? What about a newer model (opus-5.5)?
- Results: length did not change (4.5: 33.6 chars, 5.5: 34.4 chars; 0% at 10 chars or fewer). Statements echoing the examples appeared. Human judgment showed no difference or a tendency to go down. opus-5.5 refused about 10% of statements.
- Finding: showing examples or updating the model does not change length.

**Exp. 17 Numeric length instruction**
- Purpose: can an instruction that directly limits length make the LLM closer to humans?
- Results: of the four instructions, only the numeric one changed length (31.6 → 10.4 chars). In 15 games, the numeric seats averaged 11.3 chars; in human judgment the mean rank was 1.81 vs 4.16 (p<0.001), first place 15/15. The LLM judge, in contrast, rated the longer seats as more human-like (p=0.02).
- Finding: when length matches that of humans, the LLM consistently looks human-like to a human. An LLM judge cannot stand in for human judgment of human-likeness.

**Exp. 18 Instructed length and win rate**
- Purpose: what happens to strength (wins and reasoning) when statements are shorter?
- Results: on the same deals, the share of village votes on a werewolf was 78% with the current prompt, 50% at 20 chars, 42% at 10 chars, and 39% at 5 chars (correlation with length p=0.012). The village team win rate went 70% → 40% (p=0.079–0.125, not significant). The Robber reported results 4/9 → 0–2/9.
- Finding: shorter statements reduce reasoning and information sharing. There may be a trade-off between human-likeness and strength.

**Exp. 19 Is the LLM pulled by the others' length?**
- Purpose: when the other players at the table speak briefly, does the LLM get shorter too? Would sitting with humans be enough to bring it to human length?
- Results: on the same deals as Exp. 18, four seats got the numeric instruction (~11 chars) and one seat the current prompt. The current-prompt seat averaged **23.7 chars**, shorter than in the all-current-prompt games (32.6) in 10/10 pairs (p=0.002). No clear change in tone.
- Finding: the LLM is **partly** pulled by the others' length (about 30% shorter) but does not come down to their length. Sitting with humans alone will not bring it to human length.

**Exp. 20 An instruction to imitate the others**
- Purpose: if the speaking-style instruction says "match the others," does length follow the others' length?
- Results: an imitation seat (the "short" and "15–50 chars" guidance removed) was placed at the same person and deal as in Exp. 19, with the others on the current prompt (~30 chars) or the numeric instruction (~11 chars); 20 games. The imitation seat went 39.9 → **33.5 chars** (−6.2, shorter in 8/10 pairs, p≈0.1), no larger than the current prompt's change (−9.6). Under both surroundings it was longer than the current prompt (+6.5 and +9.9 chars). It did follow the others' casual tone.
- Finding: told to imitate, the LLM **matches tone but does not cut its reasoning to match length**. A numeric instruction is needed to reach human length.

## 4. Overall lessons (updated from the 12/10 version)

1. **The way a prompt is written barely moves the win rate.** Instructions, past logs, and objectives all showed no significant difference (Exp. 5, 8, 9, 12, 13). **However, strongly limiting length reduces reasoning** (Exp. 18). What the model is told to think about has no effect, but how much it is allowed to say does.
2. **The evaluation depends on the opponents.** The ranking reversed between vs-CPU and LLM-vs-LLM games (Exp. 4 → 7).
3. **The key to human-likeness is length.** Humans average about 11 chars and LLMs about 30. Humans spot LLMs over 90% of the time from this gap (Exp. 14). **Only the numeric instruction** brought length to the human level; objectives, examples, a model update, rewording, the others' statements, and an instruction to imitate the others changed it not at all or only partly (Exp. 13, 15, 16, 16b, 19, 20, trial).
4. **The LLM adapts to the others only partly.** When the others are brief it gets about 30% shorter but not down to ~11 chars (Exp. 19). Told to imitate, it matches tone, not length (Exp. 20).
5. **When length matches that of humans, the LLM looks human-like to humans** (Exp. 17: first place 15/15).
6. **An LLM judge cannot stand in for human judgment of human-likeness.** Results vary by 80 pt depending on the judge (Exp. 11), and LLM judges judge the opposite way to humans (Exp. 15, 17). Human judges are far sharper (Exp. 14: 90.7% vs 63.3%).
7. **Human-likeness and strength can trade off.** Shorter statements look more human but make village votes less accurate (Exp. 17, 18).
8. **Operational lessons**: run experiments sequentially with a budget guard; check the fallback rate; verify what an LLM points out against the code; record prompt versions, deals, and participant IDs; judge blind.

---

# Part 2: Outline of the research and the presentation (draft)

## 5. Outline of the research (draft)

**Purpose (draft)**
To examine whether an LLM can play a conversation-driven game (One Night Werewolf) while passing as human. In particular: (1) how human-likeness should be measured, (2) what determines human-likeness, and (3) whether human-likeness and strength are compatible.

**Title ideas**
- "Can LLMs Pass as Human in Werewolf? Length Is the Key to Human-likeness, and Reasoning Is the Price"
- "Who Decides What Is Human-like? Human-likeness and Strength of LLMs in One Night Werewolf"

**Claims (what the presentation argues) and evidence**

| # | Claim | Supporting experiments |
|---|---|---|
| 1 | Prompt engineering barely moves the LLM's win rate | Exp. 5 → 9 (it was noise), 8, 12, 13 |
| 2 | Human-likeness measured by LLM judges is not reliable | Exp. 11 (80 pt gap by judge), 14 (63% vs 91%), 15 and 17 (opposite to humans) |
| 3 | Humans spot LLMs by length | Exp. 14 (11 vs 30 chars; length alone gives 30/30), Exp. 3 (the gap existed in October) |
| 4 | Only a numeric instruction changes length directly, and doing so makes the LLM look human | Exp. 16 and 16b (examples do not change it), 12.4 (comparison of four instructions), 19 and 20 (the others and imitation change it only partly), 17 (first place 15/15) |
| 5 | But shorter statements reduce reasoning and information sharing (trade-off) | Exp. 18 (vote accuracy 78% → 39%), 17 (werewolf wins 11/15) |

**Storyline**
1. Background: how human-like can an LLM be in a conversation game?
2. Platform: the One Night Werewolf environment (logging, batch runs, web play with humans, bidding for speaking turns).
3. Strength: prompts do not move the win rate (claim 1).
4. Human-likeness (LLM judges): the speaking-style instruction sets length; a recommended configuration was built.
5. Turning point: mixed with real humans, the LLMs were spotted 90.7% of the time; the cue was length (claims 2 and 3).
6. Fixing length: examples, objectives, the others' statements, and imitation do not bring it to human length; a numeric instruction brings it to the human level; first in human judgment 15/15 (claim 4).
7. The price: shorter statements reduce reasoning (claim 5).
8. Conclusion and next steps: measure human-likeness with humans; making strength and human-likeness compatible is the next challenge.

## 6. Choice of data for the presentation (draft)

| Treatment | Experiments | Reason |
|---|---|---|
| **Main** (one figure each) | 14, 17, 18 | Directly support the conclusions: human judgment, length, trade-off |
| **Supporting** (one figure or table) | 9 (+5), 11, 16 and 16b, 12.4 (comparison of four instructions), 19 and 20 | "Prompts do not affect the win rate," "LLM judges are unstable," "examples do not change length," "only numbers work," "the LLM adapts to the others only partly" |
| **Brief mention** (one line or a table row) | 7, 10, 13a and 13b, 15, 3 | Only what the storyline needs |
| **Appendix** | 1, 2, 4, 6, 8, 12, audit, trial | Important for the history of the work but not directly tied to the claims |

**Figures to prepare (draft)**
- Figure A: win-rate differences and confidence intervals for all experiments (reuse Figure 1 of the 12/10 overview)
- Figure B: mean characters per message (humans and each LLM condition; Figure 2 of the 12/10 overview plus Exp. 16–18)
- Figure C: Exp. 14 human judges vs LLM judge (reuse the figure from the 12/9 report)
- Figure D: rank distribution in Exp. 17 (numeric seats vs current-prompt seats; human and LLM judge)
- Figure E: Exp. 18 instructed length vs vote accuracy and win rate (line or bar chart of the 4 conditions)
- Figure F: Exp. 19–20 2×2 (own instruction × others' length), mean characters
- Table: length comparison of the four instructions (12.4)

## 7. Rough outline of the presentation (draft, 20–30 slides)

| Part | Content | Slides |
|---|---|---|
| 1 Introduction | Title, background, purpose, rules of One Night Werewolf | 3–4 |
| 2 Platform | System architecture, logging and metrics, bidding for speaking turns | 2–3 |
| 3 Strength | Model comparison (ranking reverses with the opponents), prompts do not move the win rate (Fig. A) | 2–3 |
| 4 Human-likeness (LLM judges) | Speaking-style instruction sets length, judge dependence, recommended configuration | 3–4 |
| 5 Human experiment | Design, results (Fig. C), length gap (Fig. B) | 3–4 |
| 6 Fixing length | Examples, objectives, and models do not change it; comparison of four instructions; pulled by the others? (Exp. 19–20, Fig. F); Exp. 17 (Fig. D) | 5–6 |
| 7 The price | Exp. 18 (Fig. E) | 2 |
| 8 Reflections and improvements | How the research was run (baseline, missed signs, small samples, biased judging); operations and system | 2 |
| 9 Conclusion | Lessons, limitations, next steps | 2–3 |
| Appendix | Details of individual experiments | as needed |

## 8. Open decisions and remaining tasks before the presentation

- **Only one human judge** (Exp. 15–17): state this as a limitation in the presentation. If time allows, having another person judge the Exp. 17 judging screen (`data/exp17_judge_sheet/judge_exp17.html`, no cost) would strengthen claim 4.
- **The imitation instruction in Exp. 20 also removed the length guidance**: separating the effect of imitation from that of having no guidance needs a "15–50 chars + imitate" condition.
- **The win rate in Exp. 18 is not significant**: distinguish "vote accuracy is significant" from "the win rate is a tendency." Adding 10–20 deals would settle it (about 13 minutes per deal of 4 games).
- **The second human experiment** (LLMs with the numeric instruction at the same table as humans) is left for after the presentation.
- Exp. 16 used participants' statements as examples. If the statements themselves are to appear on slides, confirm the scope of consent.
