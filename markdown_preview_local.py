# MarkdownPreviewLocal
# Previa de Markdown dentro do proprio Sublime Text, sem dependencias.
#
# O Sublime nao renderiza HTML numa aba, entao este plugin converte o
# Markdown em texto formatado (titulos, listas, tabelas, codigo, links)
# numa vista ao lado, com cores do esquema MarkdownPreviewLocal, e
# atualiza ao digitar.
#
# Compatibilidade: sem .python-version o Sublime roda este arquivo no
# Python 3.3. Nada de f-strings, re.fullmatch, max(default=) etc.

import hashlib
import os
import re
import tempfile
import unicodedata
import webbrowser
from urllib.request import pathname2url

import sublime
import sublime_plugin

try:
    from . import mpl_html          # dentro do Sublime (pacote)
except (ImportError, ValueError):   # fora dele (testes): modulo solto
    import mpl_html


# Nome do pacote como o Sublime o carregou (o modulo se chama
# "<pacote>.markdown_preview_local"). Nao pode ser fixo: instalado pelo
# Package Control a partir do GitHub, o pacote leva o nome do repositorio
# ("sublime-markdown-preview-local"), nao o da pasta de desenvolvimento.
PACKAGE = __name__.rpartition(".")[0] or "MarkdownPreviewLocal"
SYNTAX_PATH = "Packages/%s/MarkdownPreviewLocal.sublime-syntax" % PACKAGE
COLOR_SCHEME_PATH = (
    "Packages/%s/MarkdownPreviewLocal.sublime-color-scheme" % PACKAGE)


# ---------------------------------------------------------------------------
# Marcadores que a sintaxe da previa usa para colorir o texto
# ---------------------------------------------------------------------------
#
# O Sublime nao esconde texto. Entao cada trecho inline fica entre dois
# marcadores de 1 caractere; a sintaxe (MarkdownPreviewLocal.sublime-syntax)
# pinta o marcador com a cor do fundo e o miolo com o estilo. Caracteres de
# largura zero nao servem: o Sublime os mostra como <0x200b>. Todos estes
# existem em Consolas, Cascadia e Courier New (Latin-1 / cp1252).

BOLD = ("‹", "›")      # ‹ ›
ITALIC = ("¦", "¦")    # ¦ ¦
STRIKE = ("¬", "¬")    # ¬ ¬
LINK = ("«", "»")      # « »
CODE = ("`", "`")

# Prefixos de linha que a sintaxe reconhece
H1, H2, H3, H4 = "█", "▌", "▸", "▹"   # █ ▌ ▸ ▹
CODE_BAR = "▎"                                         # ▎
QUOTE_BAR = "┃"                                        # ┃
BULLETS = ("•", "◦", "▪")                    # • ◦ ▪
TASK_DONE, TASK_TODO = "☑", "☐"                   # ☑ ☐

MIN_WIDTH, MAX_WIDTH, DEFAULT_WIDTH = 40, 100, 80


# ---------------------------------------------------------------------------
# Texto inline
# ---------------------------------------------------------------------------

_TITLE = r"(?:\s+\"[^\"]*\")?"
INLINE_PATTERNS = [
    # (regex, tipo). Vence o que comeca mais cedo; empate: ordem da lista.
    (re.compile(r"`([^`]+)`"), "code"),
    (re.compile(r"!\[([^\]]*)\]\(([^)\s]+)" + _TITLE + r"\)"), "image"),
    (re.compile(r"\[([^\]]+)\]\(([^)\s]+)" + _TITLE + r"\)"), "link"),
    (re.compile(r"<(https?://[^>\s]+)>"), "autolink"),
    (re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*(?!\*)"), "bold"),
    (re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)"), "bold"),
    (re.compile(r"~~(?=\S)(.+?)(?<=\S)~~"), "strike"),
    (re.compile(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])"),
     "italic"),
    (re.compile(r"(?<!\w)_(?=[^\s_])(.+?)(?<=[^\s_])_(?!\w)"), "italic"),
]
SPECIALS = re.compile(r"[`*_~\[<\\]")

ESCAPE_RE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|~>])")
UNESCAPE_RE = re.compile("[-]")


def _wrap(marks, text):
    return marks[0] + text + marks[1]


def _inline(text):
    if not SPECIALS.search(text):
        return text
    out = []
    pos = 0
    while pos < len(text):
        best = None
        for pattern, kind in INLINE_PATTERNS:
            match = pattern.search(text, pos)
            if match and (best is None or match.start() < best[0].start()):
                best = (match, kind)
        if best is None:
            out.append(text[pos:])
            break
        match, kind = best
        out.append(text[pos:match.start()])
        if kind == "code":
            out.append(_wrap(CODE, match.group(1)))
        elif kind == "image":
            label = "[imagem: %s]" % (match.group(1) or match.group(2))
            out.append(_wrap(LINK, label))
        elif kind in ("link", "autolink"):
            # So o texto do link: o endereco nao aparece na previa
            label = match.group(1)
            out.append(_wrap(LINK, _inline(label)))
        else:
            marks = {"bold": BOLD, "italic": ITALIC, "strike": STRIKE}[kind]
            out.append(_wrap(marks, _inline(match.group(1))))
        pos = match.end()
    return "".join(out)


def render_inline(text):
    """Troca a marcacao inline (**, *, `, [a](b), ~~) pelos marcadores."""
    text = ESCAPE_RE.sub(lambda m: chr(0xE000 + ord(m.group(1))), text)
    text = _inline(text)
    return UNESCAPE_RE.sub(lambda m: chr(ord(m.group()) - 0xE000), text)


def cell_len(text):
    """Largura em colunas: ideogramas/emoji largos contam 2, acentos 0."""
    total = 0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        total += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return total


def pad(text, width, align="left"):
    gap = width - cell_len(text)
    if gap <= 0:
        return text
    if align == "right":
        return " " * gap + text
    if align == "center":
        return " " * (gap // 2) + text + " " * (gap - gap // 2)
    return text + " " * gap


# ---------------------------------------------------------------------------
# Blocos
# ---------------------------------------------------------------------------

HEADING_RE = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)(?:\s+#+)?\s*$")
SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)\s*$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*(.*?)\s*$")
HR_RE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
QUOTE_RE = re.compile(r"^ {0,3}((?:>\s?)+)(.*)$")
TASK_RE = re.compile(r"^(\s*)[-*+]\s+\[([ xX])\]\s+(.*)$")
BULLET_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
NUMBERED_RE = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
TABLE_SEP_CELL_RE = re.compile(r"^:?-+:?$")
UNESCAPED_PIPE_RE = re.compile(r"(?<!\\)\|")


def split_row(line):
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    return [cell.strip() for cell in UNESCAPED_PIPE_RE.split(text)]


def table_alignments(line):
    """Alinhamentos se a linha for a separadora (---|:-:), senao None."""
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
            aligns.append("left")
    return aligns


def table_at(lines, index):
    """Se uma tabela comeca em lines[index], devolve (cabecalho, alinh, fim)."""
    if index + 1 >= len(lines) or "|" not in lines[index]:
        return None
    aligns = table_alignments(lines[index + 1])
    if aligns is None:
        return None
    header = split_row(lines[index])
    if len(header) != len(aligns):
        return None
    end = index + 2
    while end < len(lines) and lines[end].strip() and "|" in lines[end]:
        end += 1
    return header, aligns, end


def render_table(header, aligns, rows, width):
    """Devolve as linhas da tabela: [(linha_texto, papel)] com papel em
    top/head/sep/row/bottom, para mapear a rolagem."""
    count = len(header)
    rows = [(r + [""] * count)[:count] for r in rows]

    def cells(row, bold=False):
        result = []
        for cell in row:
            text = render_inline(cell)
            result.append(_wrap(BOLD, text) if bold and text else text)
        return result

    head = cells(header, bold=True)
    body = [cells(r) for r in rows]
    cols = [max([cell_len(head[i])] + [cell_len(r[i]) for r in body] + [1])
            for i in range(count)]
    boxed_width = sum(cols) + 3 * count + 1

    if boxed_width > width:
        # Larga demais para caixa alinhada: linhas simples, sem enchimento
        sep = "─" * min(width, max(10, cell_len(" │ ".join(head))))
        result = [(" │ ".join(head), "head"), (sep, "sep")]
        result += [(" │ ".join(r), "row") for r in body]
        return result

    def rule(left, mid, right):
        return left + mid.join("─" * (w + 2) for w in cols) + right

    def line(row):
        return "│" + "│".join(
            " " + pad(row[i], cols[i], aligns[i]) + " "
            for i in range(count)) + "│"

    result = [(rule("┌", "┬", "┐"), "top"),
              (line(head), "head"),
              (rule("├", "┼", "┤"), "sep")]
    result += [(line(r), "row") for r in body]
    result.append((rule("└", "┴", "┘"), "bottom"))
    return result


def render_markdown(source, width=DEFAULT_WIDTH):
    """Converte Markdown em (texto, mapa_de_linhas).

    mapa_de_linhas[i] = linha da previa correspondente a linha i da fonte,
    usado para sincronizar a rolagem.
    """
    width = max(MIN_WIDTH, min(width, MAX_WIDTH))
    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    total = len(lines)
    out = []
    line_map = [0] * total

    def emit(text, inline=True):
        out.append(render_inline(text) if inline else text)
        return len(out) - 1

    def blank():
        if out and out[-1] != "":
            out.append("")

    def code_line(text):
        return CODE_BAR + " " + pad(text.expandtabs(4), width - 2)

    def heading(level, title):
        blank()
        first = len(out)
        if level == 1:
            emit(H1 + " " + title)
            emit("═" * width, inline=False)
        elif level == 2:
            emit(H2 + " " + title)
            emit("─" * width, inline=False)
        elif level == 3:
            emit(H3 + " " + title)
        else:
            emit(H4 + " " + title)
        return first

    pending_para = []   # [(indice_na_fonte, texto)]
    pending_item = []   # item de lista + continuacoes, juntados numa linha
    list_stack = []     # recuos dos niveis de lista abertos

    def flush_para():
        if not pending_para:
            return
        segment, pieces = [], []
        for src_index, text in pending_para:
            hard_break = text.endswith("  ") or text.endswith("\\")
            segment.append((src_index, text.strip().rstrip("\\").strip()))
            if hard_break:
                pieces.append(segment)
                segment = []
        if segment:
            pieces.append(segment)
        for piece in pieces:
            row = emit(" ".join(t for _, t in piece))
            for src_index, _ in piece:
                line_map[src_index] = row
        del pending_para[:]

    def flush_item():
        if not pending_item:
            return
        joined = pending_item[0][1]
        for _, extra in pending_item[1:]:
            joined += " " + extra
        row = emit(joined)
        for src_index, _ in pending_item:
            line_map[src_index] = row
        del pending_item[:]

    def flush_all():
        flush_para()
        flush_item()

    def list_depth(indent):
        while list_stack and list_stack[-1] > indent:
            list_stack.pop()
        if not list_stack or list_stack[-1] < indent:
            list_stack.append(indent)
        return len(list_stack) - 1

    def add_item(index, indent_text, prefix_for, text):
        flush_all()
        depth = list_depth(len(indent_text.expandtabs(4)))
        line_map[index] = len(out)
        pending_item.append((index, "  " * depth + prefix_for(depth) + text))

    fence = None            # (caractere, tamanho) do bloco aberto
    in_front_matter = False
    if total > 1 and lines[0].strip() == "---":
        in_front_matter = any(l.strip() in ("---", "...") for l in lines[1:])

    index = 0
    while index < total:
        raw = lines[index]
        line_map[index] = len(out)

        # Front matter YAML no comeco do arquivo: nao mostrar
        if index == 0 and in_front_matter:
            index += 1
            while index < total:
                line_map[index] = 0
                done = lines[index].strip() in ("---", "...")
                index += 1
                if done:
                    break
            in_front_matter = False
            continue

        # Bloco de codigo cercado
        marker = FENCE_RE.match(raw)
        if fence is not None:
            if (marker and marker.group(1)[0] == fence[0]
                    and len(marker.group(1)) >= fence[1]
                    and not marker.group(2)):
                emit(code_line(""), inline=False)
                blank()
                fence = None
            else:
                emit(code_line(raw), inline=False)
            index += 1
            continue
        if marker and not (marker.group(1)[0] == "`"
                           and "`" in marker.group(2)):
            flush_all()
            del list_stack[:]
            blank()
            line_map[index] = len(out)
            lang = marker.group(2).split(" ")[0] if marker.group(2) else ""
            emit(code_line(lang), inline=False)
            fence = (marker.group(1)[0], len(marker.group(1)))
            index += 1
            continue

        if not raw.strip():
            flush_all()
            blank()
            line_map[index] = len(out)
            index += 1
            continue

        # Titulo no estilo "Texto\n=====" / "Texto\n-----"
        setext = SETEXT_RE.match(raw)
        if setext and pending_para:
            level = 1 if setext.group(1)[0] == "=" else 2
            title = " ".join(t.strip() for _, t in pending_para)
            row = heading(level, title)
            for src_index, _ in pending_para:
                line_map[src_index] = row
            line_map[index] = row
            del pending_para[:]
            del list_stack[:]
            index += 1
            continue

        atx = HEADING_RE.match(raw)
        if atx:
            flush_all()
            del list_stack[:]
            line_map[index] = heading(len(atx.group(1)), atx.group(2))
            index += 1
            continue

        if HR_RE.match(raw):
            flush_all()
            del list_stack[:]
            blank()
            line_map[index] = len(out)
            emit("─" * width, inline=False)
            blank()
            index += 1
            continue

        table = table_at(lines, index)
        if table:
            flush_all()
            del list_stack[:]
            header, aligns, end = table
            rows = [split_row(lines[i]) for i in range(index + 2, end)]
            rendered = render_table(header, aligns, rows, width)
            first = len(out)
            has_top = rendered[0][1] == "top"
            for text, role in rendered:
                emit(text, inline=False)
            # fonte: cabecalho, separador, linhas -> linhas da previa
            head_row = first + (1 if has_top else 0)
            line_map[index] = first
            line_map[index + 1] = head_row + 1
            for offset, i in enumerate(range(index + 2, end)):
                line_map[i] = head_row + 2 + offset
            blank()
            index = end
            continue

        quote = QUOTE_RE.match(raw)
        if quote:
            flush_all()
            del list_stack[:]
            depth = quote.group(1).count(">")
            bars = (QUOTE_BAR + " ") * depth
            text = quote.group(2)
            line_map[index] = len(out)
            emit(bars + render_inline(text) if text else bars.rstrip(),
                 inline=False)
            index += 1
            continue

        task = TASK_RE.match(raw)
        if task:
            box = TASK_DONE if task.group(2).lower() == "x" else TASK_TODO
            add_item(index, task.group(1), lambda depth: box + " ",
                     task.group(3))
            index += 1
            continue

        bullet = BULLET_RE.match(raw)
        if bullet:
            add_item(index, bullet.group(1),
                     lambda depth: BULLETS[depth % len(BULLETS)] + " ",
                     bullet.group(2))
            index += 1
            continue

        numbered = NUMBERED_RE.match(raw)
        if numbered:
            add_item(index, numbered.group(1),
                     lambda depth: numbered.group(2) + ". ",
                     numbered.group(3))
            index += 1
            continue

        # Linha comum: junta com as vizinhas do mesmo paragrafo, para a
        # marcacao que atravessa linhas (**negrito** quebrado) funcionar
        if raw[:1] in (" ", "\t") and pending_item:
            pending_item.append((index, raw.strip()))   # continuacao de item
        elif raw[:1] in (" ", "\t") and pending_para:
            flush_para()
            line_map[index] = len(out)
            emit(raw.rstrip())
        else:
            flush_item()
            del list_stack[:]
            pending_para.append((index, raw))
        index += 1

    flush_all()
    if fence is not None:
        emit(code_line(""), inline=False)
    while out and out[-1] == "":
        out.pop()
    last = max(len(out) - 1, 0)
    line_map = [min(row, last) for row in line_map]
    return "\n".join(out), line_map


# ---------------------------------------------------------------------------
# Vista de previa
# ---------------------------------------------------------------------------

# preview_id -> {"source_id": int, "line_map": [...], "text": str, "width": int}
PREVIEWS = {}
# source_id -> preview_id
SOURCES = {}
# token de debounce por fonte
PENDING = {}


def find_view(window, view_id):
    for view in window.views():
        if view.id() == view_id:
            return view
    return None


RULE_CHARS = "\u2500\u2550"     # ─ ═  (reguas de titulo e linha horizontal)
MAX_TRIES = 6


def measure_columns(view):
    """Colunas que cabem na vista, sem limites; DEFAULT_WIDTH se ainda nao
    deu para medir (layout nao assentou)."""
    try:
        extent = view.viewport_extent()[0]
        em = view.em_width()
        margin = view.settings().get("margin", 0) or 0
        cols = int((extent - 2 * margin) / em) - 4
    except Exception:
        return DEFAULT_WIDTH
    return DEFAULT_WIDTH if cols < MIN_WIDTH // 2 else cols


def clamp_width(cols):
    return max(MIN_WIDTH, min(cols, MAX_WIDTH))


def preview_width(view):
    return clamp_width(measure_columns(view))


def rule_rows(text, limit=8):
    """Linhas feitas so de reguas: nao tem espaco onde quebrar, entao se
    passarem da coluna o Sublime as parte e sobra um pedaco na linha de baixo."""
    rows = []
    for row, line in enumerate(text.split("\n")):
        if len(line) >= MIN_WIDTH and not line.strip(RULE_CHARS):
            rows.append(row)
            if len(rows) >= limit:
                break
    return rows


def wrap_overflow(view, rows):
    """Quantas colunas passaram da borda na pior linha (0 = nenhuma quebrou).

    Numa linha quebrada, o fim dela fica na linha visual de baixo e o x do
    fim e justamente o que sobrou."""
    worst = 0
    em = view.em_width() or 1
    for row in rows:
        line = view.line(view.text_point(row, 0))
        start = view.text_to_layout(line.a)
        end = view.text_to_layout(line.b)
        if end[1] > start[1]:
            worst = max(worst, int(round((end[0] - start[0]) / em)), 1)
    return worst


def show_text(preview, text):
    viewport = preview.viewport_position()
    preview.set_read_only(False)
    preview.run_command("select_all")
    preview.run_command("insert", {"characters": text})
    preview.set_read_only(True)
    preview.set_viewport_position(viewport, False)


def refresh_preview(source, preview, force=False, remeasure=False):
    """Renderiza a fonte na previa. A largura vem da medida da vista; se
    mesmo assim uma regua quebrar (a medida e uma estimativa, depende da
    fonte e da barra de rolagem), estreita pelo tanto que sobrou ate caber e
    lembra o ajuste para as proximas atualizacoes."""
    raw = measure_columns(preview)
    previous = PREVIEWS.get(preview.id())
    trim = 0
    if previous and not remeasure and abs(previous["raw"] - raw) < 2:
        trim = previous["trim"]
    shown = previous["text"] if previous and not force else None
    markdown = source.substr(sublime.Region(0, source.size()))
    for _ in range(MAX_TRIES):
        width = clamp_width(raw - trim)
        text, line_map = render_markdown(markdown, width)
        PREVIEWS[preview.id()] = {
            "source_id": source.id(), "line_map": line_map, "text": text,
            "width": width, "raw": raw, "trim": trim, "dirty": True,
        }
        if text != shown:
            show_text(preview, text)
            shown = text
        overflow = wrap_overflow(preview, rule_rows(text))
        if width <= MIN_WIDTH or not overflow:
            break
        trim = raw - width + overflow + 1


# preview_id -> (vista_fonte, vista_previa): o que a sincronia de rolagem vigia
VIEWS = {}
POLL = {"running": False}
POLL_MS = 80


def layout_y(view, row):
    return view.text_to_layout(view.text_point(row, 0))[1]


def sync_scroll(source, preview, line_map):
    """Alinha o topo da previa ao topo da tela do documento.

    Linhas da fonte que viram a mesma linha da previa (um paragrafo juntado,
    por exemplo) formam um grupo; a posicao dentro do grupo e interpolada,
    entao a previa anda junto, sem pular de paragrafo em paragrafo."""
    if not line_map:
        return
    top = source.viewport_position()[1]
    last_row = len(line_map) - 1
    row = source.rowcol(source.layout_to_text((0, top)))[0]
    row = max(0, min(row, last_row))
    first = last = row
    while first > 0 and line_map[first - 1] == line_map[row]:
        first -= 1
    while last < last_row and line_map[last + 1] == line_map[row]:
        last += 1

    y_start = layout_y(source, first)
    if last < last_row:
        y_end = layout_y(source, last + 1)
        preview_end = layout_y(preview, line_map[last + 1])
    else:
        y_end = source.layout_extent()[1]
        preview_end = preview.layout_extent()[1]
    fraction = 0.0
    if y_end > y_start:
        fraction = max(0.0, min(1.0, (top - y_start) / float(y_end - y_start)))
    preview_start = layout_y(preview, line_map[row])
    target = preview_start + fraction * (preview_end - preview_start)
    preview.set_viewport_position((0, target), False)


def poll_scroll():
    """O Sublime nao avisa quando a tela rola; entao confere a posicao da
    tela do documento varias vezes por segundo e so age se ela mudou (ou se a
    previa foi redesenhada). Rolar a previa na mao nao e desfeito."""
    if not VIEWS:
        POLL["running"] = False
        return
    for preview_id, (source, preview) in list(VIEWS.items()):
        info = PREVIEWS.get(preview_id)
        if not info or not source.is_valid() or not preview.is_valid():
            VIEWS.pop(preview_id, None)
            continue
        top = source.viewport_position()[1]
        if info.get("dirty") or info.get("top") != top:
            info["dirty"] = False
            info["top"] = top
            try:
                sync_scroll(source, preview, info["line_map"])
            except Exception as error:      # nunca derrubar o laco
                print("MarkdownPreviewLocal: rolagem:", error)
    sublime.set_timeout(poll_scroll, POLL_MS)


def start_polling():
    if not POLL["running"]:
        POLL["running"] = True
        sublime.set_timeout(poll_scroll, POLL_MS)


def single_column_if_empty(window):
    """Volta para uma coluna so, se nao sobrou vista no grupo 1."""
    if window.num_groups() > 1 and not window.views_in_group(1):
        window.set_layout({
            "cols": [0.0, 1.0],
            "rows": [0.0, 1.0],
            "cells": [[0, 0, 1, 1]],
        })


def close_preview(window, source):
    preview_id = SOURCES.pop(source.id(), None)
    if preview_id is None:
        return False
    PREVIEWS.pop(preview_id, None)
    VIEWS.pop(preview_id, None)
    preview = find_view(window, preview_id)
    if preview is not None:
        preview.close()
    single_column_if_empty(window)
    window.focus_view(source)
    return True


PREVIEW_TITLE = "Pr\u00e9via: "


def close_orphan_previews():
    """Fecha previas que o plugin nao conhece.

    O Sublime restaura vistas sem arquivo ao reabrir (hot exit), e recarregar
    o plugin zera PREVIEWS: a vista volta com o texto e a renderizacao
    antigos, sem nada que a atualize. Melhor fechar; Ctrl+Alt+M abre de novo.
    """
    for window in sublime.windows():
        closed = False
        for view in window.views():
            if (view.id() not in PREVIEWS and view.is_scratch()
                    and (view.name() or "").startswith(PREVIEW_TITLE)):
                view.close()
                closed = True
        if closed:
            single_column_if_empty(window)


def plugin_loaded():
    # A janela pode ainda estar restaurando as abas: varre duas vezes
    sublime.set_timeout(close_orphan_previews, 300)
    sublime.set_timeout(close_orphan_previews, 2500)


def fit_width(window, preview_id):
    """Refaz a previa se a largura da coluna mudou (janela redimensionada,
    layout aplicado so depois de abrir)."""
    info = PREVIEWS.get(preview_id)
    preview = find_view(window, preview_id)
    if not info or preview is None:
        return
    source = find_view(window, info["source_id"])
    if source is not None and abs(measure_columns(preview) - info["raw"]) >= 2:
        refresh_preview(source, preview, force=True, remeasure=True)


PREVIEW_SETTINGS = {
    "word_wrap": True,
    "wrap_width": 0,
    "draw_centered": False,
    "line_numbers": False,
    "gutter": False,
    "margin": 14,
    "font_size": 13,
    "line_padding_top": 2,
    "line_padding_bottom": 2,
    "scroll_past_end": False,
    "rulers": [],
    "draw_white_space": "none",
    "draw_indent_guides": False,
    "highlight_line": False,
    "match_brackets": False,
    "auto_complete": False,
    "spell_check": False,
    "caret_style": "solid",
}


class MarkdownPreviewLocalToggleCommand(sublime_plugin.TextCommand):
    def run(self, edit):
        window = self.view.window()
        if window is None:
            return
        source = self.view
        # Se o comando for chamado de dentro da previa, fecha
        if source.id() in PREVIEWS:
            real_source = find_view(window, PREVIEWS[source.id()]["source_id"])
            if real_source is not None:
                close_preview(window, real_source)
            return
        if source.id() in SOURCES:
            close_preview(window, source)
            return

        # Abre em duas colunas: fonte a esquerda, previa a direita
        if window.num_groups() == 1:
            window.set_layout({
                "cols": [0.0, 0.5, 1.0],
                "rows": [0.0, 1.0],
                "cells": [[0, 0, 1, 1], [1, 0, 2, 1]],
            })
        window.set_view_index(source, 0, 0)

        preview = window.new_file()
        name = source.name()
        if not name and source.file_name():
            name = os.path.basename(source.file_name())
        name = name or "sem titulo"
        preview.set_name(PREVIEW_TITLE + name)
        preview.set_scratch(True)
        preview.assign_syntax(SYNTAX_PATH)
        settings = preview.settings()
        for key, value in PREVIEW_SETTINGS.items():
            settings.set(key, value)
        settings.set("color_scheme", COLOR_SCHEME_PATH)
        window.set_view_index(preview, 1, 0)

        SOURCES[source.id()] = preview.id()
        VIEWS[preview.id()] = (source, preview)
        refresh_preview(source, preview)
        start_polling()
        window.focus_view(source)
        # O layout so assenta depois; remede a largura da coluna
        preview_id = preview.id()
        sublime.set_timeout(lambda: fit_width(window, preview_id), 150)
        sublime.status_message("Prévia de Markdown aberta (Ctrl+Alt+M fecha)")


# ---------------------------------------------------------------------------
# Previa no navegador (Ctrl+Alt+B), sem depender de outro plugin
# ---------------------------------------------------------------------------

def html_output_path(file_name, title):
    """Caminho do HTML na pasta temporaria. Estavel por documento: abrir de
    novo sobrescreve o mesmo arquivo em vez de acumular."""
    folder = os.path.join(tempfile.gettempdir(), "MarkdownPreviewLocal")
    stem = re.sub(r"[^\w.\-]+", "_", os.path.splitext(title)[0]) or "previa"
    key = hashlib.md5((file_name or title).encode("utf-8")).hexdigest()[:8]
    return os.path.join(folder, "%s-%s.html" % (stem, key))


def build_page(text, file_name, view_name):
    """(titulo, html) do documento; caminhos relativos (imagens, links)
    resolvem a partir da pasta do arquivo."""
    title = os.path.basename(file_name) if file_name else (
        view_name or "sem titulo")
    base_dir = os.path.dirname(file_name) if file_name else None
    return title, mpl_html.render_document(text, title, base_dir)


def open_in_browser(path):
    return webbrowser.open_new_tab("file:" + pathname2url(path))


class MarkdownPreviewLocalBrowserCommand(sublime_plugin.TextCommand):
    def run(self, edit):
        view = self.view
        text = view.substr(sublime.Region(0, view.size()))
        title, page = build_page(text, view.file_name(), view.name())
        path = html_output_path(view.file_name(), title)
        try:
            folder = os.path.dirname(path)
            if not os.path.isdir(folder):
                os.makedirs(folder)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(page)
            opened = open_in_browser(path)
        except (OSError, webbrowser.Error) as error:
            sublime.error_message(
                "Markdown Preview Local: nao consegui abrir no navegador.\n\n"
                "%s" % error)
            return
        if opened:
            sublime.status_message("Prévia aberta no navegador: " + path)
        else:
            sublime.error_message(
                "Markdown Preview Local: nenhum navegador respondeu.\n\n"
                "A página foi salva em:\n%s" % path)


class MarkdownPreviewLocalListener(sublime_plugin.EventListener):
    def on_activated_async(self, view):
        window = view.window()
        if window is None:
            return
        preview_id = SOURCES.get(view.id())
        if preview_id is None and view.id() in PREVIEWS:
            preview_id = view.id()
        if preview_id is not None:
            fit_width(window, preview_id)

    def on_modified_async(self, view):
        preview_id = SOURCES.get(view.id())
        if preview_id is None:
            return
        token = PENDING.get(view.id(), 0) + 1
        PENDING[view.id()] = token

        def later():
            if PENDING.get(view.id()) != token:
                return
            window = view.window()
            if window is None:
                return
            preview = find_view(window, preview_id)
            if preview is not None:
                refresh_preview(view, preview)

        sublime.set_timeout_async(later, 250)

    def on_selection_modified_async(self, view):
        # Mover o cursor rola a tela do documento; a sincronia de rolagem
        # (poll_scroll) cuida da previa. Aqui so garante que ela confira.
        preview_id = SOURCES.get(view.id())
        info = PREVIEWS.get(preview_id) if preview_id is not None else None
        if info:
            info["dirty"] = True

    def on_close(self, view):
        # Fechou a previa: limpa o registro
        VIEWS.pop(view.id(), None)
        if view.id() in PREVIEWS:
            source_id = PREVIEWS.pop(view.id())["source_id"]
            SOURCES.pop(source_id, None)
        # Fechou a fonte: fecha a previa junto
        preview_id = SOURCES.pop(view.id(), None)
        if preview_id is not None:
            PREVIEWS.pop(preview_id, None)
            VIEWS.pop(preview_id, None)
            window = view.window()
            if window is not None:
                preview = find_view(window, preview_id)
                if preview is not None:
                    preview.close()
