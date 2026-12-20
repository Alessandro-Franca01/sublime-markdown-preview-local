"""Testes do renderizador (sem o Sublime).

Rodar na raiz do projeto:  py -3 -m unittest discover -s tests -v
"""
import os
import random
import re
import sys
import types
import unittest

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
_sublime.set_timeout = lambda fn, ms=0: None          # nao executa sozinho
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

    def rowcol(self, point): return (point, 0)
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

    def test_selection_listener_scrolls_preview(self):
        self.toggle()
        preview = self.window.views()[-1]
        mpl.MarkdownPreviewLocalListener().on_selection_modified_async(
            self.source)
        self.assertEqual(preview.viewport[0], 0)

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


class Sublime33Compat(unittest.TestCase):
    """O Sublime roda o plugin no Python 3.3 (sem .python-version)."""

    def test_no_syntax_newer_than_python_33(self):
        with open(os.path.join(ROOT, "markdown_preview_local.py"),
                  encoding="utf-8") as f:
            code = "\n".join(l for l in f.read().split("\n")
                             if not l.lstrip().startswith("#"))
        for needle in ("re.fullmatch", "default=", "f\"", "f'", ":=",
                       "nonlocal"):
            self.assertNotIn(needle, code, needle)


if __name__ == "__main__":
    unittest.main()
