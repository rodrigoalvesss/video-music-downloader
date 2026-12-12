"""Letras de músicas: deteção da música, letra na descrição, LRCLIB e etiquetas MP3.

Só lógica, sem interface. Fontes, por ordem:
  1. descrição do vídeo (blocos pontuados por sinais positivos e negativos);
  2. LRCLIB (https://lrclib.net), API gratuita sem chave;
  3. Genius: pesquisa e letra da página da música (só texto simples, sem tempos).
"""

import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

# --------------------------------------------------------------------------
# Constantes de afinação (muda aqui para ajustar a deteção)
# --------------------------------------------------------------------------

# Pontuação mínima de um grupo de blocos para ser considerado letra.
LYRICS_THRESHOLD = 8.0
# Uma letra tem pelo menos isto de linhas (evita blocos curtos de metadados).
MIN_LYRICS_LINES = 8
# Pontuação mínima de um bloco para poder juntar-se a um grupo. Baixa de
# propósito: estrofes de uma só linha também têm de entrar.
BLOCK_MIN_SCORE = 1.0
# Uma linha "curta" tem no máximo isto de caracteres (versos são curtos,
# parágrafos de texto corrido não).
SHORT_LINE_CHARS = 80

# Sinais positivos.
KEYWORDS = ["lyrics", "letra", "[verse", "[chorus", "[refrão", "[refrao", "[verso",
            "[intro", "[outro", "[bridge", "[ponte", "[pre-chorus", "[pré-refrão", "[hook"]
KEYWORD_BONUS = 3.0          # se o grupo (ou a linha antes dele) tiver uma palavra-chave
SHORT_LINES_WEIGHT = 3.0     # multiplicado pela fração de linhas curtas
REPEATED_LINE_BONUS = 0.75   # por cada linha diferente que se repete (refrão)
REPEATED_LINE_MAX = 4.0
SIZE_BONUS_PER_10_LINES = 1.0
SIZE_BONUS_MAX = 3.0

# Sinais negativos (penalização por linha onde aparecem).
NEGATIVE_PATTERNS = [
    r"https?://|www\.",                       # endereços
    r"(^|\s)#\w+",                            # hashtags
    r"\b\d{1,2}:\d{2}(:\d{2})?\b",            # marcas de tempo
    r"\b(subscribe|follow|inscreve|subscreve|segue|siga|stream|spotify|apple music|"
    r"deezer|instagram|tiktok|facebook|twitter|merch|tickets|bilhetes|booking)\b",
    r"\b(produced|mixed|mastered|directed|filmed|edited|created|animated) by\b",
]
NEGATIVE_PENALTY = 2.0
COPYRIGHT_PENALTY = 3.0      # por linha com © ou ℗ ou "all rights reserved"
# Linhas "Etiqueta: valor" (Song: X, Artist: Y, Director: Z) são metadados.
METADATA_PATTERN = r"^\W*[\w .'’&/-]{2,25}:\s*\S"
METADATA_PENALTY = 1.5
FEW_LINES_PENALTY = 2.0      # bloco com uma só linha

# Termos a tirar do título ao adivinhar "Artista - Música".
TITLE_NOISE = [
    "official music video", "official video", "official audio", "official lyric video",
    "lyric video", "lyrics video", "music video", "video oficial", "vídeo oficial",
    "videoclipe", "videoclip", "com letra", "with lyrics", "sing along",
    "lyrics", "letra", "audio", "áudio", "hd", "hq", "4k",
]

LRCLIB_URL = "https://lrclib.net/api/search"
USER_AGENT = "VideoMusicDownloader/1.0 (app pessoal)"


# --------------------------------------------------------------------------
# Deteção da música
# --------------------------------------------------------------------------

def clean_title(title):
    """Tira parênteses, parênteses retos e termos como "Official Video" ou "4K"."""
    title = re.sub(r"\([^)]*\)|\[[^\]]*\]|【[^】]*】", " ", title)
    # Emojis e outros símbolos (categoria Unicode "So").
    title = "".join(c for c in title if unicodedata.category(c) != "So")
    for noise in TITLE_NOISE:
        title = re.sub(rf"\b{re.escape(noise)}\b", " ", title, flags=re.I)
    title = re.sub(r"\b(ft|feat)\.?\s.*$", " ", title, flags=re.I)  # tira "feat. X"
    return title.strip(" -|–—·‍️")


def detect_song(info):
    """Devolve (artista, música, origem). Origem: "metadados" ou "título"."""
    artist = info.get("artist") or (info.get("artists") or [None])[0]
    track = info.get("track")
    if artist and track:
        return artist, track, "metadados"

    title = clean_title(info.get("title") or "")
    parts = re.split(r"\s+[-–—|]\s+", title, maxsplit=1)
    if len(parts) < 2:  # sem hífen: há quem separe com vários espaços
        parts = re.split(r"\s{2,}", title, maxsplit=1)
    if len(parts) == 2:
        song = re.split(r"\s+[|–—]\s+", parts[1])[0]  # corta "| Sing Along" e afins
        return _squash(parts[0]), _squash(song), "título"
    title = _squash(title)

    # Sem "Artista - Música": usa o canal como artista (sem " - Topic", "VEVO").
    channel = info.get("uploader") or info.get("channel") or ""
    channel = re.sub(r"\s*-\s*Topic$|VEVO$|\s+Official$", "", channel, flags=re.I).strip()
    return artist or channel, track or title, "título"


def _squash(s):
    return re.sub(r"\s+", " ", s).strip(" -|–—·")


# Deteção de músicas. Muitos canais pequenos põem os videoclipes noutras categorias
# (ex.: "People & Blogs"), por isso, além da categoria, olha-se para o título e a descrição.
MUSIC_MAX_MINUTES = 15  # mais longo do que isto, não se adivinha pelo título nem pela descrição
MUSIC_TITLE_WORDS = ["official music video", "official video", "official audio", "music video",
                     "lyric video", "video oficial", "videoclipe", "videoclip", "visualizer",
                     "(prod.", "[prod.", "prod. by"]
# Créditos de música na descrição ("Beat: X", "Mix & Master: Y"…), por grupo.
# Bastam 2 grupos diferentes. Créditos de vídeo (edição, filmagem) não contam: os vlogs também os têm.
MUSIC_CREDITS = {
    "beat": r"beats?|instrumental",
    "produção": r"prod\.?|producao|produced by|produzido por|producer|produtor",
    "mistura": r"mix|mixing|mixed by|master|mastering|mastered by",
    "letra": r"letra|lyrics|written by|composicao|composer|compositor|composto por",
}
MUSIC_MIN_CREDITS = 2


def _plain(s):
    """Minúsculas e sem acentos (produção -> producao)."""
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def _credit_groups(description):
    """Grupos de créditos de música encontrados na descrição (ex.: {"beat", "letra"})."""
    found = set()
    for line in _plain(description).splitlines():
        for group, words in MUSIC_CREDITS.items():
            # palavra no início da linha, até 25 letras, ":" ou "-", e um nome a seguir
            if re.match(rf"^\W*({words})\b[^:\n]{{0,25}}[:\-–]\s*\w", line):
                found.add(group)
    return found


def music_reason(info):
    """Porque é que o vídeo parece uma música (texto curto), ou None se não parecer."""
    if "Music" in (info.get("categories") or []):
        return "categoria Music"
    if info.get("track") and (info.get("artist") or info.get("artists")):
        return "artista e música nos dados do vídeo"
    channel = info.get("channel") or info.get("uploader") or ""
    description = info.get("description") or ""
    if channel.endswith(" - Topic") or description.startswith("Provided to YouTube by"):
        return "canal do YouTube Music"
    duration = info.get("duration")
    if duration and duration > MUSIC_MAX_MINUTES * 60:
        return None
    title = _plain(info.get("title"))
    if any(word in title for word in MUSIC_TITLE_WORDS):
        return "título"
    if len(_credit_groups(description)) >= MUSIC_MIN_CREDITS:
        return "créditos na descrição"
    return None


def is_music(info):
    return music_reason(info) is not None


# --------------------------------------------------------------------------
# Letra na descrição
# --------------------------------------------------------------------------

def _negative_hits(line):
    hits = sum(1 for p in NEGATIVE_PATTERNS if re.search(p, line, re.I))
    copyright_hit = bool(re.search(r"[©℗]|all rights reserved", line, re.I))
    return hits, copyright_hit


def score_block(lines):
    """Pontuação de um bloco sozinho (sem os bónus de grupo)."""
    score = 0.0
    if len(lines) < 2:
        score -= FEW_LINES_PENALTY
    short = sum(1 for l in lines if len(l) <= SHORT_LINE_CHARS)
    score += SHORT_LINES_WEIGHT * short / len(lines)
    for line in lines:
        hits, copyright_hit = _negative_hits(line)
        score -= NEGATIVE_PENALTY * hits
        if copyright_hit:
            score -= COPYRIGHT_PENALTY
        if re.match(METADATA_PATTERN, line):
            score -= METADATA_PENALTY
    return score


def _has_keyword(lines):
    text = " ".join(lines).lower()
    return any(k in text for k in KEYWORDS)


def _strip_header(lines):
    """Tira uma primeira linha do tipo "Lyrics:", "🎤 Letra:" ou "“Sharks” Lyrics:"."""
    if lines and len(lines[0]) <= 50 and re.search(r"(lyrics|letra)\s*:?\s*$", lines[0], re.I):
        return lines[1:]
    return lines


def find_lyrics_in_description(description):
    """Procura a letra na descrição.

    Devolve (melhor_candidato_ou_None, relatório). O candidato é um dicionário
    {"text", "score"}; o relatório lista a pontuação de cada bloco e grupo,
    útil para afinar as constantes acima.
    """
    report = []
    if not description:
        return None, report

    blocks = [b.strip().splitlines() for b in re.split(r"\n\s*\n", description) if b.strip()]
    blocks = [[l.strip() for l in b if l.strip()] for b in blocks]
    scores = [score_block(b) for b in blocks]

    # Junta blocos seguidos que passam o mínimo (as estrofes de uma letra).
    # Um cabeçalho "... Lyrics:" começa sempre um grupo novo.
    groups, current = [], []
    for i, s in enumerate(scores):
        if s >= BLOCK_MIN_SCORE:
            if current and _strip_header(blocks[i]) != blocks[i]:
                groups.append(current)
                current = []
            current.append(i)
        elif current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    best = None
    for group in groups:
        lines = [l for i in group for l in blocks[i]]
        score = sum(scores[i] for i in group) / len(group)  # média dos blocos

        # Palavra-chave no grupo ou no bloco imediatamente antes ("Lyrics:").
        before = blocks[group[0] - 1] if group[0] > 0 else []
        if _has_keyword(lines) or _has_keyword(before[-1:]):
            score += KEYWORD_BONUS

        # Linhas repetidas = refrão.
        normalized = [l.lower() for l in lines]
        repeated = {l for l in normalized if normalized.count(l) > 1}
        score += min(REPEATED_LINE_BONUS * len(repeated), REPEATED_LINE_MAX)

        score += min(SIZE_BONUS_PER_10_LINES * len(lines) / 10, SIZE_BONUS_MAX)

        text = "\n\n".join("\n".join(_strip_header(blocks[i]) if i == group[0] else blocks[i])
                           for i in group).strip()
        too_short = len(lines) < MIN_LYRICS_LINES
        report.append({"blocks": [i + 1 for i in group], "lines": len(lines),
                       "score": round(score, 2), "start": lines[0][:40],
                       "too_short": too_short})
        if (not too_short and score >= LYRICS_THRESHOLD
                and (best is None or score > best["score"])):
            best = {"text": text, "score": round(score, 2)}

    # Também regista os blocos que não entraram em nenhum grupo.
    for i, s in enumerate(scores):
        if s < BLOCK_MIN_SCORE:
            report.append({"blocks": [i + 1], "lines": len(blocks[i]), "score": round(s, 2),
                           "start": blocks[i][0][:40], "excluded": True})
    report.sort(key=lambda r: r["blocks"][0])
    return best, report


# --------------------------------------------------------------------------
# LRCLIB
# --------------------------------------------------------------------------

def _lrclib_get(params):
    url = LRCLIB_URL + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def search_lrclib(artist, track, duration=None):
    """Procura no LRCLIB. Devolve {"text", "synced"} ou None.

    Prefere a letra sincronizada e, entre resultados, a de duração mais parecida
    com a do vídeo. Lança OSError se não houver ligação.
    """
    results = _lrclib_get({"artist_name": artist, "track_name": track})
    if not results:
        results = _lrclib_get({"q": f"{artist} {track}"})
    results = [r for r in results or [] if not r.get("instrumental")
               and (r.get("syncedLyrics") or r.get("plainLyrics"))]
    if not results:
        return None

    def rank(r):
        diff = abs((r.get("duration") or 0) - duration) if duration else 0
        close = diff <= 10                        # até 10 s de diferença conta como igual
        return (not close, not r.get("syncedLyrics"), diff)

    best = sorted(results, key=rank)[0]
    if best.get("syncedLyrics"):
        return {"text": best["syncedLyrics"].strip(), "synced": True}
    return {"text": best["plainLyrics"].strip(), "synced": False}


def clean_pasted_lyrics(text):
    """Limpa a letra que o utilizador copiou do browser (ex.: do Genius).

    A cópia costuma trazer linhas que não são letra: "57 Contributors", "Translations",
    "SOZINHO Lyrics", "You might also like", "Embed", publicidade a concertos…
    As indicações como "[Refrão]" ficam. Devolve (texto_limpo, linhas_tiradas).
    """
    lines = [l.rstrip() for l in (text or "").replace("\r\n", "\n").splitlines()]
    removed = 0

    # Cabeçalho: tudo até à linha "Título Lyrics" (ou "… Read More"), se estiver no início.
    for i, line in enumerate(lines[:15]):
        if line.endswith(("Lyrics", "Read More")) and len(line) < 200:
            removed += sum(1 for l in lines[:i + 1] if l.strip())
            lines = lines[i + 1:]
            break

    junk = re.compile(r"^\d+\s*Contributors?\b|^(Translations|Traduções|Tradução)$|"
                      r"^\[Letra de .*\]$|^See .+ Live$|Get tickets as low as|^\d*\s*Embed$",
                      re.I)
    result = []
    for line in lines:
        cleaned = line.replace("You might also like", "")
        cleaned = re.sub(r"\d*Embed$", "", cleaned).rstrip() if cleaned.endswith("Embed") else cleaned
        if line.strip() and (not cleaned.strip() or junk.search(cleaned.strip())):
            removed += 1
            continue
        result.append(cleaned)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(result)).strip()
    return text, removed


def genius_search_url(artist, track):
    """Endereço da pesquisa no Genius, para abrir no browser."""
    return "https://genius.com/search?q=" + urllib.parse.quote_plus(f"{artist} {track}".strip())


# --------------------------------------------------------------------------
# Genius
# --------------------------------------------------------------------------

GENIUS_SEARCH_URL = "https://genius.com/api/search/multi?per_page=5&q="


def _genius_get(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.read().decode("utf-8", "replace")


def _simple(s):
    """Minúsculas, sem acentos nem pontuação (para comparar nomes)."""
    s = re.sub(r"['’‘`´]", "", s or "")  # apóstrofos: I'M = I’M = IM
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _same_name(a, b):
    """True se um nome contém o outro, ignorando acentos e pontuação."""
    a, b = _simple(a), _simple(b)
    return bool(a and b) and (a in b or b in a)


def _genius_song_url(artist, track):
    """Endereço da página da música no Genius, ou None se nenhum resultado bater certo."""
    data = json.loads(_genius_get(GENIUS_SEARCH_URL + urllib.parse.quote(f"{artist} {track}".strip())))
    for section in data["response"]["sections"]:
        if section.get("type") != "song":
            continue
        for hit in section["hits"]:
            song = hit["result"]
            artists = song.get("artist_names") or song["primary_artist"]["name"]
            if _same_name(track, song["title"]) and (not artist or _same_name(artist, artists)):
                return song["url"]
    return None


class _LyricsParser(HTMLParser):
    """Tira o texto dos blocos <div data-lyrics-container="true"> da página.

    Dentro desses blocos, o Genius põe também partes que não são letra (ex.: o cabeçalho
    com os contribuidores), marcadas com data-exclude-from-selection="true": essas saltam-se.
    """

    VOID = {"br", "img", "hr", "input", "meta", "link", "wbr"}  # etiquetas sem fecho

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0            # profundidade atual na página
        self.container_at = None  # profundidade do bloco de letra aberto (None = fora)
        self.exclude_at = None    # profundidade da parte a saltar (None = nenhuma)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "br":
            if self.container_at is not None and self.exclude_at is None:
                self.parts.append("\n")
            return
        if tag in self.VOID:
            return
        self.depth += 1
        if self.container_at is None and attrs.get("data-lyrics-container") == "true":
            self.container_at = self.depth
        elif (self.container_at is not None and self.exclude_at is None
              and attrs.get("data-exclude-from-selection") == "true"):
            self.exclude_at = self.depth

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if self.exclude_at == self.depth:
            self.exclude_at = None
        if self.container_at == self.depth:
            self.container_at = None
            self.parts.append("\n")  # cada bloco termina numa linha nova
        self.depth -= 1

    def handle_data(self, data):
        if self.container_at is not None and self.exclude_at is None:
            self.parts.append(data)


def lyrics_from_genius_page(html):
    """Letra (texto simples) de uma página de música do Genius; "" se não a encontrar."""
    parser = _LyricsParser()
    parser.feed(html)
    text, _removed = clean_pasted_lyrics("".join(parser.parts))
    return text


def search_genius(artist, track):
    """Procura a letra no Genius. Devolve {"text", "url"} ou None se não houver.

    Pode lançar OSError/ValueError (sem internet, Genius bloqueou ou mudou a página).
    """
    url = _genius_song_url(artist, track)
    if not url:
        return None
    text = lyrics_from_genius_page(_genius_get(url))
    return {"text": text, "url": url} if text else None


# --------------------------------------------------------------------------
# Guardar
# --------------------------------------------------------------------------

LRC_LINE = re.compile(r"^\s*\[\d{1,2}:\d{2}(?:[.:]\d{1,3})?\]")


def is_synced(text):
    """True se o texto tem marcas de tempo LRC ([mm:ss.xx]) na maioria das linhas."""
    lines = [l for l in text.splitlines() if l.strip()]
    return bool(lines) and sum(1 for l in lines if LRC_LINE.match(l)) >= len(lines) / 2


def plain_text(text):
    """Tira as marcas de tempo LRC (para as etiquetas do MP3)."""
    return "\n".join(re.sub(r"\[\d{1,2}:\d{2}(?:[.:]\d{1,3})?\]\s*", "", l)
                     for l in text.splitlines()).strip()


def lyrics_path(media_path, text):
    """Ficheiro de saída ao lado do vídeo/MP3: .lrc se sincronizada, senão .letra.txt."""
    base = os.path.splitext(media_path)[0]  # (rsplit(".") falhava com pontos no nome da pasta)
    return base + (".lrc" if is_synced(text) else ".letra.txt")


LRC_TIME = re.compile(r"\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]")
SRT_MAX_SECONDS = 8  # uma linha não fica no ecrã mais do que isto (pausas instrumentais)


def lrc_to_srt(text):
    """Converte letra sincronizada (LRC) em legendas SRT, que o VLC sabe abrir.
    Cada linha fica no ecrã até começar a seguinte (no máximo SRT_MAX_SECONDS)."""
    lines = []  # (início em segundos, texto)
    for raw in text.splitlines():
        times = LRC_TIME.findall(raw)
        words = LRC_TIME.sub("", raw).strip()
        for minutes, seconds, frac in times:  # uma linha LRC pode ter vários tempos
            start = int(minutes) * 60 + int(seconds) + (int(frac) / 10 ** len(frac) if frac else 0)
            lines.append((start, words))
    lines.sort(key=lambda line: line[0])

    def stamp(t):
        ms = round(t * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"

    blocks = []
    for i, (start, words) in enumerate(lines):
        if not words:  # linha vazia na LRC = fim da linha anterior
            continue
        end = start + SRT_MAX_SECONDS
        if i + 1 < len(lines):
            end = min(end, lines[i + 1][0])
        blocks.append(f"{len(blocks) + 1}\n{stamp(start)} --> {stamp(end)}\n{words}\n")
    return "\n".join(blocks)


def save_lyrics(media_path, text):
    """Grava a letra ao lado do ficheiro. Se for sincronizada e o ficheiro for um vídeo,
    grava também Título.srt (o VLC não lê .lrc, mas abre o .srt sozinho)."""
    path = lyrics_path(media_path, text)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.strip() + "\n")
    if is_synced(text) and not media_path.lower().endswith(".mp3"):
        with open(os.path.splitext(media_path)[0] + ".srt", "w", encoding="utf-8") as f:
            f.write(lrc_to_srt(text))
    return path


def embed_in_mp3(mp3_path, artist, track, text):
    """Grava título, artista e letra nas etiquetas ID3 do MP3 (a capa já foi
    embebida pelo yt-dlp durante o download)."""
    from mutagen.id3 import ID3, ID3NoHeaderError, TIT2, TPE1, USLT

    try:
        tags = ID3(mp3_path)
    except ID3NoHeaderError:
        tags = ID3()
    tags.delall("USLT")
    tags.add(TIT2(encoding=3, text=track))
    tags.add(TPE1(encoding=3, text=artist))
    tags.add(USLT(encoding=3, lang="und", desc="", text=plain_text(text)))
    tags.save(mp3_path, v2_version=3)  # ID3v2.3: o que o Windows lê melhor
