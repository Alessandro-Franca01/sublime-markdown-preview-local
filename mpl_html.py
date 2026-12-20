# MarkdownPreviewLocal - Markdown -> HTML, para abrir a previa no navegador
# sem depender de outro plugin.
#
# So biblioteca padrao e compativel com o Python 3.3 do Sublime (nada de
# f-strings, re.fullmatch etc.). HTML cru dentro do Markdown e escapado:
# a pagina mostra o que esta escrito, sem executar nada. A unica excecao e
# <br>.

import html
import os
import re
from urllib.parse import unquote
from urllib.request import pathname2url


# ---------------------------------------------------------------------------
# Enderecos
# ---------------------------------------------------------------------------

SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]+:")
UNSAFE_SCHEMES = ("javascript:", "vbscript:", "data:")


def resolve_url(url, base_dir, image=False):
    """Endereco pronto para o HTML. Caminho relativo vira file:// a partir da
    pasta do documento (a pagina fica em outra pasta); esquemas perigosos
    viram '#'."""
    url = url.strip()
    low = url.lower()
    if low.startswith(UNSAFE_SCHEMES) and not (
            image and low.startswith("data:image/")):
        return "#"
    if not url or url.startswith("#") or url.startswith("//") \
            or SCHEME_RE.match(url) or not base_dir:
        return url
    path, sep, rest = url.partition("#")
    path, qsep, query = path.partition("?")
    full = os.path.normpath(os.path.join(base_dir, unquote(path)))
    return "file:" + pathname2url(full) + (qsep + query) + (sep + rest)


# ---------------------------------------------------------------------------
# Inline
# ---------------------------------------------------------------------------

_TITLE = r"(?:\s+\"[^\"]*\")?"
INLINE_PATTERNS = [
    # Mesmas regras do renderizador de texto (markdown_preview_local.py):
    # vence o que comeca mais cedo; empate, a ordem da lista.
    (re.compile(r"`([^`]+)`"), "code"),
    (re.compile(r"<br\s*/?>", re.I), "br"),
    (re.compile(r"!\[([^\]]*)\]\(([^)\s]+)" + _TITLE + r"\)"), "image"),
    (re.compile(r"\[([^\]]+)\]\(([^)\s]+)" + _TITLE + r"\)"), "link"),
    (re.compile(r"<(https?://[^>\s]+)>"), "autolink"),
    (re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*(?!\*)"), "bold"),
    (re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)"), "bold"),
    (re.compile(r"~~(?=\S)(.+?)(?<=\S)~~"), "strike"),
    (re.compile(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])"),
     "italic"),
    (re.compile(r"(?<!\w)_(?=[^\s_])(.+?)(?<=[^\s_])_(?!\w)"), "italic"),
    (re.compile(r"https?://[^\s<>\"]+"), "bare"),
]
SPECIALS = re.compile(r"[`*_~\[<\\!h]")
ESCAPE_RE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|~>])")
UNESCAPE_RE = re.compile("[-]")
BREAK = ""            # quebra de linha forcada, trocada por <br>
TRAILING_PUNCT = ".,;:!?)\"'"


def esc(text):
    return html.escape(text, quote=False)


def attr(text):
    return html.escape(text, quote=True)


def _inline(text, base_dir, in_link=False):
    out = []
    pos = 0
    while pos < len(text):
        best = None
        for pattern, kind in INLINE_PATTERNS:
            if in_link and kind in ("bare", "autolink", "link", "image"):
                continue
            match = pattern.search(text, pos)
            if match and (best is None or match.start() < best[0].start()):
                best = (match, kind)
        if best is None:
            out.append(esc(text[pos:]))
            break
        match, kind = best
        out.append(esc(text[pos:match.start()]))
        end = match.end()
        if kind == "code":
            out.append("<code>%s</code>" % esc(match.group(1)))
        elif kind == "br":
            out.append("<br>")
        elif kind == "image":
            out.append('<img src="%s" alt="%s">' % (
                attr(resolve_url(match.group(2), base_dir, image=True)),
                attr(match.group(1))))
        elif kind == "link":
            out.append('<a href="%s">%s</a>' % (
                attr(resolve_url(match.group(2), base_dir)),
                _inline(match.group(1), base_dir, in_link=True)))
        elif kind == "autolink":
            url = match.group(1)
            out.append('<a href="%s">%s</a>' % (attr(url), esc(url)))
        elif kind == "bare":
            trimmed = trim_url(match.group(0))
            end = match.start() + len(trimmed)
            out.append('<a href="%s">%s</a>' % (attr(trimmed), esc(trimmed)))
        else:
            tag = {"bold": "strong", "italic": "em", "strike": "del"}[kind]
            out.append("<%s>%s</%s>" % (
                tag, _inline(match.group(1), base_dir, in_link), tag))
        pos = end
    return "".join(out)


def render_inline(text, base_dir=None):
    text = ESCAPE_RE.sub(lambda m: chr(0xE000 + ord(m.group(1))), text)
    result = _inline(text, base_dir)
    result = UNESCAPE_RE.sub(
        lambda m: esc(chr(ord(m.group()) - 0xE000)), result)
    return result.replace(BREAK, "<br>")


def unescape(text):
    try:
        return html.unescape(text)          # Python 3.4+
    except AttributeError:                  # host 3.3 do Sublime
        from html.parser import HTMLParser
        return HTMLParser().unescape(text)


def strip_tags(markup):
    return unescape(re.sub(r"<[^>]+>", "", markup))


def trim_url(url):
    """Tira pontuacao do fim de uma URL solta no texto (mas mantem o ')' de
    enderecos como .../Foo_(bar))."""
    while url and url[-1] in TRAILING_PUNCT:
        if url[-1] == ")" and url.count("(") >= url.count(")"):
            break
        url = url[:-1]
    return url


# ---------------------------------------------------------------------------
# Blocos
# ---------------------------------------------------------------------------

HEADING_RE = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)(?:\s+#+)?\s*$")
SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)\s*$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*(.*?)\s*$")
HR_RE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
QUOTE_RE = re.compile(r"^ {0,3}>\s?(.*)$")
LIST_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])(?:\s+(.*))?$")
TASK_RE = re.compile(r"^\[([ xX])\]\s+(.*)$")
ALERT_RE = re.compile(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$",
                      re.I)
ALERT_TITLES = {"NOTE": "Nota", "TIP": "Dica", "IMPORTANT": "Importante",
                "WARNING": "Aviso", "CAUTION": "Cuidado"}
TABLE_SEP_CELL_RE = re.compile(r"^:?-+:?$")
UNESCAPED_PIPE_RE = re.compile(r"(?<!\\)\|")


def indent_of(line):
    return len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip(" "))


def split_row(line):
    # (igual ao do renderizador de texto)
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    return [cell.strip() for cell in UNESCAPED_PIPE_RE.split(text)]


def table_alignments(line):
    if "-" not in line or not re.match(r"^[\s|:\-]+$", line):
        return None
    cells = split_row(line)
    if not all(TABLE_SEP_CELL_RE.match(c) for c in cells):
        return None
    aligns = []
    for cell in cells:
        if cell.startswith(":") and cell.endswith(":"):
            aligns.append("center")
        elif cell.endswith(":"):
            aligns.append("right")
        else:
            aligns.append(None)
    return aligns


def table_at(lines, i):
    if i + 1 >= len(lines) or "|" not in lines[i]:
        return None
    aligns = table_alignments(lines[i + 1])
    if aligns is None or len(split_row(lines[i])) != len(aligns):
        return None
    return aligns


def opens_fence(line):
    m = FENCE_RE.match(line)
    return bool(m) and not (m.group(1)[0] == "`" and "`" in m.group(2))


def starts_block(lines, i):
    """True se lines[i] abre um bloco e portanto encerra um paragrafo."""
    line = lines[i]
    if (opens_fence(line) or HEADING_RE.match(line) or HR_RE.match(line)
            or QUOTE_RE.match(line) or table_at(lines, i)):
        return True
    m = LIST_RE.match(line)
    if m and m.group(3):
        marker = m.group(2)
        return not marker[0].isdigit() or marker[:-1] == "1"
    return False


class Converter(object):
    def __init__(self, base_dir=None):
        self.base_dir = base_dir
        self.slugs = {}

    def inline(self, text):
        return render_inline(text, self.base_dir)

    def slug(self, heading_html):
        text = strip_tags(heading_html).strip().lower()
        text = re.sub(r"[^\w\- ]", "", text, flags=re.U).replace(" ", "-")
        text = text or "secao"
        count = self.slugs.get(text, 0)
        self.slugs[text] = count + 1
        return text if count == 0 else "%s-%d" % (text, count)

    # -- blocos -----------------------------------------------------------

    def blocks(self, lines):
        """Lista de (tipo, html). Para tipo 'p' o html e so o miolo."""
        out = []
        i, n = 0, len(lines)
        while i < n:
            line = lines[i]
            if not line.strip():
                i += 1
                continue

            m = FENCE_RE.match(line)
            if m and opens_fence(line):
                i = self.code_block(lines, i, m, out)
                continue

            m = HEADING_RE.match(line)
            if m:
                level = len(m.group(1))
                inner = self.inline(m.group(2))
                out.append(("h", '<h%d id="%s">%s</h%d>' % (
                    level, attr(self.slug(inner)), inner, level)))
                i += 1
                continue

            if HR_RE.match(line):
                out.append(("hr", "<hr>"))
                i += 1
                continue

            aligns = table_at(lines, i)
            if aligns is not None:
                i = self.table(lines, i, aligns, out)
                continue

            if QUOTE_RE.match(line):
                i = self.quote(lines, i, out)
                continue

            m = LIST_RE.match(line)
            if m:
                i = self.list(lines, i, out)
                continue

            i = self.paragraph(lines, i, out)
        return out

    def code_block(self, lines, i, m, out):
        fence_char, size = m.group(1)[0], len(m.group(1))
        lang = m.group(2).split(" ")[0] if m.group(2) else ""
        body = []
        i += 1
        while i < len(lines):
            close = FENCE_RE.match(lines[i])
            if (close and close.group(1)[0] == fence_char
                    and len(close.group(1)) >= size and not close.group(2)):
                i += 1
                break
            body.append(lines[i])
            i += 1
        cls = ' class="language-%s"' % attr(lang) if lang else ""
        out.append(("code", "<pre><code%s>%s</code></pre>" % (
            cls, esc("\n".join(body)))))
        return i

    def table(self, lines, i, aligns, out):
        header = split_row(lines[i])
        i += 2
        rows = []
        while i < len(lines) and lines[i].strip() and "|" in lines[i]:
            rows.append(split_row(lines[i]))
            i += 1

        def cell(tag, text, k):
            style = ' style="text-align:%s"' % aligns[k] if aligns[k] else ""
            return "<%s%s>%s</%s>" % (tag, style, self.inline(text), tag)

        head = "".join(cell("th", c, k) for k, c in enumerate(header))
        body = []
        for row in rows:
            row = (row + [""] * len(header))[:len(header)]
            body.append("<tr>%s</tr>" % "".join(
                cell("td", c, k) for k, c in enumerate(row)))
        out.append(("table", "<table><thead><tr>%s</tr></thead>"
                    "<tbody>%s</tbody></table>" % (head, "".join(body))))
        return i

    def quote(self, lines, i, out):
        inner = []
        while i < len(lines):
            m = QUOTE_RE.match(lines[i])
            if m:
                inner.append(m.group(1))
            elif (lines[i].strip() and inner and inner[-1].strip()
                    and not starts_block(lines, i)):
                inner.append(lines[i])          # continuacao preguicosa
            else:
                break
            i += 1
        blocks = self.blocks(inner)
        cls, title = "", ""
        if blocks and blocks[0][0] == "p":
            first, _, rest = blocks[0][1].partition("\n")
            alert = ALERT_RE.match(strip_tags(first).strip())
            if alert:
                kind = alert.group(1).upper()
                cls = ' class="alert alert-%s"' % kind.lower()
                title = '<p class="alert-title">%s</p>' % ALERT_TITLES[kind]
                if rest.strip():
                    blocks[0] = ("p", rest)
                else:
                    blocks = blocks[1:]
        out.append(("quote", "<blockquote%s>%s%s</blockquote>" % (
            cls, title, self.join(blocks))))
        return i

    def paragraph(self, lines, i, out):
        text = []
        n = len(lines)
        while i < n and lines[i].strip():
            if text and SETEXT_RE.match(lines[i]):
                level = 1 if lines[i].strip()[0] == "=" else 2
                inner = self.inline(" ".join(t.strip() for t in text))
                out.append(("h", '<h%d id="%s">%s</h%d>' % (
                    level, attr(self.slug(inner)), inner, level)))
                return i + 1
            if text and starts_block(lines, i):
                break
            text.append(lines[i])
            i += 1
        parts = []
        for k, raw in enumerate(text):
            hard = raw.endswith("  ") or raw.endswith("\\")
            piece = raw.strip()
            if raw.endswith("\\"):
                piece = piece[:-1]
            parts.append(piece + (BREAK if hard and k < len(text) - 1 else ""))
        out.append(("p", self.inline("\n".join(parts))))
        return i

    def list(self, lines, i, out):
        n = len(lines)
        first = LIST_RE.match(lines[i])
        base = indent_of(lines[i])
        ordered = first.group(2)[0].isdigit()
        start = int(first.group(2)[:-1]) if ordered else 1
        items, loose = [], False
        current = None
        while i < n:
            line = lines[i]
            if not line.strip():
                j = i
                while j < n and not lines[j].strip():
                    j += 1
                if j >= n or current is None:
                    break
                nxt = lines[j]
                nm = LIST_RE.match(nxt)
                if indent_of(nxt) > current["indent"]:
                    current["lines"].extend([""] * (j - i))
                    i = j
                    continue
                if (nm and base <= indent_of(nxt) <= current["indent"]
                        and nm.group(2)[0].isdigit() == ordered):
                    loose = True
                    i = j
                    continue
                break
            m = LIST_RE.match(line)
            ind = indent_of(line)
            if m and not HR_RE.match(line) and (
                    current is None or ind <= current["indent"]):
                if ind < base or m.group(2)[0].isdigit() != ordered:
                    break
                current = {"indent": ind, "first": m.group(3) or "",
                           "lines": []}
                items.append(current)
                i += 1
                continue
            # recuado = parte do item; sem recuo, so se for continuacao
            # preguicosa do texto da linha de cima
            if current is not None and (
                    ind > current["indent"]
                    or (lines[i - 1].strip() and not starts_block(lines, i))):
                current["lines"].append(line)
                i += 1
                continue
            break

        rendered = []
        for item in items:
            rendered.append(self.list_item(item, loose))
        tag = "ol" if ordered else "ul"
        attrs = ' start="%d"' % start if ordered and start != 1 else ""
        out.append((tag, "<%s%s>%s</%s>" % (tag, attrs, "".join(rendered),
                                           tag)))
        return i

    def list_item(self, item, loose):
        content = item["first"]
        task = TASK_RE.match(content)
        box = ""
        if task:
            checked = " checked" if task.group(1).lower() == "x" else ""
            box = '<input type="checkbox" disabled%s> ' % checked
            content = task.group(2)
        rest = item["lines"]
        pad = [indent_of(l) for l in rest if l.strip() and indent_of(l) > 0]
        cut = min(pad) if pad else 0
        dedented = [l[cut:] if indent_of(l) >= cut else l.lstrip()
                    for l in rest]
        blocks = self.blocks([content] + dedented)
        cls = ' class="task"' if task else ""
        return "<li%s>%s%s</li>" % (cls, box, self.join(blocks, tight=not loose))

    @staticmethod
    def join(blocks, tight=False):
        parts = []
        for kind, markup in blocks:
            if kind == "p":
                parts.append(markup if tight else "<p>%s</p>" % markup)
            else:
                parts.append(markup)
        return "".join(parts)


def front_matter_end(lines):
    """Indice da primeira linha depois do front matter YAML, ou 0."""
    if len(lines) > 1 and lines[0].strip() == "---":
        for k in range(1, len(lines)):
            if lines[k].strip() in ("---", "..."):
                return k + 1
    return 0


def render_body(source, base_dir=None):
    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = lines[front_matter_end(lines):]
    converter = Converter(base_dir)
    return converter.join(converter.blocks(lines))


# ---------------------------------------------------------------------------
# Pagina
# ---------------------------------------------------------------------------

CSS = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1f2328;--muted:#656d76;
--border:#d0d7de;--code-bg:#f6f8fa;--inline-bg:#eff1f3;--link:#0969da;
--quote:#d0d7de;--accent:#0969da}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e6edf3;
--muted:#8b949e;--border:#30363d;--code-bg:#161b22;--inline-bg:#262c36;
--link:#58a6ff;--quote:#3d444d;--accent:#58a6ff}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.65
-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{max-width:860px;margin:0 auto;padding:32px 24px 80px}
h1,h2,h3,h4,h5,h6{line-height:1.25;margin:1.6em 0 .6em;font-weight:600}
h1{font-size:2em;padding-bottom:.3em;border-bottom:1px solid var(--border)}
h2{font-size:1.5em;padding-bottom:.3em;border-bottom:1px solid var(--border)}
h3{font-size:1.25em}h4{font-size:1em}h5{font-size:.875em}
h6{font-size:.85em;color:var(--muted)}
main>:first-child{margin-top:0}
p,ul,ol,blockquote,pre,table{margin:0 0 1em}
a{color:var(--link);text-decoration:none}a:hover{text-decoration:underline}
code{font:.875em ui-monospace,SFMono-Regular,Consolas,"Liberation Mono",
monospace;background:var(--inline-bg);padding:.15em .4em;border-radius:6px}
pre{background:var(--code-bg);padding:16px;border-radius:8px;overflow:auto;
line-height:1.45}
pre code{background:none;padding:0;font-size:.85em}
blockquote{margin-left:0;padding:0 1em;color:var(--muted);
border-left:.25em solid var(--quote)}
blockquote>:last-child{margin-bottom:0}
table{border-collapse:collapse;display:block;overflow:auto;max-width:100%}
th,td{border:1px solid var(--border);padding:6px 13px}
th{background:var(--code-bg);font-weight:600}
tr:nth-child(even) td{background:color-mix(in srgb,var(--code-bg) 55%,
transparent)}
hr{border:0;border-top:1px solid var(--border);margin:24px 0}
img{max-width:100%}
li+li{margin-top:.25em}li>p{margin:.5em 0}
ul ul,ul ol,ol ul,ol ol{margin:.25em 0 0}
li.task{list-style:none;margin-left:-1.4em}
li.task input{margin-right:.5em}
.alert{border-left:.25em solid var(--accent);padding:.25em 1em;
color:var(--fg)}
.alert-title{font-weight:600;color:var(--accent);margin:.25em 0}
.alert-warning,.alert-caution{--accent:#d29922}
.alert-caution{--accent:#f85149}.alert-tip{--accent:#3fb950}
.alert-important{--accent:#a371f7}
@media print{main{max-width:none;padding:0}}
"""


def render_document(source, title="", base_dir=None):
    body = render_body(source, base_dir)
    return ('<!DOCTYPE html>\n<html lang="pt-BR">\n<head>\n'
            '<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width,'
            'initial-scale=1">\n<title>%s</title>\n<style>%s</style>\n'
            '</head>\n<body>\n<main>\n%s\n</main>\n</body>\n</html>\n'
            % (esc(title or "Prévia"), CSS, body))
