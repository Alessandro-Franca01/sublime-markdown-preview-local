"""Testes do renderizador (sem o Sublime).

Rodar na raiz do projeto:  py -3 -m unittest discover -s tests -v
"""
import os
import random
import re
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

# O plugin importa sublime/sublime_plugin; para testar so o renderizador
# basta um par de modulos vazios.
class _Region(object):
    def __init__(self, a, b):
        self.a, self.b = a, b

    def begin(self):
        return min(self.a, self.b)


_sublime = types.ModuleType("sublime")
_sublime.Region = _Region
_sublime.status_message = lambda text: None
TIMEOUTS = []
_sublime.set_timeout = lambda fn, ms=0: TIMEOUTS.append(fn)  # nao executa
ERRORS = []
_sublime.error_message = ERRORS.append
_sublime.set_timeout_async = lambda fn, ms=0: None
_sublime.windows = lambda: []
sys.modules["sublime"] = _sublime
_plugin = types.ModuleType("sublime_plugin")
_plugin.TextCommand = object
_plugin.EventListener = object
sys.modules["sublime_plugin"] = _plugin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import markdown_preview_local as mpl  # noqa: E402
import mpl_html  # noqa: E402

ALL_MARKS = "".join(m[0] + m[1] for m in
                    (mpl.BOLD, mpl.ITALIC, mpl.STRIKE, mpl.LINK))


def render(text, width=60):
    out, line_map = mpl.render_markdown(text, width)
    return out.split("\n"), line_map


def visible(line):
    """Texto sem os marcadores (o que o leitor enxerga como texto)."""
    return re.sub("[" + re.escape(ALL_MARKS) + "`]", "", line)


class Inline(unittest.TestCase):
    def test_plain_text_untouched(self):
        self.assertEqual(mpl.render_inline("so texto, nada mais"),
                         "so texto, nada mais")

    def test_bold_italic_strike_code(self):
        self.assertEqual(mpl.render_inline("**a**"), "\u2039a\u203a")
        self.assertEqual(mpl.render_inline("*a*"), "\u00a6a\u00a6")
        self.assertEqual(mpl.render_inline("~~a~~"), "\u00aca\u00ac")
        self.assertEqual(mpl.render_inline("`a`"), "`a`")

    def test_nesting(self):
        # italico dentro de negrito, negrito dentro de italico, ***x***
        self.assertEqual(mpl.render_inline("**a *b* c**"),
                         "\u2039a \u00a6b\u00a6 c\u203a")
        self.assertEqual(mpl.render_inline("*a **b** c*"),
                         "\u00a6a \u2039b\u203a c\u00a6")
        self.assertEqual(mpl.render_inline("***x***"),
                         "\u2039\u00a6x\u00a6\u203a")

    def test_code_protects_markup(self):
        self.assertEqual(mpl.render_inline("`**x**`"), "`**x**`")

    def test_snake_case_is_not_italic(self):
        self.assertEqual(mpl.render_inline("meu_nome_aqui"), "meu_nome_aqui")

    def test_escapes(self):
        self.assertEqual(mpl.render_inline(r"\*nao\*"), "*nao*")

    def test_link_shows_only_the_text(self):
        wrapped = "\u00aba\u00bb"
        self.assertEqual(mpl.render_inline("[a](http://x.y)"), wrapped)
        self.assertEqual(mpl.render_inline('[a](http://x "titulo")'), wrapped)
        self.assertEqual(mpl.render_inline("[ver](#secao)"),
                         "\u00abver\u00bb")
        self.assertEqual(mpl.render_inline("[**b** e `c`](u)"),
                         "\u00ab\u2039b\u203a e `c`\u00bb")
        self.assertNotIn("http", mpl.render_inline("[a](http://x.y/longo)"))

    def test_image_and_autolink(self):
        self.assertIn("[imagem: foto]", mpl.render_inline("![foto](a.png)"))
        self.assertEqual(mpl.render_inline("<https://x.y>"),
                         "\u00abhttps://x.y\u00bb")   # a propria URL e o texto

    def test_every_open_marker_is_closed(self):
        for sample in ["**a** e *b* e ~~c~~ e `d` e [e](f)",
                       "**a *b* [c](d) ~~e~~ f**", "a*b c*d", "_a_ __b__"]:
            out = mpl.render_inline(sample)
            for opening, closing in (mpl.BOLD, mpl.LINK):
                self.assertEqual(out.count(opening), out.count(closing))
            self.assertEqual(out.count(mpl.ITALIC[0]) % 2, 0)
            self.assertEqual(out.count(mpl.STRIKE[0]) % 2, 0)


class Blocks(unittest.TestCase):
    def test_headings(self):
        out, _ = render("# Um\n\n## Dois\n\n### Tres\n\n#### Quatro")
        self.assertEqual(out[0], mpl.H1 + " Um")
        self.assertEqual(out[1], "\u2550" * 60)
        self.assertIn(mpl.H2 + " Dois", out)
        self.assertIn(mpl.H3 + " Tres", out)
        self.assertIn(mpl.H4 + " Quatro", out)

    def test_heading_keeps_inline_code(self):
        out, _ = render("# Use `foo`")
        self.assertEqual(out[0], mpl.H1 + " Use `foo`")

    def test_setext_headings(self):
        out, _ = render("Titulo\n======\n\nOutro\n-----")
        self.assertEqual(out[0], mpl.H1 + " Titulo")
        self.assertIn(mpl.H2 + " Outro", out)

    def test_hr_after_blank_line_is_a_rule_not_a_heading(self):
        out, _ = render("texto\n\n---\n\nmais")
        self.assertIn("\u2500" * 60, out)
        self.assertNotIn(mpl.H2 + " texto", out)

    def test_front_matter_hidden_only_when_closed(self):
        out, _ = render("---\ntitulo: x\n---\n\nTexto")
        self.assertEqual(out, ["Texto"])
        out, _ = render("---\nTexto sem fechar")
        self.assertIn("Texto sem fechar", out)

    def test_paragraph_lines_are_joined(self):
        out, _ = render("**negrito\nquebrado** fim")
        self.assertEqual(out, ["\u2039negrito quebrado\u203a fim"])

    def test_hard_break(self):
        out, _ = render("linha um  \nlinha dois")
        self.assertEqual(out, ["linha um", "linha dois"])

    def test_blank_lines_collapse(self):
        out, _ = render("a\n\n\n\nb")
        self.assertEqual(out, ["a", "", "b"])

    def test_quote_nesting_and_inline(self):
        out, _ = render("> um **b**\n> > dois\n>")
        self.assertEqual(out[0], "\u2503 um \u2039b\u203a")
        self.assertEqual(out[1], "\u2503 \u2503 dois")
        self.assertEqual(out[2], "\u2503")

    def test_lists(self):
        src = ("- a\n  - b\n    - c\n  - d\n- e\n\n"
               "1. x\n2. y\n\n- [ ] todo\n- [x] feito")
        out, _ = render(src)
        self.assertEqual(out[:5], ["\u2022 a", "  \u25e6 b", "    \u25aa c",
                                   "  \u25e6 d", "\u2022 e"])
        self.assertIn("1. x", out)
        self.assertIn("2. y", out)
        self.assertIn("\u2610 todo", out)
        self.assertIn("\u2611 feito", out)

    def test_list_item_continuation_joined(self):
        out, _ = render("- um item\n  que continua")
        self.assertEqual(out, ["\u2022 um item que continua"])

    def test_four_space_nesting(self):
        out, _ = render("- a\n    - b")
        self.assertEqual(out, ["\u2022 a", "  \u25e6 b"])


class CodeBlocks(unittest.TestCase):
    def test_block_is_a_rectangle(self):
        out, _ = render("```python\nx = 1\n\tif x:\n\t\ty\n```", width=50)
        block = [l for l in out if l.startswith(mpl.CODE_BAR)]
        self.assertEqual(len(block), 5)   # cabecalho + 3 linhas + rodape
        self.assertTrue(all(mpl.cell_len(l) == 50 for l in block))
        self.assertTrue(block[0].startswith(mpl.CODE_BAR + " python"))

    def test_code_content_is_not_interpreted(self):
        out, _ = render("```\n# nao e titulo\n**nem negrito**\n```")
        self.assertTrue(all(l.startswith(mpl.CODE_BAR) for l in out))
        self.assertIn("**nem negrito**", out[2])

    def test_tilde_and_longer_fence(self):
        out, _ = render("~~~\na\n~~~\n\nfora")
        self.assertEqual(out[-1], "fora")
        out, _ = render("````\n```\n````\n\nfora")
        self.assertEqual(out[-1], "fora")

    def test_unclosed_fence_is_closed(self):
        out, _ = render("```\ncodigo")
        self.assertTrue(all(l.startswith(mpl.CODE_BAR) for l in out))

    def test_blank_line_after_block(self):
        out, _ = render("```\na\n```\ndepois")
        self.assertEqual(out[-2:], ["", "depois"])


class Tables(unittest.TestCase):
    SRC = ("| Nome | Qtd | Preço |\n|:--|:-:|--:|\n"
           "| **maçã** | 3 | 1,5 |\n| `pera` | 10 | 22,25 |\n\nfim")

    def test_box_is_aligned(self):
        out, _ = render(self.SRC, width=60)
        table = [l for l in out if l and l[0] in "┌│├└"]
        self.assertEqual(len(table), 6)
        self.assertEqual(len({mpl.cell_len(l) for l in table}), 1)
        self.assertTrue(table[0].startswith("\u250c"))
        self.assertTrue(table[2].startswith("\u251c"))
        self.assertTrue(table[-1].startswith("\u2514"))

    def test_alignment_columns(self):
        out, _ = render(self.SRC, width=60)
        row = [l for l in out if "22,25" in l][0]
        cells = row.strip("\u2502").split("\u2502")
        self.assertTrue(cells[2].endswith("22,25 "))      # direita
        self.assertTrue(cells[1].startswith("  10"))      # centro

    def test_without_separator_is_plain_text(self):
        out, _ = render("| a | b |\n| c | d |")
        self.assertFalse(any(l.startswith("\u250c") for l in out))

    def test_escaped_pipe(self):
        out, _ = render("| a |\n|---|\n| x \\| y |")
        self.assertTrue(any("x | y" in l for l in out))

    def test_too_wide_falls_back(self):
        src = "| " + " | ".join(["coluna comprida"] * 8) + " |\n" \
              "|" + "---|" * 8 + "\n| " + " | ".join(["x"] * 8) + " |"
        out, _ = render(src, width=40)
        self.assertFalse(any(l.startswith("\u250c") for l in out))
        self.assertTrue(any("coluna comprida" in l for l in out))

    def test_ragged_rows(self):
        out, _ = render("| a | b |\n|---|---|\n| so um |")
        table = [l for l in out if l and l[0] in "┌│├└"]
        self.assertEqual(len({mpl.cell_len(l) for l in table}), 1)


class LineMap(unittest.TestCase):
    def check(self, src):
        out, line_map = render(src)
        self.assertEqual(len(line_map), len(src.split("\n")))
        for row in line_map:
            self.assertTrue(0 <= row < len(out), (row, len(out)))
        self.assertEqual(line_map, sorted(line_map), "rolagem fora de ordem")

    def test_readme_and_samples(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            self.check(f.read())
        self.check("")
        self.check("\n\n\n")
        self.check("# so titulo")
        self.check("```\nabre e nao fecha")
        self.check("---\nfm\n---\n# t\n| a |\n|---|\n| 1 |\ntexto")

    def test_fuzz_never_raises_and_stays_ordered(self):
        pieces = ["# t", "## t", "- a", "  - b", "1. c", "> q", ">> q", "```",
                  "~~~", "| a | b |", "|---|:-:|", "| 1 | 2 |", "---",
                  "===", "texto **b** `c`", "  indentado", "", "", "\t- x",
                  "- [ ] t", "***", "![i](a.png)", "[l](u)", "a  ", "\\"]
        rng = random.Random(7)
        for _ in range(400):
            src = "\n".join(rng.choice(pieces)
                            for _ in range(rng.randint(0, 25)))
            for width in (20, 60, 200):
                out, line_map = mpl.render_markdown(src, width)
                n = len(out.split("\n"))
                self.assertTrue(all(0 <= r < max(n, 1) for r in line_map))
                self.assertEqual(line_map, sorted(line_map), src)


class FakeView(object):
    _next = 1

    def __init__(self, window, text="", name="", scratch=False, width_px=800):
        self._window, self.text, self._name = window, text, name
        self._scratch, self._settings = scratch, {}
        self.width_px, self.read_only, self.viewport = width_px, False, (0, 0)
        self._id = FakeView._next
        FakeView._next += 1
        self.closed = False

    def id(self): return self._id
    def window(self): return self._window
    def name(self): return self._name
    def set_name(self, n): self._name = n
    def file_name(self): return None
    def is_scratch(self): return self._scratch
    def set_scratch(self, v): self._scratch = v
    def set_read_only(self, v): self.read_only = v
    def assign_syntax(self, s): self._settings["syntax"] = s
    def size(self): return len(self.text)
    def substr(self, region): return self.text[region.a:region.b]
    def viewport_extent(self): return (self.width_px, 600)
    def em_width(self): return 8.0
    def viewport_position(self): return self.viewport
    def set_viewport_position(self, pos, animate=True): self.viewport = pos
    # Quebra de linha: wrap_cols colunas por linha visual; espacos no fim da
    # linha podem passar da borda, texto sem espaco nao (como no Sublime).
    wrap_cols = None

    def _starts(self):
        pos, out = 0, []
        for line in self.text.split("\n"):
            out.append(pos)
            pos += len(line) + 1
        return out

    def text_point(self, row, col): return self._starts()[row] + col

    def line(self, point):
        starts = self._starts()
        row = max(r for r, st in enumerate(starts) if st <= point)
        end = starts[row] + len(self.text.split("\n")[row])
        return _Region(starts[row], end)

    def text_to_layout(self, point):
        starts = self._starts()
        lines = self.text.split("\n")
        visual = 0
        for row, line in enumerate(lines):
            if starts[row] <= point <= starts[row] + len(line):
                col = point - starts[row]
                if self.wrap_cols and len(line.rstrip(" ")) > self.wrap_cols \
                        and col > self.wrap_cols:
                    visual += 1
                x = 0
                if self.wrap_cols and len(line.rstrip(" ")) > self.wrap_cols \
                        and col > self.wrap_cols:
                    x = (col - self.wrap_cols) * self.em_width()
                return (x, visual * 20)
            visual += 1
            if self.wrap_cols:
                visual += max(0, (len(line.rstrip(" ")) - 1)
                              // self.wrap_cols)
        return (0, visual * 20)

    def rowcol(self, point):
        starts = self._starts()
        row = max(r for r, st in enumerate(starts) if st <= point)
        return (row, point - starts[row])

    def layout_to_text(self, xy):
        row = max(0, min(int(xy[1] // 20), len(self.text.split("\n")) - 1))
        return self._starts()[row]

    def layout_extent(self):
        return (self.width_px, len(self.text.split("\n")) * 20)

    def is_valid(self): return not self.closed
    def sel(self): return [_Region(0, 0)]

    def settings(self):
        view = self

        class Settings(object):
            def get(self, key, default=None): return view._settings.get(key, default)
            def set(self, key, value): view._settings[key] = value
        return Settings()

    def run_command(self, name, args=None):
        if name == "select_all":
            return
        if name == "insert":
            self.text = args["characters"]

    def close(self):
        self.closed = True
        self._window._views.remove(self)


class FakeWindow(object):
    def __init__(self):
        self._views, self.layout, self.groups = [], None, 1

    def views(self): return list(self._views)
    def num_groups(self): return self.groups
    def views_in_group(self, g): return [v for v in self._views if getattr(v, "group", 0) == g]
    def set_layout(self, layout):
        self.layout = layout
        self.groups = len(layout["cells"])
    def set_view_index(self, view, group, index): view.group = group
    def focus_view(self, view): pass

    def new_file(self):
        view = FakeView(self)
        self._views.append(view)
        return view


class PluginSide(unittest.TestCase):
    """Caminho do plugin que fala com o Sublime, com vistas de mentira."""

    def setUp(self):
        mpl.PREVIEWS.clear()
        mpl.SOURCES.clear()
        self.window = FakeWindow()
        self.source = FakeView(self.window, "# Oi\n\n**x** e *y*\n", "a.md")
        self.window._views.append(self.source)
        _sublime.windows = lambda: [self.window]

    def toggle(self):
        cmd = mpl.MarkdownPreviewLocalToggleCommand()
        cmd.view = self.source
        cmd.run(None)

    def test_open_renders_and_close_cleans_up(self):
        self.toggle()
        self.assertEqual(self.window.num_groups(), 2)
        preview = self.window.views()[-1]
        self.assertEqual(preview.name(), "Pr\u00e9via: a.md")
        self.assertTrue(preview.read_only)
        expected, _ = mpl.render_markdown(self.source.text,
                                          mpl.preview_width(preview))
        self.assertEqual(preview.text, expected)
        self.assertIn("\u2039x\u203a", preview.text)      # negrito sem **
        self.assertNotIn("**", preview.text)
        self.toggle()                                       # fecha
        self.assertTrue(preview.closed)
        self.assertEqual(self.window.num_groups(), 1)
        self.assertEqual((mpl.PREVIEWS, mpl.SOURCES), ({}, {}))

    def test_edit_updates_preview(self):
        self.toggle()
        preview = self.window.views()[-1]
        self.source.text = "# Novo\n\n- item\n"
        mpl.refresh_preview(self.source, preview)
        self.assertIn("Novo", preview.text)
        self.assertIn("\u2022 item", preview.text)

    def test_rule_that_would_wrap_is_trimmed_to_fit(self):
        # coluna real mais estreita que a medida: a regua quebraria
        self.source.text = "# Titulo\n\n---\n\n```\ncodigo\n```\n"
        self.window._views.remove(self.source)
        self.source = FakeView(self.window, self.source.text, "a.md",
                               width_px=800)
        self.window._views.append(self.source)
        measured = None

        def toggle_with_cols(cols):
            cmd = mpl.MarkdownPreviewLocalToggleCommand()
            cmd.view = self.source
            FakeView.wrap_cols = cols
            cmd.run(None)
            return self.window.views()[-1]

        try:
            preview = toggle_with_cols(70)
        finally:
            FakeView.wrap_cols = None
        info = mpl.PREVIEWS[preview.id()]
        self.assertLessEqual(info["width"], 70)
        self.assertGreater(info["trim"], 0)
        # nenhuma linha de regua ficou maior que a coluna real
        for line in preview.text.split("\n"):
            if line and not line.strip("\u2500\u2550"):
                self.assertLessEqual(len(line), 70)
        # o ajuste e lembrado nas proximas atualizacoes
        FakeView.wrap_cols = 70
        try:
            mpl.refresh_preview(self.source, preview)
        finally:
            FakeView.wrap_cols = None
        self.assertEqual(mpl.PREVIEWS[preview.id()]["trim"], info["trim"])

    def test_no_trim_when_everything_fits(self):
        self.toggle()
        preview = self.window.views()[-1]
        self.assertEqual(mpl.PREVIEWS[preview.id()]["trim"], 0)

    def test_resize_refits_width(self):
        self.toggle()
        preview = self.window.views()[-1]
        before = mpl.PREVIEWS[preview.id()]["width"]
        preview.width_px = 400
        mpl.fit_width(self.window, preview.id())
        self.assertLess(mpl.PREVIEWS[preview.id()]["width"], before)

    def test_selection_change_marks_preview_for_resync(self):
        self.toggle()
        preview = self.window.views()[-1]
        mpl.PREVIEWS[preview.id()]["dirty"] = False
        mpl.MarkdownPreviewLocalListener().on_selection_modified_async(
            self.source)
        self.assertTrue(mpl.PREVIEWS[preview.id()]["dirty"])

    def test_orphan_preview_is_closed_after_reload(self):
        # vista restaurada pelo Sublime: mesmo nome, mas o plugin a desconhece
        stale = FakeView(self.window, "texto **antigo**", "Pr\u00e9via: README.md",
                         scratch=True)
        stale.group = 1
        self.window._views.append(stale)
        self.window.groups = 2
        keep = FakeView(self.window, "meu rascunho", "Pr\u00e9via: " "x")
        self.window._views.append(keep)           # nao e scratch: preservada
        mpl.close_orphan_previews()
        self.assertTrue(stale.closed)
        self.assertFalse(keep.closed)
        self.assertFalse(self.source.closed)
        self.assertEqual(self.window.num_groups(), 1)

    def test_live_preview_is_not_treated_as_orphan(self):
        self.toggle()
        preview = self.window.views()[-1]
        mpl.close_orphan_previews()
        self.assertFalse(preview.closed)


class Html(unittest.TestCase):
    def body(self, src, base_dir=None):
        return mpl_html.render_body(src, base_dir)

    def test_headings_get_unique_ids(self):
        out = self.body("# Título A\n\n## Título A\n\nSetext\n======")
        self.assertIn('<h1 id="título-a">', out)
        self.assertIn('<h2 id="título-a-1">', out)
        self.assertIn('<h1 id="setext">Setext</h1>', out)

    def test_html_in_markdown_is_escaped(self):
        out = self.body("<script>alert(1)</script> e <b>x</b>")
        self.assertNotIn("<script", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertNotIn("<b>", out)

    def test_br_is_allowed(self):
        self.assertIn("a<br>b", self.body("a<br>b"))
        self.assertIn("a<br>\nb", self.body("a  \nb"))

    def test_inline(self):
        out = self.body("**b** *i* ~~s~~ `c<d>` ***x***")
        for piece in ("<strong>b</strong>", "<em>i</em>", "<del>s</del>",
                      "<code>c&lt;d&gt;</code>",
                      "<strong><em>x</em></strong>"):
            self.assertIn(piece, out)

    def test_escaped_markup_stays_literal_and_safe(self):
        self.assertIn("*não*", self.body(r"\*não\*"))
        self.assertIn("&lt;", self.body(r"\<"))

    def test_links_and_unsafe_schemes(self):
        out = self.body("[a](https://x.y/z) [b](javascript:alert(1))")
        self.assertIn('<a href="https://x.y/z">a</a>', out)
        self.assertNotIn("javascript:", out)
        self.assertIn('<a href="#">b</a>', out)

    def test_bare_and_auto_links(self):
        out = self.body("veja https://x.y/a, e <https://z.w>.")
        self.assertIn('<a href="https://x.y/a">https://x.y/a</a>,', out)
        self.assertIn('<a href="https://z.w">https://z.w</a>.', out)
        # nao aninha <a> dentro do texto de um link
        out = self.body("[https://x.y](https://x.y)")
        self.assertEqual(out.count("<a "), 1)

    def test_relative_paths_resolve_from_the_document_folder(self):
        base = os.path.join(ROOT, "docs")
        out = self.body("![f](img/a%20b.png) [d](../x.md#s) [h](#top)", base)
        self.assertIn('src="file:', out)
        self.assertIn("img/a%20b.png", out)
        self.assertIn('href="file:', out)
        self.assertIn('href="#top"', out)
        self.assertIn("alt=\"f\"", out)
        # sem pasta base, nao inventa caminho
        self.assertIn('src="img/a.png"', self.body("![f](img/a.png)"))

    def test_table(self):
        out = self.body("| A | B |\n|:-:|--:|\n| 1 | **2** |\n| 3 |")
        self.assertIn('<th style="text-align:center">A</th>', out)
        self.assertIn('<th style="text-align:right">B</th>', out)
        self.assertIn("<td style=\"text-align:right\"><strong>2</strong></td>",
                      out)
        self.assertEqual(out.count("<tr>"), 3)     # cabecalho + 2 linhas

    def test_code_block_is_escaped(self):
        out = self.body("```python\nx = '<a>' # **n**\n```")
        self.assertIn('<pre><code class="language-python">', out)
        self.assertIn("&lt;a&gt;", out)
        self.assertNotIn("<strong>", out)

    def test_nested_lists_and_tasks(self):
        out = self.body("- a\n  - b\n    - c\n- d\n\n1. x\n2. y\n\n"
                        "- [x] feito\n- [ ] falta")
        self.assertIn("<ul><li>a<ul><li>b<ul><li>c</li></ul></li></ul></li>"
                      "<li>d</li></ul>", out)
        self.assertIn("<ol><li>x</li><li>y</li></ol>", out)
        self.assertIn('<input type="checkbox" disabled checked> feito', out)
        self.assertIn('<input type="checkbox" disabled> falta', out)

    def test_ordered_list_start_and_loose_list(self):
        out = self.body("3. a\n4. b")
        self.assertIn('<ol start="3">', out)
        out = self.body("- a\n\n- b")
        self.assertIn("<li><p>a</p></li>", out)

    def test_list_item_with_nested_paragraph_and_code(self):
        out = self.body("1. passo\n\n   ```\n   code\n   ```\n2. fim")
        self.assertIn("<pre><code>code</code></pre>", out)
        self.assertIn("<li>fim</li>", out.replace("<li><p>fim</p></li>",
                                                  "<li>fim</li>"))

    def test_blockquote_nested_and_alert(self):
        out = self.body("> um\n> > dois\n\n> [!WARNING]\n> cuidado **aqui**")
        self.assertIn("<blockquote><p>um</p><blockquote><p>dois</p>"
                      "</blockquote></blockquote>", out)
        self.assertIn('class="alert alert-warning"', out)
        self.assertIn("Aviso", out)
        self.assertIn("cuidado <strong>aqui</strong>", out)
        self.assertNotIn("[!WARNING]", out)

    def test_hr_front_matter_and_setext(self):
        out = self.body("---\ntitulo: x\n---\n\ntexto\n\n---\n\nfim")
        self.assertNotIn("titulo", out)
        self.assertIn("<hr>", out)
        out = self.body("---\nsem fechar")
        self.assertIn("sem fechar", out)

    def test_paragraph_stops_at_blocks(self):
        out = self.body("texto\n# T\ntexto2\n- item\ntexto3")
        self.assertEqual(out.count("<p>"), 2)
        self.assertIn("<ul><li>item", out)

    def test_document_is_self_contained(self):
        page = mpl_html.render_document("# Oi", "a <b>.md")
        self.assertTrue(page.startswith("<!DOCTYPE html>"))
        self.assertIn('<meta charset="utf-8">', page)
        self.assertIn("<title>a &lt;b&gt;.md</title>", page)
        self.assertIn("<style>", page)
        self.assertNotIn("<script", page)
        self.assertNotRegex(page, r'(src|href)="https?://')   # sem rede

    def test_readme_and_sample_convert(self):
        for name in ("README.md", os.path.join("tests", "exemplo.md")):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                page = mpl_html.render_document(f.read(), name, ROOT)
            self.assertIn("<h1", page)
            self.assertNotIn("<script", page)

    def test_fuzz_never_raises_or_leaks_html(self):
        pieces = ["# t", "- a", "  - b", "1. c", "> q", "```", "~~~",
                  "| a | b |", "|---|:-:|", "| 1 | 2 |", "---", "===",
                  "<script>x</script>", "**b** `c`", "  ind", "", "", "\t- x",
                  "- [ ] t", "[l](javascript:x)", "![i](a.png)", "a  ", "\\",
                  "> [!NOTE]", "[a](b", "**", "`", "_", "http://x.y/(a)."]
        rng = random.Random(11)
        for _ in range(500):
            src = "\n".join(rng.choice(pieces)
                            for _ in range(rng.randint(0, 25)))
            out = mpl_html.render_body(src, ROOT)
            self.assertNotIn("<script", out, src)
            self.assertNotIn('href="javascript', out, src)
            self.assertNotIn('src="javascript', out, src)


class BrowserCommand(unittest.TestCase):
    def setUp(self):
        self.window = FakeWindow()
        self.view = FakeView(self.window, "# Olá\n\n**mundo** [x](https://a.b)\n",
                             "")
        self.view.file_name = lambda: os.path.join(ROOT, "docs", "a b.md")
        self.window._views.append(self.view)
        self.opened = []
        self.real_open = mpl.open_in_browser
        self.real_tmp = mpl.tempfile.gettempdir
        self.tmp = tempfile.mkdtemp()
        mpl.tempfile.gettempdir = lambda: self.tmp
        mpl.open_in_browser = lambda path: self.opened.append(path) or True
        del ERRORS[:]

    def tearDown(self):
        mpl.open_in_browser = self.real_open
        mpl.tempfile.gettempdir = self.real_tmp
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_command(self):
        cmd = mpl.MarkdownPreviewLocalBrowserCommand()
        cmd.view = self.view
        cmd.run(None)

    def test_writes_html_and_opens_it_without_any_other_plugin(self):
        self.run_command()
        self.assertEqual(len(self.opened), 1)
        path = self.opened[0]
        self.assertTrue(path.startswith(self.tmp))
        self.assertTrue(path.endswith(".html"))
        with open(path, encoding="utf-8") as f:
            page = f.read()
        self.assertIn("<h1", page)
        self.assertIn("<strong>mundo</strong>", page)
        self.assertIn("<title>a b.md</title>", page)
        self.assertEqual(ERRORS, [])

    def test_same_document_reuses_the_same_file(self):
        self.run_command()
        self.run_command()
        self.assertEqual(self.opened[0], self.opened[1])
        self.assertEqual(len(os.listdir(os.path.dirname(self.opened[0]))), 1)

    def test_other_document_gets_another_file(self):
        self.run_command()
        self.view.file_name = lambda: os.path.join(ROOT, "outra", "a b.md")
        self.run_command()
        self.assertNotEqual(self.opened[0], self.opened[1])

    def test_unsaved_buffer_works(self):
        self.view.file_name = lambda: None
        self.view.set_name("rascunho")
        self.run_command()
        self.assertIn("rascunho", os.path.basename(self.opened[0]))

    def test_no_browser_reports_where_the_page_is(self):
        mpl.open_in_browser = lambda path: False
        self.run_command()
        self.assertEqual(len(ERRORS), 1)
        self.assertIn(".html", ERRORS[0])

    def test_does_not_depend_on_the_third_party_plugin(self):
        with open(os.path.join(ROOT, "Default (Windows).sublime-keymap"),
                  encoding="utf-8") as f:
            keymap = f.read()
        self.assertIn("markdown_preview_local_browser", keymap)
        self.assertNotIn('"markdown_preview"', keymap)


class ScrollSync(unittest.TestCase):
    """Cada linha tem 20px. line_map: 2 linhas da fonte -> 1 da previa."""

    def setUp(self):
        mpl.PREVIEWS.clear()
        mpl.SOURCES.clear()
        mpl.VIEWS.clear()
        mpl.POLL["running"] = False
        del TIMEOUTS[:]
        self.window = FakeWindow()
        self.source = FakeView(self.window, "\n".join("s%d" % i for i in range(100)))
        self.preview = FakeView(self.window, "\n".join("p%d" % i for i in range(50)))
        self.window._views += [self.source, self.preview]
        self.line_map = [i // 2 for i in range(100)]

    def sync(self, top):
        self.source.viewport = (0, top)
        mpl.sync_scroll(self.source, self.preview, self.line_map)
        return self.preview.viewport[1]

    def test_top_aligns_to_top(self):
        self.assertEqual(self.sync(0), 0)

    def test_start_of_a_group(self):
        self.assertEqual(self.sync(20 * 10), 20 * 5)

    def test_inside_a_group_is_interpolated(self):
        # fonte linha 11 = metade do grupo (linhas 10-11 -> previa 5)
        self.assertEqual(self.sync(20 * 11), 20 * 5 + 10)
        self.assertEqual(self.sync(20 * 11 + 10), 20 * 5 + 15)

    def test_monotonic_over_the_whole_document(self):
        last = -1
        for top in range(0, 20 * 100, 7):
            y = self.sync(top)
            self.assertGreaterEqual(y, last)
            last = y

    def test_empty_map_is_ignored(self):
        mpl.sync_scroll(self.source, self.preview, [])
        self.assertEqual(self.preview.viewport, (0, 0))

    def start(self):
        self.source.viewport = (0, 0)
        mpl.PREVIEWS[self.preview.id()] = {
            "source_id": self.source.id(), "line_map": self.line_map,
            "dirty": True}
        mpl.VIEWS[self.preview.id()] = (self.source, self.preview)
        mpl.start_polling()

    def tick(self):
        fn = TIMEOUTS.pop(0)
        fn()

    def test_poll_follows_scrolling_of_the_document(self):
        self.start()
        self.tick()                                  # primeira conferencia
        self.assertEqual(self.preview.viewport[1], 0)
        self.source.viewport = (0, 20 * 20)
        self.tick()
        self.assertEqual(self.preview.viewport[1], 20 * 10)
        self.assertEqual(len(TIMEOUTS), 1)           # segue vigiando

    def test_poll_does_not_undo_manual_scroll_of_the_preview(self):
        self.start()
        self.tick()
        self.preview.viewport = (0, 333)             # o usuario rolou a previa
        self.tick()                                  # a fonte nao mexeu
        self.assertEqual(self.preview.viewport[1], 333)

    def test_redraw_resyncs_even_if_document_did_not_move(self):
        self.start()
        self.tick()
        self.preview.viewport = (0, 333)
        mpl.PREVIEWS[self.preview.id()]["dirty"] = True
        self.tick()
        self.assertEqual(self.preview.viewport[1], 0)

    def test_poll_stops_when_nothing_to_watch(self):
        self.start()
        mpl.VIEWS.clear()
        self.tick()
        self.assertEqual(TIMEOUTS, [])
        self.assertFalse(mpl.POLL["running"])

    def test_poll_drops_closed_views_and_survives_errors(self):
        self.start()
        self.preview.close()
        self.tick()
        self.assertEqual(mpl.VIEWS, {})
        # erro na sincronia nao derruba o laco (e e avisado no console)
        self.setUp()
        self.start()
        self.source.viewport = (0, 5)
        self.source.layout_to_text = lambda xy: 1 / 0
        with mock.patch("builtins.print") as printed:
            self.tick()
        self.assertTrue(printed.called)
        self.assertEqual(len(TIMEOUTS), 1)

    def test_opening_the_preview_starts_watching_and_closing_stops(self):
        src = FakeView(self.window, "# Oi\n\ntexto\n", "a.md")
        self.window._views.append(src)
        cmd = mpl.MarkdownPreviewLocalToggleCommand()
        cmd.view = src
        cmd.run(None)
        self.assertEqual(len(mpl.VIEWS), 1)
        self.assertTrue(mpl.POLL["running"])
        cmd.run(None)                                # fecha
        self.assertEqual(mpl.VIEWS, {})
        self.tick()
        self.assertFalse(mpl.POLL["running"])


class PackageName(unittest.TestCase):
    """Instalado pelo Package Control, o pacote leva o nome do repositorio do
    GitHub; o plugin nao pode supor a pasta 'MarkdownPreviewLocal'."""

    REPO_NAME = "sublime-markdown-preview-local"

    def load_as(self, package):
        import importlib.util
        pkg = types.ModuleType(package)
        pkg.__path__ = [ROOT]
        name = package + ".markdown_preview_local"
        spec = importlib.util.spec_from_file_location(
            name, os.path.join(ROOT, "markdown_preview_local.py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules[package] = pkg
        sys.modules[name] = module
        self.addCleanup(lambda: [sys.modules.pop(k, None) for k in
                                 (package, name, package + ".mpl_html")])
        spec.loader.exec_module(module)
        return module

    def test_name_comes_from_the_package_it_was_loaded_in(self):
        module = self.load_as(self.REPO_NAME)
        self.assertEqual(module.PACKAGE, self.REPO_NAME)
        self.assertEqual(
            module.SYNTAX_PATH,
            "Packages/%s/MarkdownPreviewLocal.sublime-syntax" % self.REPO_NAME)
        self.assertEqual(
            module.COLOR_SCHEME_PATH,
            "Packages/%s/MarkdownPreviewLocal.sublime-color-scheme"
            % self.REPO_NAME)

    def test_development_folder_name_still_works(self):
        module = self.load_as("MarkdownPreviewLocal")
        self.assertEqual(module.PACKAGE, "MarkdownPreviewLocal")
        # modulo solto (testes): cai no nome da pasta de desenvolvimento
        self.assertEqual(mpl.PACKAGE, "MarkdownPreviewLocal")

    def test_preview_opens_with_syntax_and_colors_of_the_installed_name(self):
        module = self.load_as(self.REPO_NAME)
        window = FakeWindow()
        source = FakeView(window, "# Oi\n", "a.md")
        window._views.append(source)
        cmd = module.MarkdownPreviewLocalToggleCommand()
        cmd.view = source
        cmd.run(None)
        preview = window.views()[-1]
        self.assertEqual(
            preview.settings().get("syntax"),
            "Packages/%s/MarkdownPreviewLocal.sublime-syntax" % self.REPO_NAME)
        self.assertEqual(
            preview.settings().get("color_scheme"),
            "Packages/%s/MarkdownPreviewLocal.sublime-color-scheme"
            % self.REPO_NAME)

    def test_referenced_resources_exist_in_the_repository(self):
        for path in (mpl.SYNTAX_PATH, mpl.COLOR_SCHEME_PATH):
            self.assertTrue(
                os.path.isfile(os.path.join(ROOT, path.split("/")[-1])), path)

    def test_no_hardcoded_package_folder_in_the_code(self):
        for name in ("markdown_preview_local.py", "mpl_html.py"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                self.assertNotIn("Packages/MarkdownPreviewLocal", f.read())


class PackagingFiles(unittest.TestCase):
    """O que o Package Control instala vem do zip do GitHub (git archive)."""

    def read(self, name):
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            return f.read()

    def test_dev_only_files_are_left_out_of_the_installed_package(self):
        rules = [line.split() for line in
                 self.read(".gitattributes").splitlines() if line.strip()]
        ignored = set(r[0] for r in rules if "export-ignore" in r[1:])
        self.assertTrue({"tests", ".gitattributes", ".gitignore"} <= ignored)

    def test_files_the_plugin_needs_are_not_excluded(self):
        ignored = [line.split()[0] for line in
                   self.read(".gitattributes").splitlines()
                   if "export-ignore" in line]
        for needed in ("markdown_preview_local.py", "mpl_html.py",
                       "MarkdownPreviewLocal.sublime-syntax",
                       "MarkdownPreviewLocal.sublime-color-scheme",
                       "Default.sublime-commands",
                       "Default (Windows).sublime-keymap"):
            self.assertNotIn(needed, ignored)

    def test_package_root_is_the_repository_root(self):
        for needed in ("markdown_preview_local.py", "mpl_html.py",
                       "Default.sublime-commands"):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, needed)))

    def test_readme_explains_installation_and_the_name_in_the_list(self):
        text = self.read("README.md")
        self.assertIn("Package Control: Add Repository", text)
        self.assertIn("https://github.com/Alessandro-Franca01/"
                      "sublime-markdown-preview-local", text)
        self.assertIn("Package Control: Install Package", text)


class Sublime33Compat(unittest.TestCase):
    """O Sublime roda o plugin no Python 3.3 (sem .python-version)."""

    def test_no_syntax_newer_than_python_33(self):
        for name in ("markdown_preview_local.py", "mpl_html.py"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                code = "\n".join(l for l in f.read().split("\n")
                                 if not l.lstrip().startswith("#"))
            for needle in ("re.fullmatch", "default=", "f\"", "f'", ":=",
                           "nonlocal", "exist_ok", "html.unescape(",
                           "pathlib", "yield from"):
                if needle == "html.unescape(" and name == "mpl_html.py":
                    continue            # so dentro do helper com plano B
                self.assertNotIn(needle, code, (name, needle))


if __name__ == "__main__":
    unittest.main()
