# MarkdownPreviewLocal

Plugin leve de prévia de Markdown **dentro do Sublime Text**, criado
para o Alessandro em 19/12/2026. Sem dependências: só Python puro,
usando o que o Sublime já traz.

## Como usar

1. Abrir um arquivo `.md` no Sublime.
2. Apertar **Ctrl+Alt+M** (ou `Ctrl+Shift+P` e escolher
   *Markdown Preview Local: Abrir/Fechar Prévia*).
3. A prévia abre na coluna da direita, formatada com as cores do tema.
4. Editar à esquerda: a prévia atualiza sozinha e rola acompanhando
   o cursor.
5. Ctrl+Alt+M de novo fecha a prévia e volta para uma coluna.

Para a prévia **no navegador** (plugin MarkdownPreview, que já estava
instalado), o atalho é **Ctrl+Alt+B**: abre direto no Chrome, sem
passar pela paleta de comandos nem escolher conversor.

## O que ele formata

- Títulos com destaque e linha separadora
- Negrito, itálico, riscado e código inline, sem mostrar a marcação
- Blocos de código cercados, com o nome da linguagem
- Listas com marcador, listas numeradas e caixas de tarefa ☐/☑
- Tabelas alinhadas, com cabeçalho em destaque
- Links mostrando o texto e o endereço
- Citações e linhas horizontais
- Parágrafos e itens de lista juntados numa linha só, para a
  marcação que atravessa linhas funcionar

## Limites honestos

O Sublime não renderiza HTML numa aba, então a prévia é texto
formatado, não uma página web: não mostra imagens, o tamanho da
fonte é um só e tabelas muito largas podem quebrar a linha. Para a
prévia idêntica à web, continua valendo o MarkdownPreview no
navegador.

## Arquivos

- `markdown_preview_local.py` — o plugin inteiro
- `MarkdownPreviewLocal.sublime-syntax` — cores da prévia
- `MarkdownPreviewLocal.sublime-color-scheme` — esquema de cores claro
- `Default.sublime-commands` — comando na paleta
- `Default (Windows).sublime-keymap` — atalhos Ctrl+Alt+M e Ctrl+Alt+B

Instalado em
`%APPDATA%\Sublime Text\Packages\MarkdownPreviewLocal`.
Para desinstalar, apagar essa pasta.
