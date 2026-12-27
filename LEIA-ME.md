# Achar Legenda

Versão atual: **v1.2.8** — correção da busca por episódio:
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
- Abrir a v1.2.8 por cima das versões anteriores migra sem duplicar: sai o item
  “Buscar legendas”, entra “Achar legenda” com logo, mesmo CLSID,
  configuração/chaves preservadas. Se o submenu não registrar neste
  Windows, o app deixa o botão simples “Achar legenda” abrindo a
  janela completa, para ninguém ficar sem botão.
- A primeira abertura da caixinha pode demorar alguns segundos
  buscando na internet (nome literal do arquivo + título, em
  paralelo); depois o resultado fica guardado por 30 minutos e
  abre rapidinho. O cache é versionado: resultado guardado por
  versão antiga não é reaproveitado.
- No Gerenciador de Tarefas, o processo que busca/baixa/abre a
  janela aparece como **Achar Legenda** (aba Processos, com a logo;
  na aba Detalhes, `AcharLegenda.exe`). Parado, sem usar, não fica
  processo nenhum aberto. Se o Windows/antivírus bloquear esse
  executável (aconteceu no PC do Carlos na v1.2.2), o app abre
  automaticamente com o interpretador de reserva para funcionar de
  qualquer jeito; nesse caso o Gerenciador de Tarefas pode mostrar
  "Python" enquanto ele roda.
- Para remover: abra a janela completa (pelo fim da caixinha) e
  clique em **Remover submenu** (sai o item dos vídeos e o da
  pasta). Abrir o `AcharLegenda.exe` de novo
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
  + Python embutido enxuto, reaproveitando a técnica do Eu Quero Eu
  Posso sem alterar aquele projeto).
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
