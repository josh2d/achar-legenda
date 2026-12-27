# Achar Legenda

Versão atual: **v1.3.7** — num arquivo **.mkv**, o botão
direito mostra **Extrair legenda embutida** logo abaixo do
**Achar legenda**, também com setinha: abre uma caixinha com
as legendas de dentro do MKV (português primeiro, ex.:
"Português (Brasil) — Completa", "Português — Forçada",
"Inglês") e você clica na faixa que quiser extrair; ela sai
como `.srt` ao lado do vídeo, com o mesmo nome, sem precisar
de MKVToolNix/FFmpeg instalados. Legenda de imagem (tipo
PGS) aparece marcada como imagem e desabilitada. Só MKV
mesmo: em MP4 e outros formatos esse item não aparece. Se o
MKV não tiver legenda embutida, a caixinha avisa e oferece
buscar na internet. Na janela completa, buscando em
Português (Brasil), as legendas em inglês também são listadas,
sempre no fim da lista, depois de todas as em português (com
separador "— Em inglês —"; os importantes são os PT-BR). Na
caixinha do botão direito e na pasta da série continua só
português. Também é menos suspeito para o antivírus:
sem executável remendado (só o `pythonw.exe` original do
Python embutido, intacto), conteúdo embutido como recurso
do próprio .exe (nada anexado depois do fim do arquivo),
informações de versão completas e manifesto sem pedir
administrador. A caixinha também não fica mais presa num
erro velho: se uma busca falhar, abrir a caixinha de novo busca
de novo (erro não fica guardado), "não achei" vale só 3 minutos
e atualizar o aplicativo limpa os resultados guardados da
caixinha (configuração e chaves ficam). Se o OpenSubtitles recusar o download com a chave (limite do dia/login, erro 403), o aplicativo tenta sozinho outro jeito de baixar a MESMA legenda antes de mostrar erro. Baixando pela janela completa, o botão **Fechar** do pop-up “Legenda pronta!” fecha o aplicativo inteiro (e **Abrir pasta** abre a pasta e também fecha); pelos caminhos do botão direito, Fechar fecha só o pop-up.
 Quando a fonte avaliou
a legenda, a caixinha e a janela completa mostram a avaliação
em estrelas (ex.: **★ 4,8**, de 0 a 5) e, entre legendas
parecidas, as mais bem avaliadas vêm primeiro — a igual ao seu
arquivo continua no topo. Também reconhece episódio com espaço:
arquivos escritos como `S01 E01` (com espaço), `S01.E01`,
`S01-E01`, `1x01`, `Season 1 Episode 1` ou
`Temporada 1 Episódio 1` agora são reconhecidos; se não achar
legenda igualzinha ao arquivo, a caixinha mostra as outras pelo
nome/título+episódio. Também tem a **pasta da série de uma vez**:
botão direito numa pasta → **Achar legenda** → janelinha com os
vídeos da pasta e das subpastas (quem já tem legenda vem
desmarcado, quem não tem vem marcado) → **Baixar legendas** baixa
a melhor legenda de cada um, um por um, com progresso e
resuminho no fim. Também busca pela **impressão digital
do arquivo** (um código tirado do comecinho e do finalzinho do
vídeo; só o código é enviado ao OpenSubtitles, nunca o vídeo),
além de **literalmente pelo nome do arquivo** (ex.:
`Linda.Linda.Linda.2005.1080p.BluRay.x264.AAC5.1-[YTS.GG -
YTS.BZ]`) e pelo título/ano. Se o OpenSubtitles reconhecer a
impressão digital, a legenda feita para o arquivo exato vem no
topo, marcada com “✔ igual ao seu arquivo”, e as outras opções
continuam listadas embaixo; se não reconhecer (ou o arquivo for
pequeno demais), a busca pelo nome continua como antes.

Aplicativo Windows,
feito para o Carlos: clique com o botão direito num arquivo de
vídeo → passe o mouse em **Achar legenda** (com a logo do lado) →
abre a caixinha com as legendas em português (Brasil) disponíveis →
clique numa e ela é salva ao lado do vídeo, com o mesmo nome +
`.srt`. No fim da caixinha, **Abrir Achar Legenda completo** abre a
janela do app (busca manual, botão **Escolher pasta**,
fontes, configurações e remover o submenu).

- Arquivo único: `AcharLegenda.exe` (sem .bat, sem CMD, sem
  precisar instalar Python). Dar dois cliques nele só
  instala/atualiza o submenu, mostra um aviso curtinho que fecha
  sozinho em poucos segundos e encerra — o submenu continua
  funcionando no botão direito, sem janela aberta. Na primeira vez
  ele se prepara em `%LOCALAPPDATA%\BuscadorDeLegendas` (pasta
  interna mantida para preservar configuração/chaves/cache das
  versões anteriores) com barrinha de progresso e instala o submenu
  só para o usuário atual, sem pedir administrador.
- Abrir a v1.3.7 por cima das versões anteriores migra sem duplicar: sai o item
  “Buscar legendas”, entra “Achar legenda” com logo, mesmo CLSID,
  configuração/chaves preservadas. Se o submenu não registrar neste
  Windows, o app deixa o botão simples “Achar legenda” abrindo a
  janela completa, para ninguém ficar sem botão.
- A primeira abertura da caixinha pode demorar alguns segundos
  buscando na internet (nome literal do arquivo + título, em
  paralelo); depois o resultado fica guardado por 30 minutos e
  abre rapidinho. Erro de busca não fica guardado: abrir de novo
  tenta de novo. O cache é versionado e limpo ao atualizar:
  resultado guardado por versão antiga não é reaproveitado.
- No Gerenciador de Tarefas, o processo que busca/baixa/abre a
  janela aparece como **Python** (`pythonw.exe` original do Python
  embutido, sem remendo nenhum — a cópia renomeada das versões
  antigas virou gatilho de antivírus e saiu na v1.3.0; atualizar
  apaga essa cópia antiga). Parado, sem usar, não fica processo
  nenhum aberto.
- Para remover: abra a janela completa (pelo fim da caixinha) e
  clique em **Remover submenu** (sai o item dos vídeos, o da
  pasta e o de extrair do .mkv). Abrir o `AcharLegenda.exe` de novo
  reinstala.
- No Windows 11, itens clássicos do menu podem ficar em
  **Mostrar mais opções**.
- Sem assinatura digital: o Windows SmartScreen pode avisar na
  primeira vez ("Mais informações" → "Executar assim mesmo").

## Fontes (tabela enviada pelo Carlos)

Projeto inspirado no Legendas Brasil.

Automáticas dentro do app: OpenSubtitles, Addic7ed (séries),
Moviesubtitles.org (filmes) e Subtitle Cat (quando a legenda já
existe pronta no idioma).

Com chave gratuita opcional (Configurações): OpenSubtitles (API
oficial), SubDL e SubSource. Sem chave, essas e as demais
(Legendei, Legendas.net, Podnapisi, TVsubtitles.net, YTS-Subs,
Downsub) abrem a busca já preenchida no site, na
aba **Fontes**. Nenhuma chave vem embutida; as chaves ficam só no
`config.json` local do app.

## Segurança do download

Só arquivos de legenda (`.srt/.ass/.ssa/.vtt/.sub`) são extraídos de
pacotes ZIP; executáveis e caminhos com `..` são rejeitados. Em
pacote de temporada, o episódio certo é escolhido. Antes de
substituir uma legenda existente, o app pergunta — no modo
pasta, quem já tem legenda vem desmarcado e só é substituído se
você marcar de propósito.

## Créditos

| O que foi usado | Crédito / licença |
|---|---|
| Python | © Python Software Foundation — [Python Software Foundation License](https://docs.python.org/3/license.html) |
| Tk/Tkinter | Tcl/Tk — licença BSD-style |
| miniz | © Rich Geldreich e contribuidores — licença MIT |
| OpenSubtitles | Fonte de legendas (automática; API oficial com chave gratuita opcional) |
| Addic7ed | Fonte de legendas de séries (automática) |
| Moviesubtitles.org | Fonte de legendas de filmes (automática) |
| Subtitle Cat | Fonte de legendas (automática) |
| SubDL | Fonte de legendas (chave gratuita opcional) |
| SubSource | Fonte de legendas (chave gratuita opcional) |
| Legendei | Fonte de legendas (abre busca no site) |
| Legendas.net | Fonte de legendas (abre busca no site) |
| Podnapisi | Fonte de legendas (abre busca no site) |
| TVsubtitles.net | Fonte de legendas (abre busca no site) |
| YTS-Subs | Fonte de legendas (abre busca no site) |
| Downsub | Fonte de legendas (abre busca no site) |

As legendas pertencem a quem as criou/traduziu e aos sites que as
hospedam; o aplicativo apenas procura e baixa a legenda escolhida,
sem hospedar nem redistribuir legendas. Detalhes em
[`LICENCAS.md`](LICENCAS.md).

Projeto inspirado no Legendas Brasil.

## Desenvolvimento

- `app/app.py` — janela (Tkinter), modo instalar-e-fechar, helper
  do submenu e download; `app/legendas_core.py` — núcleo (parse do
  nome, fontes, download seguro, registro do menu).
- `build/make_process_exe.py` — gera `python/AcharLegenda.exe`
  (cópia do interpretador embutido com logo e informações de versão
  do app) para o processo aparecer como "Achar Legenda" no
  Gerenciador de Tarefas; `--inspect` confere os recursos do PE.
- `build/make_logo.py` — gera a logo (balão de legenda + lupa):
  `app/icon.png`, `app/icon.ico` multirresolução e
  `AcharLegenda-logo.png`.
- `build/build.sh` — monta o `AcharLegenda.exe` (launcher C + miniz
  + Python embutido enxuto, num arquivo único que se instala sozinho).
- `tests/test_core.py` — testes unitários:
  `python3 -m unittest discover -s tests -v`
- `menu/menu.c` — extensão COM do Explorer (submenu com logo via
  `MENUITEMINFO.hbmpItem`, ícone embutido na DLL por `menu/menu.rc`);
  sem rede na DLL: ela dispara o helper escondido
  (`app.py --submenu-search`), que busca em paralelo e grava cache
  JSON; clicar numa legenda dispara `app.py --download-cached`
  (download fora do Explorer) e “Abrir Achar Legenda completo”
  dispara `app.py --gui`.
- `build/test-wine.sh` — teste de ponta a ponta no Wine: cópia
  limpa (exe instala e fecha sozinho, submenu registrado), migração
  simulada da v1.1.0 sem duplicar, harness COM
  (`tests/menu_harness.c`) carregando a DLL de verdade, conferindo
  texto/logo do item, montando a caixinha e invocando uma legenda,
  com busca/download reais; janela completa abrindo e ficando
  aberta; remover/instalar.
