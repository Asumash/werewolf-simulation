# -*- coding: utf-8 -*-
"""最終発表スライド案（.pptx）を作る。前回（10/27中間報告）のスライドをテンプレートにして、
背景・配色・フォント（タイトル Noto Serif JP／本文 Noto Sans JP）・下線・表の見た目をそろえる。

使い方（リポジトリのルートから）:
    python docs/slides/make_figs.py      # 図を作る
    python docs/slides/build_slides.py   # スライドを作る
出力: docs/slides/最終発表スライド案_20261215.pptx
"""
import re
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt, Emu

HERE = Path(__file__).resolve().parent
FIG = HERE / "figs"
TEMPLATE = HERE / "template_midterm.pptx"
OUT = HERE / "最終発表スライド案_20261215.pptx"

NAVY, RED, BEIGE, GRAY, LBLUE, BOXBG, BORDER, HEADTXT = (
    "1A2238", "C25B3F", "B9A98C", "3E4653", "BFD0DE", "F1F0EA", "C8C8C6", "F3F1EA")
SERIF, SANS = "Noto Serif JP", "Noto Sans JP"

prs = Presentation(str(TEMPLATE))
# 前回のスライドを全部はずし、レイアウト・テーマだけを使う
for sid in list(prs.slides._sldIdLst):
    prs.part.drop_rel(sid.rId); prs.slides._sldIdLst.remove(sid)
LAYOUT = prs.slide_layouts[1]          # 'Title and body'（背景 FBFBF8）

MAIN_TOTAL = None                       # 本編の枚数（後で決まる）
_page_boxes = []                        # (shape, 番号) 本編のページ番号を最後に書き込む


# ─────────────────────────── 文字の部品 ───────────────────────────
def font(run, size, bold=False, color=GRAY, serif=False):
    f = run.font
    f.size = Pt(size); f.bold = bold
    f.color.rgb = RGBColor.from_string(color)
    name = SERIF if serif else SANS
    f.name = name
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rPr, qn(tag))
        el.set("typeface", name)


TOKEN = re.compile(r"(\*\*.+?\*\*|!!.+?!!)")


def rich(p, text, size, color=GRAY, bold=False, serif=False):
    """**太字（紺）** と !!強調（赤茶・太字）!! の簡易記法。"""
    for part in TOKEN.split(text):
        if not part:
            continue
        r = p.add_run()
        if part.startswith("**"):
            r.text = part[2:-2]; font(r, size, True, NAVY, serif)
        elif part.startswith("!!"):
            r.text = part[2:-2]; font(r, size, True, RED, serif)
        else:
            r.text = part; font(r, size, bold, color, serif)


def bullet(p, level, char="•"):
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(Inches(0.32 + 0.42 * level)))
    pPr.set("indent", str(-Inches(0.3)))
    buClr = etree.SubElement(pPr, qn("a:buClr"))
    etree.SubElement(buClr, qn("a:srgbClr")).set("val", BEIGE)
    etree.SubElement(pPr, qn("a:buFont")).set("typeface", "Arial")
    etree.SubElement(pPr, qn("a:buChar")).set("char", char)


def no_bullet(p):
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", "0"); pPr.set("indent", "0")
    etree.SubElement(pPr, qn("a:buNone"))


def text(slide, x, y, w, h, lines, size=24, color=GRAY, align=None, anchor=MSO_ANCHOR.TOP, spacing=1.15, after=6):
    """lines: 文字列、または (文字列, {size, level(箇条書き), color, bold, align, after}) のリスト。
    level=None は箇条書きなし。文字列の先頭が '- ' なら箇条書き、'  - ' なら2段目。"""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    first = True
    for ln in lines:
        opt = {}
        if isinstance(ln, tuple):
            ln, opt = ln
        level = opt.get("level")
        if level is None and ln.startswith("  - "):
            level, ln = 1, ln[4:]
        elif level is None and ln.startswith("- "):
            level, ln = 0, ln[2:]
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.line_spacing = spacing
        p.space_after = Pt(opt.get("after", after))
        a = opt.get("align", align)
        if a:
            p.alignment = a
        sz = opt.get("size", size if level in (None, 0) else size - 3)
        rich(p, ln, sz, opt.get("color", color), opt.get("bold", False))
        if level is None:
            no_bullet(p)
        else:
            bullet(p, level, "•" if level == 0 else "–")
    return tb


# ─────────────────────────── スライドの部品 ───────────────────────────
def new_slide(label, topic, page=True):
    s = prs.slides.add_slide(LAYOUT)
    for ph in list(s.placeholders):
        ph._element.getparent().remove(ph._element)
    # タイトル（前回と同じ：小さい見出し＋大きい題、Noto Serif JP 太字・紺）
    tb = s.shapes.add_textbox(Inches(0.72), Inches(0.36), Inches(12.0), Inches(0.72))
    tf = tb.text_frame; tf.word_wrap = False
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.BOTTOM
    p = tf.paragraphs[0]
    n = len(topic)
    big = 32 if n <= 18 else (28 if n <= 22 else (25 if n <= 26 else 22))
    if label:
        r = p.add_run(); r.text = label + "　"; font(r, 20, True, NAVY, serif=True)
    r = p.add_run(); r.text = topic; font(r, big, True, NAVY, serif=True)
    # 下線（薄い水色・4.5pt）
    ln = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(0.65), Inches(1.12), Inches(12.68), Inches(1.12))
    ln.line.color.rgb = RGBColor.from_string(LBLUE); ln.line.width = Pt(4.5)
    if page:
        pb = s.shapes.add_textbox(Inches(11.55), Inches(6.98), Inches(1.5), Inches(0.4))
        _page_boxes.append((pb, len(prs.slides)))
    return s


def table(slide, rows, x, y, w, col_w=None, size=17, row_h=0.46, aligns=None, bold_first_col=False):
    nr, nc = len(rows), len(rows[0])
    gf = slide.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(w), Inches(row_h * nr))
    tbl = gf.table
    tblPr = tbl._tbl.tblPr
    tblPr.set("firstRow", "0"); tblPr.set("bandRow", "0")
    for el in tblPr.findall(qn("a:tableStyleId")):
        tblPr.remove(el)
    if col_w:
        tot = sum(col_w)
        for i, cw in enumerate(col_w):
            tbl.columns[i].width = Inches(w * cw / tot)
    for ri in range(nr):
        tbl.rows[ri].height = Inches(row_h)
        for ci in range(nc):
            cell = tbl.cell(ri, ci)
            head = ri == 0
            if head:
                cell.fill.solid(); cell.fill.fore_color.rgb = RGBColor.from_string(NAVY)
            else:
                cell.fill.background()
            tcPr = cell._tc.get_or_add_tcPr()
            for i, side in enumerate(("a:lnL", "a:lnR", "a:lnT", "a:lnB")):
                lnx = etree.Element(qn(side), w="12700", cap="flat", cmpd="sng", algn="ctr")
                sf = etree.SubElement(lnx, qn("a:solidFill"))
                etree.SubElement(sf, qn("a:srgbClr")).set("val", NAVY if head else BORDER)
                tcPr.insert(i, lnx)
            cell.margin_left = cell.margin_right = Inches(0.12)
            cell.margin_top = cell.margin_bottom = Inches(0.04)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame; tf.word_wrap = True
            p = tf.paragraphs[0]
            a = (aligns[ci] if aligns else (PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.CENTER))
            p.alignment = a
            val = str(rows[ri][ci])
            if head:
                rich(p, val, size, HEADTXT, True)
            else:
                rich(p, val, size, GRAY, bold_first_col and ci == 0)
    return gf


def box(slide, x, y, w, h, lines, size=22, color=NAVY):
    """前回付録の囲み（生成り色の面＋左の金茶の帯）。"""
    bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    bg.fill.solid(); bg.fill.fore_color.rgb = RGBColor.from_string(BOXBG); bg.line.fill.background(); bg.shadow.inherit = False
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(0.09), Inches(h))
    bar.fill.solid(); bar.fill.fore_color.rgb = RGBColor.from_string(BEIGE); bar.line.fill.background(); bar.shadow.inherit = False
    text(slide, x + 0.3, y + 0.12, w - 0.45, h - 0.2, lines, size=size, color=color, anchor=MSO_ANCHOR.MIDDLE)


def pill(slide, x, y, w, h, label, fill=NAVY, color="FFFFFF", size=16, bold=True):
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid(); sh.fill.fore_color.rgb = RGBColor.from_string(fill); sh.line.fill.background(); sh.shadow.inherit = False
    tf = sh.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.08); tf.margin_top = tf.margin_bottom = Inches(0.03)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    lines = label.split("\n")
    for i, l in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.CENTER
        rich(p, l, size if i == 0 else size - 3, color, bold if i == 0 else False)
    return sh


def arrow(slide, x, y, w, h, fill=BEIGE):
    sh = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid(); sh.fill.fore_color.rgb = RGBColor.from_string(fill); sh.line.fill.background(); sh.shadow.inherit = False


def pic(slide, name, x, y, w=None, h=None):
    return slide.shapes.add_picture(str(FIG / name), Inches(x), Inches(y),
                                    Inches(w) if w else None, Inches(h) if h else None)


def note(slide, s):
    tf = slide.notes_slide.notes_text_frame
    if tf is not None:            # テンプレートのノートに本文枠がない場合は書かない
        tf.text = s


C = PP_ALIGN.CENTER

# ═══════════════════════════ 本編 ═══════════════════════════
# 1 表紙
s = prs.slides.add_slide(prs.slide_layouts[1])
for ph in list(s.placeholders):
    ph._element.getparent().remove(ph._element)
text(s, 0.4, 1.75, 12.5, 2.0, [("人狼ゲームを用いた", {"align": C}), ("「強さ」と「人間らしさ」の同時評価", {"align": C})],
     size=44, color=NAVY)
for p in s.shapes[-1].text_frame.paragraphs:
    for r in p.runs:
        font(r, 44, True, NAVY, serif=True)
ln = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(0.65), Inches(3.96), Inches(12.68), Inches(3.96))
ln.line.color.rgb = RGBColor.from_string(LBLUE); ln.line.width = Pt(4.5)
text(s, 0.4, 4.25, 12.5, 0.6, [("― 人間らしさの鍵は「長さ」、その代償は「推理」―", {"align": C})], size=24, color=GRAY)
t = text(s, 0.4, 5.15, 12.5, 0.6, [("B4 松村明日麻", {"align": C})], size=24)
for r in t.text_frame.paragraphs[0].runs:
    font(r, 24, True, NAVY, serif=True)
note(s, "最終発表（研究室内）。前回の中間報告と同じタイトルで、今回の結論を副題にした。")

# 2 目次
s = new_slide("", "目次")
text(s, 0.9, 1.6, 11.5, 5.3, ["- 前回からの進展と今日の結論", "- 背景と研究目的・既存研究", "- 実験環境",
                             "- 強さの軸：プロンプトで勝率は変わるか", "- 人間らしさの軸：LLM judge で測った段階",
                             "- 対人実験：本物の人間で確かめる", "- 長さを直す、そしてその代償", "- 反省と改良点",
                             "- まとめと今後の課題"], size=26, after=8)

# 3 前回からの進展と今日の結論
s = new_slide("導入", "前回（10/27）からの進展と今日の結論")
text(s, 0.75, 1.45, 12.0, 1.6, ["**前回まで**：プロンプトでLLMの弱点を直せた（総合勝率 25%→48.6%）。",
                                "　　　　　　LLM審判は、人間とAIをほぼ完璧に見分けた。"], size=22)
box(s, 0.75, 3.0, 11.9, 3.6, [
    "**今日の結論**",
    "① LLM審判ではなく本物の人間で測ると、LLMは人間に紛れられなかった（人間を!!90.7%!!で特定）。",
    "② 決め手は**発言の長さ**。字数を数値で指示すると、人間の判定で!!15試合すべて1位!!になった。",
    "③ ただし短くすると推理が落ちる。投票が人狼に入る割合 !!78%→39%!!。",
], size=21)
note(s, "結論を先に言う。以降はこの3点がどう出てきたかを順に説明する。")

# 4 研究目的
s = new_slide("研究目的", "「強さ」と「人間らしさ」を同時に評価する")
text(s, 0.75, 1.45, 12.0, 1.0, ["人間・CPU・LLM が混在するリアルタイムのワンナイト人狼で、2つの目標をどこまで達成でき、どう測れるかを問う。"], size=22)
table(s, [["", "強さ", "人間らしさ"],
          ["中身", "ゲーム上の役割を達成できるか", "AIであることを隠し通せるか"],
          ["測るもの", "勝率・投票の正解率・CO率", "人間の判定／LLM審判の判定"],
          ["求められる性質", "緻密さ・一貫性", "不完全さ（短い・直感・無駄話）"]],
      0.75, 2.75, 11.8, col_w=[2.2, 4.8, 4.8], size=19, row_h=0.62)
text(s, 0.75, 5.55, 12.0, 1.3, ["**今回の問い**　(1) 人間らしさは何で測るべきか　(2) 何が人間らしさを決めるか",
                                "　　　　　　(3) 人間らしさと強さは両立するか"], size=21)

# 5 既存研究と本研究の位置づけ
s = new_slide("既存研究", "本研究の位置づけ")
table(s, [["研究", "対戦の形", "人間との対戦", "人間らしさの評価"],
          ["Xu et al. 2023 [1]", "LLM同士・ターン制", "なし", "なし"],
          ["Werewolf Arena 2024 [2]", "LLM同士・発話権の入札", "なし", "なし"],
          ["MaKTO 2025 [3]", "ターン制・学習あり", "あり", "人間かAIかの判定（検出率48.9%）"],
          ["**本研究**", "**リアルタイム（180秒）・入札**", "**あり（人間1＋LLM4）**", "**人間の判定とLLM審判を比較**"]],
      0.75, 1.6, 11.8, col_w=[3.0, 3.2, 2.2, 3.8], size=17, row_h=0.62)
text(s, 0.75, 5.1, 12.0, 1.6, ["- プロンプトだけ（学習なし）で、リアルタイムの会話でどこまで人間に紛れられるか",
                               "- 人間らしさを「誰が」測るか（人間かLLMか）も比べる"], size=20)

# 6 ワンナイト人狼と実験環境
s = new_slide("実験環境", "ワンナイト人狼と対戦システム")
text(s, 0.75, 1.45, 6.3, 5.4, [
    "**ルール**",
    "- 5人。人狼2・占い師・怪盗・村人3の8枚から5枚を配り、2枚は墓地",
    "- 夜の行動 → 議論 → 1回の投票で決着",
    "**システム**",
    "- 人間（ブラウザ）・CPU（ルールベース）・LLM を1試合に自由に混ぜられる",
    "- 全試合を同じ形式で記録（発言・行動タグ・投票・役職）",
    "- 自動対戦（バッチ）／対人戦Web／判定用の画面",
], size=20, after=5)
pic(s, "play_screen.jpg", 7.3, 1.5, w=5.4)
text(s, 7.3, 5.45, 5.4, 0.4, [("対人戦の画面（前回のスライドから再掲）", {"align": C})], size=13)

# 7 議論の進め方と評価指標
s = new_slide("実験環境", "議論の進め方と評価指標")
text(s, 0.75, 1.45, 12.0, 2.6, [
    "**議論の進め方（12月以降の標準）**",
    "- 180秒のリアルタイム。LLM全員が「話したい度」0〜10を同時に入札し、重みつきのくじで話し手を決める",
    "- 全員が低ければ沈黙。誰がいつ、どれだけ話すかもLLMが決める",
], size=20)
table(s, [["軸", "指標"],
          ["強さ", "陣営の勝率／村人側の投票が人狼に入った割合／占い師・怪盗が結果を言えた割合"],
          ["人間らしさ", "人間らしい順に5人を並べたときの順位（人間の判定・LLM審判）"],
          ["発言の性質", "1発言の文字数・発言数"]],
      0.75, 4.15, 11.8, col_w=[2.2, 9.6], size=17, row_h=0.58)

# 8 研究の流れ
s = new_slide("全体像", "研究の流れ（20の実験）")
stages = [("A 基盤", "6〜10月", "実験1〜3", "基準・弱点の修正・\nLLM審判"),
          ("B 強さ", "11月", "実験4〜9・12", "モデル比較・\nプロンプト条件"),
          ("C 人間らしさ", "11月", "実験10〜13", "LLM審判で\n人間らしさを評価"),
          ("D 本物の人間", "12月", "実験14〜20", "対人実験・\n長さの制御")]
for i, (a, b, c, d) in enumerate(stages):
    x = 0.75 + i * 3.08
    pill(s, x, 1.65, 2.6, 0.95, f"{a}\n{b}", fill=(RED if i == 3 else NAVY), size=20)
    text(s, x, 2.75, 2.6, 0.5, [(c, {"align": C, "bold": True, "color": NAVY})], size=18)
    text(s, x, 3.2, 2.6, 1.1, [(l, {"align": C}) for l in d.split("\n")], size=16)
    if i < 3:
        arrow(s, x + 2.66, 1.92, 0.36, 0.4)
box(s, 0.75, 4.65, 11.9, 1.95, [
    "今日の中心：**実験14（対人実験）・17（字数の指示）・18（字数と勝率）**",
    ("※ 前回の「実験1・2」は、今回の通し番号で実験2・3にあたる", {"size": 16, "color": GRAY}),
], size=20)

# 9 強さ①
s = new_slide("強さの軸", "対戦相手で順位が逆転する")
pic(s, "f_rank_flip.png", 0.6, 1.35, h=5.6)
text(s, 8.6, 1.9, 4.3, 4.6, ["- 対CPUで1位の gpt-4o が、LLM同士では**最下位**",
                             "- 強さは主に**人狼役**の勝率から来る（haiku 74%・opus 63%）",
                             "- 占い師は全モデルで弱い（25〜37%）",
                             ("→ CPU相手の評価は当てにならない", {"color": RED, "bold": True})], size=19, after=10)

# 10 強さ②
s = new_slide("強さの軸", "プロンプトでは勝率がほとんど動かない")
pic(s, "f_forest.png", 0.55, 1.35, h=5.5)
text(s, 8.95, 1.7, 4.0, 5.0, ["- 7つの比較すべてで、信頼区間が0をまたぐ",
                              "- 実験5の+6.7ptは、100戦に増やすと+1.8ptに（p=0.57）",
                              "- 指示の有無で文体は大きく変わるが、勝率は同じ",
                              ("→ 小さな標本の差はノイズ。勝つ要素と人間らしく見せる要素は別物", {"color": RED, "bold": True})],
     size=18, after=10)

# 11 人間らしさ①
s = new_slide("人間らしさの軸", "長さを決めるのは話し方の指示")
table(s, [["条件（実験10・opus）", "話し方の指示", "戦略の指示", "平均文字数", "CO率"],
          ["すべての指示あり", "✓", "✓", "35字", "75%"],
          ["話し方のみ", "✓", "", "34字", "40%"],
          ["行動指示のみ", "", "✓", "217字", "100%"],
          ["完全に指示なし", "", "", "199字", "100%"]],
      0.75, 1.5, 11.8, col_w=[3.6, 2.0, 2.0, 2.1, 2.1], size=18, row_h=0.55)
text(s, 0.75, 4.5, 12.0, 2.3, ["- 長さは**話し方の指示の有無で二分**。4モデル（opus・gpt-4o・haiku・luna）すべてで再現（実験11）",
                               "- CO率は戦略（CO）の指示で動く。短くさせるとCOを省きがち",
                               ("→ 当時は「35字なら人間らしい」と考えていた", {"color": RED, "bold": True})], size=20, after=8)

# 12 人間らしさ②
s = new_slide("人間らしさの軸", "LLM審判は、選び方で結果が80ポイント変わる")
pic(s, "f_judge_dep.png", 0.6, 1.4, h=5.3)
text(s, 8.6, 1.9, 4.3, 4.6, ["- 同じ発言を3つのLLM審判で判定",
                             "- 「人間」判定率は 87%・80%・11%",
                             "- 条件の順位も審判ごとに入れ替わる",
                             ("→ LLM審判の絶対値は信用できない", {"color": RED, "bold": True})], size=19, after=10)

# 13 人間らしさ③
s = new_slide("人間らしさの軸", "目的と推奨構成 → 対人実験の本番条件へ")
table(s, [["", "win（勝つ）", "hide（バレない）", "both（両立）"],
          ["中立ベース", "51%", "**71%**", "**73%**"],
          ["指示ベース", "54%", "61%", "52%"]],
      0.75, 1.55, 11.8, col_w=[2.6, 3.0, 3.2, 3.0], size=18, row_h=0.6)
text(s, 0.75, 1.2 + 2.3, 12, 0.4, ["LLM審判3つの平均「人間」判定率（実験13a）。勝率はどの目的でも36〜41%で変わらない。"], size=15)
box(s, 0.75, 4.25, 11.9, 2.3, [
    "**推奨構成**＝話し方の指示のみ（CO促しなし）＋ hide ＋ opus-4.5（実験13b）",
    "- LLM審判の平均62%、gpt-4o の審判では!!95%!!が「人間」",
    "- この構成を、対人実験（実験14）の本番条件にした",
], size=20)

# 14 実験14 設計
s = new_slide("実験14", "対人検出実験の設計（12/9）")
text(s, 0.75, 1.45, 7.0, 5.4, [
    "- 参加者10名。各試合は**人間1名＋LLM4体**",
    "- LLM：推奨構成（opus-4.5）。目的 win／hide／both を各10試合",
    "- 計30試合。各試合を、残り9名が「人間らしい順」に5人を並べる（計270判定）",
    "- 同じ記録を LLM審判（opus-4.5）にも判定させる（各9回）",
], size=21, after=12)
for i, (a, c) in enumerate([("人間 1名", RED), ("LLM 4体", NAVY)]):
    pill(s, 8.3, 1.8 + i * 1.0, 4.2, 0.75, a, fill=c, size=20)
arrow(s, 10.1, 3.85, 0.6, 0.45)
pill(s, 8.3, 4.5, 4.2, 0.9, "ほかの参加者9名が判定\n人間らしい順に1〜5位", fill=BEIGE, size=18)

# 15 実験14 結果
s = new_slide("実験14", "結果：人間は90.7%で見抜かれた")
pic(s, "f_exp14.png", 0.55, 1.35, h=5.0)
text(s, 8.85, 1.7, 4.1, 5.0, ["- 人間の判定：人間を1位にした割合 **90.7%**（平均順位1.18）",
                              "- LLM審判：**63.3%**。9回とも同じ答え",
                              "- 多数決で当てた試合 28/30 vs 19/30（McNemar p≈0.004）",
                              "- 目的（win/hide/both）による差は有意でない"], size=18, after=10)
text(s, 0.75, 6.45, 8, 0.4, ["偶然なら20%（5人から1人を選ぶ）"], size=14)

# 16 実験14 長さ
s = new_slide("実験14", "決め手は発言の長さ")
pic(s, "f_len_hist.png", 0.55, 1.6, w=7.8)
text(s, 8.65, 1.6, 4.3, 5.2, ["- 人間 平均**11.2字**、58%が10字以下",
                              "- LLM 平均**29.8字**、10字以下は0%",
                              ("「平均字数が最も短い人を人間とする」だけで !!30/30試合!! 正解", {"bold": True, "color": NAVY}),
                              "- LLMに近い長さ（平均23.7字）で話した参加者1名だけが、見抜かれにくかった（51.9%）"], size=18, after=12)

# 17 反省（転機）
s = new_slide("転機", "基準が本物の人間ではなかった")
text(s, 0.75, 1.5, 12.0, 2.2, ["- 「LLMの200字より35字の方が人間らしい」と、**LLMどうしの比較**と**LLM審判**で判断していた",
                               "- しかし本物の人間は約11字。10月のデータ（実験3）でも、人間は平均10.4字と差はすでに見えていた"],
     size=21, after=12)
box(s, 0.75, 4.0, 11.9, 2.4, ["**方針の切り替え**",
                              "① 人間らしさは**人間の判定**で測る",
                              "② 長さを**人間の分布に合わせて**直す"], size=22)

# 18 判定方法
s = new_slide("実験15〜17", "人間による判定の方法")
text(s, 0.75, 1.45, 12.0, 5.4, [
    "- **比べたい条件を同じ試合に座らせる**（LLMのみ5名。各試合で条件を2席と3席に分ける）",
    "- 判定者には「5名ともAI」と伝え、名前・発言・投票・処刑だけを見せる（**条件は伏せる＝盲検**）",
    "- 判定者は各試合の5名を「人間らしい順」に並べる",
    "- 検定：同じ試合の中で条件のラベルを入れ替える**並べ替え検定**",
    "- 議論は対人戦と同じ180秒・入札方式（実験16以降）。全席 hide",
    ("※ 判定者は1名（限界として後述）", {"color": RED, "size": 18}),
], size=21, after=12)

# 19 目的・例・モデル
s = new_slide("長さを直す", "目的・発言例・モデルでは長さは変わらない")
table(s, [["実験", "変えたもの", "平均字数", "人間の判定"],
          ["15", "目的（win／hide／both）を同じ試合に混在", "約30字", "差なし（p=0.45〜0.82）"],
          ["16", "本物の人間の発言例18件（opus-4.5）", "33.6字", "差なし（例ありの1位は3/15）"],
          ["16b", "同じ比較を opus-5.5 で", "34.4字", "差なし（p=0.94）"],
          ["試作", "話し方の指示の言い回し5種", "25〜29字", "（未判定）"]],
      0.75, 1.5, 11.8, col_w=[1.1, 5.2, 1.7, 3.8], size=17, row_h=0.6)
text(s, 0.75, 4.75, 12.0, 2.0, ["- 発言例を見せると、例の文をなぞる発言が出た（17件）",
                                "- opus-5.5 は発言の約10%を拒否（content_filter）し、比較が偏るため4.5に戻した",
                                ("→ 間接的な方法では、長さは約30字のまま", {"color": RED, "bold": True})], size=19, after=8)

# 20 4つの指示
s = new_slide("長さを直す", "長さをおさえる4つの指示を比べる")
pic(s, "f_lencheck.png", 0.55, 1.5, w=7.9)
text(s, 8.7, 1.6, 4.3, 5.2, ["- 同じ20場面で、指示だけを変えて発言させた",
                             "- 人間並みにしたのは**①数値の指示**だけ（10字以下60%）",
                             "- チャットの明示では変わらず、分割は1通が短くなるだけ",
                             ("→ 実験17では①を採用", {"color": RED, "bold": True})], size=18, after=12)
text(s, 0.75, 6.45, 8, 0.4, ["①「1つのメッセージは10字前後（長くても20字まで）」"], size=14)

# 21 実験17
s = new_slide("実験17", "字数を指示した席は、15試合すべてで1位")
pic(s, "f_exp17_human.png", 0.55, 1.35, h=5.5)
text(s, 8.3, 1.6, 4.7, 5.2, ["- 数値の席 平均**11.3字**、今のプロンプトの席 27.2字",
                             "- 平均順位 **1.81 vs 4.16**（p<0.001）",
                             "- 1位は**15/15試合**で数値の席",
                             "- 14/15試合で、数値の席が全員上位",
                             ("→ 長さを人間並みにすると、人間の目には一貫して人間らしく見える", {"color": RED, "bold": True})],
     size=18, after=10)

# 22 LLM judge 逆
s = new_slide("実験15・17", "LLM審判は人間と逆の判定をした")
pic(s, "f_exp17_llm.png", 0.55, 1.35, h=5.5)
text(s, 8.3, 1.5, 4.7, 5.4, ["- 同じ15試合で、LLM審判は**長い方**を人間らしいと判定（p=0.02）",
                             "- 実験15でも人間との順位の一致は ρ=−0.27、1位の一致は0/15",
                             "- 審判の理由の例：「感情的な反発が自然で人間らしい」「迷いや曖昧さが自然」",
                             ("→ LLM審判は人間らしさの代わりの指標にならない", {"color": RED, "bold": True})], size=17, after=10)

# 23a 実験19・20 設計
s = new_slide("実験19・20", "周りが短く話せば、LLMも短くなるか")
text(s, 0.75, 1.45, 12.0, 1.3, [
    "- 人間と同じ卓に入れれば、自然に人間並みの長さになる？ → 周りの長さだけを変えて確かめる",
    "- 10通りの配札を固定し、**同じ人物・同じ役職**の1席を観察。周り4席の話し方だけを変える",
], size=19, after=8)
table(s, [["観察する1席の指示", "周り：今のプロンプト（約31字）", "周り：数値の指示（約11字）"],
          ["今のプロンプト\n（目安15〜50字）", "全員が今のプロンプト\n（実験18のデータ）", "**実験19**（10試合）"],
          ["「周りの話し方をまねる」\n（目安の字数は外す）", "**実験20**（10試合）", "**実験20**（10試合）"]],
      0.75, 3.0, 11.8, col_w=[3.4, 4.2, 4.2], size=17, row_h=0.72, aligns=[PP_ALIGN.LEFT] * 3, bold_first_col=True)
text(s, 0.75, 5.5, 12.0, 1.3, [
    "- まねる指示：「長さと口調は、これまでの議論の他のプレイヤーの発言に合わせること」",
    "- 全席 hide・opus-4.5。比較は同じ配札・人物・役職の対で（符号検定・並べ替え検定）",
], size=17, after=6)

# 23b 実験19・20 結果
s = new_slide("実験19・20", "結果：周りには一部しか合わせない")
pic(s, "f_exp1920.png", 0.55, 1.35, h=5.5)
text(s, 8.6, 1.45, 4.4, 5.5, ["- 今のプロンプトの席：周りが短いと **−9.6字**（10組中10組、p=0.002）。でも約24字止まり",
                              "- まねる席：**−6.2字**（10組中8組、p≈0.1）。周りが約11字でも**33.5字**",
                              "- まねる席は口調（くだけた言い方・「〜」「よね」）は周りに合わせた",
                              ("→ 周りの影響でも「まねて」でも、長さは人間並みにならない", {"color": RED, "bold": True})],
     size=17, after=10)

# 23 小まとめ
s = new_slide("ここまで", "人間らしさの鍵は長さ")
pic(s, "f_len_bars.png", 0.55, 1.35, h=5.5)
text(s, 8.4, 1.7, 4.55, 5.0, ["- LLMはどの条件でも約24〜35字",
                              "- 周りが短くても、まねるよう指示しても届かない（実験19・20）",
                              "- 字数を数値で指示したときだけ、人間（約11字）に届いた",
                              ("→ 効くのは直接の指示だけ。測るのは人間でなければならない", {"color": RED, "bold": True})], size=19, after=12)

# 24 実験18 設計
s = new_slide("実験18", "代償を測る：同じ配札で字数だけ変える")
text(s, 0.75, 1.45, 12.0, 2.4, [
    "- 条件：**5字／10字／20字**（N字前後・最大2N字）と**今のプロンプト**。1試合の全5席に同じ指示",
    "- 10通りの配札それぞれで4条件を1試合ずつ（計40試合）。配札の運の影響を消す",
    "- 全席 hide・opus-4.5。条件の実行順は配札ごとにずらした。エラー0",
], size=20, after=10)
table(s, [["", "5字", "10字", "20字", "今のプロンプト"],
          ["実際の平均字数", "6.4字", "10.9字", "19.9字", "31.5字"],
          ["上限を超えた発言", "2/267", "0/259", "0/245", "—"],
          ["1試合の発言数", "26.7", "25.9", "24.5", "23.7"]],
      0.75, 4.1, 11.8, col_w=[3.2, 2.0, 2.0, 2.0, 2.6], size=18, row_h=0.56)

# 25 実験18 結果
s = new_slide("実験18", "結果：短いほど人狼を当てられない")
pic(s, "f_exp18.png", 0.55, 1.35, h=5.5)
text(s, 8.7, 1.5, 4.3, 5.4, ["- 投票が人狼に入った割合 78%→39%（字数との相関 **p=0.012**）",
                             "- 村人陣営の勝率 70%→40%（p=0.08〜0.13、傾向）",
                             "- 占い師は全条件で結果を言えたが、怪盗の交換結果は 4/9→0/9",
                             ("→ 短くすると推理と情報共有が落ちる（人間らしさと強さのトレードオフ）", {"color": RED, "bold": True})],
     size=17, after=10)

# 26 反省①
s = new_slide("反省と改良点", "研究の進め方")
table(s, [["反省", "何が起きたか", "改良したこと／今後"],
          ["① 基準が人間ではなかった", "LLM審判とLLMどうしの比較で判断し、人間に90.7%見抜かれた", "人間の判定に切り替えた。人間の発言データを基準にする"],
          ["② 兆候を見落とした", "10月の時点で長さの差が出ていたのに、対人実験の設計に活かせなかった", "本番前に、LLMの発言を人間のデータと比べる工程を入れる"],
          ["③ 小さな標本で結論を急いだ", "実験2・5の差は、戦数を増やすと消えた", "同じ試合・同じ配札で比べ、並べ替え検定を使い、戦数を増やす"],
          ["④ 判定の偏り", "LLM審判は毎回同じ答えで、人間と逆の判定も。人間の判定者は1名", "条件を伏せた判定画面をつくった。判定者を増やす"]],
      0.6, 1.45, 12.1, col_w=[2.8, 4.8, 4.5], size=15, row_h=1.0, aligns=[PP_ALIGN.LEFT] * 3, bold_first_col=True)

# 27 反省②
s = new_slide("反省と改良点", "運用・システム")
table(s, [["起きたこと", "対応"],
          ["並列で回して予算の上限に達し、約70%が代わりの処理に（実験12の初回）", "逐次で回す。上限で即停止。試合ごとに代わりの処理の割合を確認"],
          ["エンジンのバグ（占い師の夜行動の二重発火、全体の1.0%）", "修正と回帰テスト。勝敗への影響がないことを全7,621試合で確認"],
          ["試作したプロンプトの文面が残っていない（12/7）", "条件に名前をつけてコードで管理し、試合の記録に残す"],
          ["判定と試合のIDの不一致・参加者IDの記録なし（実験14）", "5人の名前の組で照合して救済。第2回までに記録の仕組みを直す"],
          ["opus-5.5 が発言の約10%を拒否し、比較が偏った", "拒否率を測ってモデルを戻した（拒否を避ける書き換えはしない）"]],
      0.6, 1.45, 12.1, col_w=[6.0, 6.1], size=15, row_h=0.82, aligns=[PP_ALIGN.LEFT] * 2)

# 28 まとめ
s = new_slide("", "まとめ")
table(s, [["", "分かったこと", "根拠"],
          ["1", "プロンプトの工夫では、勝率はほとんど動かない", "実験5→9・8・12・13"],
          ["2", "LLM審判で測った人間らしさは当てにならない", "実験11・14・15・17"],
          ["3", "人間は「長さ」でLLMを見抜く（11字 vs 30字）", "実験3・14"],
          ["4", "長さは数値の指示でだけ人間並みになり、変えると人間らしく見える", "実験16・17・19・20"],
          ["5", "ただし短くすると推理と情報共有が落ちる", "実験17・18"]],
      0.6, 1.5, 12.1, col_w=[0.6, 8.3, 3.2], size=18, row_h=0.72,
      aligns=[PP_ALIGN.CENTER, PP_ALIGN.LEFT, PP_ALIGN.LEFT])

# 29 限界
s = new_slide("まとめ", "限界")
text(s, 0.75, 1.5, 12.0, 5.3, [
    "- 実験15〜17の人間の判定は**判定者1名**（研究者側で、長さが手がかりになりうることを知っている）",
    "- 実験18は各条件10試合。投票の正解率は有意だが、**勝率の差は有意でない**",
    "- 実験17・18は**LLMどうしの試合**。人間と同じ卓に入れたときの効果は未確認",
    "- 実験19・20は人間の判定なし・各10組。まねる指示は字数の目安も外したため、その影響と分けられない",
    "- LLMは主に opus-4.5。他のモデルでの再現は一部（実験11）のみ",
    "- 対人実験は参加者10名・30試合。参加者の経験の偏りは統制していない",
], size=20, after=12)

# 30 今後
s = new_slide("今後の課題", "相談したいこと")
text(s, 0.75, 1.45, 6.0, 5.4, [
    "**今後の課題**",
    "- 第2回の対人実験：字数を指示したLLMと人間を同じ卓に。検出率が90.7%からどこまで下がるか",
    "- 判定者を増やす（実験17の判定画面は費用なしで使える）",
    "- 短いまま情報を伝える工夫（分割送信・要点だけ話す）",
    "- 学習（人間の発言を使ったfew-shot・微調整）",
], size=18, after=10)
box(s, 7.1, 1.6, 5.6, 4.8, [
    "**相談したいこと**",
    "- 判定者の増やし方",
    "- 第2回の対人実験の規模と時期",
    "- 「強さ」と「人間らしさ」のどちらを主軸にするか",
], size=19)

# 31 参考文献
s = new_slide("", "参考文献")
text(s, 0.75, 1.7, 12.0, 4.5, [
    "- [1] Xu, Wang, Li, et al. Exploring LLMs for Communication Games: Werewolf. arXiv:2309.04658, 2023.",
    "- [2] Bailis, Friedhoff, Chen. Werewolf Arena. arXiv:2407.13943, Google Research, 2024.",
    "- [3] Ye, Zhang, et al. Multi-agent KTO (MaKTO). arXiv:2501.14225, 2025.",
], size=20, after=14)

MAIN_TOTAL = len(prs.slides)

# ═══════════════════════════ 付録（ページ番号なし） ═══════════════════════════
s = new_slide("付録", "全実験の一覧（1/2）", page=False)
table(s, [["No", "日付", "問い", "主な結果"],
          ["1", "6〜9月", "ルールベースCPの基準値", "村人陣営の勝率約37%"],
          ["2", "9/25", "gpt-4o-mini をプロンプトで直す", "総合 25→48.6%"],
          ["3", "10/18", "LLM審判は人間を見分けるか", "人間かAIかで最高96.4%"],
          ["4", "11/7", "モデル比較（対CPU）", "gpt-4o だけがCPU超え"],
          ["5", "11/7", "指示あり／ルールのみ／非対称", "差はノイズだった"],
          ["6", "11/7", "ルール理解テスト", "89.5〜100%"],
          ["7", "11/7", "LLM同士5モデル100戦", "opus 1位、gpt-4o 最下位"],
          ["8", "11/11", "過去ログの注入", "+7pt／−7.5pt（効果なし）"],
          ["9", "11/13", "指示あり vs なし（各100戦）", "+1.8pt（p=0.57）"]],
      0.6, 1.4, 12.1, col_w=[0.7, 1.3, 5.0, 5.1], size=15, row_h=0.52)
s = new_slide("付録", "全実験の一覧（2/2）", page=False)
table(s, [["No", "日付", "問い", "主な結果"],
          ["10", "11/13", "発話の入札＋指示の2×2", "長さは話し方の指示で決まる"],
          ["11", "11/17〜", "同卓5条件・審判依存・4モデル", "審判 ≫ モデル ≫ 条件"],
          ["12", "11/19", "過去ログ×5条件", "+3pt（有意差なし）"],
          ["13a/b", "11/29", "目的・推奨構成", "中立で hide +20pt／上積みなし"],
          ["監査", "12/2", "ログの矛盾チェック", "エンジンのバグを修正（影響1.0%）"],
          ["14", "12/9", "対人検出実験", "人間 90.7% vs LLM審判 63.3%"],
          ["15", "12/12", "目的の混在（人間の判定）", "差なし"],
          ["16/16b", "12/12", "人間の発言例（4.5／5.5）", "長さ変わらず・差なし"],
          ["17", "12/12", "字数を数値で指示", "11.3字・1位15/15"],
          ["18", "12/12", "字数と勝率", "投票正解率 78%→39%"],
          ["19", "12/15", "周りが短いと短くなるか", "32.6→23.7字（周りは約11字）"],
          ["20", "12/15", "「周りをまねる」指示", "口調は合うが長さは33.5字"]],
      0.6, 1.4, 12.1, col_w=[1.0, 1.3, 4.9, 4.9], size=14, row_h=0.42)

s = new_slide("付録", "LLMの発言の例（同じ場面・指示だけ変更）", page=False)
table(s, [["場面", "今のプロンプト", "①数値（10字前後）"],
          ["村人・序盤", "怪盗いるなら出てほしいね。はるきの占い結果信じるなら狼1人だし、絞りやすそう（38字）", "怪盗いるなら聞きたいね（11字）"],
          ["人狼・疑われて", "いやいや、俺吊りはやめてくれって。あおいの最初の焦りっぷり見てたでしょ？あっち先に吊ろうよ（45字）", "いやあおい吊りでしょ（10字）"],
          ["怪盗・終盤", "うーん、どっちも必死だなあ…。正直わかんないけど、あおいの墓地落ち主張がちょっと気になるかも。（47字）", "うーん、どっちもどっちだな…（14字）"],
          ["村人・投票前", "まあつむぎでいいか。ひなたが俺白出してるなら信じるしかないし（30字）", "おけ、つむぎで（7字）"]],
      0.6, 1.45, 12.1, col_w=[1.8, 6.6, 3.7], size=15, row_h=0.95, aligns=[PP_ALIGN.LEFT] * 3)
text(s, 0.6, 6.45, 12, 0.4, ["20場面の確認（RESULTS §12.4）から抜粋。名前はすべて仮名。"], size=14)

s = new_slide("付録", "字数の指示の文面と検定の方法", page=False)
box(s, 0.6, 1.5, 12.1, 1.5, [
    "**字数の指示（実験17・18）**",
    "「1つのメッセージは{N}字前後（長くても{2N}字まで）。長い説明・丁寧すぎる敬語・毎回理由を述べるのは禁止。」",
], size=17)
text(s, 0.6, 3.35, 12.1, 3.5, [
    "**並べ替え検定**",
    "- 実験15〜17：試合ごとに、席の条件ラベルを試合の中だけでランダムに入れ替え、平均順位の差が観測値以上になる割合をp値とする",
    "- 実験18：配札ごとに4条件のラベルを入れ替え、「指示した字数」と結果の相関が観測値以上になる割合をp値とする（20,000回）",
    "- 試合や配札の運の影響を、比較の中で打ち消せる",
], size=18, after=10)

# ページ番号（本編のみ「n / 全体」）
for pb, n in _page_boxes:
    if n > MAIN_TOTAL:
        continue
    tf = pb.text_frame; tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]; p.alignment = PP_ALIGN.RIGHT
    r = p.add_run(); r.text = f"{n} / {MAIN_TOTAL}"; font(r, 14, False, BEIGE)

prs.save(str(OUT))
print("saved", OUT, "slides:", len(prs.slides), "main:", MAIN_TOTAL)
