"""Núcleo do Achar Legenda: parse, fontes, download seguro.

Sem dependências externas (só biblioteca padrão do Python).
"""
import concurrent.futures
import gzip
import html as html_mod
import io
import json
import os
import re
import struct
import threading
import time
from collections import Counter
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib

VERSION = "1.3.7"
APP_NAME = "Achar Legenda"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 AcharLegenda/" + VERSION
)

def launch_mode(args):
    """Decide o que abrir a partir dos argumentos.

    Sem argumentos (dois cliques no .exe): instala/atualiza o submenu,
    mostra um aviso curtinho e fecha sozinho. Com --gui/--completo ou
    com o caminho de um vídeo: abre a janela completa e fica aberto.
    Com --pasta <pasta> (botão direito numa pasta): abre a janelinha
    da temporada, para baixar as legendas de vários vídeos de uma vez.
    """
    args = list(args or [])
    if "--extrair-faixa" in args:
        idx = args.index("--extrair-faixa")
        video = args[idx + 1] if idx + 1 < len(args) else None
        try:
            track = int(args[idx + 2])
        except (IndexError, ValueError):
            track = None
        return ("extrair-faixa", (video, track))
    if "--extrair" in args:
        idx = args.index("--extrair")
        video = args[idx + 1] if idx + 1 < len(args) else None
        return ("extrair", video)
    if "--pasta" in args:
        idx = args.index("--pasta")
        folder = args[idx + 1] if idx + 1 < len(args) else None
        return ("pasta", folder)
    video = None
    for arg in args:
        if arg and not arg.startswith("--"):
            video = arg
            break
    if video and os.path.isdir(video):
        return ("pasta", video)
    if "--gui" in args or "--completo" in args or "--demo" in args or video:
        return ("gui", video)
    return ("install-close", None)


VIDEO_EXTS = [".mkv", ".mp4", ".avi", ".mov", ".wmv", ".m4v", ".mpg",
              ".mpeg", ".ts", ".webm"]
SUBTITLE_EXTS = {".srt", ".ass", ".ssa", ".vtt", ".sub"}

# Submenu do Explorer (igual ao NanaZip): extensão COM registrada só
# no usuário atual. A DLL é versionada para a atualização não travar
# se o Explorer ainda tiver a DLL antiga carregada.
MENU_CLSID = "{7B3F2A91-4C6D-4E8A-9F21-5A8C3D6E1B47}"
MENU_DLL_NAME = "AcharLegendaMenu-%s.dll" % VERSION
MENU_LABEL = "Achar legenda"
# Executável do processo do app: o pythonw.exe ORIGINAL do Python
# embutido, sem remendo nenhum. Até a v1.2.9 havia uma cópia
# renomeada com recursos trocados ("Achar Legenda" no Gerenciador
# de Tarefas); o Windows Defender passou a bloquear o download
# como "Cavalo de Tróia" (falso positivo), e executável remendado
# é gatilho clássico de antivírus. Carlos aceitou aparecer
# "Python" no Gerenciador de Tarefas.
PROCESS_EXE_NAME = "pythonw.exe"
# Nome da cópia remendada das versões até a v1.2.9: a atualização
# apaga esse arquivo da pasta instalada.
LEGACY_PROCESS_EXE_NAME = "AcharLegenda.exe"
MENU_HANDLER_NAME = "AcharLegenda"
OLD_MENU_HANDLER_NAME = "BuscadorDeLegendas"  # v1.1.0 e anteriores
SIMPLE_MENU_KEY = "AcharLegenda"
# Botão direito numa pasta (e no fundo de uma pasta aberta): abre a
# janelinha da temporada. Item simples com logo, sem submenu.
FOLDER_MENU_KEYS = [
    "Software\\Classes\\Directory\\shell\\%s" % SIMPLE_MENU_KEY,
    "Software\\Classes\\Directory\\Background\\shell\\%s"
    % SIMPLE_MENU_KEY,
]
OLD_SIMPLE_MENU_KEY = "BuscadorDeLegendas"
SUBMENU_CACHE_TTL = 30 * 60  # sucesso: 30 min
# "Não achei" vale pouco: uma correção/atualização ou uma fonte que
# voltou não pode ficar escondida atrás de um vazio velho.
SUBMENU_CACHE_EMPTY_TTL = 3 * 60  # segundos
# Erro/timeout NÃO vale nada: abrir a caixinha de novo busca de novo.
# (Era o defeito da v1.2.8: um erro gravado prendia a caixinha em
# "Não consegui buscar agora" por 30 min, mesmo com a janela
# completa achando as legendas.)
SUBMENU_CACHE_ERROR_TTL = 0
# v17 CONGELADO desde a v1.3.6 (v1.3.7): o nome do cache NÃO muda
# mais a cada versão. Era o defeito provável no PC do Carlos: ao
# atualizar, o Explorer continua com a DLL ANTIGA carregada na
# memória (ela só sai reiniciando o Explorer/logando de novo), e a
# DLL antiga esperava o cache com o marcador da versão dela
# (faixas-v16-...) enquanto o helper novo gravava outro nome
# (faixas-v17-...) — a caixinha esperava um arquivo que nunca
# chegava, em TODOS os MKVs, enquanto a janela completa funcionava.
# Agora o marcador fica estável e o helper grava o mesmo resultado
# também nos nomes das versões recentes (CACHE_ALIAS_VERSIONS),
# para a DLL de qualquer versão recente achar o cache.
SUBMENU_CACHE_VERSION = "v17"
CACHE_ALIAS_VERSIONS = ("v14", "v15", "v16", "v17")
SUBMENU_MAX_ITEMS = 10
SUBMENU_LABEL_MAX = 90


def process_exe_path(install_dir, exists=None):
    """Caminho do executável do processo: pythonw.exe original."""
    return os.path.join(install_dir, "python", PROCESS_EXE_NAME)


def cleanup_legacy_files(install_dir):
    """Apaga executáveis que as versões antigas deixavam na pasta.

    Até a v1.2.9 o payload trazia a cópia remendada do interpretador
    (python/AcharLegenda.exe), o python.exe de console e os
    lançadores do venv — nenhum é usado. Tirar esses executáveis
    da pasta instalada deixa a instalação mais comum/transparente
    para o antivírus. Config, chaves e cache não são tocados.
    Retorna a lista de caminhos apagados.
    """
    targets = [
        os.path.join(install_dir, "python", LEGACY_PROCESS_EXE_NAME),
        os.path.join(install_dir, "python", "python.exe"),
        os.path.join(install_dir, "python", "Lib", "venv", "scripts",
                     "nt", "python.exe"),
        os.path.join(install_dir, "python", "Lib", "venv", "scripts",
                     "nt", "pythonw.exe"),
    ]
    # Restos ".antigo-*" de atualizações com arquivo em uso.
    for sub in ("app", "python"):
        folder = os.path.join(install_dir, sub)
        try:
            names = os.listdir(folder)
        except OSError:
            names = []
        for name in names:
            if ".antigo-" in name:
                targets.append(os.path.join(folder, name))
    removed = []
    for path in targets:
        try:
            os.unlink(path)
            removed.append(path)
        except OSError:
            pass
    return removed

LANGUAGES = {
    "pt-BR": {"label": "Português (Brasil)", "os_legacy": "pob",
              "os_api": "pt-BR", "subdl": "BR_PT",
              "addic7ed": "Portuguese (Brazilian)",
              "moviesub": ["brazilian", "portuguese"], "cat": "pt-BR"},
    "en": {"label": "English", "os_legacy": "eng", "os_api": "en",
           "subdl": "EN", "addic7ed": "English",
           "moviesub": ["english"], "cat": "en"},
    "pt-PT": {"label": "Português (Portugal)", "os_legacy": "por",
              "os_api": "pt-PT", "subdl": "PT",
              "addic7ed": "Portuguese",
              "moviesub": ["portuguese"], "cat": "pt"},
    "es": {"label": "Español", "os_legacy": "spa", "os_api": "es",
           "subdl": "ES", "addic7ed": "Spanish (Spain)",
           "moviesub": ["spanish"], "cat": "es"},
}

# Todas as plataformas da tabela enviada pelo Carlos.
SOURCES = [
    {"name": "OpenSubtitles", "mode": "automática",
     "note": "Maior acervo; busca pela impressão digital do arquivo, pelo nome e por título/ano. Chave oficial opcional melhora limites.",
     "search_url": "https://www.opensubtitles.com/en/search-all/q-{q}"},
    {"name": "SubDL", "mode": "com chave (opcional)",
     "note": "Várias versões de release. Sem chave, abre a busca no site.",
     "search_url": "https://subdl.com/search/{qslug}"},
    {"name": "Legendei", "mode": "abrir no site",
     "note": "Catálogo PT-BR. O site não respondeu à busca automática no teste.",
     "search_url": "https://legendei.to/?s={q}"},
    {"name": "SubSource", "mode": "com chave (opcional)",
     "note": "Releases alternativos. Sem chave, abre a busca no site.",
     "search_url": "https://subsource.net/search/{qslug}"},
    {"name": "Legendas.net", "mode": "abrir no site",
     "note": "PT-BR, mas o download pede login no site.",
     "search_url": "https://legendas.net/search?query={q}"},
    {"name": "Addic7ed", "mode": "automática (séries)",
     "note": "Episódios organizados por temporada/release.",
     "search_url": "https://www.addic7ed.com/search.php?search={q}&Submit=Search"},
    {"name": "Podnapisi", "mode": "abrir no site",
     "note": "Reserva multilíngue. Não respondeu à busca automática no teste.",
     "search_url": "https://www.podnapisi.net/subtitles/search/advanced?keywords={q}"},
    {"name": "TVsubtitles.net", "mode": "abrir no site",
     "note": "Séries por temporada/episódio; PT-BR limitado. Não respondeu no teste.",
     "search_url": "https://www.tvsubtitles.net/search.php?q={q}"},
    {"name": "Moviesubtitles.org", "mode": "automática (filmes)",
     "note": "Filmes, incluindo clássicos. PT-BR nem sempre existe.",
     "search_url": "https://www.moviesubtitles.org/search.php?q={q}"},
    {"name": "YTS-Subs", "mode": "abrir no site",
     "note": "Legendas de releases YTS/YIFY; busca do site é interativa.",
     "search_url": "https://yifysubtitles.ch/search?q={q}"},
    {"name": "Subtitle Cat", "mode": "automática (quando já existe)",
     "note": "Só baixa legenda já pronta no idioma; tradução automática fica no site.",
     "search_url": "https://www.subtitlecat.com/index.php?search={q}"},
    {"name": "Downsub", "mode": "abrir no site",
     "note": "Para vídeo online (ex.: YouTube), não para arquivo de filme/série.",
     "search_url": "https://downsub.com/"},
]


class SourceError(Exception):
    pass


class SearchErrors(dict):
    """Erros da busca, sabendo se foi falha total ou só parcial.

    A caixinha usa isso para o rótulo certo: 0 resultados sem falha
    total é "Nenhuma legenda em português encontrada"; "Não consegui
    buscar agora" só quando TODAS as buscas falharam; e "Demorou
    demais para buscar" quando todas estouraram o tempo.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.total_failure = False
        self.all_timeout = False


# ---------------------------------------------------------------- parse ----
_RELEASE_TOKENS = [
    "2160p", "1080p", "720p", "480p", "360p", "4k", "uhd", "hdr", "dv",
    "web-dl", "webdl", "webrip", "web", "bluray", "blu-ray", "bdrip",
    "brrip", "dvdrip", "hdtv", "amzn", "nf", "dsnp", "hmax", "atvp",
    "x264", "x265", "h264", "h265", "hevc", "avc", "aac", "aac5.1",
    "aac2.0", "ac3", "eac3", "dd5.1", "ddp5.1", "dd2.0", "ddp2.0",
    "dts", "dts-hd", "atmos", "remux", "proper", "repack",
    "extended", "unrated", "yts", "yify", "rarbg", "galaxyrg", "flux",
    "10bit", "multi", "dual", "dublado", "legendado", "internal",
]


def _clean_title(text):
    text = re.sub(r"[\[\]{}()]", " ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -")
    return text


_EDITION_RE = re.compile(
    r"(?<![A-Za-z0-9])("
    r"2160p|1080p|720p|480p|360p|4K|UHD|"
    r"BluRay|Blu-ray|WEB-DL|WEBDL|WEBRip|BDRip|BRRip|DVDRip|HDTV|"
    r"REMUX|WEB|"
    r"x264|x265|H\.?264|H\.?265|HEVC|AVC|"
    r"AAC5\.1|AAC2\.0|AAC|DDP5\.1|DD5\.1|DDP2\.0|DD2\.0|EAC3|AC3|"
    r"DTS-HD|DTS|Atmos|5\.1|"
    r"AMZN|NF|DSNP|HMAX|ATVP|MUBI|"
    r"YTS\.(?:GG|BZ|MX|AM|LT)|YTS|YIFY|RARBG|GalaxyRG"
    r")(?![A-Za-z0-9])", re.I)


# Temporada/episódio do jeito que os arquivos vêm escritos de verdade:
# S01E01, S01 E01, S01.E01, S01-E01, S01_E01, 1x01,
# "Season 1 Episode 1", "Temporada 1 Episódio 1" (com/sem acento).
# O caso do Carlos (print de 2026-12-26) era "STREET FIGHTER - S01 E01
# - The Adventure Begins (480p - BluRay)": com espaço, o parser antigo
# não reconhecia, o título ia poluído e a caixinha vinha vazia.
_EPISODE_PATTERNS = [
    re.compile(
        r"(?<![A-Za-z0-9])(?:season|temporada)[.\s_-]*(\d{1,2})"
        r"[.\s_-]*(?:episode|epis[oó]dio|ep\.?)[.\s_-]*(\d{1,3})"
        r"(?!\d)", re.I),
    re.compile(
        r"(?<![A-Za-z0-9])S(\d{1,2})[.\s_-]*E(\d{1,3})(?!\d)", re.I),
    re.compile(
        r"(?<![A-Za-z0-9])(\d{1,2})x(\d{2,3})(?!\d)", re.I),
]


def _episode_match(text):
    """Primeiro marcador de temporada/episódio do texto, ou None."""
    best = None
    for pattern in _EPISODE_PATTERNS:
        match = pattern.search(text or "")
        if match and (best is None or match.start() < best.start()):
            best = match
    return best


def _episode_markers(season, episode):
    """Formas compactas do episódio: s01e01, s1e01, 1x01."""
    return ("s%02de%02d" % (season, episode),
            "s%de%02d" % (season, episode),
            "%dx%02d" % (season, episode))


def _edition_tokens(stem, year=None, season=None, episode=None):
    """Tokens da edição na ordem do nome (1080p, BluRay, x264...).

    Só procura depois do ano/episódio, para um título que contenha
    uma palavra parecida (ex.: "Web") não virar token de edição.
    """
    start = 0
    if season is not None:
        m = _episode_match(stem)
        if m:
            start = m.end()
    elif year:
        m = re.search(r"\b%d\b" % year, stem)
        if m:
            start = m.end()
    tokens, seen = [], set()
    for match in _EDITION_RE.finditer(stem, start):
        token = match.group(1)
        key = token.lower().replace("-", "").replace(".", "")
        if key not in seen:
            seen.add(key)
            tokens.append(token)
    return tokens


def parse_filename(name):
    """Extrai título, ano, temporada/episódio e tokens de release."""
    base = os.path.basename(str(name))
    stem = re.sub(r"\.(mkv|mp4|avi|mov|wmv|m4v|mpg|mpeg|ts|webm|srt)$",
                  "", base, flags=re.I)
    work = stem
    season = episode = None
    m = _episode_match(work)
    if m:
        season, episode = int(m.group(1)), int(m.group(2))
        title_part = work[:m.start()]
        rest = work[m.end():]
    else:
        title_part, rest = work, ""
    year = None
    ym = re.search(r"\b(19\d{2}|20[0-4]\d)\b", title_part)
    if ym and season is None:
        year = int(ym.group(1))
        rest = title_part[ym.end():] + " " + rest
        title_part = title_part[:ym.start()]
    elif ym and season is not None:
        year = int(ym.group(1))
        title_part = title_part[:ym.start()] + title_part[ym.end():]
    # Remove tokens de release que sobraram no título.
    low_rest = (rest + " " + stem).lower().replace("_", "-")
    tokens = []
    for tok in _RELEASE_TOKENS:
        if re.search(r"(?<![a-z0-9])" + re.escape(tok) + r"(?![a-z0-9])",
                     low_rest):
            tokens.append(tok)
    group = None
    gm = re.search(r"\[([^\]]+)\]\s*$", stem.strip())
    if gm:
        # Ex.: "...AAC5.1-[YTS.GG - YTS.BZ]" — o grupo é o colchete.
        group = gm.group(1).strip()
    else:
        gm = re.search(r"-([A-Za-z0-9]{2,})$", stem.strip())
        # "-E03" no fim é o episódio (S01-E03), não grupo de release.
        if gm and gm.group(1).lower() not in ("dl",) and \
                not re.fullmatch(r"[Ss]?\d{1,2}[Ee]\d{1,3}|[Ee]\d{1,3}",
                                 gm.group(1)):
            group = gm.group(1)
    if group and group.lower() not in tokens:
        tokens.append(group.lower())
    episode_title = ""
    if season is not None:
        words = [w for w in _clean_title(rest).split()
                 if any(c.isalnum() for c in w)
                 and w.lower() not in _RELEASE_TOKENS
                 and not re.fullmatch(r"(19|20)\d{2}", w)]
        episode_title = " ".join(words)
    title = _clean_title(title_part)
    # Se o título ficou com token de qualidade no fim, corta.
    words = title.split()
    while words and words[-1].lower() in _RELEASE_TOKENS:
        words.pop()
    title = " ".join(words)
    edition = _edition_tokens(stem, year, season, episode)
    if group and not any(group.lower() in token.lower()
                         or token.lower() in group.lower()
                         for token in edition):
        edition.append(group)
    return {"title": title, "year": year, "season": season,
            "episode": episode, "episode_title": episode_title,
            "tokens": tokens, "group": group,
            "stem": stem, "edition_tokens": edition}


def normalize(text):
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def title_query(parsed):
    """Consulta clássica: título + ano, ou título + episódio."""
    query = (parsed.get("title") or "").strip()
    if parsed.get("season") is not None:
        query += " S%02dE%02d" % (parsed["season"], parsed["episode"])
    elif parsed.get("year"):
        query += " %d" % parsed["year"]
    return query.strip()


def literal_queries(parsed):
    """Consultas pelo nome do arquivo, do jeito que ele está escrito.

    Pedido do Carlos: buscar também literalmente igual ao nome do
    arquivo (ex.: "Linda.Linda.Linda.2005.1080p.BluRay.x264.AAC5.1-
    [YTS.GG - YTS.BZ]") para achar a legenda da mesma edição; se não
    tiver igualzinha, as outras do título aparecem depois. Se o
    arquivo tiver só o nome, as consultas são só o nome.

    Retorna [(tipo, consulta, rótulo em português)], sem duplicar.
    """
    stem = (parsed.get("stem") or parsed.get("title") or "").strip()
    if not stem:
        return []
    # Pontos/underscores viram espaços, menos os de números e
    # domínios/versões (AAC5.1 continua AAC5.1; YTS.GG vira YTS GG
    # só nesta variante — a exata mantém tudo como está).
    protected = re.sub(r"(?<!\d)(\d)\.(\d)(?!\d)",
                       r"\1<PONTO>\2", stem)
    spaces = re.sub(r"[._]+", " ", protected).replace("<PONTO>", ".")
    spaces = re.sub(r"\s+", " ", spaces).strip()
    edition = title_query(parsed)
    for token in parsed.get("edition_tokens") or []:
        if token.lower() not in edition.lower():
            edition = (edition + " " + token).strip()
    candidates = [
        ("literal", stem, "igual ao nome do arquivo"),
        ("literal-espacos", spaces, "nome do arquivo com espaços"),
        ("edicao", edition, "título + edição do arquivo"),
    ]
    queries, seen = [], set()
    for kind, query, label in candidates:
        query = re.sub(r"\s+", " ", query or "").strip()
        key = query.casefold()
        if query and key not in seen:
            seen.add(key)
            queries.append((kind, query, label))
    return queries


_LANG_TOKENS = {
    "pt", "br", "pob", "por", "portuguese", "brazilian", "portugues",
    "eng", "english", "ingles", "spa", "spanish", "espanol", "es",
    "fre", "fra", "french", "ger", "deu", "german", "ita", "italian",
    "sub", "subs", "subtitle", "subtitles", "legenda", "legendas",
}


def _release_tokens(text):
    """Tokens comparáveis de um nome de release/arquivo.

    Pontos, espaços, caixa e colchetes não importam: "Filme.2024.
    1080p.BluRay-[YTS.GG]" e "Filme 2024 1080p BluRay [YTS GG]"
    viram a mesma sequência. Sufixo de idioma (.pt-BR, -eng) e
    prefixo de faixa (Track03_) são removidos.
    """
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"\.(srt|ass|ssa|vtt|sub)$", "", text.strip(),
                  flags=re.I)
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    merged, i = [], 0
    pairs = {("web", "dl"): "webdl", ("blu", "ray"): "bluray",
             ("h", "264"): "h264", ("h", "265"): "h265",
             ("x", "264"): "x264", ("x", "265"): "x265",
             ("dts", "hd"): "dtshd"}
    while i < len(tokens):
        pair = tuple(tokens[i:i + 2])
        if pair in pairs:
            merged.append(pairs[pair])
            i += 2
        elif tokens[i] in ("aac", "dd", "ddp") and \
                i + 2 < len(tokens) and tokens[i + 1] in ("5", "2") \
                and tokens[i + 2] in ("1", "0"):
            merged.append(tokens[i] + tokens[i + 1] + tokens[i + 2])
            i += 3
        elif re.fullmatch(r"(aac|dd|ddp)[52]", tokens[i]) and \
                i + 1 < len(tokens) and tokens[i + 1] in ("1", "0"):
            # AAC5.1 / DD5.1 escritos com ponto: aac5 + 1 -> aac51.
            merged.append(tokens[i] + tokens[i + 1])
            i += 2
        elif tokens[i] == "5" and i + 1 < len(tokens) \
                and tokens[i + 1] == "1":
            merged.append("51")
            i += 2
        elif tokens[i] == "2" and i + 1 < len(tokens) \
                and tokens[i + 1] == "0":
            merged.append("20")
            i += 2
        else:
            merged.append(tokens[i])
            i += 1
    # Prefixo de faixa: track03, track 3, faixa2...
    while merged and re.fullmatch(r"(track|faixa)\d*", merged[0]):
        merged.pop(0)
        if merged and merged[0].isdigit() and len(merged[0]) <= 2:
            merged.pop(0)
    # Sufixo de idioma: ...-pt-BR, ....eng, ...(brazilian)
    while merged and merged[-1] in _LANG_TOKENS:
        merged.pop()
    return merged


_QUALITY_TOKENS = {"2160p", "1080p", "720p", "480p", "360p", "4k", "uhd"}
_SOURCE_TOKENS = {"bluray", "webdl", "webrip", "bdrip", "brrip",
                  "dvdrip", "hdtv", "remux", "web"}
_CODEC_TOKENS = {"x264", "x265", "h264", "h265", "hevc", "avc"}
_KNOWN_GROUPS = {"yts", "yify", "rarbg", "galaxyrg", "flux", "reward",
                 "mubi", "tyrant", "vxt", "mkvking", "lol", "dimension",
                 "evolve", "ntb", "playweb", "amzn", "nf", "dsnp"}


def _edition_features(tokens):
    token_set = set(tokens)
    return {
        "quality": token_set & _QUALITY_TOKENS,
        "source": token_set & _SOURCE_TOKENS,
        "codec": token_set & _CODEC_TOKENS,
        "audio": {t for t in token_set
                  if t.startswith(("aac", "dd", "eac3", "ac3", "dts"))
                  or t in ("atmos", "51")},
        "group": token_set & _KNOWN_GROUPS,
    }


def release_match(result, parsed):
    """Quão igual a legenda é ao nome/edição do arquivo do usuário.

    Retorna dict com exact (igualzinha), similarity 0..1, level
    (3 igual, 2 muito parecida, 1 parecida, 0 outra) e label.
    Qualidade/fonte diferentes (1080p vs 720p, BluRay vs WEBRip)
    derrubam o nível mesmo com o título igual.
    """
    file_tokens = _release_tokens(parsed.get("stem") or
                                  parsed.get("title"))
    candidates = []
    for text in (result.get("release"), result.get("file_name")):
        tokens = _release_tokens(text)
        if tokens and tokens not in candidates:
            candidates.append(tokens)
    if not file_tokens or not candidates:
        return {"exact": False, "similarity": 0.0, "level": 0,
                "label": ""}
    best = None
    file_counter = Counter(file_tokens)
    file_feats = _edition_features(file_tokens)
    for tokens in candidates:
        exact = tokens == file_tokens
        common = sum((file_counter & Counter(tokens)).values())
        precision = common / len(tokens) if tokens else 0
        recall = common / len(file_tokens) if file_tokens else 0
        similarity = (2 * precision * recall / (precision + recall)
                      if precision + recall else 0.0)
        feats = _edition_features(tokens)
        mismatch = {}
        for key in ("quality", "source", "codec", "group"):
            mismatch[key] = bool(file_feats[key] and feats[key]
                                 and not (file_feats[key] & feats[key]))
        score = similarity
        if exact:
            score += 10
        # Mesma qualidade/fonte vale mais que token solto igual.
        if file_feats["quality"] & feats["quality"]:
            score += 0.18
        if file_feats["source"] & feats["source"]:
            score += 0.22
        if file_feats["codec"] & feats["codec"]:
            score += 0.06
        if file_feats["group"] & feats["group"]:
            score += 0.10
        if mismatch["quality"]:
            score -= 0.30
        if mismatch["source"]:
            score -= 0.30
        if mismatch["codec"]:
            score -= 0.08
        if mismatch["group"]:
            score -= 0.10
        entry = (score, exact, similarity, mismatch, feats)
        if best is None or entry[0] > best[0]:
            best = entry
    _score, exact, similarity, mismatch, feats = best
    if exact:
        level, label = 3, "✔ igual ao seu arquivo"
    elif similarity >= 0.72 and not mismatch["quality"] \
            and not mismatch["source"]:
        level, label = 2, "muito parecida com seu arquivo"
    elif similarity >= 0.48 or (
            file_feats["quality"] & feats["quality"]
            and file_feats["source"] & feats["source"]):
        level, label = 1, "parecida com seu arquivo"
    else:
        level, label = 0, ""
    return {"exact": bool(exact), "similarity": round(similarity, 3),
            "level": level, "label": label, "mismatch": mismatch,
            "features": {k: sorted(v) for k, v in feats.items()},
            "file_features": {k: sorted(v)
                              for k, v in file_feats.items()}}


def score_result(result, parsed, lang, match=None):
    """Pontuação de qualidade do match (maior = melhor).

    A legenda igualzinha ao nome do arquivo ganha de todas; depois
    vêm as mais parecidas (mesma qualidade/fonte/grupo). Downloads
    só desempatam — nunca passam na frente de uma edição igual.
    """
    match = match or release_match(result, parsed)
    score = 0
    if result.get("lang") == lang:
        score += 100
    elif str(result.get("lang", "")).startswith("pt"):
        score += 40
    if match.get("exact"):
        score += 1000
    score += int(260 * float(match.get("similarity") or 0))
    score += 120 * int(match.get("level") or 0)
    feats = match.get("features") or {}
    file_feats = match.get("file_features") or {}
    mismatch = match.get("mismatch") or {}
    weights = {"quality": (55, -110), "source": (75, -140),
               "codec": (15, -30), "group": (35, -45)}
    for key, (bonus, penalty) in weights.items():
        if set(file_feats.get(key) or []) & set(feats.get(key) or []):
            score += bonus
        elif mismatch.get(key):
            score += penalty
    if set(file_feats.get("quality") or []) & \
            set(feats.get("quality") or []) and \
            set(file_feats.get("source") or []) & \
            set(feats.get("source") or []):
        score += 40  # mesma qualidade E mesma fonte: sincronia provável
    file_audio = set(file_feats.get("audio") or [])
    audio = set(feats.get("audio") or [])
    if file_audio & audio:
        score += 18
    elif file_audio and audio and any(
            a.startswith("aac") and b.startswith("aac")
            for a in file_audio for b in audio):
        score += 6  # AAC vs AAC5.1: perto, mas não igual
    release = normalize(result.get("release") or result.get("file_name"))
    if parsed.get("season") is not None:
        if result.get("season") == parsed["season"] and \
                result.get("episode") == parsed["episode"]:
            score += 60
        elif result.get("season") is not None:
            score -= 120
        compact = release.replace(" ", "")
        if any(marker in compact for marker in _episode_markers(
                parsed["season"], parsed["episode"])):
            score += 40
    if parsed.get("year") and result.get("year"):
        try:
            score += 30 if int(result["year"]) == parsed["year"] else -80
        except (TypeError, ValueError):
            pass
    episode_words = [w for w in
                     normalize(parsed.get("episode_title")).split()
                     if w not in _TITLE_STOPWORDS]
    if episode_words:
        haystack = set(normalize(
            (result.get("release") or "") + " " +
            (result.get("title") or "")).split())
        common_ep = sum(1 for w in episode_words if w in haystack)
        if common_ep == len(episode_words):
            score += 80  # nome do episódio bate: é este episódio
        elif common_ep:
            score += 30
    title_words = Counter(normalize(parsed.get("title")).split())
    rel_words = Counter(release.split())
    if title_words:
        common = sum((title_words & rel_words).values())
        score += int(30 * common / sum(title_words.values()))
    try:
        score += min(15, int(result.get("downloads") or 0) // 5000)
    except (TypeError, ValueError):
        pass
    # Avaliação só desempata entre legendas parecidas (máx. 10
    # pontos): nunca passa na frente da igual ao arquivo/hash.
    rating = rating_value(result)
    if rating is not None:
        score += int(round(rating * 2))
    return score


def rating_value(result):
    """Avaliação da legenda em escala de 0 a 5, ou None.

    O OpenSubtitles (legado e API oficial) avalia de 0 a 10;
    0/ausente quer dizer "ninguém avaliou" — não é nota zero e
    não vira estrela. As outras fontes automáticas não trazem
    avaliação, então devolvem None (nada é inventado).
    """
    try:
        value = float(str(result.get("rating")).replace(",", "."))
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    if value > 5:  # escala 0-10 do OpenSubtitles
        value = value / 2.0
    return min(5.0, value)


def rating_label(result):
    """'★ 4,8' quando a fonte avaliou; '' quando não avaliou."""
    value = rating_value(result)
    if value is None:
        return ""
    return "★ " + ("%.1f" % value).replace(".", ",")


def moviehash(path):
    """Impressão digital do OpenSubtitles (hash do arquivo).

    tamanho + soma dos primeiros 64KiB + soma dos últimos 64KiB,
    em palavras de 64 bits little-endian, módulo 2**64. Só esse
    código é enviado ao OpenSubtitles — nunca o vídeo.

    Retorna (hash, tamanho). Arquivo menor que 128KiB, ilegível ou
    que mudou durante a leitura: (None, tamanho) — quem chamou
    segue buscando pelo nome, sem erro na cara do usuário.
    """
    if not path or not os.path.isfile(path):
        return None, 0
    try:
        size = os.path.getsize(path)
    except OSError:
        return None, 0
    if size < 131072:
        return None, size
    chunk = 65536
    total = size
    try:
        with open(path, "rb") as f:
            for offset in (0, size - chunk):
                f.seek(offset)
                data = f.read(chunk)
                if len(data) != chunk:
                    return None, size
                for (word,) in struct.iter_unpack("<Q", data):
                    total = (total + word) & 0xFFFFFFFFFFFFFFFF
    except OSError:
        return None, size
    return "%016x" % total, size


# ------------------------------------------------------------ download -----
def extract_subtitle(data, season=None, episode=None):
    """Devolve (extensão, bytes, nome_interno) de zip/gz/arquivo cru.

    Rejeita executáveis e path traversal; em season pack escolhe o
    episódio certo.
    """
    if not data:
        raise SourceError("O download veio vazio.")
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except Exception:
            raise SourceError("O arquivo baixado está corrompido (gzip).")
    if data[:2] == b"PK":
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except Exception:
            raise SourceError("O arquivo baixado está corrompido (zip).")
        candidates = []
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if name.endswith("/"):
                continue
            parts = name.split("/")
            if ".." in parts or name.startswith("/") or \
                    re.match(r"^[a-zA-Z]:", name):
                continue  # path traversal: ignora a entrada
            ext = os.path.splitext(name)[1].lower()
            if ext not in SUBTITLE_EXTS:
                continue  # executáveis e outros arquivos: ignora
            if info.file_size > 20 * 1024 * 1024:
                continue
            candidates.append((name, ext, info))
        if not candidates:
            raise SourceError(
                "O pacote baixado não tinha legenda (.srt/.ass/.vtt).")
        chosen = None
        if season is not None and episode is not None:
            pats = [r"s%02d[.\s_-]*e%02d" % (season, episode),
                    r"s%d[.\s_-]*e%02d" % (season, episode),
                    r"%dx%02d" % (season, episode),
                    r"s%02d[.\s_-]*e%d\b" % (season, episode)]
            for name, ext, info in candidates:
                low = name.lower()
                if any(re.search(p, low) for p in pats):
                    chosen = (name, ext, info)
                    break
        if chosen is None:
            candidates.sort(key=lambda c: (c[1] != ".srt", -c[2].file_size))
            chosen = candidates[0]
        return chosen[1], zf.read(chosen[2]), chosen[0]
    # Arquivo cru: confere se parece legenda.
    head = data[:4096].decode("utf-8", "replace")
    if "-->" in head or "[Script Info]" in head or head.lstrip().startswith("WEBVTT"):
        ext = ".ass" if "[Script Info]" in head else \
            ".vtt" if head.lstrip().startswith("WEBVTT") else ".srt"
        return ext, data, "legenda" + ext
    raise SourceError("O arquivo baixado não parece uma legenda.")


def decode_subtitle_text(data):
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


# ---------------------------------------------------------------- http -----
def _quote_component(text, safe):
    """Codifica um pedaço de URL sem dupla codificação.

    Sequências %XX já válidas são preservadas (%20 não vira %2520);
    espaços, controles e não-ASCII viram %XX em UTF-8.
    """
    parts = re.split(r"(%[0-9A-Fa-f]{2})", str(text or ""))
    return "".join(
        part if re.fullmatch(r"%[0-9A-Fa-f]{2}", part)
        else urllib.parse.quote(part, safe=safe)
        for part in parts)


def normalize_url(url):
    """Deixa a URL segura para o urllib sem quebrar o que já está certo.

    Alguns sites (ex.: Subtitle Cat) entregam links com espaços
    literais — "...[YTS.GG - YTS.BZ]-pt-BR.srt" — e o urllib recusa
    ("URL can't contain control characters"). Aqui espaços, controles
    e acentos são codificados; separadores e caracteres que os
    servidores aceitam (colchetes, parênteses etc.) são preservados,
    e %20 já codificado não é codificado de novo.
    """
    if not url:
        return url
    url = str(url).strip()
    # urlsplit apaga tab/quebra de linha; codifica controles antes.
    url = re.sub(r"[\x00-\x1f\x7f]",
                 lambda m: "%%%02X" % ord(m.group(0)), url)
    parts = urllib.parse.urlsplit(url)
    netloc = _quote_component(parts.netloc, safe="@:[]-._~!$&'()*+,;=")
    path = _quote_component(parts.path, safe="/:@!$&'()*+,;=~._-[]")
    query = _quote_component(parts.query, safe="/?:@!$&'()*+,;=~._-[]")
    fragment = _quote_component(parts.fragment,
                                 safe="/?:@!$&'()*+,;=~._-[]")
    return urllib.parse.urlunsplit(
        (parts.scheme, netloc, path, query, fragment))


def _friendly_http_error(exc):
    """Erro de rede em português simples (sem despejar inglês cru)."""
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 404:
            return "o site não encontrou esse arquivo (erro 404)"
        if exc.code in (401, 403):
            return ("o site recusou o acesso (erro %d); pode ser "
                    "limite de downloads ou login" % exc.code)
        if exc.code == 429:
            return "o site pediu para esperar um pouco (limite de uso)"
        if exc.code >= 500:
            return "o site está com problema agora (erro %d)" % exc.code
        return "o site respondeu com erro %d" % exc.code
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, TimeoutError) or "timed out" in str(reason):
        return "o site demorou demais para responder"
    if isinstance(exc, (ValueError, urllib.error.URLError)) and \
            "control characters" in str(exc):
        return "o link dessa legenda veio com caracteres estranhos"
    return "não consegui falar com o site agora"


# A mesma página pode ser pedida por várias consultas (nome literal,
# com espaços, edição, título). Cache curto em memória, com trava por
# URL, evita repetir a requisição e mantém a busca dentro do teto.
_HTTP_CACHE = {}
_HTTP_CACHE_LOCKS = {}
_HTTP_CACHE_GUARD = threading.Lock()
_HTTP_CACHE_TTL = 120  # segundos
_HTTP_CACHE_MAX_BYTES = 5 * 1024 * 1024


def http_get(url, headers=None, timeout=25):
    hdrs = {"User-Agent": USER_AGENT,
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"}
    if headers:
        hdrs.update(headers)
    if hdrs.get("Referer"):
        hdrs["Referer"] = normalize_url(hdrs["Referer"])
    url = normalize_url(url)
    cache_key = (url, tuple(sorted(hdrs.items())))
    with _HTTP_CACHE_GUARD:
        lock = _HTTP_CACHE_LOCKS.setdefault(cache_key, threading.Lock())
    with lock:
        now = time.time()
        cached = _HTTP_CACHE.get(cache_key)
        if cached and cached[0] > now:
            return cached[1]
        req = urllib.request.Request(url, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                outcome = (resp.read(), resp.geturl(), resp.headers)
        except Exception as e:
            raise SourceError(_friendly_http_error(e))
        if len(outcome[0]) <= _HTTP_CACHE_MAX_BYTES:
            with _HTTP_CACHE_GUARD:
                if len(_HTTP_CACHE) > 256:
                    _HTTP_CACHE.clear()
                _HTTP_CACHE[cache_key] = (now + _HTTP_CACHE_TTL, outcome)
        return outcome


def http_json(url, headers=None, timeout=25):
    data, _, _ = http_get(url, headers, timeout)
    return json.loads(data.decode("utf-8", "replace"))


def _result(source, lang, release, download, **kw):
    r = {"source": source, "lang": lang, "release": release or "",
         "file_name": kw.pop("file_name", release or ""),
         "downloads": kw.pop("downloads", None),
         "rating": kw.pop("rating", None),
         "year": kw.pop("year", None),
         "season": kw.pop("season", None),
         "episode": kw.pop("episode", None),
         "download": download}
    r.update(kw)
    return r


_TITLE_STOPWORDS = {"the", "a", "an", "o", "a", "os", "as", "um",
                    "uma", "de", "do", "da", "dos", "das", "e", "and",
                    "of", "to", "in", "on"}


def _result_relevant(result, parsed, query_kind="titulo"):
    """Descarta resultado claramente de outro filme/episódio.

    Consulta literal pode trazer vizinhos errados (ex.: buscar
    "Linda Linda Linda ... YTS" e vir outro filme com "Linda").
    Ano informado diferente, episódio diferente ou título que não
    bate com o nome/metadado tiram o resultado da lista.
    """
    if parsed.get("season") is not None:
        if result.get("season") and (
                result["season"] != parsed["season"] or
                (result.get("episode") and
                 result["episode"] != parsed["episode"])):
            return False
        release = normalize(result.get("release") or
                            result.get("file_name")).replace(" ", "")
        if result.get("season") == parsed["season"] and \
                result.get("episode") == parsed["episode"]:
            return True
        if any(marker in release for marker in _episode_markers(
                parsed["season"], parsed["episode"])):
            return True
        if result.get("source") == "Addic7ed":
            return True  # página do episódio certo
        return query_kind == "titulo"
    if parsed.get("year") and result.get("year"):
        try:
            if int(result["year"]) != parsed["year"]:
                return False
        except (TypeError, ValueError):
            pass
    title_tokens = Counter(
        t for t in normalize(parsed.get("title")).split()
        if t not in _TITLE_STOPWORDS)
    if not title_tokens:
        return True
    if normalize(result.get("title")) == normalize(parsed.get("title")) \
            and result.get("title"):
        return True
    haystack = Counter(normalize(" ".join(
        str(result.get(key) or "")
        for key in ("release", "file_name", "title"))).split())
    if not (title_tokens - haystack):
        return True
    # Fonte de página específica do filme: o rótulo pode ser só o
    # idioma/release, mas a página já era a do título certo.
    if result.get("source") == "Moviesubtitles.org" and \
            normalize(result.get("title")):
        return True
    common = sum((title_tokens & haystack).values())
    needed = sum(title_tokens.values())
    # Na busca por título, aceita título traduzido/parcial; na
    # literal, exige o título inteiro para não poluir a lista.
    if query_kind == "titulo" and common >= max(1, (needed * 3 + 4) // 5):
        return True
    return False


# ------------------------------------------------------------- fontes ------
def _os_legacy_result(item, lang, hash_match=False):
    season = int(item.get("SeriesSeason") or 0) or None
    episode = int(item.get("SeriesEpisode") or 0) or None
    return _result(
        "OpenSubtitles", lang,
        item.get("SubFileName") or item.get("MovieReleaseName"),
        {"kind": "url", "url": item.get("SubDownloadLink")},
        file_name=item.get("SubFileName") or "",
        downloads=_to_int(item.get("SubDownloadsCnt")),
        rating=item.get("SubRating"),
        year=_to_int(item.get("MovieYear")),
        season=season, episode=episode,
        title=item.get("MovieName") or "",
        subtitle_id=str(item.get("IDSubtitleFile") or ""),
        hash_match=bool(hash_match))


_OS_LEGACY_HEADERS = {"User-Agent": "TemporaryUserAgent",
                      "X-User-Agent": "TemporaryUserAgent"}


def search_opensubtitles_legacy(parsed, lang, query=None):
    """OpenSubtitles sem chave, por texto (nome/título)."""
    code = LANGUAGES[lang]["os_legacy"]
    if query is None:
        query = title_query(parsed)
    url = ("https://rest.opensubtitles.org/search/query-%s/"
           "sublanguageid-%s" % (urllib.parse.quote(query), code))
    data = http_json(url, _OS_LEGACY_HEADERS)
    out, seen = [], set()
    if isinstance(data, list):
        for item in data:
            fid = item.get("IDSubtitleFile")
            if not fid or fid in seen:
                continue
            seen.add(fid)
            out.append(_os_legacy_result(item, lang))
    return out


def search_opensubtitles_hash_legacy(lang, movie_hash, size):
    """OpenSubtitles sem chave, só pela impressão digital.

    Tudo que volta desta consulta foi feito para este arquivo
    exato, então vem marcado hash_match (topo da lista, com selo).
    """
    code = LANGUAGES[lang]["os_legacy"]
    url = ("https://rest.opensubtitles.org/search/moviehash-%s/"
           "moviebytesize-%d/sublanguageid-%s"
           % (movie_hash, size, code))
    data = http_json(url, _OS_LEGACY_HEADERS)
    out, seen = [], set()
    if isinstance(data, list):
        for item in data:
            fid = item.get("IDSubtitleFile")
            if not fid or fid in seen:
                continue
            seen.add(fid)
            out.append(_os_legacy_result(item, lang, hash_match=True))
    return out


def search_opensubtitles_api(parsed, lang, api_key, query=None,
                            movie_hash=None):
    if movie_hash:
        # Só as legendas feitas para este arquivo exato
        # (moviehash_match=only); a resposta marca cada uma com
        # moviehash_match=true.
        params = {"languages": LANGUAGES[lang]["os_api"],
                  "moviehash": movie_hash,
                  "moviehash_match": "only"}
        url = ("https://api.opensubtitles.com/api/v1/subtitles?"
               + urllib.parse.urlencode(sorted(params.items())))
        headers = {"Api-Key": api_key, "Accept": "application/json",
                   "User-Agent": "AcharLegenda v" + VERSION}
        data = http_json(url, headers)
        out = []
        for item in data.get("data", []):
            attr = item.get("attributes", {})
            files = attr.get("files") or []
            if not files or attr.get("moviehash_match") is False:
                continue
            feat = attr.get("feature_details") or {}
            out.append(_result(
                "OpenSubtitles", lang,
                attr.get("release") or files[0].get("file_name"),
                {"kind": "os_api", "file_id": files[0].get("file_id")},
                file_name=files[0].get("file_name") or "",
                downloads=attr.get("download_count"),
                rating=attr.get("ratings"),
                year=feat.get("year"),
                season=feat.get("season_number"),
                episode=feat.get("episode_number"),
                title=feat.get("title") or "",
                subtitle_id=str(files[0].get("file_id") or ""),
                hash_match=True))
        return out
    params = {"query": query or parsed["title"],
              "languages": LANGUAGES[lang]["os_api"]}
    if parsed.get("season") is not None:
        params["type"] = "episode"
        params["season_number"] = parsed["season"]
        params["episode_number"] = parsed["episode"]
    else:
        params["type"] = "movie"
        if parsed.get("year"):
            params["year"] = parsed["year"]
    url = ("https://api.opensubtitles.com/api/v1/subtitles?"
           + urllib.parse.urlencode(params))
    headers = {"Api-Key": api_key, "Accept": "application/json",
               "User-Agent": "AcharLegenda v" + VERSION}
    data = http_json(url, headers)
    out = []
    for item in data.get("data", []):
        attr = item.get("attributes", {})
        files = attr.get("files") or []
        if not files:
            continue
        feat = attr.get("feature_details") or {}
        out.append(_result(
            "OpenSubtitles", lang,
            attr.get("release") or files[0].get("file_name"),
            {"kind": "os_api", "file_id": files[0].get("file_id")},
            file_name=files[0].get("file_name") or "",
            downloads=attr.get("download_count"),
            rating=attr.get("ratings"),
            year=feat.get("year"),
            season=feat.get("season_number"),
            episode=feat.get("episode_number"),
            title=feat.get("title") or "",
            subtitle_id=str(files[0].get("file_id") or ""),
            hash_match=False))
    return out


def search_subdl(parsed, lang, api_key, query=None):
    params = {"api_key": api_key,
              "film_name": query or parsed["title"],
              "languages": LANGUAGES[lang]["subdl"], "subs_per_page": 30}
    if parsed.get("season") is not None:
        params["type"] = "tv"
        params["season_number"] = parsed["season"]
        params["episode_number"] = parsed["episode"]
    else:
        params["type"] = "movie"
        if parsed.get("year"):
            params["year"] = parsed["year"]
    url = ("https://api.subdl.com/api/v1/subtitles?"
           + urllib.parse.urlencode(params))
    data = http_json(url)
    out = []
    for item in data.get("subtitles", []) or []:
        rel = item.get("release_name") or item.get("name") or ""
        out.append(_result(
            "SubDL", lang, rel,
            {"kind": "subdl", "url": item.get("url")},
            file_name=rel, downloads=item.get("downloads"),
            year=_to_int(item.get("year")),
            season=_to_int(item.get("season")),
            episode=_to_int(item.get("episode"))))
    return out


def search_subsource(parsed, lang, api_key, query=None):
    base = "https://api.subsource.net/api/v1"
    headers = {"X-API-Key": api_key, "Accept": "application/json"}
    search_text = query or parsed["title"]
    query = urllib.parse.urlencode({"query": search_text,
                                    "search": search_text})
    data = http_json(base + "/movies/search?" + query, headers)
    movies = data.get("data") or data.get("results") or \
        data.get("movies") or []
    if isinstance(movies, dict):
        movies = movies.get("data") or []
    out = []
    lang_names = {"pt-BR": ["brazilian", "portuguese"],
                  "en": ["english"], "pt-PT": ["portuguese"],
                  "es": ["spanish"]}[lang]
    for movie in movies[:3]:
        mid = movie.get("id") or movie.get("movieId") or movie.get("_id")
        if not mid:
            continue
        params = {"movieId": mid, "limit": 100}
        if parsed.get("season") is not None:
            params["season"] = parsed["season"]
        url = base + "/subtitles?" + urllib.parse.urlencode(params)
        try:
            sdata = http_json(url, headers)
        except Exception:
            continue
        subs = sdata.get("data") or sdata.get("subtitles") or []
        if isinstance(subs, dict):
            subs = subs.get("data") or []
        for item in subs:
            item_lang = str(item.get("language") or "").lower()
            if item_lang and not any(n in item_lang for n in lang_names):
                continue
            rel = (item.get("releaseInfo") or item.get("release_name")
                   or item.get("name") or "")
            sid = item.get("id") or item.get("_id")
            out.append(_result(
                "SubSource", lang, rel,
                {"kind": "subsource", "id": sid},
                file_name=rel, downloads=item.get("downloads"),
                year=_to_int(movie.get("year") or movie.get("releaseYear")),
                season=_to_int(item.get("season")),
                episode=_to_int(item.get("episode"))))
    return out


def search_addic7ed(parsed, lang):
    if parsed.get("season") is None:
        return None  # só séries: nem busca em filme
    show = re.sub(r"\s+", "_", parsed["title"].strip())
    url = ("https://www.addic7ed.com/serie/%s/%d/%d/x"
           % (urllib.parse.quote(show), parsed["season"],
              parsed["episode"]))
    data, final, _ = http_get(url)
    text = data.decode("utf-8", "replace")
    wanted = LANGUAGES[lang]["addic7ed"]
    out = []
    chunks = re.split(r'class="NewsTitle"', text)
    for chunk in chunks[1:]:
        vm = re.search(r"Version\s+([^,<]+)", chunk)
        version = html_mod.unescape(vm.group(1)).strip() if vm else ""
        for href, dlang in re.findall(
                r'href="(/original/\d+/\d+|/updated/\d+/\d+/\d+)"[^>]*>'
                r'.*?face-secondary">\s*<span[^>]*></span>\s*([^<]+)</div>',
                chunk, re.S):
            if dlang.strip() != wanted:
                continue
            out.append(_result(
                "Addic7ed", lang,
                "%s S%02dE%02d %s" % (parsed["title"], parsed["season"],
                                      parsed["episode"], version),
                {"kind": "url",
                 "url": urllib.parse.urljoin(final, href),
                 "referer": final},
                season=parsed["season"], episode=parsed["episode"]))
    return out


def search_moviesubtitles(parsed, lang, query=None):
    if parsed.get("season") is not None:
        return None  # só filmes: nem busca em episódio
    url = ("https://www.moviesubtitles.org/search.php?q="
           + urllib.parse.quote_plus(query or parsed["title"]))
    data, final, _ = http_get(url)
    text = data.decode("utf-8", "replace")
    movies = []
    for href, label in re.findall(
            r'href="(/movie-\d+\.html)"[^>]*>([^<]+)</a>', text):
        label = html_mod.unescape(label).strip()
        ym = re.search(r"\((\d{4})\)", label)
        year = int(ym.group(1)) if ym else None
        title = re.sub(r"\s*\(\d{4}\)\s*$", "", label)
        if normalize(title) == normalize(parsed["title"]) or \
                normalize(parsed["title"]) in normalize(title):
            movies.append((href, title, year))
    movies.sort(key=lambda m: 0 if parsed.get("year") and
                m[2] == parsed["year"] else 1)
    out = []
    wanted = LANGUAGES[lang]["moviesub"]
    for href, title, year in movies[:2]:
        data, final, _ = http_get(urllib.parse.urljoin(final, href))
        page = data.decode("utf-8", "replace")
        for shref, sid, label in re.findall(
                r'href="(/subtitle-(\d+)\.html)"[^>]*>(.*?)</a>',
                page, re.S):
            label = re.sub(r"\s+", " ",
                           re.sub(r"<[^>]+>", " ", label)).strip()
            low = label.lower()
            if not any(w in low for w in wanted):
                continue
            if lang == "pt-PT" and "brazilian" in low:
                continue
            out.append(_result(
                "Moviesubtitles.org", lang, label,
                {"kind": "url",
                 "url": urllib.parse.urljoin(
                     final, "/download-%s.html" % sid),
                 "referer": final},
                year=year, title=title))
    return out


def search_subtitlecat(parsed, lang, query=None):
    if query is None:
        query = title_query(parsed)
    url = ("https://www.subtitlecat.com/index.php?search="
           + urllib.parse.quote_plus(query))
    data, final, _ = http_get(url)
    text = data.decode("utf-8", "replace")
    details = []
    for href, label in re.findall(
            r'href="(subs/[^"]+\.html)"[^>]*>(.*?)</a>', text, re.S):
        label = re.sub(r"<[^>]+>", "", label).strip()
        if label and href not in [d[0] for d in details]:
            details.append((href, label))
    code = LANGUAGES[lang]["cat"]
    # Só abre páginas que são do filme/episódio certo, as mais
    # parecidas com o nome do arquivo primeiro (a busca do site
    # pode listar dezenas de vizinhos com uma palavra em comum).
    relevant = []
    for href, label in details:
        label_parsed = parse_filename(label)
        probe = {"source": "Subtitle Cat", "release": label,
                 "file_name": label, "title": "",
                 "year": label_parsed.get("year"),
                 "season": label_parsed.get("season"),
                 "episode": label_parsed.get("episode")}
        if _result_relevant(probe, parsed, "literal"):
            relevant.append(
                (release_match(probe, parsed)["similarity"], href, label,
                 probe))
    relevant.sort(key=lambda item: -item[0])
    out = []
    for _similarity, href, label, probe in relevant[:6]:
        try:
            data, dfinal, _ = http_get(urllib.parse.urljoin(final, href))
        except Exception:
            continue
        page = data.decode("utf-8", "replace")
        for srt in re.findall(r'href="([^"]+\.srt)"', page):
            if srt.lower().endswith("-%s.srt" % code.lower()):
                out.append(_result(
                    "Subtitle Cat", lang, label,
                    {"kind": "url",
                     "url": urllib.parse.urljoin(dfinal, srt),
                     "referer": dfinal},
                    file_name=urllib.parse.unquote(
                        os.path.basename(srt)),
                    season=probe.get("season") or parsed.get("season"),
                    episode=probe.get("episode") or parsed.get("episode"),
                    year=probe.get("year") or parsed.get("year")))
                break
    return out


def _to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _search_jobs(parsed, lang, config, video_path, hash_info=None):
    """Trabalhos de busca: impressão digital + nome literal + título.

    Cada fonte que aceita texto livre recebe as consultas literais
    (nome exato, com espaços, título+edição) e a consulta clássica
    por título/ano/episódio. O Addic7ed é página do episódio (não
    aceita texto de release): entra uma vez, e a ordenação escolhe
    a versão igual/parecida entre as listadas.
    Retorna [(id, fonte, tipo, consulta, rótulo, função)].
    """
    queries = literal_queries(parsed)
    title_q = title_query(parsed)
    if title_q and all(title_q.casefold() != q.casefold()
                       for _k, q, _l in queries):
        label = ("título + episódio" if parsed.get("season") is not None
                 else "título + ano" if parsed.get("year") else "título")
        queries = queries + [("titulo", title_q, label)]
    jobs = []

    def add(source, kind, query, label, fn):
        jobs.append(("%s|%s|%s" % (source, kind, query), source, kind,
                     query, label, fn))

    def add_queries(source, make_fn, include_title=True):
        for kind, query, label in queries:
            if kind == "titulo" and not include_title:
                continue
            add(source, kind, query, label, make_fn(kind, query))

    # Impressão digital primeiro: é a busca mais certeira (legenda
    # feita para este arquivo exato) e entra no topo com selo. Com
    # chave oficial usa a API (moviehash_match=only); sem chave,
    # a consulta por hash do OpenSubtitles legado.
    movie_hash, size = hash_info or (None, 0)
    if movie_hash:
        if config.get("opensubtitles_key"):
            add("OpenSubtitles (API oficial)", "hash", movie_hash,
                "impressão digital do arquivo",
                lambda: search_opensubtitles_api(
                    parsed, lang, config["opensubtitles_key"],
                    movie_hash=movie_hash))
        add("OpenSubtitles", "hash", movie_hash,
            "impressão digital do arquivo",
            lambda: search_opensubtitles_hash_legacy(
                lang, movie_hash, size))
    if config.get("opensubtitles_key"):
        add_queries(
            "OpenSubtitles (API oficial)",
            lambda kind, query: (lambda: search_opensubtitles_api(
                parsed, lang, config["opensubtitles_key"],
                query=None if kind == "titulo" else query)))
    add_queries(
        "OpenSubtitles",
        lambda kind, query: (lambda: search_opensubtitles_legacy(
            parsed, lang,
            query=None if kind == "titulo" else query)))
    if config.get("subdl_key"):
        add_queries(
            "SubDL",
            lambda kind, query: (lambda: search_subdl(
                parsed, lang, config["subdl_key"],
                query=None if kind == "titulo" else query)))
    if config.get("subsource_key"):
        add_queries(
            "SubSource",
            lambda kind, query: (lambda: search_subsource(
                parsed, lang, config["subsource_key"],
                query=None if kind == "titulo" else query)))
    if parsed.get("season") is not None:
        add("Addic7ed", "episodio", title_q, "página do episódio",
            lambda: search_addic7ed(parsed, lang))
    else:
        add_queries(
            "Moviesubtitles.org",
            lambda kind, query: (lambda: search_moviesubtitles(
                parsed, lang,
                query=None if kind == "titulo" else query)))
    add_queries(
        "Subtitle Cat",
        lambda kind, query: (lambda: search_subtitlecat(
            parsed, lang, query=None if kind == "titulo" else query)))
    return jobs


def search_all(parsed, lang, config=None, video_path=None, log=None,
               parallel=False, overall_timeout=25, max_workers=16):
    """Busca nas fontes automáticas/com chave. Retorna ordenado.

    Busca pelo nome literal do arquivo E pelo título/ano/episódio:
    a legenda igualzinha à edição do arquivo vem primeiro, depois
    as mais parecidas, depois as demais. Com parallel=True (helper
    do submenu e janela), tudo roda ao mesmo tempo com teto de
    overall_timeout segundos; consulta que passar do teto é
    descartada nesta rodada.
    """
    config = config or {}
    # Impressão digital do arquivo (só o código sai daqui, nunca o
    # vídeo). Arquivo pequeno/ilegível: segue só pelo nome.
    hash_info, hash_status = (None, 0), None
    if video_path:
        movie_hash, size = moviehash(video_path)
        if movie_hash:
            hash_info, hash_status = (movie_hash, size), "ok"
        elif size >= 131072 or not os.path.isfile(video_path):
            hash_status = "ilegivel"
        else:
            hash_status = "pequeno"  # inclui arquivo vazio (0 bytes)
    jobs = _search_jobs(parsed, lang, config, video_path, hash_info)
    lang_label = LANGUAGES.get(lang, {}).get("label", lang)
    stem = (parsed.get("stem") or parsed.get("title") or "").strip()
    has_edition = bool(parsed.get("edition_tokens")) or \
        normalize(stem) != normalize(title_query(parsed))
    if log and stem:
        if has_edition:
            log("Buscando igual ao nome do arquivo: %s" % stem)
            log("Também buscando pelo título: %s — se não tiver uma "
                "igualzinha, mostro as outras." % title_query(parsed))
        else:
            log("Buscando pelo nome do arquivo: %s" % stem)
    if log and hash_status == "ok":
        log("Também buscando pela impressão digital do arquivo "
            "(só o código é enviado, nunca o vídeo).")
    elif log and hash_status == "pequeno":
        log("Arquivo pequeno demais para a impressão digital; "
            "buscando pelo nome.")
    elif log and hash_status == "ilegivel" and video_path:
        log("Não consegui ler o arquivo para a impressão digital; "
            "buscando pelo nome.")
    outcomes = {}  # id do trabalho -> (found|None, erro|None)

    def run_one(job):
        job_id, _source, _kind, _query, _label, fn = job
        try:
            return job_id, fn(), None
        except Exception as e:
            return job_id, None, str(e)[:160]

    if parallel and len(jobs) > 1:
        executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=min(len(jobs), max(1, max_workers)))
        futures = {executor.submit(run_one, job): job[0] for job in jobs}
        try:
            for future in concurrent.futures.as_completed(
                    futures, timeout=overall_timeout):
                job_id, found, error = future.result()
                outcomes[job_id] = (found, error)
        except concurrent.futures.TimeoutError:
            pass
        for future, job_id in futures.items():
            if job_id not in outcomes:
                outcomes[job_id] = (None, "demorou demais para responder")
        executor.shutdown(wait=False, cancel_futures=True)
    else:
        for job in jobs:
            job_id, found, error = run_one(job)
            outcomes[job_id] = (found, error)

    results, errors = [], SearchErrors()
    hash_found = hash_empty = hash_error = False
    for job_id, source, kind, _query, label, _fn in jobs:
        found, error = outcomes.get(job_id, (None, "sem resposta"))
        if error is not None:
            errors["%s (%s)" % (source, label)] = error
            if kind == "hash":
                hash_error = True
            elif log:
                log("%s (%s): não consegui buscar agora (%s)."
                    % (source, label, error))
            continue
        if found is None:
            continue  # fonte não se aplica
        if kind == "hash":
            # Reconhecido pelo arquivo em si: não passa pelo filtro
            # de nome/título (vale até com o arquivo renomeado).
            relevant = [dict(r, found_by=[label]) for r in found]
            if relevant:
                hash_found = True
            else:
                hash_empty = True
            results.extend(relevant)
            continue
        # Filtra filme/episódio errado que a consulta literal trouxe.
        relevant = [dict(r, found_by=[label]) for r in found
                    if _result_relevant(r, parsed, kind)]
        if log:
            if relevant:
                log("%s (%s): %d legenda(s)."
                    % (source, label, len(relevant)))
            elif found:
                log("%s (%s): só veio legenda de outro título/ano, "
                    "descartei." % (source, label))
            else:
                log("%s (%s): busquei, mas não tem legenda em %s "
                    "nessa busca." % (source, label, lang_label))
        results.extend(relevant)
    applicable = [job for job in jobs
                  if outcomes.get(job[0], (None, "sem resposta"))[1]
                  is not None
                  or outcomes.get(job[0], (None, None))[0] is not None]
    failed = [job for job in applicable
              if outcomes.get(job[0], (None, "sem resposta"))[1]
              is not None]
    if applicable and len(failed) == len(applicable):
        errors.total_failure = True
        errors.all_timeout = all(
            "demorou demais" in str(
                outcomes.get(job[0], (None, ""))[1] or "")
            for job in failed)
    if log and hash_status == "ok":
        if hash_found:
            log("Impressão digital: o OpenSubtitles reconheceu este "
                "arquivo ✔ A legenda feita para ele vem primeiro.")
        elif hash_error:
            log("Impressão digital: não consegui conferir agora; "
                "buscando pelo nome.")
        elif hash_empty:
            log("Impressão digital: o OpenSubtitles não reconheceu "
                "este arquivo; buscando pelo nome.")

    for r in results:
        match = release_match(r, parsed)
        r["exact_match"] = match["exact"]
        r["match_level"] = match["level"]
        r["match_label"] = match["label"]
        r["similarity"] = match["similarity"]
        r["score"] = score_result(r, parsed, lang, match)
        if r.get("hash_match"):
            # Feita para este arquivo exato: selo e topo da lista,
            # com as outras opções continuando embaixo.
            r["exact_match"] = True
            r["match_level"] = 3
            r["match_label"] = "✔ igual ao seu arquivo"
            r["score"] += 2000
    # Deduplica: a mesma legenda pode vir da impressão digital, da
    # busca literal e da busca por título. Fica uma só — a do hash
    # quando houver — lembrando todos os jeitos que acharam.
    def _rank(r):
        return (bool(r.get("hash_match")),
                (r.get("download") or {}).get("kind") == "os_api",
                r.get("score") or 0)

    best, by_subtitle_id = {}, {}
    for r in results:
        key = (r["source"],
               tuple(_release_tokens(r.get("release") or
                                     r.get("file_name"))))
        current = best.get(key)
        subtitle_id = str(r.get("subtitle_id") or "")
        if current is None and subtitle_id:
            current = by_subtitle_id.get((r["source"], subtitle_id))
        if current is None:
            best[key] = r
            if subtitle_id:
                by_subtitle_id[(r["source"], subtitle_id)] = r
            continue
        found_by = list(current.get("found_by") or [])
        for label in r.get("found_by") or []:
            if label not in found_by:
                found_by.append(label)
        downloads = max(current.get("downloads") or 0,
                        r.get("downloads") or 0) or None
        winner = r if _rank(r) > _rank(current) else current
        # Guarda os OUTROS jeitos de baixar a MESMA legenda: se o
        # caminho principal falhar (ex.: API oficial com chave
        # recusando por limite, erro 403), o download tenta o
        # alternativo sozinho em vez de mandar o usuário tentar
        # outra legenda. Era o defeito do print do Carlos: a
        # legenda vinda sem chave perdia para a com chave e o
        # caminho que funcionava era descartado.
        loser = current if winner is r else r
        alts = []
        for cand in [loser.get("download")] + \
                list(loser.get("download_alt") or []) + \
                list(winner.get("download_alt") or []):
            if cand and cand != winner.get("download") \
                    and cand not in alts:
                alts.append(cand)
        if alts:
            winner["download_alt"] = alts
        winner["found_by"] = found_by
        winner["downloads"] = downloads
        ratings = [x for x in (rating_value(current), rating_value(r))
                   if x is not None]
        if ratings:
            winner["rating"] = max(ratings) * 2  # volta p/ escala 0-10
        if current.get("hash_match") or r.get("hash_match"):
            winner["hash_match"] = True
            winner["exact_match"] = True
            winner["match_level"] = 3
            winner["match_label"] = "✔ igual ao seu arquivo"
            if winner["score"] < 2000:
                winner["score"] += 2000
        # Aponta as duas chaves para o vencedor.
        for k, v in list(best.items()):
            if v is current or v is r:
                best[k] = winner
        best[key] = winner
        if subtitle_id:
            by_subtitle_id[(r["source"], subtitle_id)] = winner
        current_id = str(current.get("subtitle_id") or "")
        if current_id:
            by_subtitle_id[(current["source"], current_id)] = winner
    unique = []
    for r in best.values():
        if all(r is not u for u in unique):
            unique.append(r)
    ordered = sorted(
        unique,
        key=lambda r: (-int(bool(r.get("hash_match"))),
                       -int(bool(r.get("exact_match"))),
                       -int(r.get("match_level") or 0),
                       -r["score"],
                       -(rating_value(r) or 0),
                       -(r.get("downloads") or 0)))
    if log and ordered and ordered[0].get("hash_match"):
        pass  # já avisado no log da impressão digital
    elif log and stem and has_edition:
        if ordered and ordered[0].get("exact_match"):
            log("Achei uma legenda igualzinha ao seu arquivo — ela "
                "vem primeiro ✔")
        elif ordered:
            if parsed.get("season") is not None:
                log("Não achei uma igualzinha ao seu arquivo; "
                    "mostrando as outras legendas de %s."
                    % title_query(parsed))
            elif parsed.get("year"):
                log("Não achei uma igualzinha ao seu arquivo; "
                    "mostrando as outras legendas de %s (%d)."
                    % (parsed.get("title"), parsed["year"]))
            else:
                log("Não achei uma igualzinha ao seu arquivo; "
                    "mostrando as outras legendas de %s."
                    % parsed.get("title"))
    return ordered, errors


# Janela completa em PT-BR: inglês só no fim da lista (pedido do
# Carlos). A caixinha do submenu e o lote da pasta continuam só
# em português; isto vale só para a janela completa.
FULL_WINDOW_MAX_PT = 30
FULL_WINDOW_MAX_EN = 20
FULL_WINDOW_MAX_TOTAL = 50


def combine_full_window_results(pt_results, en_results):
    """PT-BR primeiro, inglês por último — sem exceção.

    Nem a legenda em inglês igualzinha ao arquivo (ou reconhecida
    pela impressão digital) passa na frente de uma PT-BR: os
    importantes são os PT-BR. Dentro de cada idioma a ordem da
    busca é preservada (igual ao arquivo e ★ continuam valendo).
    Duplicatas dentro do mesmo idioma são removidas e a lista tem
    teto sensato para a janela não virar bagunça.
    """
    def clean(results, lang, limit):
        out, seen = [], set()
        for r in results or []:
            if (r.get("lang") or lang) != lang:
                continue
            key = (r.get("source"),
                   tuple(_release_tokens(r.get("release") or
                                         r.get("file_name"))),
                   str(r.get("subtitle_id") or ""))
            if key in seen:
                continue
            seen.add(key)
            out.append(r)
            if len(out) >= limit:
                break
        return out

    pt = clean(pt_results, "pt-BR", FULL_WINDOW_MAX_PT)
    en = clean(en_results, "en",
               min(FULL_WINDOW_MAX_EN,
                   FULL_WINDOW_MAX_TOTAL - len(pt)))
    return pt + en


def search_full_window(parsed, lang, config=None, video_path=None,
                       log=None, parallel=True, overall_timeout=25,
                       search_fn=None):
    """Busca da janela completa.

    Em Português (Brasil), busca também em inglês — em paralelo,
    com a mesma cascata (impressão digital → nome completo →
    título+edição → título+episódio) — e lista o inglês sempre
    depois de todas as PT-BR. Falha/demora do inglês não esconde
    nem atrasa o resultado PT-BR além do teto overall_timeout.
    Em outro idioma escolhido, comportamento de sempre, sem
    forçar inglês no fim.
    """
    search = search_fn or search_all
    if lang != "pt-BR":
        return search(parsed, lang, config, video_path=video_path,
                      log=log, parallel=parallel,
                      overall_timeout=overall_timeout)
    if log:
        log("Na janela completa também listo as legendas em inglês, "
            "sempre depois das em português.")
    en_log = (lambda msg: log("Inglês: %s" % msg)) if log else None
    deadline = time.time() + overall_timeout
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)
    pt_future = executor.submit(
        search, parsed, "pt-BR", config, video_path=video_path,
        log=log, parallel=parallel,
        overall_timeout=overall_timeout, max_workers=8)
    en_future = executor.submit(
        search, parsed, "en", config, video_path=video_path,
        log=en_log, parallel=parallel,
        overall_timeout=overall_timeout, max_workers=8)
    try:
        pt_results, pt_errors = pt_future.result(
            timeout=max(1, deadline - time.time()))
    except Exception as e:
        pt_results, pt_errors = [], SearchErrors({"português": str(e)})
        pt_errors.total_failure = True
    en_results = []
    try:
        en_results, _en_errors = en_future.result(
            timeout=max(0, deadline - time.time()))
    except Exception:
        en_results = []
        if log:
            log("Não consegui buscar as legendas em inglês agora; "
                "mostrando as em português.")
    executor.shutdown(wait=False, cancel_futures=True)
    combined = combine_full_window_results(pt_results, en_results)
    pt_count = sum(1 for r in combined if r.get("lang") == "pt-BR")
    en_count = len(combined) - pt_count
    if log:
        log("Achei %d em português e %d em inglês; as em inglês "
            "ficam no fim da lista." % (pt_count, en_count))
    errors = pt_errors
    if combined and getattr(errors, "total_failure", False):
        # Achou (nem que seja só em inglês): não é falha total.
        errors.total_failure = False
        errors.all_timeout = False
    return combined, errors


def _download_attempts(result):
    """Jeitos de baixar esta legenda, em ordem de tentativa.

    O principal, os alternativos guardados na deduplicação e, para
    legenda só da API oficial, o download sem chave montado pelo
    ID do arquivo (dl.opensubtitles.org/en/download/file/<id>,
    conferido ao vivo). Assim, se a API com chave recusar por
    limite/login (403), a mesma legenda ainda baixa pelo outro
    caminho, sem o usuário precisar escolher outra.
    """
    attempts = []
    for cand in [result.get("download")] + \
            list(result.get("download_alt") or []):
        if cand and cand not in attempts:
            attempts.append(cand)
    for cand in list(attempts):
        if cand.get("kind") == "os_api" and cand.get("file_id"):
            legacy = {"kind": "url",
                      "url": "https://dl.opensubtitles.org/en/"
                             "download/file/%s" % cand["file_id"]}
            if legacy not in attempts:
                attempts.append(legacy)
    return attempts


def _download_once(result, dl, config):
    kind = dl.get("kind")
    if kind == "os_api":
        headers = {"Api-Key": config.get("opensubtitles_key", ""),
                   "Accept": "application/json",
                   "Content-Type": "application/json",
                   "User-Agent": "AcharLegenda v" + VERSION}
        body = json.dumps({"file_id": dl["file_id"]}).encode()
        req = urllib.request.Request(
            normalize_url(
                "https://api.opensubtitles.com/api/v1/download"),
            data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                info = json.loads(resp.read().decode("utf-8", "replace"))
        except Exception as e:
            raise SourceError(
                "o OpenSubtitles recusou o download com a chave "
                "(%s)" % _friendly_http_error(e))
        if not info.get("link"):
            raise SourceError(
                "o OpenSubtitles não liberou o download com a chave "
                "(limite de downloads do dia ou login)")
        data, _, _ = http_get(info["link"])
    elif kind == "subdl":
        url = dl.get("url") or ""
        if url.startswith("/"):
            url = "https://dl.subdl.com" + url
        headers = {}
        if config.get("subdl_key"):
            headers["x-api-key"] = config["subdl_key"]
        data, _, _ = http_get(url, headers)
    elif kind == "subsource":
        url = ("https://api.subsource.net/api/v1/subtitles/%s/download"
               % dl.get("id"))
        data, _, _ = http_get(
            url, {"X-API-Key": config.get("subsource_key", "")})
    elif kind == "url":
        headers = {}
        if dl.get("referer"):
            headers["Referer"] = dl["referer"]
        try:
            data, _, _ = http_get(dl["url"], headers)
        except SourceError as e:
            # O OpenSubtitles às vezes responde 401/429 por limite
            # momentâneo e libera segundos depois: tenta mais uma
            # vez antes de mostrar erro para o usuário.
            if not any(code in str(e)
                       for code in ("401", "429", "503")):
                raise
            time.sleep(2)
            data, _, _ = http_get(dl["url"], headers)
    else:
        raise SourceError("Esta legenda só pode ser baixada no site.")
    ext, data, inner = extract_subtitle(
        data, result.get("season"), result.get("episode"))
    text = decode_subtitle_text(data)
    if "-->" not in text and "[Script Info]" not in text \
            and "WEBVTT" not in text[:100]:
        # Veio página de erro disfarçada: não é a legenda. Falha
        # aqui para o próximo caminho de download ser tentado.
        raise SourceError("o site mandou um arquivo que não é legenda")
    return ext, data, inner


def download_result(result, config=None):
    """Baixa a legenda e devolve (extensão, bytes, nome_interno).

    Se o caminho principal falhar (403/401/429/limite), tenta os
    outros jeitos de baixar a MESMA legenda antes de mostrar erro.
    """
    config = config or {}
    attempts = _download_attempts(result)
    if not attempts:
        raise SourceError("Esta legenda só pode ser baixada no site.")
    errors = []
    for dl in attempts:
        try:
            return _download_once(result, dl, config)
        except Exception as e:
            errors.append(str(e))
    if any("OpenSubtitles" in e for e in errors):
        raise SourceError(
            "o OpenSubtitles recusou o download desta legenda "
            "(limite de downloads do dia ou login). Tente outra "
            "legenda da lista, de outra fonte, espere um pouco, ou "
            "confira no opensubtitles.com, no seu consumer, se o "
            "\"Allow anonymous\" está ativado")
    raise SourceError(errors[-1] if errors else
                      "não consegui baixar esta legenda")


# ------------------------------------------- pasta / temporada (lote) ----
FOLDER_MAX_VIDEOS = 200


def _natural_key(text):
    return [int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", text)]


def subtitle_beside(video_path):
    """Legenda que já existe ao lado do vídeo (mesmo nome), ou None."""
    folder = os.path.dirname(os.path.abspath(video_path))
    stem = os.path.splitext(os.path.basename(video_path))[0].lower()
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    for name in names:
        base, ext = os.path.splitext(name)
        if base.lower() == stem and ext.lower() in SUBTITLE_EXTS:
            return os.path.join(folder, name)
    return None


def scan_folder(folder, limit=FOLDER_MAX_VIDEOS):
    """Vídeos da pasta e das subpastas, prontos para a janelinha.

    Quem já tem legenda ao lado vem desmarcado (para não baixar de
    novo à toa); quem não tem vem marcado. Ordenado pelo caminho
    relativo, com episódios em ordem natural (E2 antes de E10).
    """
    folder = os.path.abspath(folder or "")
    found = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(
            (d for d in dirs if not d.startswith(".")),
            key=_natural_key)
        # Legendas desta pasta, para conferir sem reler o disco.
        subtitles = {}
        for name in files:
            base, ext = os.path.splitext(name)
            if ext.lower() in SUBTITLE_EXTS:
                subtitles.setdefault(base.lower(), name)
        for name in files:
            if os.path.splitext(name)[1].lower() not in VIDEO_EXTS:
                continue
            path = os.path.join(root, name)
            stem = os.path.splitext(name)[0]
            existing = subtitles.get(stem.lower())
            found.append({
                "path": path,
                "name": name,
                "rel": os.path.relpath(path, folder),
                "has_subtitle": bool(existing),
                "subtitle_path": (os.path.join(root, existing)
                                  if existing else None),
                "selected": not existing,
            })
    found.sort(key=lambda item: _natural_key(item["rel"]))
    total = len(found)
    return {"folder": folder, "items": found[:limit], "total": total,
            "limit": limit, "truncated": total > limit}


def download_best_subtitle(video_path, config=None, lang="pt-BR",
                           log=None, search_fn=None, download_fn=None):
    """Baixa a melhor legenda de um vídeo e salva ao lado dele.

    Mesma ordem de sempre: impressão digital no topo, depois
    igualzinha à edição, depois as mais parecidas. Se a primeira
    falhar no download, tenta as próximas da lista.
    """
    config = config or {}
    parsed = parse_filename(video_path)
    search = search_fn or search_all
    download = download_fn or download_result
    results, _errors = search(
        parsed, lang, config, video_path=video_path, log=log,
        parallel=True, overall_timeout=25)
    if not results:
        lang_name = {"pt-BR": "português"}.get(
            lang, LANGUAGES.get(lang, {}).get("label", lang))
        return {"ok": False, "video": video_path,
                "motivo": "não achei legenda em %s para este vídeo"
                          % lang_name}
    last_error = None
    for result in results[:10]:
        result = dict(result)
        if result.get("season") is None:
            result["season"] = parsed.get("season")
            result["episode"] = parsed.get("episode")
        try:
            ext, data, _inner = download(result, config)
            text = decode_subtitle_text(data)
            if "-->" not in text and "[Script Info]" not in text \
                    and "WEBVTT" not in text[:100]:
                raise SourceError(
                    "a legenda baixada veio estranha, sem tempos")
            dest = os.path.splitext(video_path)[0] + \
                (".srt" if ext == ".srt" else ext)
            with open(dest, "wb") as f:
                f.write(text.encode("utf-8"))
            return {"ok": True, "video": video_path, "dest": dest,
                    "source": result.get("source"),
                    "release": result.get("release"),
                    "bytes": len(text.encode("utf-8")),
                    "timestamps": text.count("-->")}
        except Exception as e:
            last_error = str(e)
    return {"ok": False, "video": video_path,
            "motivo": "achei legenda, mas não consegui baixar (%s)"
                      % (last_error or "erro desconhecido")[:120]}


def batch_summary_text(summary):
    baixadas = len(summary.get("baixadas") or [])
    sem = len(summary.get("sem") or [])
    if baixadas == 1:
        head = "Baixei 1 legenda"
    else:
        head = "Baixei %d legendas" % baixadas
    if sem == 0:
        return head + ", não ficou nenhum sem. ✔"
    if sem == 1:
        return head + ", 1 ficou sem legenda."
    return head + ", %d ficaram sem legenda." % sem


def run_batch(video_paths, config=None, lang="pt-BR", progress=None,
              log=None, download_one=None):
    """Baixa as legendas dos vídeos marcados, um por um.

    Falha num episódio não para os outros. progress(atual, total,
    video, resultado_ou_None) é chamado antes de cada vídeo (com
    resultado None) e depois dele (com o resultado).
    """
    config = config or {}
    one = download_one or download_best_subtitle
    videos = list(video_paths or [])
    summary = {"baixadas": [], "sem": [], "total": len(videos)}
    for index, video in enumerate(videos, start=1):
        if progress:
            progress(index, len(videos), video, None)
        try:
            result = one(video, config=config, lang=lang, log=log)
        except Exception as e:
            result = {"ok": False, "video": video,
                      "motivo": "deu um erro inesperado (%s)"
                                % str(e)[:120]}
        if result.get("ok"):
            summary["baixadas"].append(result)
        else:
            summary["sem"].append(result)
        if progress:
            progress(index, len(videos), video, result)
    summary["text"] = batch_summary_text(summary)
    return summary


def source_search_url(source, parsed):
    q = parsed["title"]
    if parsed.get("season") is not None:
        q += " S%02dE%02d" % (parsed["season"], parsed["episode"])
    elif parsed.get("year"):
        q += " %d" % parsed["year"]
    return normalize_url(source["search_url"].format(
        q=urllib.parse.quote_plus(q),
        qslug=urllib.parse.quote(re.sub(r"\s+", "-", q.lower()))))


# ------------------------------------------------- submenu / cache -------
def _fnv1a64(data):
    """FNV-1a 64 bits — a DLL do submenu calcula o mesmo valor."""
    h = 0xCBF29CE484222325
    for byte in data:
        h ^= byte
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def submenu_cache_filename(video_path, lang="pt-BR",
                           cache_version=None):
    """Nome do cache do submenu para este vídeo+idioma.

    A DLL (C) reproduz este cálculo: FNV-1a dos bytes UTF-8 de
    "<caminho>|<idioma>|cache-<versão>", em hexadecimal de 16
    dígitos. A versão do cache muda quando a busca muda (v2 =
    busca pelo nome literal do arquivo), para o resultado guardado
    por uma versão antiga nunca ser reaproveitado.
    """
    version = cache_version or SUBMENU_CACHE_VERSION
    key = ("%s|%s|cache-%s" % (video_path, lang,
                               version)).encode("utf-8")
    return "submenu-%s-%016x.json" % (version, _fnv1a64(key))


def submenu_cache_path(cache_dir, video_path, lang="pt-BR"):
    return os.path.join(
        cache_dir, submenu_cache_filename(video_path, lang))


def submenu_label(result):
    """Rótulo curto do item do submenu: ★★★ Fonte — release… ★ 4,8

    As primeiras estrelas dizem o quanto combina com o arquivo; a
    última, com número, é a avaliação da legenda na fonte (só
    quando a fonte avaliou de verdade).

    Truncado em ~90 caracteres e com & escapado como && (no menu do
    Windows, & sozinho vira atalho de teclado e some do texto).
    """
    level = int(result.get("match_level") or 0)
    if result.get("hash_match") or result.get("exact_match"):
        stars = "✔ igual ao seu arquivo ★★★"
    elif level >= 2:
        stars = "★★★"
    elif level == 1:
        stars = "★★"
    else:
        stars = "★"
    release = re.sub(r"\s+", " ",
                     str(result.get("release") or
                         result.get("file_name") or "")).strip()
    label = "%s %s — %s" % (stars, result.get("source") or "?", release)
    rating = rating_label(result)
    suffix = ("  " + rating) if rating else ""
    # A avaliação fica no fim e nunca é cortada: quem encolhe é o
    # nome da release.
    if len(label) + len(suffix) > SUBMENU_LABEL_MAX:
        label = label[:SUBMENU_LABEL_MAX - len(suffix) - 1].rstrip() + "…"
    return (label + suffix).replace("&", "&&")


def build_submenu_payload(video_path, lang, results, errors=None,
                          log_messages=None, now=None):
    now = time.time() if now is None else now
    items = []
    for result in (results or [])[:SUBMENU_MAX_ITEMS]:
        item = dict(result)
        item["label"] = submenu_label(result)
        items.append(item)
    status = ("ok" if items
              else "timeout" if getattr(errors, "all_timeout", False)
              else "error" if getattr(errors, "total_failure", False)
              else "empty")
    ttl = (SUBMENU_CACHE_TTL if status == "ok"
           else SUBMENU_CACHE_EMPTY_TTL if status == "empty"
           else SUBMENU_CACHE_ERROR_TTL)
    return {
        "version": VERSION,
        "video": video_path,
        "lang": lang,
        "created_at": now,
        "expires_at": now + ttl,
        "status": status,
        "items": items,
        "errors": errors or {},
        "log": log_messages or [],
    }


def write_submenu_cache(cache_path, payload):
    folder = os.path.dirname(os.path.abspath(cache_path))
    os.makedirs(folder, exist_ok=True)
    tmp_path = cache_path + ".tmp-%d" % os.getpid()
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp_path, cache_path)  # troca atômica: DLL nunca lê metade


def read_submenu_cache(cache_path):
    try:
        with open(cache_path, encoding="utf-8") as f:
            payload = json.load(f)
    except Exception:
        return None
    if not isinstance(payload, dict) or \
            not isinstance(payload.get("items"), list):
        return None
    return payload


def submenu_cache_fresh(payload, now=None):
    """Cache reaproveitável? Depende do status, não só do relógio.

    Sucesso vale 30 min; "não achei" vale 3 min; erro/timeout
    nunca é reaproveitado — a próxima abertura da caixinha busca
    de novo e se recupera sozinha.
    """
    if not payload:
        return False
    status = payload.get("status")
    if status not in ("ok", "empty"):
        return False
    now = time.time() if now is None else now
    ttl = (SUBMENU_CACHE_TTL if status == "ok"
           else SUBMENU_CACHE_EMPTY_TTL)
    try:
        created = float(payload.get("created_at") or 0)
        expires = float(payload.get("expires_at") or 0)
    except (TypeError, ValueError):
        return False
    # Confere pela idade também: payload velho com expires_at
    # generoso (gravado por versão anterior) não volta a valer.
    return expires > now and created > 0 and (now - created) <= ttl


def diagnostic_path(cache_dir):
    """diagnostico.txt na pasta do app (ao lado da pasta cache)."""
    if not cache_dir:
        return None
    folder = os.path.dirname(os.path.abspath(cache_dir)) \
        if os.path.basename(os.path.abspath(cache_dir)) == "cache" \
        else os.path.abspath(cache_dir)
    return os.path.join(folder, "diagnostico.txt")


def write_diagnostic(cache_dir, message):
    """Registro simples p/ Carlos mandar se a caixinha falhar.

    Uma linha por etapa (data, versão, arquivo, resultado, erro
    exato, tempos). Nunca grava chave nem conteúdo do vídeo e
    nunca levanta: diagnóstico não pode quebrar o helper.
    Tamanho limitado (corta o começo quando passa de 256 KB).
    """
    path = diagnostic_path(cache_dir)
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        line = "[%s] v%s %s\n" % (stamp, VERSION,
                                   str(message)[:600])
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)
        if os.path.getsize(path) > 256 * 1024:
            with open(path, encoding="utf-8", errors="replace") as f:
                tail = f.read()[-128 * 1024:]
            with open(path, "w", encoding="utf-8") as f:
                f.write(tail)
    except Exception:
        pass


def write_cache_aliases(cache_dir, kind, video_path, payload,
                        lang="pt-BR"):
    """Grava o payload nos nomes de cache das versões recentes.

    A DLL que o Explorer já tinha carregada antes da atualização
    espera o nome da versão dela; gravando em todos os nomes
    recentes, qualquer DLL recente acha o resultado do helper
    novo sem precisar reiniciar o Explorer.
    """
    if not cache_dir:
        return
    for version in CACHE_ALIAS_VERSIONS:
        if kind == "faixas":
            name = embedded_cache_filename(video_path, version)
        else:
            name = submenu_cache_filename(video_path, lang, version)
        try:
            write_submenu_cache(os.path.join(cache_dir, name), payload)
        except OSError:
            pass


def clear_submenu_cache(cache_dir):
    """Apaga os caches da caixinha (sem tocar config/chaves).

    Chamado ao instalar/atualizar: a caixinha nunca mostra
    resultado — nem erro — gravado pela versão anterior.
    Devolve quantos arquivos saíram.
    """
    removed = 0
    try:
        names = os.listdir(cache_dir)
    except OSError:
        return 0
    for name in names:
        if (name.startswith("submenu-")
                or name.startswith("faixas-")) and (
                name.endswith(".json") or ".json." in name):
            try:
                os.unlink(os.path.join(cache_dir, name))
                removed += 1
            except OSError:
                pass
    return removed


def submenu_search(video_path, lang="pt-BR", config=None, cache_dir=None,
                   force=False, overall_timeout=25, search_fn=None):
    """Helper do submenu: busca (paralelo) e grava o cache JSON.

    Retorna (payload, veio_do_cache, segundos). Nunca levanta: em
    erro, grava status "error" para a DLL mostrar item claro.
    """
    started = time.time()
    cache_path = submenu_cache_path(cache_dir, video_path, lang)
    if not force:
        payload = read_submenu_cache(cache_path)
        if submenu_cache_fresh(payload) and \
                payload.get("version") == VERSION and \
                payload.get("video") == video_path:
            return payload, True, time.time() - started
    # Se outro helper já está buscando o mesmo vídeo, espera ele.
    # Lock mais velho que o teto da busca é de helper morto: ignora
    # e busca, sem ficar preso esperando quem já morreu.
    lock_path = cache_path + ".lock"
    try:
        lock_age = time.time() - os.path.getmtime(lock_path)
    except OSError:
        lock_age = None
    if lock_age is not None and lock_age < overall_timeout + 5 \
            and not force:
        deadline = time.time() + overall_timeout + 3
        while time.time() < deadline:
            time.sleep(0.2)
            payload = read_submenu_cache(cache_path)
            if submenu_cache_fresh(payload) and \
                    payload.get("version") == VERSION and \
                    payload.get("video") == video_path:
                return payload, True, time.time() - started
    log_messages = []
    try:
        os.makedirs(cache_dir, exist_ok=True)
        with open(lock_path, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass
    try:
        parsed = parse_filename(video_path)
        fn = search_fn or search_all
        results, errors = fn(
            parsed, lang, config or {}, video_path=video_path,
            log=log_messages.append, parallel=True,
            overall_timeout=overall_timeout)
        payload = build_submenu_payload(
            video_path, lang, results, errors, log_messages)
    except Exception as e:
        payload = build_submenu_payload(video_path, lang, [], {},
                                        log_messages)
        payload["status"] = "error"
        payload["expires_at"] = payload["created_at"]  # não reaproveita
        payload["error"] = str(e)[:200]
    finally:
        try:
            os.unlink(lock_path)
        except OSError:
            pass
    payload["elapsed_ms"] = int((time.time() - started) * 1000)
    write_cache_aliases(cache_dir, "submenu", video_path, payload,
                        lang=lang)
    write_diagnostic(
        cache_dir,
        "busca caixinha: arquivo=%r status=%s itens=%d tempo=%dms"
        % (video_path, payload.get("status"),
           len(payload.get("items") or []), payload["elapsed_ms"]))
    return payload, False, time.time() - started



# ------------------------------------------- legenda embutida (MKV) --
# Leitor Matroska (EBML) em Python puro, só para extrair a legenda
# em português embutida num .mkv (pedido do Carlos, estilo
# gMKVExtractGUI, mas sem depender de MKVToolNix/FFmpeg no PC dele).
# Lê em streaming/seek: nunca carrega o filme inteiro na memória,
# só os blocos da faixa de legenda escolhida.

EXTRACT_MENU_KEY = "AcharLegendaExtrair"
EXTRACT_MENU_LABEL = "Extrair legenda embutida"

_MKV_TEXT_CODECS = {"S_TEXT/UTF8", "S_TEXT/ASS", "S_TEXT/SSA",
                    "S_TEXT/WEBVTT"}
_MKV_IMAGE_CODECS = {"S_HDMV/PGS", "S_VOBSUB", "S_DVBSUB",
                     "S_HDMV/TEXTST"}
# IDs EBML (como inteiros, já com o bit marcador).
_EBML_ID = 0x1A45DFA3
_SEGMENT_ID = 0x18538067
_SEEKHEAD_ID = 0x114D9B74
_INFO_ID = 0x1549A966
_TIMESTAMP_SCALE_ID = 0x2AD7B1
_TRACKS_ID = 0x1654AE6B
_TRACK_ENTRY_ID = 0xAE
_CLUSTER_ID = 0x1F43B675
_CUES_ID = 0x1C53BB6B
_TAGS_ID = 0x1254C367
_CHAPTERS_ID = 0x1043A770
_ATTACHMENTS_ID = 0x1941A469
_SEGMENT_LEVEL_IDS = {_SEEKHEAD_ID, _INFO_ID, _TRACKS_ID, _CLUSTER_ID,
                      _CUES_ID, _TAGS_ID, _CHAPTERS_ID,
                      _ATTACHMENTS_ID}


class MkvExtractError(Exception):
    """Erro simples, em português, ao extrair legenda do MKV."""

    def __init__(self, message, kind="erro"):
        super().__init__(message)
        self.kind = kind


def _ebml_read_id(f):
    first = f.read(1)
    if not first:
        return None
    b0 = first[0]
    if b0 == 0:
        raise MkvExtractError(
            "Este arquivo não parece um MKV válido.", "invalido")
    length = 1
    mask = 0x80
    while length <= 4 and not (b0 & mask):
        length += 1
        mask >>= 1
    if length > 4:
        raise MkvExtractError(
            "Este arquivo não parece um MKV válido.", "invalido")
    rest = f.read(length - 1)
    if len(rest) != length - 1:
        raise MkvExtractError(
            "Este MKV parece cortado/incompleto.", "invalido")
    return int.from_bytes(first + rest, "big")


def _ebml_read_size(f):
    """Tamanho EBML; None = tamanho desconhecido (até o pai acabar)."""
    first = f.read(1)
    if not first:
        raise MkvExtractError(
            "Este MKV parece cortado/incompleto.", "invalido")
    b0 = first[0]
    if b0 == 0:
        raise MkvExtractError(
            "Este arquivo não parece um MKV válido.", "invalido")
    length = 1
    mask = 0x80
    while length <= 8 and not (b0 & mask):
        length += 1
        mask >>= 1
    if length > 8:
        raise MkvExtractError(
            "Este arquivo não parece um MKV válido.", "invalido")
    rest = f.read(length - 1)
    if len(rest) != length - 1:
        raise MkvExtractError(
            "Este MKV parece cortado/incompleto.", "invalido")
    value = b0 & (mask - 1)
    for byte in rest:
        value = (value << 8) | byte
    if value == (1 << (7 * length)) - 1:
        return None  # desconhecido
    return value


def _ebml_read_element(f, end):
    """(id, início_dos_dados, fim) ou None se acabou o pai."""
    pos = f.tell()
    if pos >= end:
        return None
    elem_id = _ebml_read_id(f)
    if elem_id is None:
        return None
    size = _ebml_read_size(f)
    data_start = f.tell()
    elem_end = end if size is None else min(end, data_start + size)
    return elem_id, data_start, elem_end


def _ebml_uint(f, start, end):
    f.seek(start)
    data = f.read(max(0, end - start))
    return int.from_bytes(data, "big") if data else 0


def _ebml_text(f, start, end):
    f.seek(start)
    return f.read(max(0, end - start)).decode("utf-8", "replace")


def _mkv_parse_track(f, start, end):
    track = {"number": None, "type": None, "codec": "", "language": "",
             "language_bcp47": "", "name": "", "forced": False,
             "hearing_impaired": False, "default": False,
             "codec_private": b"", "compression": None}
    pos = start
    while pos < end:
        f.seek(pos)
        elem = _ebml_read_element(f, end)
        if elem is None:
            break
        elem_id, data_start, elem_end = elem
        if elem_id == 0xD7:      # TrackNumber
            track["number"] = _ebml_uint(f, data_start, elem_end)
        elif elem_id == 0x83:    # TrackType (17 = legenda)
            track["type"] = _ebml_uint(f, data_start, elem_end)
        elif elem_id == 0x86:    # CodecID
            track["codec"] = _ebml_text(f, data_start, elem_end).strip()
        elif elem_id == 0x63A2:  # CodecPrivate (cabeçalho ASS)
            f.seek(data_start)
            # Cabeçalho ASS é pequeno; teto evita ler um bloco
            # gigante/malformado só para listar as faixas.
            track["codec_private"] = f.read(
                min(elem_end - data_start, 1024 * 1024))
        elif elem_id == 0x22B59C:  # Language
            track["language"] = _ebml_text(
                f, data_start, elem_end).strip().lower()
        elif elem_id == 0x22B59D:  # LanguageBCP47
            track["language_bcp47"] = _ebml_text(
                f, data_start, elem_end).strip().lower()
        elif elem_id == 0x536E:  # Name
            track["name"] = _ebml_text(f, data_start, elem_end).strip()
        elif elem_id == 0x55AA:  # FlagForced
            track["forced"] = bool(_ebml_uint(f, data_start, elem_end))
        elif elem_id == 0x55AB:  # FlagHearingImpaired (SDH)
            track["hearing_impaired"] = bool(
                _ebml_uint(f, data_start, elem_end))
        elif elem_id == 0x88:    # FlagDefault
            track["default"] = bool(_ebml_uint(f, data_start, elem_end))
        elif elem_id == 0x6D80:  # ContentEncodings
            track["compression"] = _mkv_parse_compression(
                f, data_start, elem_end)
        pos = elem_end
    return track


def _mkv_parse_compression(f, start, end):
    """Algoritmo de compressão do conteúdo (0 = zlib) ou None."""
    pos = start
    while pos < end:
        f.seek(pos)
        elem = _ebml_read_element(f, end)
        if elem is None:
            break
        elem_id, data_start, elem_end = elem
        if elem_id == 0x6240:  # ContentEncoding
            scope = 1
            algo = None
            inner = data_start
            while inner < elem_end:
                f.seek(inner)
                sub = _ebml_read_element(f, elem_end)
                if sub is None:
                    break
                sub_id, sub_start, sub_end = sub
                if sub_id == 0x5032:      # ContentEncodingScope
                    scope = _ebml_uint(f, sub_start, sub_end)
                elif sub_id == 0x5034:    # ContentCompression
                    p2 = sub_start
                    while p2 < sub_end:
                        f.seek(p2)
                        sub2 = _ebml_read_element(f, sub_end)
                        if sub2 is None:
                            break
                        if sub2[0] == 0x4254:  # ContentCompAlgo
                            algo = _ebml_uint(f, sub2[1], sub2[2])
                        p2 = sub2[2]
                inner = sub_end
            if algo is not None and (scope & 1):
                return algo
        pos = elem_end
    return None


def _mkv_scan(f, file_size):
    """Varre o Segment: escala de tempo, faixas e clusters.

    Não lê os dados dos clusters (seek por cima), então arquivo
    grande não pesa. Retorna (timestamp_scale_ns, tracks, clusters)
    com clusters = [(início_dos_dados, fim), ...].
    """
    f.seek(0)
    elem = _ebml_read_element(f, file_size)
    if elem is None or elem[0] != _EBML_ID:
        raise MkvExtractError(
            "Este arquivo não parece um MKV válido.", "invalido")
    f.seek(elem[2])
    seg = _ebml_read_element(f, file_size)
    if seg is None or seg[0] != _SEGMENT_ID:
        raise MkvExtractError(
            "Este arquivo não parece um MKV válido.", "invalido")
    seg_start, seg_end = seg[1], seg[2]
    scale = 1000000  # padrão Matroska: 1 ms
    tracks = []
    clusters = []
    pos = seg_start
    while pos < seg_end:
        f.seek(pos)
        elem = _ebml_read_element(f, seg_end)
        if elem is None:
            break
        elem_id, data_start, elem_end = elem
        if elem_id == _INFO_ID:
            inner = data_start
            while inner < elem_end:
                f.seek(inner)
                sub = _ebml_read_element(f, elem_end)
                if sub is None:
                    break
                if sub[0] == _TIMESTAMP_SCALE_ID:
                    value = _ebml_uint(f, sub[1], sub[2])
                    if value > 0:
                        scale = value
                inner = sub[2]
        elif elem_id == _TRACKS_ID:
            inner = data_start
            while inner < elem_end:
                f.seek(inner)
                sub = _ebml_read_element(f, elem_end)
                if sub is None:
                    break
                if sub[0] == _TRACK_ENTRY_ID:
                    tracks.append(_mkv_parse_track(f, sub[1], sub[2]))
                inner = sub[2]
        elif elem_id == _CLUSTER_ID:
            if elem_end < seg_end or data_start < seg_end:
                clusters.append((data_start, elem_end))
            if elem_end >= seg_end:
                # Cluster de tamanho desconhecido até o fim do
                # Segment: os próximos clusters, se houver, são
                # achados na leitura dos blocos.
                break
        pos = elem_end
        if elem_end <= data_start and elem_id not in _SEGMENT_LEVEL_IDS:
            break  # proteção contra arquivo malformado em loop
    return scale, tracks, clusters, seg_end


def _mkv_track_is_portuguese(track):
    lang = (track.get("language_bcp47") or track.get("language")
            or "").lower()
    if lang.startswith("pt") or lang in ("por", "pob"):
        return True
    name = normalize(track.get("name") or "")
    return any(word in name for word in (
        "portugues", "portuguese", "brazil", "brasil", "pt-br",
        "ptbr", "pob"))


def _mkv_track_score(track):
    """Maior = melhor faixa PT: completa antes de forçada/SDH."""
    score = 0
    lang = (track.get("language_bcp47") or "").lower()
    if lang.startswith("pt-br"):
        score += 40
    elif lang.startswith("pt"):
        score += 30
    elif (track.get("language") or "") in ("por", "pob"):
        score += 30
    name = normalize(track.get("name") or "")
    if "brasil" in name or "brazil" in name:
        score += 40
    if track.get("forced") or "forcada" in name or "forced" in name:
        score -= 100
    if track.get("hearing_impaired") or "sdh" in name \
            or "surdos" in name or "hearing" in name:
        score -= 50
    if "completa" in name or "full" in name or "integral" in name:
        score += 10
    if track.get("default"):
        score += 5
    return score


def _mkv_parse_seekhead(f, start, end):
    """SeekHead -> {id_do_elemento: posição_relativa_ao_segmento}."""
    positions = {}
    pos = start
    while pos < end:
        f.seek(pos)
        elem = _ebml_read_element(f, end)
        if elem is None:
            break
        elem_id, data_start, elem_end = elem
        if elem_id == 0x4DBB:  # Seek
            seek_id = None
            seek_pos = None
            inner = data_start
            while inner < elem_end:
                f.seek(inner)
                sub = _ebml_read_element(f, elem_end)
                if sub is None:
                    break
                if sub[0] == 0x53AB:      # SeekID
                    f.seek(sub[1])
                    raw = f.read(sub[2] - sub[1])
                    seek_id = int.from_bytes(raw, "big") if raw else None
                elif sub[0] == 0x53AC:    # SeekPosition
                    seek_pos = _ebml_uint(f, sub[1], sub[2])
                inner = sub[2]
            if seek_id is not None and seek_pos is not None:
                positions.setdefault(seek_id, seek_pos)
        pos = elem_end
    return positions


def _mkv_parse_tracks_element(f, start, end):
    tracks = []
    inner = start
    while inner < end:
        f.seek(inner)
        sub = _ebml_read_element(f, end)
        if sub is None:
            break
        if sub[0] == _TRACK_ENTRY_ID:
            tracks.append(_mkv_parse_track(f, sub[1], sub[2]))
        inner = sub[2]
    return tracks


def _mkv_parse_info_element(f, start, end):
    scale = 1000000
    inner = start
    while inner < end:
        f.seek(inner)
        sub = _ebml_read_element(f, end)
        if sub is None:
            break
        if sub[0] == _TIMESTAMP_SCALE_ID:
            value = _ebml_uint(f, sub[1], sub[2])
            if value > 0:
                scale = value
        inner = sub[2]
    return scale


def _mkv_scan_tail_tracks(f, seg_start, seg_end):
    """Último recurso rápido: procura Tracks/SeekHead no fim do arquivo.

    Alguns muxers põem metadados depois dos clusters sem SeekHead
    útil no começo. Ler só a cauda (até 32 MB) e validar cada
    candidato evita varrer um filme de 12 GB elemento por elemento
    num disco lento. Retorna tracks ou None.
    """
    window = 32 * 1024 * 1024
    start = max(seg_start, seg_end - window)
    if seg_end - start <= 0:
        return None
    try:
        f.seek(start)
        data = f.read(seg_end - start)
    except OSError:
        return None
    for elem_id, is_tracks in ((_TRACKS_ID, True),
                               (_SEEKHEAD_ID, False)):
        needle = elem_id.to_bytes(4, "big")
        positions = []
        at = data.find(needle)
        while at >= 0:
            positions.append(start + at)
            at = data.find(needle, at + 1)
        # Do fim para o começo: metadado de verdade costuma ser o
        # último; ocorrência dentro de cluster não valida.
        for pos in reversed(positions[-200:]):
            try:
                f.seek(pos)
                elem = _ebml_read_element(f, seg_end)
                if elem is None or elem[0] != elem_id:
                    continue
                if elem[2] - elem[1] > 64 * 1024 * 1024:
                    continue
                if is_tracks:
                    tracks = _mkv_parse_tracks_element(
                        f, elem[1], elem[2])
                    if tracks and all(
                            t.get("number") and t.get("type")
                            and t.get("codec") for t in tracks):
                        return tracks
                else:
                    seek = _mkv_parse_seekhead(f, elem[1], elem[2])
                    rel = seek.get(_TRACKS_ID)
                    if rel is None:
                        continue
                    at_tracks = seg_start + rel
                    if not (seg_start <= at_tracks < seg_end):
                        continue
                    f.seek(at_tracks)
                    sub = _ebml_read_element(f, seg_end)
                    if sub is not None and sub[0] == _TRACKS_ID:
                        tracks = _mkv_parse_tracks_element(
                            f, sub[1], sub[2])
                        if tracks:
                            return tracks
            except Exception:
                continue
    return None


def _mkv_scan_headers(f, file_size):
    """Só os cabeçalhos: escala + faixas, sem varrer os clusters.

    Era o defeito da v1.3.5 no MKV gigante do Carlos (11,9 GB,
    2160p): listar as faixas enumerava TODOS os clusters do
    arquivo (milhares de seeks num disco lento) e a caixinha
    desistia, enquanto a janela completa, sem teto, funcionava.
    Agora: lê SeekHead/Info/Tracks do começo e PARA no primeiro
    cluster; se as faixas não estiverem antes dos clusters, pula
    direto pra elas pela posição do SeekHead. Só sem SeekHead e
    sem Tracks no começo é que varre os elementos do Segment
    (seek por cima dos clusters, como antes).
    Retorna (timestamp_scale_ns, tracks).
    """
    f.seek(0)
    elem = _ebml_read_element(f, file_size)
    if elem is None or elem[0] != _EBML_ID:
        raise MkvExtractError(
            "Este arquivo não parece um MKV válido.", "invalido")
    f.seek(elem[2])
    seg = _ebml_read_element(f, file_size)
    if seg is None or seg[0] != _SEGMENT_ID:
        raise MkvExtractError(
            "Este arquivo não parece um MKV válido.", "invalido")
    seg_start, seg_end = seg[1], seg[2]
    scale = 1000000
    tracks = None
    seek_positions = {}
    pos = seg_start
    hit_cluster = False
    while pos < seg_end:
        f.seek(pos)
        elem = _ebml_read_element(f, seg_end)
        if elem is None:
            break
        elem_id, data_start, elem_end = elem
        if elem_id == _CLUSTER_ID:
            hit_cluster = True
            break  # daqui pra frente é o filme; cabeçalho acabou
        if elem_id == _SEEKHEAD_ID:
            seek_positions.update(
                _mkv_parse_seekhead(f, data_start, elem_end))
        elif elem_id == _INFO_ID:
            scale = _mkv_parse_info_element(f, data_start, elem_end)
        elif elem_id == _TRACKS_ID:
            tracks = _mkv_parse_tracks_element(f, data_start, elem_end)
        if tracks is not None and pos > seg_start:
            # Faixas achadas no cabeçalho: não precisa de mais nada
            # para listar (a escala padrão vale se o Info vier
            # depois, o que não acontece na prática).
            break
        if elem_end <= pos:
            break  # proteção contra arquivo malformado em loop
        pos = elem_end
    if tracks is None and _TRACKS_ID in seek_positions:
        # Faixas depois dos clusters: pula direto pela SeekHead,
        # sem enumerar cluster nenhum.
        at = seg_start + seek_positions[_TRACKS_ID]
        if seg_start <= at < seg_end:
            f.seek(at)
            elem = _ebml_read_element(f, seg_end)
            if elem is not None and elem[0] == _TRACKS_ID:
                tracks = _mkv_parse_tracks_element(f, elem[1], elem[2])
    if tracks is None and hit_cluster:
        # Sem SeekHead útil no começo: procura metadados na cauda
        # do arquivo (rápido) antes de varrer elemento por elemento.
        tail_tracks = _mkv_scan_tail_tracks(f, seg_start, seg_end)
        if tail_tracks is not None:
            return scale, tail_tracks
        # Último recurso: varre os elementos do Segment pulando os
        # clusters (comportamento antigo).
        _scale, all_tracks, _clusters, _end = _mkv_scan(f, file_size)
        return _scale, all_tracks
    return scale, tracks or []



def list_mkv_subtitle_tracks(path):
    """Faixas de legenda do MKV (número, codec, idioma, nome...)."""
    with open(path, "rb") as f:
        file_size = os.fstat(f.fileno()).st_size
        _scale, tracks = _mkv_scan_headers(f, file_size)
    return [t for t in tracks if t.get("type") == 17]


_MKV_LANGUAGE_NAMES = {
    "pt": "Português", "por": "Português", "pob": "Português",
    "en": "Inglês", "eng": "Inglês",
    "es": "Espanhol", "spa": "Espanhol",
    "fr": "Francês", "fra": "Francês", "fre": "Francês",
    "de": "Alemão", "deu": "Alemão", "ger": "Alemão",
    "it": "Italiano", "ita": "Italiano",
    "ja": "Japonês", "jpn": "Japonês",
    "ko": "Coreano", "kor": "Coreano",
    "zh": "Chinês", "zho": "Chinês", "chi": "Chinês",
    "ru": "Russo", "rus": "Russo",
    "ar": "Árabe", "ara": "Árabe",
    "hi": "Hindi", "hin": "Hindi",
    "nl": "Holandês", "nld": "Holandês", "dut": "Holandês",
    "pl": "Polonês", "pol": "Polonês",
    "tr": "Turco", "tur": "Turco",
    "sv": "Sueco", "swe": "Sueco",
    "da": "Dinamarquês", "dan": "Dinamarquês",
    "fi": "Finlandês", "fin": "Finlandês",
    "no": "Norueguês", "nor": "Norueguês",
    "cs": "Tcheco", "ces": "Tcheco", "cze": "Tcheco",
    "hu": "Húngaro", "hun": "Húngaro",
    "el": "Grego", "ell": "Grego", "gre": "Grego",
    "he": "Hebraico", "heb": "Hebraico",
    "id": "Indonésio", "ind": "Indonésio",
    "th": "Tailandês", "tha": "Tailandês",
    "vi": "Vietnamita", "vie": "Vietnamita",
    "uk": "Ucraniano", "ukr": "Ucraniano",
}


def _mkv_language_label(track):
    bcp47 = (track.get("language_bcp47") or "").lower()
    lang = (track.get("language") or "").lower()
    if bcp47.startswith("pt-br") or lang == "pob" or (
            _mkv_track_is_portuguese(track)
            and "brasil" in normalize(track.get("name") or "")):
        return "Português (Brasil)"
    if bcp47.startswith("pt"):
        return "Português"
    code = bcp47.split("-")[0] if bcp47 else lang
    if code in _MKV_LANGUAGE_NAMES:
        return _MKV_LANGUAGE_NAMES[code]
    if code and code not in ("und", "zxx", "mis"):
        return code.upper()
    # Sem idioma gravado: tenta pelo nome da faixa.
    if _mkv_track_is_portuguese(track):
        return "Português"
    return "Idioma não informado"


def _mkv_track_is_image(track):
    return (track.get("codec") or "").upper() in _MKV_IMAGE_CODECS


def _mkv_track_is_text(track):
    return (track.get("codec") or "").upper() in _MKV_TEXT_CODECS


def mkv_track_label(track):
    """Rótulo da faixa na caixinha: idioma + tipo + nome, se houver.

    Ex.: "Português (Brasil) — Completa", "Português — Forçada",
    "Inglês", "Português (Brasil) — SDH (imagem, não dá pra
    extrair como texto)". O nome gravado na faixa entra quando
    diz algo além do idioma/tipo. & escapado como && (menu).
    """
    name = re.sub(r"\s+", " ", str(track.get("name") or "")).strip()
    normalized = normalize(name)
    forced = bool(track.get("forced")) or "forcada" in normalized \
        or "forced" in normalized
    sdh = bool(track.get("hearing_impaired")) or "sdh" in normalized \
        or "surdos" in normalized or "hearing" in normalized
    parts = [_mkv_language_label(track)]
    if forced:
        parts.append("Forçada")
    elif sdh:
        parts.append("SDH")
    elif _mkv_track_is_portuguese(track) and _mkv_track_is_text(track):
        parts.append("Completa")
    # Nome da faixa: só se acrescentar informação (não repete
    # idioma/tipo que já estão no rótulo).
    name_words = set(re.findall(r"[a-z0-9]+", normalized))
    known_words = {
        "portugues", "portuguese", "brasil", "brazil", "pt", "br",
        "por", "pob", "ingles", "english", "eng", "forcada",
        "forced", "sdh", "completa", "full", "integral", "legenda",
        "legendas", "subtitle", "subtitles", "sub", "subs",
    }
    if name and not name_words.issubset(known_words):
        extra = re.sub(
            r"^(português|portuguese|inglês|english)\s*[-—:]?\s*",
            "", name, flags=re.I).strip(" -—()")
        parts.append(extra or name)
    label = " — ".join(parts)
    if _mkv_track_is_image(track):
        label += " (imagem, não dá pra extrair como texto)"
    if len(label) > SUBMENU_LABEL_MAX:
        label = label[:SUBMENU_LABEL_MAX - 1].rstrip() + "…"
    return label.replace("&", "&&")


def embedded_track_items(path):
    """Faixas de legenda do MKV prontas pra caixinha de escolha.

    Português primeiro (completa antes de forçada/SDH), depois os
    outros idiomas. Cada item é serializável (cache JSON) e diz
    se dá pra extrair como texto ou se é imagem desabilitada.
    """
    tracks = list_mkv_subtitle_tracks(path)

    def sort_key(track):
        portuguese = _mkv_track_is_portuguese(track)
        return (
            0 if portuguese else 1,
            -_mkv_track_score(track) if portuguese else 0,
            _mkv_language_label(track),
            track.get("number") or 0,
        )

    items = []
    labels_seen = Counter()
    for track in sorted(tracks, key=sort_key):
        label = mkv_track_label(track)
        labels_seen[label] += 1
        if labels_seen[label] > 1:
            label = "%s (faixa %s)" % (label, track.get("number"))
        image = _mkv_track_is_image(track)
        items.append({
            "label": label,
            "track": track.get("number"),
            "codec": track.get("codec") or "",
            "language": track.get("language") or "",
            "language_bcp47": track.get("language_bcp47") or "",
            "name": track.get("name") or "",
            "forced": bool(track.get("forced")),
            "hearing_impaired": bool(track.get("hearing_impaired")),
            "default": bool(track.get("default")),
            "portuguese": _mkv_track_is_portuguese(track),
            "image": image,
            "extractable": _mkv_track_is_text(track),
            "disabled": not _mkv_track_is_text(track),
        })
    return items


# Cache das faixas embutidas: a DLL dispara o helper ao montar o
# menu e lê este JSON ao abrir a caixinha (mesmo padrão da busca).
# Vale enquanto o arquivo não mudar (tamanho + mtime conferidos)
# e por no máximo EMBEDDED_CACHE_TTL; erro nunca é reaproveitado.
EMBEDDED_CACHE_TTL = 30 * 60


def embedded_cache_filename(video_path, cache_version=None):
    """Nome do cache de faixas — a DLL reproduz este cálculo."""
    version = cache_version or SUBMENU_CACHE_VERSION
    key = ("%s|faixas|cache-%s" % (video_path,
                                   version)).encode("utf-8")
    return "faixas-%s-%016x.json" % (version, _fnv1a64(key))


def embedded_cache_path(cache_dir, video_path):
    return os.path.join(cache_dir, embedded_cache_filename(video_path))


def _file_stamp(path):
    try:
        st = os.stat(path)
    except OSError:
        return None, None
    return st.st_size, st.st_mtime_ns


def build_embedded_payload(video_path, items, status="ok",
                           error=None, now=None):
    now = time.time() if now is None else now
    size, mtime_ns = _file_stamp(video_path)
    ttl = EMBEDDED_CACHE_TTL if status in ("ok", "empty") else 0
    payload = {
        "version": VERSION,
        "video": video_path,
        "created_at": now,
        "expires_at": now + ttl,
        "status": status,
        "file_size": size,
        "file_mtime_ns": mtime_ns,
        "items": items or [],
    }
    if error:
        payload["error"] = str(error)[:200]
    return payload


def embedded_cache_fresh(payload, video_path, now=None):
    """Cache de faixas reaproveitável para ESTE arquivo, agora?

    Erro nunca vale; sucesso/vazio valem até o TTL e só enquanto
    tamanho e mtime do MKV forem os mesmos de quando foi lido —
    arquivo trocado/editado invalida na hora.
    """
    if not payload or payload.get("status") not in ("ok", "empty"):
        return False
    if payload.get("version") != VERSION:
        return False
    if payload.get("video") != video_path:
        return False
    size, mtime_ns = _file_stamp(video_path)
    if size is None or payload.get("file_size") != size \
            or payload.get("file_mtime_ns") != mtime_ns:
        return False
    now = time.time() if now is None else now
    try:
        created = float(payload.get("created_at") or 0)
        expires = float(payload.get("expires_at") or 0)
    except (TypeError, ValueError):
        return False
    return expires > now and created > 0 \
        and (now - created) <= EMBEDDED_CACHE_TTL


def embedded_tracks_search(video_path, cache_dir=None, force=False):
    """Helper da caixinha de faixas: lê os cabeçalhos e grava o cache.

    Retorna (payload, veio_do_cache, segundos). Nunca levanta: em
    erro grava status "error" com o motivo (que não é
    reaproveitado depois). Grava o resultado nos nomes de cache
    das versões recentes (DLL antiga ainda carregada no Explorer
    acha o arquivo) e registra cada etapa no diagnostico.txt.
    """
    started = time.time()
    cache_path = embedded_cache_path(cache_dir, video_path)
    write_diagnostic(
        cache_dir,
        "faixas helper iniciou: arquivo=%r cache=%s"
        % (video_path, os.path.basename(cache_path)))
    if not force:
        payload = read_submenu_cache(cache_path)
        if embedded_cache_fresh(payload, video_path):
            # Regrava nos nomes das versões recentes: a DLL (nova
            # ou a antiga ainda no Explorer) espera um cache mais
            # novo que o início do helper.
            write_cache_aliases(cache_dir, "faixas", video_path,
                                payload)
            write_diagnostic(
                cache_dir,
                "faixas do cache: status=%s itens=%d"
                % (payload.get("status"),
                   len(payload.get("items") or [])))
            return payload, True, time.time() - started
    error = None
    try:
        try:
            items = embedded_track_items(video_path)
        except OSError:
            # Disco lento/ocupado: uma segunda chance.
            time.sleep(0.3)
            items = embedded_track_items(video_path)
        payload = build_embedded_payload(
            video_path, items, status="ok" if items else "empty")
    except Exception as e:
        error = e
        payload = build_embedded_payload(
            video_path, [], status="error", error=e)
    payload["elapsed_ms"] = int((time.time() - started) * 1000)
    write_cache_aliases(cache_dir, "faixas", video_path, payload)
    if error is not None:
        write_diagnostic(
            cache_dir,
            "faixas ERRO: arquivo=%r erro=%s: %s tempo=%dms"
            % (video_path, type(error).__name__, error,
               payload["elapsed_ms"]))
    else:
        write_diagnostic(
            cache_dir,
            "faixas ok: arquivo=%r status=%s itens=%d tempo=%dms"
            % (video_path, payload.get("status"),
               len(payload.get("items") or []),
               payload["elapsed_ms"]))
    return payload, False, time.time() - started


def _mkv_block_frames(data):
    """Desmonta um bloco: (track, rel_timestamp, [frames])."""
    if len(data) < 4:
        return None
    b0 = data[0]
    if b0 == 0:
        return None
    length = 1
    mask = 0x80
    while length <= 8 and not (b0 & mask):
        length += 1
        mask >>= 1
    if length > 8 or len(data) < length + 3:
        return None
    track = data[0] & (mask - 1)
    for byte in data[1:length]:
        track = (track << 8) | byte
    rel = struct.unpack_from(">h", data, length)[0]
    flags = data[length + 2]
    payload = data[length + 3:]
    lacing = (flags >> 1) & 0x3
    if lacing == 0:
        return track, rel, [payload]
    if not payload:
        return track, rel, []
    count = payload[0] + 1
    rest = payload[1:]
    sizes = []
    if lacing == 1:  # Xiph
        for _ in range(count - 1):
            size = 0
            while rest and rest[0] == 255:
                size += 255
                rest = rest[1:]
            if not rest:
                return track, rel, []
            size += rest[0]
            rest = rest[1:]
            sizes.append(size)
    elif lacing == 2:  # tamanho fixo
        if count == 0 or len(rest) % count:
            return track, rel, []
        sizes = [len(rest) // count] * (count - 1)
    elif lacing == 3:  # EBML (vint com sinal nas diferenças)
        def read_vint(buf, signed):
            if not buf or buf[0] == 0:
                return None, buf
            ln = 1
            m = 0x80
            while ln <= 8 and not (buf[0] & m):
                ln += 1
                m >>= 1
            if ln > 8 or len(buf) < ln:
                return None, buf
            value = buf[0] & (m - 1)
            for byte in buf[1:ln]:
                value = (value << 8) | byte
            if signed:
                value -= (1 << (7 * ln - 1)) - 1
            return value, buf[ln:]
        first, rest = read_vint(rest, False)
        if first is None:
            return track, rel, []
        sizes = [first]
        for _ in range(count - 2):
            diff, rest = read_vint(rest, True)
            if diff is None:
                return track, rel, []
            sizes.append(sizes[-1] + diff)
    frames = []
    offset = 0
    for size in sizes:
        frames.append(rest[offset:offset + size])
        offset += size
    frames.append(rest[offset:])
    return track, rel, frames


def _mkv_read_cues(f, clusters, seg_end, track_number, compression):
    """Cues brutas da faixa: [(início_ms_bruto, duração_bruta, frame)].

    Tempos ainda em unidades do TimestampScale. Cluster de tamanho
    desconhecido: para ao encontrar outro elemento de nível do
    Segment e continua nele.
    """
    cues = []
    pending = list(clusters)
    seen_starts = set()
    while pending:
        start, end = pending.pop(0)
        if start in seen_starts:
            continue
        seen_starts.add(start)
        cluster_ts = 0
        pos = start
        while pos < end:
            f.seek(pos)
            try:
                elem = _ebml_read_element(f, end)
            except MkvExtractError:
                break
            if elem is None:
                break
            elem_id, data_start, elem_end = elem
            if elem_id in _SEGMENT_LEVEL_IDS and pos != start:
                # Cluster desconhecido acabou; o resto é outro
                # elemento do Segment (outro cluster etc.).
                if elem_id == _CLUSTER_ID:
                    pending.append((data_start, seg_end))
                pos = elem_end
                break
            if elem_id == 0xE7:  # Timestamp do cluster
                cluster_ts = _ebml_uint(f, data_start, elem_end)
            elif elem_id == 0xA3:  # SimpleBlock
                f.seek(data_start)
                data = f.read(elem_end - data_start)
                parsed = _mkv_block_frames(data)
                if parsed and parsed[0] == track_number:
                    _t, rel, frames = parsed
                    for frame in frames:
                        cues.append((cluster_ts + rel, None, frame))
            elif elem_id == 0xA0:  # BlockGroup
                block = None
                duration = None
                inner = data_start
                while inner < elem_end:
                    f.seek(inner)
                    sub = _ebml_read_element(f, elem_end)
                    if sub is None:
                        break
                    if sub[0] == 0xA1:      # Block
                        f.seek(sub[1])
                        block = f.read(sub[2] - sub[1])
                    elif sub[0] == 0x9B:    # BlockDuration
                        duration = _ebml_uint(f, sub[1], sub[2])
                    inner = sub[2]
                if block is not None:
                    parsed = _mkv_block_frames(block)
                    if parsed and parsed[0] == track_number:
                        _t, rel, frames = parsed
                        for frame in frames:
                            cues.append((cluster_ts + rel, duration,
                                         frame))
            pos = elem_end
    if compression is not None:
        if compression != 0:
            raise MkvExtractError(
                "A legenda embutida usa uma compressão que eu não "
                "sei abrir (%s)." % compression, "compressao")
        out = []
        for start_ts, duration, frame in cues:
            try:
                frame = zlib.decompress(frame)
            except zlib.error:
                pass  # frame já sem compressão/estranho: mantém
            out.append((start_ts, duration, frame))
        cues = out
    return cues


def _ass_clean_text(text):
    text = re.sub(r"\{[^}]*\}", "", text)
    text = text.replace("\\N", "\n").replace("\\n", "\n")
    text = text.replace("\\h", " ")
    return text.strip()


def _ass_dialogue_text(frame_text):
    """Texto de uma linha Dialogue do bloco ASS (sem os campos)."""
    # Bloco ASS no Matroska: ReadOrder,Layer,Style,Name,MarginL,
    # MarginR,MarginV,Effect,Text (8 vírgulas; o texto pode ter
    # vírgulas e tags com vírgula dentro, ex. {\pos(10,10)}).
    parts = frame_text.split(",", 8)
    if len(parts) == 9 and parts[0].strip().lstrip("-").isdigit() \
            and parts[1].strip().lstrip("-").isdigit():
        return _ass_clean_text(parts[8])
    # Alguns muxers gravam só o texto no bloco.
    return _ass_clean_text(frame_text)


def _srt_timestamp(ms):
    ms = max(0, int(round(ms)))
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, seconds, ms)


def extract_embedded_subtitle(path, track_number=None):
    """Extrai uma legenda embutida do MKV como texto .srt.

    Sem track_number: a melhor faixa em português (botão da
    janela completa / item simples de reserva). Com track_number:
    exatamente a faixa que o Carlos escolheu na caixinha, em
    qualquer idioma.

    Retorna dict com status:
    - "ok": text (.srt), track, cues (quantidade de falas)
    - "sem-pt": tem legenda, mas nenhuma em português
    - "imagem": a faixa (ou só as em português) é de imagem
      (PGS/VobSub), não vira texto
    - "sem-legenda": nenhuma faixa de legenda
    Levanta MkvExtractError com mensagem simples se o arquivo não
    for MKV válido ou a faixa estiver vazia/ilegível.
    """
    if not os.path.isfile(path):
        raise MkvExtractError("Não encontrei esse arquivo.", "erro")
    with open(path, "rb") as f:
        file_size = os.fstat(f.fileno()).st_size
        scale, tracks, clusters, seg_end = _mkv_scan(f, file_size)
        subs = [t for t in tracks if t.get("type") == 17]
        if not subs:
            return {"status": "sem-legenda", "tracks": subs}
        if track_number is not None:
            chosen = [t for t in subs
                      if t.get("number") == track_number]
            if not chosen:
                raise MkvExtractError(
                    "Não encontrei essa faixa de legenda neste MKV "
                    "(o arquivo pode ter mudado). Abra o botão "
                    "direito de novo para ver as faixas atuais.",
                    "faixa")
            track = chosen[0]
            if not _mkv_track_is_text(track):
                return {"status": "imagem", "tracks": subs,
                        "track": track}
        else:
            pt = [t for t in subs if _mkv_track_is_portuguese(t)]
            if not pt:
                return {"status": "sem-pt", "tracks": subs}
            pt_text = [t for t in pt if _mkv_track_is_text(t)]
            if not pt_text:
                return {"status": "imagem", "tracks": subs, "pt": pt}
            track = max(pt_text, key=_mkv_track_score)
        raw_cues = _mkv_read_cues(
            f, clusters, seg_end, track["number"],
            track.get("compression"))
    codec = (track.get("codec") or "").upper()
    factor = scale / 1000000.0  # unidades -> milissegundos
    cues = []
    for start_raw, duration_raw, frame in raw_cues:
        text = frame.decode("utf-8-sig", "replace").strip("\x00").strip()
        if codec in ("S_TEXT/ASS", "S_TEXT/SSA"):
            text = _ass_dialogue_text(text)
        elif codec == "S_TEXT/WEBVTT":
            text = re.sub(r"<[^>]+>", "", text).strip()
        if not text:
            continue
        start_ms = start_raw * factor
        duration_ms = (duration_raw * factor
                       if duration_raw is not None else None)
        cues.append([start_ms, duration_ms, text])
    cues.sort(key=lambda c: c[0])
    if not cues:
        raise MkvExtractError(
            "Essa faixa de legenda deste MKV está vazia ou não "
            "consegui ler.", "vazia")
    lines = []
    for index, (start_ms, duration_ms, text) in enumerate(cues):
        if duration_ms is None or duration_ms <= 0:
            next_start = (cues[index + 1][0]
                          if index + 1 < len(cues) else None)
            if next_start is not None and next_start > start_ms:
                end_ms = min(next_start, start_ms + 7000)
            else:
                end_ms = start_ms + 2000
        else:
            end_ms = start_ms + duration_ms
        if end_ms <= start_ms:
            end_ms = start_ms + 1000
        lines.append("%d\n%s --> %s\n%s\n" % (
            index + 1, _srt_timestamp(start_ms),
            _srt_timestamp(end_ms), text))
    return {"status": "ok", "text": "\n".join(lines), "track": track,
            "cues": len(cues), "tracks": subs}


# -------------------------------------------------------------- registro ---
def registry_entries(process_exe_path, app_py_path, icon_path):
    """Item simples (reserva): abre a janela completa do app."""
    command = '"%s" "%s" --gui "%%1"' % (process_exe_path, app_py_path)
    entries = []
    for ext in VIDEO_EXTS:
        base = ("Software\\Classes\\SystemFileAssociations\\%s\\shell\\"
                "%s" % (ext, SIMPLE_MENU_KEY))
        entries.append((base, "", MENU_LABEL))
        entries.append((base, "Icon", '"%s",0' % icon_path))
        entries.append((base + "\\command", "", command))
    return entries


def folder_registry_entries(process_exe_path, app_py_path, icon_path):
    """Item "Achar legenda" no botão direito de uma pasta.

    Na pasta: --pasta "%1". No fundo de uma pasta aberta: --pasta
    "%V" (a pasta atual). Mesmo nome e logo do item dos vídeos.
    """
    entries = []
    for base, placeholder in [(FOLDER_MENU_KEYS[0], "%1"),
                              (FOLDER_MENU_KEYS[1], "%V")]:
        command = ('"%s" "%s" --pasta "%s"'
                   % (process_exe_path, app_py_path, placeholder))
        entries.append((base, "", MENU_LABEL))
        entries.append((base, "Icon", '"%s",0' % icon_path))
        entries.append((base + "\\command", "", command))
    return entries


def extract_registry_entries(process_exe_path, app_py_path, icon_path):
    """Item simples "Extrair legenda embutida", SÓ no .mkv.

    Só é usado no modo simples (reserva, quando o submenu COM não
    registra). Com o submenu funcionando, quem mostra o item é a
    própria DLL, logo abaixo do "Achar legenda" e com a setinha
    das faixas — o item estático caía longe no menu (print do
    Carlos) e a instalação do submenu o remove. Carlos pediu só
    MKV: em .mp4 e nos outros formatos este item não aparece.
    """
    base = ("Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\"
            "%s" % EXTRACT_MENU_KEY)
    command = ('"%s" "%s" --extrair "%%1"'
               % (process_exe_path, app_py_path))
    return [
        (base, "", EXTRACT_MENU_LABEL),
        (base, "Icon", '"%s",0' % icon_path),
        (base + "\\command", "", command),
    ]


def submenu_registry_entries(dll_path):
    """Entradas do submenu COM (HKCU, sem admin). Mesmo CLSID de antes."""
    entries = [
        ("Software\\Classes\\CLSID\\%s" % MENU_CLSID, "", APP_NAME),
        ("Software\\Classes\\CLSID\\%s\\InprocServer32" % MENU_CLSID,
         "", dll_path),
        ("Software\\Classes\\CLSID\\%s\\InprocServer32" % MENU_CLSID,
         "ThreadingModel", "Apartment"),
    ]
    for ext in VIDEO_EXTS:
        entries.append((
            "Software\\Classes\\SystemFileAssociations\\%s\\shellex\\"
            "ContextMenuHandlers\\%s" % (ext, MENU_HANDLER_NAME),
            "", MENU_CLSID))
    return entries


def old_menu_registry_paths():
    """Chaves das versões antigas (nome anterior), para migrar sem duplicar."""
    paths = []
    for ext in VIDEO_EXTS:
        paths.append(
            "Software\\Classes\\SystemFileAssociations\\%s\\shellex\\"
            "ContextMenuHandlers\\%s" % (ext, OLD_MENU_HANDLER_NAME))
        paths.append(
            "Software\\Classes\\SystemFileAssociations\\%s\\shell\\%s"
            % (ext, OLD_SIMPLE_MENU_KEY))
    return paths


def _write_registry(entries):
    import winreg
    for key_path, value_name, value in entries:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, value)


def _read_registry(key_path, value_name=""):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        value, _ = winreg.QueryValueEx(key, value_name)
        return value


def _delete_registry_tree(key_path):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            while True:
                try:
                    sub = winreg.EnumKey(key, 0)
                except OSError:
                    break
                _delete_registry_tree(key_path + "\\" + sub)
    except OSError:
        return
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)
    except OSError:
        pass


def _remove_old_menu_entries():
    for path in old_menu_registry_paths():
        _delete_registry_tree(path)


def install_context_menu(process_exe_path, app_py_path, icon_path):
    """Item simples (reserva se o submenu falhar), já com nome novo.

    Inclui o item da pasta (temporada), que é simples nos dois modos.
    """
    _write_registry(registry_entries(process_exe_path, app_py_path,
                                     icon_path))
    _write_registry(folder_registry_entries(process_exe_path,
                                            app_py_path, icon_path))
    _write_registry(extract_registry_entries(process_exe_path,
                                             app_py_path, icon_path))
    _remove_old_menu_entries()


def _remove_simple_video_menu():
    for ext in VIDEO_EXTS:
        for key_name in (SIMPLE_MENU_KEY, OLD_SIMPLE_MENU_KEY):
            _delete_registry_tree(
                "Software\\Classes\\SystemFileAssociations\\%s\\shell\\%s"
                % (ext, key_name))


def remove_folder_menu():
    """Remove o item da pasta (botão direito na pasta/fundo dela)."""
    for base in FOLDER_MENU_KEYS:
        _delete_registry_tree(base)


def remove_extract_menu():
    """Remove o item "Extrair legenda embutida" do .mkv."""
    _delete_registry_tree(
        "Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\%s"
        % EXTRACT_MENU_KEY)


def extract_menu_installed():
    """Item de extrair registrado no .mkv, apontando pro --extrair."""
    try:
        command = _read_registry(
            "Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\"
            "%s\\command" % EXTRACT_MENU_KEY)
        return bool(command) and "--extrair" in str(command)
    except Exception:
        return False


def remove_context_menu():
    """Remove o item simples, o da pasta e o de extrair do .mkv."""
    _remove_simple_video_menu()
    remove_folder_menu()
    remove_extract_menu()


def install_submenu(dll_path, process_exe_path=None, app_py_path=None,
                    icon_path=None):
    """Registra o submenu e remove itens antigos/simples (sem duplicar).

    Com process_exe_path/app_py_path/icon_path, registra também o
    item da pasta (temporada). O item estático "Extrair legenda
    embutida" da v1.3.2 é REMOVIDO: desde a v1.3.3 quem mostra
    esse item é a DLL, logo abaixo do "Achar legenda" e com a
    setinha das faixas. Levanta exceção se a DLL não existir ou
    o registro não conferir, para quem chamou poder restaurar o
    item simples.
    """
    if not dll_path or not os.path.isfile(dll_path):
        raise SourceError("A DLL do submenu não foi encontrada.")
    _write_registry(submenu_registry_entries(dll_path))
    if not submenu_installed(dll_path):
        raise SourceError("O registro do submenu não conferiu.")
    _remove_old_menu_entries()
    _remove_simple_video_menu()
    remove_extract_menu()
    if process_exe_path and app_py_path and icon_path:
        _write_registry(folder_registry_entries(
            process_exe_path, app_py_path, icon_path))


def remove_submenu():
    for ext in VIDEO_EXTS:
        for handler in (MENU_HANDLER_NAME, OLD_MENU_HANDLER_NAME):
            _delete_registry_tree(
                "Software\\Classes\\SystemFileAssociations\\%s\\shellex\\"
                "ContextMenuHandlers\\%s" % (ext, handler))
    _delete_registry_tree("Software\\Classes\\CLSID\\%s" % MENU_CLSID)


def remove_all_context_menus():
    remove_submenu()
    remove_context_menu()


def simple_menu_installed():
    for key_name in (SIMPLE_MENU_KEY, OLD_SIMPLE_MENU_KEY):
        try:
            if _read_registry(
                    "Software\\Classes\\SystemFileAssociations\\.mkv\\"
                    "shell\\%s\\command" % key_name):
                return True
        except Exception:
            continue
    return False


def old_menu_present():
    """True se ainda há handler/item simples com o nome antigo."""
    try:
        if _read_registry(
                "Software\\Classes\\SystemFileAssociations\\.mkv\\shellex\\"
                "ContextMenuHandlers\\%s" % OLD_MENU_HANDLER_NAME):
            return True
    except Exception:
        pass
    try:
        return bool(_read_registry(
            "Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\"
            "%s\\command" % OLD_SIMPLE_MENU_KEY))
    except Exception:
        return False


def folder_menu_installed():
    """Item da pasta registrado, apontando para o modo --pasta."""
    try:
        command = _read_registry(FOLDER_MENU_KEYS[0] + "\\command")
        return bool(command) and "--pasta" in str(command)
    except Exception:
        return False


def submenu_installed(dll_path=None):
    try:
        handler = _read_registry(
            "Software\\Classes\\SystemFileAssociations\\.mkv\\shellex\\"
            "ContextMenuHandlers\\%s" % MENU_HANDLER_NAME)
        if str(handler).upper() != MENU_CLSID.upper():
            return False
        inproc = _read_registry(
            "Software\\Classes\\CLSID\\%s\\InprocServer32" % MENU_CLSID)
        if not inproc or not os.path.isfile(inproc):
            return False
        if dll_path and os.path.normcase(os.path.abspath(inproc)) != \
                os.path.normcase(os.path.abspath(dll_path)):
            return False
        return True
    except Exception:
        return False


def context_menu_status(dll_path=None):
    if submenu_installed(dll_path) and folder_menu_installed() \
            and not extract_menu_installed() \
            and not old_menu_present():
        return "submenu"
    if old_menu_present():
        return "antigo"
    if simple_menu_installed():
        return "simples"
    if submenu_installed(dll_path):
        # Submenu de versão anterior: sem o item da pasta (v1.2.8)
        # ou ainda com o item estático de extrair longe no menu
        # (v1.3.2): quem chama reinstala para completar/juntar.
        complete = folder_menu_installed() \
            and not extract_menu_installed()
        return "submenu" if complete else "atualizar"
    return None


def context_menu_installed():
    return context_menu_status() is not None
