# -*- coding: utf-8 -*-
"""Minimal Markdown -> HTML for the summary docs (headings, tables, lists, quotes, bold, code)."""
import html, re, sys

CSS = """
@page { size: A4; margin: 16mm 15mm 16mm 15mm; }
body { font-family: "Noto Sans JP", "Yu Gothic", "Meiryo", sans-serif; font-size: 10pt;
       line-height: 1.65; color: #2a2f38; }
h1 { font-family: "Noto Serif JP", "Yu Mincho", serif; color: #1A2238; font-size: 17pt;
     border-bottom: 3px solid #BFD0DE; padding-bottom: 4px; margin: 0.2em 0 0.6em; }
h1.part { page-break-before: always; font-size: 16pt; }
h2 { font-family: "Noto Serif JP", "Yu Mincho", serif; color: #1A2238; font-size: 13.5pt;
     border-left: 5px solid #C25B3F; padding-left: 8px; margin: 1.3em 0 0.5em; }
h3 { color: #1A2238; font-size: 11pt; margin: 1.1em 0 0.35em; }
p { margin: 0.35em 0; }
ul, ol { margin: 0.3em 0 0.5em; padding-left: 1.6em; }
li { margin: 0.18em 0; }
li ul { margin: 0.1em 0 0.2em; padding-left: 1.3em; list-style: circle; }
table { border-collapse: collapse; width: 100%; margin: 0.5em 0 0.8em; font-size: 8.8pt;
        page-break-inside: auto; }
tr { page-break-inside: avoid; }
th { background: #1A2238; color: #F3F1EA; font-weight: bold; padding: 4px 6px; text-align: left;
     border: 1px solid #C8C8C6; }
td { padding: 3.5px 6px; border: 1px solid #C8C8C6; vertical-align: top; }
tr:nth-child(even) td { background: #F6F5F0; }
code { font-family: Consolas, "BIZ UDGothic", monospace; font-size: 0.88em; background: #EFEDE6;
       padding: 0 3px; border-radius: 2px; }
blockquote { margin: 0.7em 0; padding: 6px 10px; background: #F1F0EA; border-left: 4px solid #B9A98C;
             font-size: 9pt; }
hr { border: none; border-top: 1px solid #D5D3CC; margin: 1em 0; }
strong { color: #1A2238; }
pre.flow { font-family: "BIZ UDGothic", "Yu Gothic", monospace; font-size: 8.6pt; line-height: 1.5; background: #F1F0EA; border-left: 4px solid #B9A98C; padding: 8px 10px; white-space: pre-wrap; page-break-inside: avoid; }
"""

def inline(s):
    parts = re.split(r"(`[^`]+`)", s)
    out = []
    for p in parts:
        if p.startswith("`") and p.endswith("`") and len(p) > 1:
            out.append("<code>" + html.escape(p[1:-1]) + "</code>")
        else:
            t = html.escape(p)
            t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
            t = t.replace("&lt;br&gt;", "<br>")
            out.append(t)
    return "".join(out)

def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]

def convert(md, title):
    lines = md.split("\n")
    out, i, para, n_h1 = [], 0, [], 0
    def flush():
        if para:
            out.append("<p>" + "<br>".join(inline(x) for x in para) + "</p>")
            para.clear()
    while i < len(lines):
        l = lines[i]
        s = l.strip()
        if not s:
            flush(); i += 1; continue
        m = re.match(r"^(#{1,3}) (.*)$", l)
        if m:
            flush(); lvl = len(m.group(1))
            cls = ""
            if lvl == 1:
                n_h1 += 1
                if n_h1 > 1:
                    cls = ' class="part"'
            out.append(f"<h{lvl}{cls}>{inline(m.group(2))}</h{lvl}>"); i += 1; continue
        if s.startswith("```"):
            flush(); i += 1; buf = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(html.escape(lines[i])); i += 1
            out.append('<pre class="flow">' + "\n".join(buf) + "</pre>"); i += 1; continue
        if s == "---":
            flush()
            # skip a rule directly before a part heading (page break already)
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if not (j < len(lines) and lines[j].startswith("# ")):
                out.append("<hr>")
            i += 1; continue
        if s.startswith("|"):
            flush(); rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i]); i += 1
            hdr = cells(rows[0]); body = [cells(r) for r in rows[2:]]
            t = ["<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in hdr) + "</tr></thead><tbody>"]
            for r in body:
                t.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
            t.append("</tbody></table>"); out.append("".join(t)); continue
        if s.startswith("> "):
            flush(); q = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q.append(lines[i].strip()[1:].strip()); i += 1
            out.append("<blockquote>" + "<br>".join(inline(x) for x in q) + "</blockquote>"); continue
        if re.match(r"^- ", s):
            flush(); items = []
            while i < len(lines) and re.match(r"^- ", lines[i].strip()):
                ind = (len(lines[i]) - len(lines[i].lstrip(" "))) // 2
                items.append((ind, lines[i].strip()[2:])); i += 1
            h = []; cur = -1
            for ind, x in items:
                if ind > cur:
                    h.append("<ul>" * (ind - cur)); cur = ind
                else:
                    h.append("</li>")
                    while cur > ind:
                        h.append("</ul></li>"); cur -= 1
                h.append(f"<li>{inline(x)}")
            h.append("</li>")
            while cur > 0:
                h.append("</ul></li>"); cur -= 1
            h.append("</ul>")
            out.append("".join(h)); continue
        if re.match(r"^\d+\. ", s):
            flush(); items = []
            while i < len(lines) and re.match(r"^\d+\. ", lines[i].strip()):
                items.append(re.sub(r"^\d+\. ", "", lines[i].strip())); i += 1
            out.append("<ol>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ol>"); continue
        para.append(s); i += 1
    flush()
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>" + html.escape(title) +
            "</title><style>" + CSS + "</style></head><body>" + "\n".join(out) + "</body></html>")

if __name__ == "__main__":
    src, dst, lang = sys.argv[1], sys.argv[2], sys.argv[3]
    md = open(src, encoding="utf-8").read()
    title = md.split("\n", 1)[0].lstrip("# ").strip()
    h = convert(md, title).replace("<html>", f"<html lang='{lang}'>", 1)
    open(dst, "w", encoding="utf-8").write(h)
    print("wrote", dst)
