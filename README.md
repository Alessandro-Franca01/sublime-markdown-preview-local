# MarkdownPreviewLocal

Plugin leve de prévia de Markdown **dentro do Sublime Text**, criado
para o Alessandro em 19/12/2026. Sem dependências: só Python puro,
usando o que o Sublime já traz.

## Instalação pelo Package Control

Instala direto do GitHub e recebe as atualizações sozinho:

1. `Ctrl+Shift+P` → **Package Control: Add Repository** → colar
   `https://github.com/Alessandro-Franca01/sublime-markdown-preview-local`
2. `Ctrl+Shift+P` → **Package Control: Install Package** → procurar
   **`sublime-markdown-preview-local`** (o nome do pacote é o nome do
   repositório) e escolher.
3. Pronto: abra um `.md` e use Ctrl+Alt+M / Ctrl+Alt+B. As melhorias
   chegam pelo Package Control (ao abrir o Sublime, ou em
   **Package Control: Upgrade Package**).

Se o pacote não aparecer na lista, abra o console (menu *View > Show Console*) e procure
mensagens do Package Control: costumam ser erro de rede ou o limite de
consultas do GitHub, que passa sozinho depois de um tempo. Não instale
ao mesmo tempo uma cópia manual na pasta `Packages`: os comandos e
atalhos ficariam duplicados (apague a pasta `MarkdownPreviewLocal`
antes).

Para quem mantém o projeto: cada versão estável recebe uma tag semântica
na `master` (`v1.0.0`, `v1.0.1`, `v1.1.0`...), que é o que o Package
Control usa para identificar versões.

## Como usar

1. Abrir um arquivo `.md` no Sublime.
2. Apertar **Ctrl+Alt+M** (ou `Ctrl+Shift+P` e escolher
   *Markdown Preview Local: Abrir/Fechar Prévia*).
3. A prévia abre na coluna da direita, formatada com as cores do tema.
4. Editar à esquerda: a prévia atualiza sozinha.
5. Rolar a tela do documento (ou mover o cursor) rola a prévia junto,
   alinhada ao mesmo trecho, mesmo em documento longo. Rolar a prévia
   com o mouse não é desfeito, até a tela do documento se mexer de novo.
6. Ctrl+Alt+M de novo fecha a prévia e volta para uma coluna.

## Prévia no navegador

**Ctrl+Alt+B** (ou *Markdown Preview Local: Abrir no Navegador* na
paleta) gera uma página HTML completa e abre no navegador padrão. Não
depende de nenhum outro plugin.

- A página é um arquivo único, com o estilo embutido (claro ou escuro
  conforme o sistema), e fica em `%TEMP%\MarkdownPreviewLocal`. Abrir de
  novo o mesmo documento sobrescreve o arquivo, sem acumular.
- É um retrato do documento no momento do atalho (não atualiza
  sozinha): aperte Ctrl+Alt+B de novo para ver as mudanças.
- Funciona também em abas ainda não salvas.
- Imagens e links relativos (`![x](img/a.png)`, `[y](../b.md)`) são
  resolvidos a partir da pasta do arquivo.
- Títulos ganham âncora (`[ver](#secao)` funciona), e há tabelas,
  tarefas, listas aninhadas e alertas do GitHub (`> [!NOTE]`).
- HTML escrito dentro do Markdown é mostrado como texto, não
  executado (a única exceção é `<br>`).

## O que ele formata

- Títulos em quatro níveis (H1 e H2 com linha de régua na largura da
  coluna), inclusive no estilo `Texto` + `=====`
- Negrito, itálico, riscado e código inline, sem mostrar a marcação e
  com aninhamento (`**negrito com *itálico* dentro**`)
- Blocos de código como retângulo sombreado, com o nome da linguagem
  no cabeçalho (cercas de crase ou til)
- Listas com marcadores que mudam a cada nível, listas numeradas e
  caixas de tarefa ☐/☑
- Tabelas em caixa, com colunas alinhadas e respeitando `:--`, `:-:`
  e `--:`; se não couberem na coluna, viram linhas simples
- Citações, inclusive aninhadas, com formatação dentro
- Links mostrando só o texto, sublinhado (o endereço não aparece),
  imagens como `[imagem: texto]` e linhas horizontais
- Parágrafos e itens juntados numa linha só, para a marcação que
  atravessa linhas funcionar; quebra forçada (dois espaços ou `\`)
  é respeitada
- Front matter YAML escondido (só se estiver fechado)

A largura de réguas, blocos de código e tabelas acompanha a coluna da
prévia (entre 40 e 100 caracteres) e se ajusta quando a janela muda.
Se uma régua ainda assim quebrar em duas linhas, a prévia se estreita
sozinha até ela caber.

## Limites honestos

O Sublime não renderiza HTML numa aba, então a prévia é texto
formatado, não uma página web: não mostra imagens, o tamanho da
fonte é um só e linhas longas quebram sem recuo. Cada trecho de
negrito/itálico/link deixa uma coluna em branco de cada lado (o
marcador invisível). Para ver o documento como página web, use o
Ctrl+Alt+B.

## Arquivos

- `markdown_preview_local.py` — o plugin: prévia no Sublime, rolagem e
  comando do navegador
- `mpl_html.py` — conversor de Markdown para HTML (prévia no navegador)
- `tests/test_render.py` — testes do renderizador (rodam sem o Sublime):
  `py -3 -m unittest discover -s tests`
- `MarkdownPreviewLocal.sublime-syntax` — sintaxe da prévia (onde cada marcador vira cor)
- `MarkdownPreviewLocal.sublime-color-scheme` — esquema de cores claro (paleta e estilos)
- `Default.sublime-commands` — comandos na paleta
- `.gitattributes` — deixa `tests/` e arquivos de desenvolvimento fora do
  pacote instalado
- `Default (Windows).sublime-keymap` — atalhos Ctrl+Alt+M (prévia) e
  Ctrl+Alt+B (navegador)

Instalado pelo Package Control, fica no pacote
`sublime-markdown-preview-local` (desinstalar: **Package Control:
Remove Package**). Numa instalação manual, a pasta é
`%APPDATA%\Sublime Text\Packages\MarkdownPreviewLocal` (desinstalar:
apagar essa pasta). O plugin funciona com qualquer um dos dois nomes.
