# Achar Legenda

> ## ⚠️ Programa 100% gratuito e sem fins lucrativos
> **É proibido vender ou cobrar por este aplicativo.** Se alguém tentou te vender, não pague: baixe de graça aqui no GitHub.

Aplicativo Windows que acha **legendas em português (Brasil)** para o seu filme ou série direto pelo **botão direito** no arquivo de vídeo — sem abrir navegador, sem caçar site por site.

**🌐 Site:** https://josh2d.github.io/achar-legenda/
**⬇️ Baixar:** [última versão nas Releases](https://github.com/josh2d/achar-legenda/releases/latest)

## Como usar

1. Baixe o `AcharLegenda.exe` nas [Releases](https://github.com/josh2d/achar-legenda/releases/latest) e abra **uma vez**. Ele se instala sozinho, mostra um avisinho e fecha — é assim mesmo.
2. Clique com o **botão direito** no arquivo do filme/série (no Windows 11, pode estar em **"Mostrar mais opções"**).
3. Passe o mouse em **"Achar legenda"**: abre uma caixinha com as legendas em português disponíveis — as que mais combinam com o seu arquivo vêm primeiro.
4. Clique na legenda que quiser: ela baixa e é salva na **mesma pasta do vídeo, com o mesmo nome + `.srt`**. O player (VLC, MPC etc.) reconhece sozinho.

A busca é feita de dois jeitos ao mesmo tempo: **literalmente pelo nome do arquivo** (ex.: `Filme.2024.1080p.BluRay.x264-[YTS.GG]`) e pelo título/ano. Se existir uma legenda igualzinha à edição do seu arquivo, ela vem primeiro, marcada com **"✔ igual ao seu arquivo"**; se não tiver, vêm as mais parecidas e depois as outras do título. Se o arquivo tiver só o nome, a busca é só pelo nome.

## O que ele faz

- Arquivo único `AcharLegenda.exe`: sem .bat, sem CMD, sem precisar instalar Python, sem pedir administrador.
- Submenu no botão direito do Windows (como o do NanaZip), com logo, cache de 30 minutos e **"Abrir Achar Legenda completo"** no fim da caixinha para a janela com busca manual, fontes e configurações.
- Fontes automáticas dentro do app: **OpenSubtitles, Addic7ed (séries), Moviesubtitles.org (filmes) e Subtitle Cat**. Com chave gratuita opcional: OpenSubtitles (API oficial), SubDL e SubSource. As demais (Legendei, Legendas.net, Podnapisi, TVsubtitles.net, YTS-Subs, Downsub) abrem a busca já preenchida no site, na aba **Fontes**.
- Download seguro: só arquivos de legenda (`.srt/.ass/.ssa/.vtt/.sub`) são extraídos de pacotes ZIP; executáveis e caminhos com `..` são rejeitados. Antes de substituir uma legenda existente, o app pergunta.
- Se o Windows/antivírus bloquear o executável do processo, o app abre automaticamente com o interpretador de reserva para funcionar de qualquer jeito.
- Sem assinatura digital: o Windows SmartScreen pode avisar na primeira vez (**"Mais informações" → "Executar assim mesmo"**).

Projeto inspirado no Legendas Brasil.

## Uso responsável

Este aplicativo **não guarda nem distribui nenhuma legenda**: ele apenas procura nos sites públicos de legendas e baixa a que você escolher. Use para conteúdo próprio, liberado ou com permissão. Os créditos das legendas são de quem as criou e dos sites que as hospedam.

## Como foi feito

- **Python + Tkinter** — janela do aplicativo, busca nas fontes e download seguro (`app/`).
- **C (extensão COM do Explorer)** — o submenu no botão direito (`menu/`). A DLL não acessa a internet: um ajudante escondido busca em paralelo e grava um cache que a caixinha lê.
- **C (lançador)** — o `AcharLegenda.exe` único que prepara/atualiza a instalação e fecha sozinho (`build/launcher.c`, com o miniz para descompactar).
- Testes unitários em `tests/` e teste de ponta a ponta no Wine em `build/test-wine.sh` — o aplicativo é testado antes de cada entrega.

## Créditos

- Fontes de legendas: OpenSubtitles, Addic7ed, Moviesubtitles.org, Subtitle Cat, SubDL, SubSource, Legendei, Legendas.net, Podnapisi, TVsubtitles.net, YTS-Subs e Downsub.
- [Python](https://www.python.org/) e Tkinter — interpretador embutido no executável.
- [miniz](https://github.com/richgel999/miniz) — descompactação no lançador.
- Veja [`LICENCAS.md`](LICENCAS.md) para os avisos de licença.

## Licença e preço

Gratuito e sem fins lucrativos: **proibido vender ou cobrar** por este aplicativo. O código está aqui para quem quiser ver como foi feito.
