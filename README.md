# Achar Legenda

> ## ⚠️ Programa 100% gratuito e sem fins lucrativos
> **É proibido vender ou cobrar por este aplicativo.** Se alguém tentou te vender, não pague: baixe de graça aqui no GitHub.

Aplicativo Windows que acha **legendas em português (Brasil)** para o seu filme ou série direto pelo **botão direito** no arquivo de vídeo — sem abrir navegador, sem caçar site por site.

**🌐 Site:** https://josh2d.github.io/achar-legenda/
**⬇️ Baixar:** [última versão nas Releases](https://github.com/josh2d/achar-legenda/releases/tag/v1.2.8)

## Como usar

1. Baixe o `AcharLegenda.exe` nas [Releases](https://github.com/josh2d/achar-legenda/releases/tag/v1.2.8) e abra **uma vez**. Ele se instala sozinho, mostra um avisinho e fecha — é assim mesmo.
2. Clique com o **botão direito** no arquivo do filme/série (no Windows 11, pode estar em **"Mostrar mais opções"**).
3. Passe o mouse em **"Achar legenda"**: abre uma caixinha com as legendas em português disponíveis — as que mais combinam com o seu arquivo vêm primeiro.
4. Clique na legenda que quiser: ela baixa e é salva na **mesma pasta do vídeo, com o mesmo nome + `.srt`**. O player (VLC, MPC etc.) reconhece sozinho.

**Pasta da série de uma vez:** clique com o botão direito numa pasta e escolha **"Achar legenda"** — abre uma janelinha com os vídeos da pasta e das subpastas (quem já tem legenda vem desmarcado, quem não tem vem marcado); aperte **"Baixar legendas"** e ele baixa a melhor legenda de cada um, um por um, com progresso e resuminho no fim.

Episódios escritos como `S01 E01` (com espaço), `S01.E01`, `S01-E01`, `1x01`, `Season 1 Episode 1` ou `Temporada 1 Episódio 1` são reconhecidos; se não houver legenda igualzinha ao arquivo, a caixinha mostra as outras pelo nome/título+episódio.

A busca é feita de três jeitos ao mesmo tempo: pela **impressão digital do arquivo** (um código tirado do comecinho e do finalzinho do vídeo — só o código é enviado ao OpenSubtitles, nunca o vídeo), **literalmente pelo nome do arquivo** (ex.: `Filme.2024.1080p.BluRay.x264-[YTS.GG]`) e pelo título/ano. Se o OpenSubtitles reconhecer a impressão digital, a legenda feita para o seu arquivo exato vem no topo, marcada com **"✔ igual ao seu arquivo"**, e as outras opções continuam listadas embaixo; se não reconhecer, a busca pelo nome continua como antes.

## O que ele faz

- Arquivo único `AcharLegenda.exe`: sem .bat, sem CMD, sem precisar instalar Python, sem pedir administrador.
- Submenu no botão direito do Windows (como o do NanaZip), com logo, cache de 30 minutos e **"Abrir Achar Legenda completo"** no fim da caixinha para a janela com busca manual, fontes e configurações.
- Fontes automáticas dentro do app: **OpenSubtitles, Addic7ed (séries), Moviesubtitles.org (filmes) e Subtitle Cat**. Com chave gratuita opcional: OpenSubtitles (API oficial), SubDL e SubSource. As demais (Legendei, Legendas.net, Podnapisi, TVsubtitles.net, YTS-Subs, Downsub) abrem a busca já preenchida no site, na aba **Fontes**.
- Download seguro: só arquivos de legenda (`.srt/.ass/.ssa/.vtt/.sub`) são extraídos de pacotes ZIP; executáveis e caminhos com `..` são rejeitados. Antes de substituir uma legenda existente, o app pergunta.
- Se o Windows/antivírus bloquear o executável do processo, o app abre automaticamente com o interpretador de reserva para funcionar de qualquer jeito.
- Sem assinatura digital: o Windows SmartScreen pode avisar na primeira vez (**"Mais informações" → "Executar assim mesmo"**).

Projeto inspirado no Legendas Brasil.


## 🔑 Chaves gratuitas (opcional)

O aplicativo já busca sem chave. Mas com uma **chave gratuita** sua, mais três fontes entram na busca automática dentro do aplicativo: **OpenSubtitles oficial** (limites melhores), **SubDL** e **SubSource**. Não precisa fazer nos três — pode fazer só em um.

**Onde colar no aplicativo (vale pros três):** botão direito num filme → passe o mouse em **"Achar legenda"** → clique em **"Abrir Achar Legenda completo"** → aba **Configurações**. Cole cada chave na sua caixinha e clique em **"Salvar chaves"**. Já vale na próxima busca.

1. **OpenSubtitles:** crie uma conta gratuita em `opensubtitles.com` (Sign Up, confirme pelo e-mail). Logado, clique no seu perfil → **API consumers** → **NEW CONSUMER**, coloque qualquer nome (ex.: Achar Legenda), ative **Allow anonymous** e clique em **Save**. Copie a Api-Key e cole no aplicativo.
2. **SubDL:** crie uma conta gratuita em `subdl.com`, abra o painel da conta na parte de API (`subdl.com/panel/api`), gere/copie a API key e cole no aplicativo. A conta gratuita dá 2.000 buscas e 50 downloads por dia.
3. **SubSource:** crie uma conta gratuita em `subsource.net`, abra o seu perfil/painel na aba API (`subsource.net/dashboard/profile`), gere/copie a API key e cole no aplicativo.

> ⚠️ A chave é como uma senha sua: **não compartilhe com ninguém**. Cole só dentro do aplicativo, onde ela fica guardada só no seu computador.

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
