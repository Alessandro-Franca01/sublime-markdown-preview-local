# MarkdownPreviewLocal
# Previa de Markdown dentro do proprio Sublime Text, sem dependencias.
#
# O Sublime nao renderiza HTML numa aba, entao este plugin converte o
# Markdown em texto formatado (titulos, listas, tabelas, codigo, links)
# numa vista ao lado, com cores do tema atual, atualizando ao digitar.

import os
import re

import sublime
import sublime_plugin


# ---------------------------------------------------------------------------
# Conversao Markdown -> texto formatado + regioes de cor
# ---------------------------------------------------------------------------

# Marcadores invisiveis que a sintaxe da previa usa para colorir o texto
# Os marcadores sao a propria marcacao do Markdown; a sintaxe da previa
# pinta os marcadores de branco (invisiveis no fundo branco) e o texto
# com o estilo. Caracteres de largura zero nao servem: o Sublime os
# mostra como <0x200b>.
MARKERS = {
    "bold": ("**", "**"),
    "italic": ("*", "*"),
    "code": ("`", "`"),
    "link": ("«", "»"),
    "strike": ("~~", "~~"),
    "tablehead": ("**", "**"),
}

INLINE_PATTERNS = [
    # (regex, tipo) -- a ordem importa: codigo e link antes de negrito/italico
    (re.compile(r"`([^`]+)`"), "code"),
    (re.compile(r"!\[([^\]]*)\]\(([^)]+)\)"), "image"),
    (re.compile(r"\[([^\]]+)\]\(([^)]+)\)"), "link"),
    (re.compile(r"\*\*([^*]+)\*\*"), "bold"),
    (re.compile(r"__([^_]+)__"), "bold"),
    (re.compile(r"~~([^~]+)~~"), "strike"),
    (re.compile(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])"), "italic"),
    (re.compile(r"(?<![\w_])_([^_\n]+)_(?![\w_])"), "italic"),
]


def render_inline(text, base_offset, regions):
    """Remove a marcacao inline e registra as regioes de cor.

    regions recebe tuplas (inicio, fim, tipo) em coordenadas do texto final.
    Retorna o texto limpo.
    """
    out = []
    pos = 0
    length = len(text)
    while pos < length:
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
        start = base_offset + sum(len(p) for p in out)
        if kind == "image":
            label = "[imagem: %s]" % (match.group(1) or match.group(2))
            out.append(MARKERS["link"][0] + label + MARKERS["link"][1])
            regions.append((start, start + len(label), "link"))
        elif kind == "link":
            label = match.group(1)
            url = match.group(2).strip()
            out.append(MARKERS["link"][0] + label + MARKERS["link"][1])
            regions.append((start, start + len(label), "link"))
            if url and url != label and not url.startswith("#"):
                suffix = " (%s)" % url
                out.append(suffix)
                regions.append(
                    (start + len(label), start + len(label) + len(suffix), "url")
                )
        else:
            label = match.group(1)
            open_m, close_m = MARKERS.get(kind, ("", ""))
            out.append(open_m + label + close_m)
            regions.append((start, start + len(label), kind))
        pos = match.end()
    return "".join(out)


HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE_RE = re.compile(r"^\s*```(\S*)\s*$")
HR_RE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
QUOTE_RE = re.compile(r"^(\s*)>\s?(.*)$")
TASK_RE = re.compile(r"^(\s*)[-*+]\s+\[([ xX])\]\s+(.*)$")
BULLET_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
NUMBERED_RE = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")


def is_table_row(line):
    stripped = line.strip()
    return stripped.startswith("|") and stripped.count("|") >= 2


def render_markdown(source):
    """Converte Markdown em (texto, regioes, mapa_de_linhas).

    mapa_de_linhas[i] = linha da previa correspondente a linha i da fonte,
    usado para sincronizar a rolagem.
    """
    lines = source.split("\n")
    out_lines = []
    regions = []  # (inicio, fim, tipo) em coordenadas do texto final
    line_map = []
    offset = 0  # posicao do inicio da proxima linha no texto final

    def emit(text, kind=None, inline=True):
        nonlocal offset
        start = offset
        if inline:
            text = render_inline(text, start, regions)
        out_lines.append(text)
        if kind:
            regions.append((start, start + len(text), kind))
        offset += len(text) + 1
        return len(out_lines) - 1

    in_code = False
    in_front_matter = False
    prev_was_table = False
    prev_table_header = ""
    pending_para = []  # [(indice_na_fonte, texto)] paragrafo sendo juntado
    pending_item = []  # item de lista + continuacoes, juntados numa linha

    def flush_para():
        if not pending_para:
            return
        joined = " ".join(t.strip() for _, t in pending_para)
        preview_line = emit(joined)
        for src_index, _ in pending_para:
            line_map[src_index] = preview_line
        pending_para.clear()

    def flush_item():
        if not pending_item:
            return
        joined = pending_item[0][1]
        for _, extra in pending_item[1:]:
            joined += " " + extra
        preview_line = emit(joined)
        for src_index, _ in pending_item:
            line_map[src_index] = preview_line
        pending_item.clear()

    def flush_all():
        flush_para()
        flush_item()

    for index, raw in enumerate(lines):
        line_map.append(len(out_lines))

        # Front matter YAML no comeco do arquivo: nao mostrar
        if index == 0 and raw.strip() == "---":
            in_front_matter = True
            continue
        if in_front_matter:
            if raw.strip() in ("---", "..."):
                in_front_matter = False
            continue

        fence = FENCE_RE.match(raw)
        if fence:
            flush_all()
            line_map[index] = len(out_lines)
            if in_code:
                emit("└" + "─" * 40, kind="fence", inline=False)
                in_code = False
            else:
                lang = fence.group(1)
                label = "┌─ " + lang if lang else "┌" + "─" * 40
                emit(label, kind="fence", inline=False)
                in_code = True
            prev_was_table = False
            continue
        if in_code:
            emit("│ " + raw, kind="codeblock", inline=False)
            continue

        if not raw.strip():
            flush_all()
            line_map[index] = len(out_lines)
            emit("", inline=False)
            prev_was_table = False
            continue

        heading = HEADING_RE.match(raw)
        if heading:
            flush_all()
            line_map[index] = len(out_lines)
            level = len(heading.group(1))
            title = heading.group(2)
            if out_lines and out_lines[-1].strip():
                emit("", inline=False)
            if level == 1:
                emit("█ " + title.upper(), inline=False)
                emit("═" * max(10, len(title) + 2), inline=False)
            elif level == 2:
                emit("▌ " + title, inline=False)
                emit("─" * max(10, len(title) + 2), inline=False)
            else:
                emit("▸ " + title, inline=False)
            prev_was_table = False
            continue

        if HR_RE.match(raw):
            flush_all()
            line_map[index] = len(out_lines)
            emit("─" * 60, kind="fence", inline=False)
            prev_was_table = False
            continue

        if is_table_row(raw):
            flush_all()
            line_map[index] = len(out_lines)
            if TABLE_SEP_RE.match(raw) and "-" in raw:
                header = prev_table_header or raw
                sep = "".join("┼" if ch == "|" else "─" for ch in header)
                emit(sep, kind="fence", inline=False)
            else:
                kind = "tablehead" if not prev_was_table else None
                if kind:
                    prev_table_header = raw.rstrip()
                    emit(MARKERS["tablehead"][0] + raw.rstrip()
                         + MARKERS["tablehead"][1], inline=False)
                else:
                    emit(raw.rstrip())
            prev_was_table = True
            continue
        prev_was_table = False

        quote = QUOTE_RE.match(raw)
        if quote:
            flush_all()
            line_map[index] = len(out_lines)
            emit(quote.group(1) + "┃ " + quote.group(2), inline=False)
            continue

        task = TASK_RE.match(raw)
        if task:
            flush_all()
            line_map[index] = len(out_lines)
            box = "☑" if task.group(2).lower() == "x" else "☐"
            pending_item.append(
                (index, "%s%s %s" % (task.group(1), box, task.group(3))))
            continue

        bullet = BULLET_RE.match(raw)
        if bullet:
            flush_all()
            line_map[index] = len(out_lines)
            pending_item.append(
                (index, "%s• %s" % (bullet.group(1), bullet.group(2))))
            continue

        numbered = NUMBERED_RE.match(raw)
        if numbered:
            flush_all()
            line_map[index] = len(out_lines)
            pending_item.append((index, "%s%s. %s" % (
                numbered.group(1), numbered.group(2), numbered.group(3))))
            continue

        # Linha comum: junta com as vizinhas do mesmo paragrafo, para a
        # marcacao que atravessa linhas (**negrito** quebrado) funcionar
        if raw[:1] in (" ", "\t") and pending_item:
            # Continuacao de item de lista
            pending_item.append((index, raw.strip()))
        elif raw[:1] in (" ", "\t") and pending_para:
            flush_para()
            line_map[index] = len(out_lines)
            emit(raw.rstrip())
        else:
            flush_item()
            pending_para.append((index, raw))

    flush_all()
    if in_code:
        emit("└" + "─" * 40, kind="fence", inline=False)

    return "\n".join(out_lines), regions, line_map


# ---------------------------------------------------------------------------
# Vista de previa
# ---------------------------------------------------------------------------

REGION_SCOPES = {
    "h1": "markup.heading.1.markdown",
    "h2": "markup.heading.2.markdown",
    "h3": "markup.heading.3.markdown",
    "bold": "markup.bold.markdown",
    "italic": "markup.italic.markdown",
    "strike": "markup.strikethrough.markdown",
    "code": "markup.raw.inline.markdown",
    "codeblock": "markup.raw.block.markdown",
    "fence": "comment",
    "link": "markup.underline.link.markdown",
    "url": "comment",
    "quote": "markup.quote.markdown",
    "tablehead": "markup.bold.markdown",
}

# preview_id -> {"source_id": int, "line_map": [...]}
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


def apply_regions(view, regions):
    # A cor da previa vem da sintaxe MarkdownPreviewLocal, nao de regioes:
    # regioes do Sublime pintam o fundo e deixam o texto ilegiveis aqui.
    pass


def refresh_preview(source, preview):
    text, regions, line_map = render_markdown(
        source.substr(sublime.Region(0, source.size()))
    )
    viewport = preview.viewport_position()
    preview.set_read_only(False)
    preview.run_command("select_all")
    preview.run_command("insert", {"characters": text})
    preview.set_read_only(True)
    apply_regions(preview, regions)
    preview.set_viewport_position(viewport, False)
    PREVIEWS[preview.id()] = {"source_id": source.id(), "line_map": line_map}


def close_preview(window, source):
    preview_id = SOURCES.pop(source.id(), None)
    if preview_id is None:
        return False
    PREVIEWS.pop(preview_id, None)
    preview = find_view(window, preview_id)
    if preview is not None:
        preview.close()
    # Volta para uma coluna so, se nao sobrou outra vista no grupo 1
    if window.num_groups() > 1 and not window.views_in_group(1):
        window.set_layout({
            "cols": [0.0, 1.0],
            "rows": [0.0, 1.0],
            "cells": [[0, 0, 1, 1]],
        })
    window.focus_view(source)
    return True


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
        preview.set_name("Prévia: " + name)
        preview.set_scratch(True)
        preview.assign_syntax(
            "Packages/MarkdownPreviewLocal/"
            "MarkdownPreviewLocal.sublime-syntax"
        )
        settings = preview.settings()
        settings.set("word_wrap", True)
        settings.set("line_numbers", False)
        settings.set("gutter", False)
        settings.set("margin", 14)
        settings.set("font_size", 13)
        settings.set("scroll_past_end", False)
        settings.set("rulers", [])
        settings.set("draw_white_space", "none")
        settings.set(
            "color_scheme",
            "Packages/MarkdownPreviewLocal/"
            "MarkdownPreviewLocal.sublime-color-scheme",
        )
        window.set_view_index(preview, 1, 0)

        SOURCES[source.id()] = preview.id()
        refresh_preview(source, preview)
        window.focus_view(source)
        sublime.status_message("Prévia de Markdown aberta (Ctrl+Alt+M fecha)")


class MarkdownPreviewLocalListener(sublime_plugin.EventListener):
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
        preview_id = SOURCES.get(view.id())
        if preview_id is None or not view.sel():
            return
        info = PREVIEWS.get(preview_id)
        if not info:
            return
        window = view.window()
        if window is None:
            return
        preview = find_view(window, preview_id)
        if preview is None:
            return
        source_line, _ = view.rowcol(view.sel()[0].begin())
        line_map = info["line_map"]
        if source_line >= len(line_map):
            return
        preview_line = line_map[source_line]
        point = preview.text_point(preview_line, 0)
        # Rola a previa para acompanhar o cursor, sem roubar o foco
        preview.set_viewport_position(
            (0, preview.text_to_layout(point)[1] - 80), False
        )

    def on_close(self, view):
        # Fechou a previa: limpa o registro
        if view.id() in PREVIEWS:
            source_id = PREVIEWS.pop(view.id())["source_id"]
            SOURCES.pop(source_id, None)
        # Fechou a fonte: fecha a previa junto
        preview_id = SOURCES.pop(view.id(), None)
        if preview_id is not None:
            PREVIEWS.pop(preview_id, None)
            window = view.window()
            if window is not None:
                preview = find_view(window, preview_id)
                if preview is not None:
                    preview.close()
