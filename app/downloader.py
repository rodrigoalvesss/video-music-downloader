"""Lógica de download com o yt-dlp (sem nada de interface gráfica).

A interface passa um objeto `ui` com estes métodos, chamados a partir da
thread de download:
    ui.status(texto)                -> mensagem de estado curta
    ui.progress(fração, detalhe)    -> fração entre 0 e 1 (ou None) e texto
    ui.log(texto)                   -> linha no registo de resultados
    ui.ask_overwrite(caminhos)      -> True se o utilizador quiser substituir
    ui.confirm(título, texto)       -> True para continuar (ex.: playlist grande)
    ui.finished(ok, total, cancelado)
    ui.file_saved(caminho)              -> vídeo/MP3 criado (para "Mostrar na pasta")
    ui.transcript_saved(caminho_txt)    -> última transcrição criada
    ui.lyrics_candidate(dados)          -> música descarregada (para a janela "Letra")
    ui.history_add(título, link, caminho) -> download concluído (para o histórico)
"""

import collections
import glob
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from app import lyrics, transcript
from app.settings import config_dir

# Qualidades do menu -> altura máxima (None = sem limite, "audio" = MP3).
QUALITIES = {
    "Melhor disponível": None,
    "2160p": 2160,
    "1440p": 1440,
    "1080p": 1080,
    "720p": 720,
    "480p": 480,
    "Só áudio (MP3)": "audio",
}
AUDIO_QUALITY = "Só áudio (MP3)"  # usada pelo modo "Música (MP3)" da janela

# Ordem de preferência dentro dos formatos permitidos: resolução, depois
# 60 fps, depois H.264 + AAC em MP4 (o que qualquer leitor do Windows abre).
FORMAT_SORT = ["res", "fps", "vcodec:h264", "acodec:aac", "ext:mp4:m4a"]

# Pasta onde o botão "Atualizar yt-dlp" instala a versão nova quando a app
# corre como .exe (o main.py acrescenta-a ao sys.path no arranque).
UPDATED_LIB_DIR = os.path.join(config_dir(), "yt_dlp_atualizado")

PLAYLIST_CONFIRM_ABOVE = 20  # pede confirmação para playlists com mais vídeos do que isto


class Cancelled(Exception):
    """Lançada pelos hooks quando o utilizador carrega em "Cancelar"."""


class FriendlyError(Exception):
    """Erro cuja mensagem já está em português e pronta a mostrar."""


class _SilentLogger:
    """O yt-dlp escreve na consola; no .exe não há consola, por isso calamo-lo.
    Os erros a sério chegam-nos na mesma como exceções."""

    def debug(self, msg):
        pass

    info = warning = error = debug


# --------------------------------------------------------------------------
# Verificações do sistema
# --------------------------------------------------------------------------

def has_ffmpeg():
    return shutil.which("ffmpeg") is not None


def has_deno():
    return shutil.which("deno") is not None


# Programas externos de que a app precisa -> identificador no winget.
WINGET_IDS = {"ffmpeg": "Gyan.FFmpeg", "Deno": "DenoLand.Deno"}


def missing_tools():
    """Lista os programas externos que faltam ("ffmpeg" e/ou "Deno")."""
    missing = []
    if not has_ffmpeg():
        missing.append("ffmpeg")
    if not has_deno():
        missing.append("Deno")
    return missing


def has_winget():
    """O winget vem com o Windows 10/11 atualizado; nos antigos pode faltar."""
    return shutil.which("winget") is not None


def install_commands(missing):
    """Um comando "winget install" por cada programa em falta."""
    return [f"winget install --id {WINGET_IDS[name]} -e" for name in missing]


def open_install_window(missing):
    """Abre uma janela de terminal visível que instala os programas em falta.

    A janela fica à vista: o utilizador vê o que acontece e é ele quem responde
    se o winget pedir para aceitar os termos ou o Windows pedir autorização.
    No fim, a janela espera por uma tecla antes de fechar.
    (Os textos do "echo" não têm acentos porque a consola pode não os mostrar.)
    """
    steps = ["echo A instalar: " + ", ".join(missing)]
    steps += install_commands(missing)
    steps += ["echo.",
              "echo Fim. Se correu bem, fecha esta janela e volta a abrir a app.",
              "pause"]
    # Tudo o que vem depois de "cmd /c" corre nessa janela; "&" separa os passos.
    subprocess.Popen("cmd /c " + " & ".join(steps),
                     creationflags=subprocess.CREATE_NEW_CONSOLE)


# --------------------------------------------------------------------------
# Excerto (descarregar só um pedaço do vídeo)
# --------------------------------------------------------------------------

def parse_time(text):
    """Converte "80", "1:20" ou "1:02:03" em segundos. Vazio -> None.
    Lança ValueError se o texto não for um tempo válido."""
    text = text.strip()
    if not text:
        return None
    # Horas e minutos livres; minutos e segundos depois de ":" vão de 0 a 59.
    if not re.fullmatch(r"\d+(:[0-5]?\d){0,2}", text):
        raise ValueError(text)
    seconds = 0
    for part in text.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds


def parse_excerpt(start_text, end_text):
    """Lê os campos "de" e "a" do excerto. Devolve (início, fim) em segundos,
    com fim = None para "até ao fim", ou None se os dois estiverem vazios.
    Lança FriendlyError com a explicação se algum estiver mal escrito."""
    try:
        start, end = parse_time(start_text), parse_time(end_text)
    except ValueError as e:
        raise FriendlyError(f"Tempo do excerto inválido: «{e}». "
                            "Escreve, por exemplo, 80, 1:20 ou 1:02:03.")
    if start is None and end is None:
        return None
    start = start or 0
    if end is not None and end <= start:
        raise FriendlyError("No excerto, o fim tem de vir depois do início.")
    return start, end


def format_time(seconds, sep=":"):
    """80 -> "1:20" (ou "1m20s" com sep="m", para nomes de ficheiros)."""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if sep == "m":
        return f"{hours}h{minutes:02}m{secs:02}s" if hours else f"{minutes}m{secs:02}s"
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def excerpt_label(excerpt, for_file=False):
    """(80, 125) -> "1:20–2:05", ou "1m20s-2m05s" para pôr no nome do ficheiro."""
    start, end = excerpt
    if for_file:
        return f"{format_time(start, 'm')}-{format_time(end, 'm') if end is not None else 'fim'}"
    return f"{format_time(start)}–{format_time(end) if end is not None else 'fim'}"


def get_duration(url):
    """Duração do vídeo em segundos (para a barra do excerto), sem o descarregar.
    Devolve None se não for possível (link inválido, playlist, sem internet…)."""
    options = {"logger": _SilentLogger(), "quiet": True, "noprogress": True,
               "noplaylist": True, "skip_download": True}
    try:
        with _youtube_dl(options) as ydl:
            info = ydl.extract_info(url, download=False, process=False)
    except Exception:
        return None
    duration = info.get("duration") if isinstance(info, dict) else None
    return int(duration) if duration else None


def ytdlp_version():
    from yt_dlp.version import __version__
    return __version__


# O yt-dlp demora ~0,5 s a carregar. Para a janela abrir mais depressa, não é
# importado no arranque: a janela chama preload() numa thread logo a seguir.

def preload():
    """Carrega o yt-dlp em segundo plano e devolve a versão."""
    import yt_dlp  # noqa: F401  (só para o carregar)
    return ytdlp_version()


def _youtube_dl(options):
    from yt_dlp import YoutubeDL  # rápido se o preload() já o carregou
    return YoutubeDL(options)


# --------------------------------------------------------------------------
# Tradução de erros para português
# --------------------------------------------------------------------------

# Nome bonito dos sites mais comuns (o yt-dlp chama-lhes "Youtube", "TwitchVod"…).
SITE_NAMES = {"youtube": "YouTube", "twitch": "Twitch", "vimeo": "Vimeo", "tiktok": "TikTok",
              "instagram": "Instagram", "facebook": "Facebook", "twitter": "X",
              "dailymotion": "Dailymotion", "soundcloud": "SoundCloud", "reddit": "Reddit"}


def site_name(info):
    """De que site vem o vídeo (para as mensagens): "YouTube", "Twitch", "vimeo.com"…"""
    key = (info.get("extractor_key") or info.get("extractor") or "").lower()
    for prefix, name in SITE_NAMES.items():
        if key.startswith(prefix):
            return name
    return info.get("webpage_url_domain") or "site"


def translate_error(exc):
    """Converte um erro do yt-dlp numa mensagem clara em português."""
    if isinstance(exc, FriendlyError):
        return str(exc)
    msg = str(exc).lower()
    if "is not a valid url" in msg or "unsupported url" in msg:
        return "Link inválido ou não suportado. Confirma que copiaste o link completo."
    if "private video" in msg:
        return "Este vídeo é privado. Só o dono (ou quem ele autorizar) o pode ver."
    if "confirm your age" in msg or "age-restricted" in msg:
        return "Este vídeo tem restrição de idade e exige início de sessão no site."
    if "not a bot" in msg:
        return "O YouTube pediu verificação anti-robô. Tenta mais tarde."
    if "http error 429" in msg or "too many requests" in msg:
        return "O site recusou temporariamente (demasiados pedidos). Tenta mais tarde."
    if "requested format is not available" in msg:
        return "O formato pedido não está disponível. Escolhe outra qualidade."
    if "ffmpeg" in msg and ("not found" in msg or "not installed" in msg):
        return "O ffmpeg não foi encontrado. Instala-o (winget install Gyan.FFmpeg) e reinicia a app."
    if any(s in msg for s in ("getaddrinfo failed", "failed to resolve", "name resolution",
                              "network is unreachable", "timed out", "connection refused",
                              "connection reset", "no route to host", "unable to connect")):
        return ("Não foi possível ligar ao servidor. Verifica a ligação à internet "
                "e se o link está correto.")
    if "unavailable" in msg or "not available" in msg or "has been removed" in msg:
        return "Vídeo indisponível: pode ter sido removido ou estar bloqueado no teu país."
    # Caso desconhecido: mostra o original, sem o prefixo "ERROR: [youtube] id:".
    original = re.sub(r"^error:\s*(\[[^\]]+\]\s*[\w-]+:\s*)?", "", str(exc), flags=re.I)
    return f"Erro inesperado: {original.strip()}"


# --------------------------------------------------------------------------
# Atualização do yt-dlp
# --------------------------------------------------------------------------

PYPI_URL = "https://pypi.org/pypi/yt-dlp/json"  # o site de onde o pip descarrega o yt-dlp
_installed_now = None  # versão instalada nesta sessão (só conta depois de reabrir a app)


def _version_tuple(text):
    """"2026.12.06" e "2026.12.6" -> (2026, 12, 6), para comparar números e não texto."""
    numbers = []
    for part in text.split("."):
        if not part.isdigit():
            break
        numbers.append(int(part))
    return tuple(numbers)


def latest_ytdlp_version():
    """Pergunta ao PyPI qual é a versão mais recente. Devolve None se não responder.
    (O pedido não leva dados do utilizador.)"""
    import json
    import urllib.request
    try:
        request = urllib.request.Request(PYPI_URL, headers={"User-Agent": lyrics.USER_AGENT})
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)["info"]["version"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def newer_app_release(current):
    """Pergunta ao GitHub qual é a Release mais recente da app.
    Se for mais nova do que `current`, devolve um dicionário com "version", "page"
    (página da Release), "zip_url" e "sha256" (do .zip da app; None se faltarem).
    Senão, ou sem internet/resposta, devolve None (não é um erro a mostrar)."""
    import json
    import urllib.request
    from app.settings import GITHUB_REPO
    url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": lyrics.USER_AGENT,
                                                       "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(request, timeout=10) as response:
            data = json.load(response)
        version = data["tag_name"].lstrip("vV")  # as etiquetas são "v1.3.0"
        page = data["html_url"]
        # O .zip da app e a sua impressão digital ("sha256:…"), publicada pelo GitHub.
        zip_url = sha256 = None
        for asset in data.get("assets") or []:
            if asset.get("name", "").endswith("-windows.zip"):
                zip_url = asset.get("browser_download_url")
                digest = asset.get("digest") or ""
                sha256 = digest[len("sha256:"):].lower() if digest.startswith("sha256:") else None
                break
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if _version_tuple(version) > _version_tuple(current):
        return {"version": version, "page": page, "zip_url": zip_url, "sha256": sha256}
    return None


def update_ytdlp():
    """Atualiza o yt-dlp com o pip, se houver versão nova. Devolve (sucesso, mensagem).

    Primeiro compara a versão em uso com a do PyPI: assim sabe dizer "já tens a
    mais recente" sem descarregar nada. (No .exe não dá para confiar na resposta
    do pip: com --target, ele instala sempre de novo e diz sempre que instalou.)
    """
    global _installed_now
    current = _installed_now or ytdlp_version()
    latest = latest_ytdlp_version()
    if latest and _version_tuple(current) >= _version_tuple(latest):
        return True, f"Já tens a versão mais recente do yt-dlp ({current})."

    if getattr(sys, "frozen", False):
        # No .exe, sys.executable é o próprio .exe: usamos o Python do PATH e
        # instalamos numa pasta ao lado do .exe, que tem prioridade no arranque.
        python = shutil.which("python")
        if not python:
            return False, "Para atualizar é preciso ter o Python instalado e no PATH."
        cmd = [python, "-m", "pip", "install", "-U", "--no-deps",
               "--target", UPDATED_LIB_DIR, "yt-dlp", "yt-dlp-ejs"]
    else:
        cmd = [sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]"]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"Não foi possível executar o pip: {e}"

    if result.returncode != 0:
        last = (result.stderr or result.stdout).strip().splitlines()[-1:] or ["?"]
        return False, f"A atualização falhou:\n{last[0]}"
    if latest:
        _installed_now = latest
        return True, (f"yt-dlp atualizado de {current} para {latest}.\n"
                      "Fecha e volta a abrir a app para usar a versão nova.")
    # O PyPI não respondeu: fica a resposta do pip.
    if "Successfully installed" in result.stdout:
        return True, "yt-dlp atualizado. Fecha e volta a abrir a app para usar a versão nova."
    return True, "Já tens a versão mais recente do yt-dlp."


# --------------------------------------------------------------------------
# Legendas dentro do MP4 (extra "Legendas dentro do vídeo")
# --------------------------------------------------------------------------

# O MP4 guarda o idioma com 3 letras ("por"); o YouTube e o Whisper usam 2 ("pt").
LANG3 = {"pt": "por", "en": "eng", "es": "spa", "fr": "fra", "de": "deu", "it": "ita",
         "nl": "nld", "pl": "pol", "ru": "rus", "uk": "ukr", "ja": "jpn", "ko": "kor",
         "zh": "zho", "ar": "ara", "hi": "hin", "tr": "tur", "sv": "swe"}


def _subtitle_names(video_path):
    """Nomes das faixas de legendas que o vídeo já tem (precisa do ffprobe)."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "s", "-show_entries",
             "stream_tags=handler_name", "-of", "csv=p=0", video_path],
            capture_output=True, text=True, encoding="utf-8", timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW)
        return [line.strip() for line in result.stdout.splitlines()]
    except (OSError, subprocess.TimeoutExpired):
        return []


def embed_subtitles(video_path, subtitle_path, lang, name):
    """Acrescenta uma faixa de legendas ao MP4 (sem voltar a codificar o vídeo).

    `name` aparece no menu Legendas do VLC ("Transcrição", "Letra"). Se já houver
    uma faixa com esse nome, é substituída. Lança RuntimeError se o ffmpeg falhar.
    """
    if not video_path.lower().endswith(".mp4"):
        raise RuntimeError("só funciona com vídeos .mp4")
    kept = [n for n in _subtitle_names(video_path) if n != name]
    new_index = len(kept)  # a faixa nova fica a seguir às que ficam
    temp_path = video_path[:-4] + ".legendas.tmp.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", video_path, "-i", subtitle_path,
           "-map", "0", "-map", f"-0:s:m:handler_name:{name}", "-map", "1",
           "-c", "copy", "-c:s", "mov_text",
           f"-metadata:s:s:{new_index}", f"language={LANG3.get(lang.split('-')[0], 'und')}",
           f"-metadata:s:s:{new_index}", f"handler_name={name}",
           temp_path]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode != 0 or not os.path.exists(temp_path):
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise RuntimeError((result.stderr.strip().splitlines() or ["ffmpeg falhou"])[-1])
    os.replace(temp_path, video_path)


# --------------------------------------------------------------------------
# Download
# --------------------------------------------------------------------------

def is_music(info):
    """True se o vídeo parece uma música (regras em lyrics.music_reason)."""
    return lyrics.is_music(info)


def _format_selector(height):
    """Seletor igual ao do teu comando, com a altura máxima escolhida."""
    if height is None:
        return "bv*+ba/b"
    return f"bv*[height<={height}]+ba/b[height<={height}]"


class DownloadJob:
    """Descarrega uma lista de links, um de cada vez. Corre numa thread própria."""

    def __init__(self, urls, folder, quality, transcript_on, only_transcript, language, ui,
                 lyrics=True, playlist=False, whisper=True, embed=False,
                 music_mode=False, excerpt=None):
        # Fila de links: a janela pode acrescentar mais durante o download (add_urls).
        self._pending = collections.deque(dict.fromkeys(urls))
        self._seen = set(self._pending)
        self._lock = threading.Lock()
        self._closed = False
        # Automáticos, decididos vídeo a vídeo (ver is_music):
        self.lyrics = lyrics    # músicas: janela "Letra" no fim
        self.whisper = whisper  # outros vídeos sem legendas: transcrição no PC
        self.playlist = playlist  # True = "Playlist inteira"; False = "Só este vídeo"
        self.embed = embed      # extra "Legendas dentro do vídeo"
        self.music_mode = music_mode  # modo "Música (MP3)": todos os links são músicas
        # Excerto: (início, fim) em segundos, ou None para o vídeo inteiro.
        # Cada link tem o seu (link -> excerto); `excerpt` vale para os links iniciais.
        # Com excerto, os tempos da letra e das legendas não batiam certo com o
        # pedaço, por isso não há janela "Letra" nem legendas dentro do vídeo.
        self._excerpts = {u: excerpt for u in self._pending} if excerpt else {}
        self.excerpt = excerpt  # excerto do link que está a ser tratado agora
        self._current_media = None  # vídeo/MP3 do link atual (para as legendas no MP4)
        self._last_txt = None       # última transcrição do link atual (para o histórico)
        self.folder = folder
        self.quality = QUALITIES[quality]
        self.want_video = not only_transcript
        self.want_transcript = transcript_on or only_transcript
        self.language = language
        self.ui = ui
        self._cancel = threading.Event()
        self._current_base = None  # para limpar ficheiros parciais ao cancelar
        self._phase = "info"       # "info", "video" ou "transcript" (para o texto do progresso)

    # ----- controlo -----

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def cancel(self):
        self._cancel.set()

    def add_urls(self, urls, excerpt=None):
        """Acrescenta links à fila (usam as opções deste download, com o seu próprio
        excerto). Devolve quantos eram novos, ou None se o download já acabou."""
        with self._lock:
            if self._closed:
                return None
            new = [u for u in dict.fromkeys(urls) if u not in self._seen]
            self._seen.update(new)
            self._pending.extend(new)
            if excerpt:
                self._excerpts.update({u: excerpt for u in new})
        return len(new)

    # ----- opções do yt-dlp -----

    def _base_options(self):
        audio_only = self.quality == "audio"
        return {
            "logger": _SilentLogger(),
            "quiet": True,
            "noprogress": True,
            "noplaylist": True,  # num link "vídeo + playlist", só o vídeo
            "outtmpl": os.path.join(self.folder, "%(title)s.%(ext)s"),
            "format": "ba/b" if audio_only else _format_selector(self.quality),
            "format_sort": [] if audio_only else FORMAT_SORT,
            "merge_output_format": "mp4",
            "progress_hooks": [self._progress_hook],
            "postprocessor_hooks": [self._postprocessor_hook],
        }

    def _video_options(self, overwrite):
        opts = self._base_options()
        opts["overwrites"] = overwrite
        if self.quality == "audio":
            opts["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }]
            if self.lyrics:
                # Título, artista e capa dentro do MP3.
                opts["writethumbnail"] = True
                opts["postprocessors"] += [
                    {"key": "FFmpegMetadata", "add_metadata": True},
                    {"key": "EmbedThumbnail"},
                ]
        if self.excerpt:
            from yt_dlp.utils import download_range_func
            start, end = self.excerpt
            opts["download_ranges"] = download_range_func(
                None, [(start, end if end is not None else float("inf"))])
            opts["force_keyframes_at_cuts"] = True  # corte certo ao segundo (mais lento)
            # O intervalo vai no nome, para não substituir o vídeo inteiro.
            label = excerpt_label(self.excerpt, for_file=True)
            opts["outtmpl"] = os.path.join(self.folder, f"%(title)s ({label}).%(ext)s")
        return opts

    def _transcript_options(self, track, overwrite):
        opts = self._base_options()
        opts.update({
            "skip_download": True,
            "ignore_no_formats_error": True,
            "overwrites": overwrite,
            # Pede só a faixa escolhida: manual OU automática.
            "writesubtitles": not track["auto"],
            "writeautomaticsub": track["auto"],
            "subtitleslangs": [re.escape(track["key"])],
            "subtitlesformat": "srt/vtt/best",
        })
        if has_ffmpeg():  # converte vtt -> srt quando o YouTube não dá srt
            opts["postprocessors"] = [{"key": "FFmpegSubtitlesConvertor",
                                       "format": "srt", "when": "before_dl"}]
        return opts

    # ----- hooks (chamados pelo yt-dlp durante o download) -----

    def _progress_hook(self, d):
        if self._cancel.is_set():
            raise Cancelled()
        info = d.get("info_dict") or {}
        if d["status"] == "finished":
            # O áudio é a última parte a descarregar; a seguir o ffmpeg junta tudo.
            if self._phase == "video" and info.get("vcodec") == "none" and self.quality != "audio":
                self.ui.status("A juntar vídeo e áudio…")
            return
        if d["status"] != "downloading":
            return
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        fraction = d["downloaded_bytes"] / total if total else None
        if self._phase == "transcript":
            kind = "legendas"
        elif info.get("vcodec") == "none":
            kind = "áudio"
        else:
            kind = "vídeo"
        self.ui.progress(fraction, {"kind": kind, "speed": d.get("speed"),
                                    "eta": d.get("eta")})

    def _postprocessor_hook(self, d):
        if self._cancel.is_set():
            raise Cancelled()
        if d["status"] == "started":
            names = {"ExtractAudio": "A converter para MP3…",
                     "SubtitlesConvertor": "A converter legendas para .srt…"}
            text = names.get(d.get("postprocessor"))
            if text:
                self.ui.status(text)

    # ----- trabalho principal -----

    def _expand_playlist(self, url):
        """Modo "Playlist inteira": devolve a lista dos vídeos da playlist, [] se o
        utilizador desistir, ou None se o link não for uma playlist."""
        self.ui.status("A ler a playlist…")
        try:
            probe = self._base_options()
            probe["extract_flat"] = "in_playlist"  # só a lista, sem abrir cada vídeo
            with _youtube_dl(probe) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception:
            return None  # o erro aparece depois, ao tratar o link
        if info.get("_type") != "playlist":
            return None
        videos = [e.get("url") or e.get("webpage_url") for e in info.get("entries") or [] if e]
        videos = [v for v in videos if v]
        self.ui.log(f"Playlist «{info.get('title', url)}»: {len(videos)} vídeo(s).")
        if len(videos) > PLAYLIST_CONFIRM_ABOVE and not self.ui.confirm(
                "Playlist grande",
                f"A playlist «{info.get('title', '')}» tem {len(videos)} vídeos.\n"
                "Descarregar todos?"):
            self.ui.log("Playlist não descarregada.")
            return []
        return videos

    def _next_url(self):
        with self._lock:
            if self._pending:
                return self._pending.popleft()
            self._closed = True  # a partir daqui add_urls recusa (evita links perdidos)
            return None

    def _run(self):
        ok = done = 0
        cancelled = False
        while True:
            if self._cancel.is_set():
                with self._lock:
                    self._closed = True
                cancelled = True
                break
            url = self._next_url()
            if url is None:  # fila vazia
                break
            if self.playlist and re.search(r"[?&]list=|/playlist", url):
                videos = self._expand_playlist(url)
                if videos is not None:  # era mesmo uma playlist: os vídeos vão para a frente
                    with self._lock:
                        new = [v for v in dict.fromkeys(videos) if v not in self._seen]
                        self._seen.update(new)
                        self._pending.extendleft(reversed(new))
                    continue
            done += 1
            total = done + len(self._pending)
            prefix = f"[{done}/{total}] " if total > 1 else ""
            try:
                if self._process(url, prefix):
                    ok += 1
            except Cancelled:
                self._remove_partial_files()
                self.ui.log(f"{prefix}Cancelado.")
                cancelled = True
                break
            except Exception as e:  # mostra o erro e passa ao link seguinte
                self.ui.log(f"{prefix}✗ {url}\n    {translate_error(e)}")
        with self._lock:
            self._closed = True
        self.ui.finished(ok, done, cancelled)

    def _process(self, url, prefix):
        """Trata um link. Devolve True se descarregou alguma coisa."""
        if not re.match(r"https?://", url, re.I):
            raise FriendlyError("Link inválido: tem de começar por http:// ou https://")
        if self.want_video and self.quality == "audio" and not has_ffmpeg():
            raise FriendlyError("A conversão para MP3 precisa do ffmpeg, que não foi encontrado.")
        self.excerpt = self._excerpts.get(url) if self.want_video else None
        if self.excerpt and not has_ffmpeg():
            raise FriendlyError("Para descarregar só um excerto é preciso o ffmpeg, que não foi encontrado.")
        if self.excerpt:
            self.ui.log(f"{prefix}✂ Excerto {excerpt_label(self.excerpt)}: sem janela Letra nem "
                        "legendas dentro do vídeo. As legendas do site são do vídeo inteiro; "
                        "a transcrição no PC é só do excerto.")
        self._last_txt = None

        self._phase = "info"
        self.ui.status(f"{prefix}A obter informação do vídeo…")
        self.ui.progress(None, None)
        probe = self._base_options()
        probe["extract_flat"] = "in_playlist"  # numa playlist, não abre cada vídeo
        # "Só este vídeo": num link watch?v=...&list=..., fica só com o vídeo.
        probe["noplaylist"] = True
        with _youtube_dl(probe) as ydl:
            info = ydl.extract_info(url, download=False)
            if info.get("_type") == "playlist":
                raise FriendlyError("Isto é um link de playlist. Escolhe «Playlist inteira» "
                                    "para a descarregar.")
            base = os.path.splitext(ydl.prepare_filename(info))[0]
        self._current_base = base
        title = info.get("title", url)

        if self.want_video and self.excerpt and info.get("duration") \
                and self.excerpt[0] >= info["duration"]:
            raise FriendlyError(f"O excerto começa depois do fim do vídeo "
                                f"(o vídeo tem {format_time(info['duration'])}).")

        # Caminhos finais que vamos criar.
        media = None
        if self.want_video:
            ext = "mp3" if self.quality == "audio" else info.get("ext", "mp4")
            label = f" ({excerpt_label(self.excerpt, for_file=True)})" if self.excerpt else ""
            media = f"{base}{label}.{ext}"
        self._current_media = media
        reason = "modo Música" if self.music_mode else lyrics.music_reason(info)
        music = reason is not None
        if music and self.lyrics:
            self.ui.log(f"{prefix}🎵 Música detetada ({reason}): «{title}»")

        track = None
        use_whisper = False  # transcrever no PC (vídeo sem legendas no site)
        site = site_name(info)  # "YouTube", "Twitch"… (para as mensagens)
        if self.want_transcript:
            track = transcript.choose_track(info, self.language)
            langs = transcript.available_languages(info)
            if not track and langs:
                self.ui.log(f"{prefix}⚠ «{title}» não tem legendas em «{self.language}». "
                            f"Idiomas disponíveis: {', '.join(langs)}.")
            elif not track and music:
                # Nas músicas, a letra é muito melhor do que transcrever o canto.
                if self.want_video:
                    note = "a letra é procurada no fim (janela Letra)."
                else:
                    note = ("em «Só transcrição» não há janela Letra; usa «Vídeo» ou "
                            "«Vídeo + transcrição» para procurar a letra.")
                self.ui.log(f"{prefix}Sem legendas no {site}. Como é uma música, {note}")
            elif not track and self.whisper:
                use_whisper = True
                what = "o excerto vai ser transcrito" if self.excerpt else "vai ser transcrito"
                self.ui.log(f"{prefix}«{title}» não tem legendas no {site}: {what} no PC.")
            elif not track:
                self.ui.log(f"{prefix}⚠ «{title}» não tem legendas no {site} (nem automáticas). "
                            "Para o transcrever no PC, instala o faster-whisper.")

        transcript_files = [f"{base}.{track['key']}.srt", f"{base}.{track['key']}.txt"] if track else []
        targets = ([media] if media else []) + transcript_files
        if not targets and not use_whisper:
            return False

        do_video = self.want_video
        overwrite = False
        existing = [p for p in targets if os.path.exists(p)]
        if self.playlist:
            # "Playlist inteira": salta o que já está na pasta, sem perguntar
            # (útil para voltar a descarregar a mesma playlist só com os vídeos novos).
            if media in existing:
                do_video = False
            if transcript_files and all(p in existing for p in transcript_files):
                track = None
            if use_whisper and glob.glob(glob.escape(base) + ".*.txt"):
                use_whisper = False  # já foi transcrito antes
            if not do_video and not track and not use_whisper:
                self.ui.log(f"{prefix}Saltado (já existe): «{title}»")
                return False
        elif existing:
            if not self.ui.ask_overwrite(existing):
                self.ui.log(f"{prefix}Ignorado (já existia): «{title}»")
                return False
            overwrite = True

        if do_video:
            self._phase = "video"
            if self.excerpt:  # o ffmpeg descarrega e corta, mas não diz quanto falta
                self.ui.status(f"{prefix}A descarregar e cortar o excerto de «{title}»… "
                               "(sem percentagem; num excerto longo pode demorar uns minutos)")
            else:
                self.ui.status(f"{prefix}A descarregar «{title}»…")
            with _youtube_dl(self._video_options(overwrite)) as ydl:
                ydl.process_ie_result(info, download=True)
            self.ui.log(f"{prefix}✓ {os.path.basename(media)}")
            self.ui.file_saved(media)
            if self.lyrics and music and not self.excerpt:
                # Dados para a janela "Letra", que abre no fim de todos os downloads.
                keys = ("title", "artist", "artists", "track", "categories", "uploader",
                        "channel", "description", "duration")
                self.ui.lyrics_candidate({
                    "info": {k: info.get(k) for k in keys},
                    "media_path": media,
                    "is_mp3": self.quality == "audio",
                    "embed": self.embed,
                })

        transcript_ok = False
        if track:
            transcript_ok = self._download_transcript(info, track, base, overwrite, prefix)
        elif use_whisper:
            # Com excerto, ouve-se só o pedaço cortado (muito mais rápido, e os tempos batem
            # certo com ele); a transcrição fica com o mesmo nome: "Título (5h16m19s-…).pt.srt".
            out_base = os.path.splitext(media)[0] if self.excerpt and media else base
            transcript_ok = self._transcribe_locally(info, out_base, prefix)

        saved = media if do_video else (self._last_txt if transcript_ok else None)
        if saved:
            self.ui.history_add(title, url, saved)
        return do_video or transcript_ok

    # ----- extras: legendas dentro do MP4 e transcrição no PC -----

    def _embed(self, subtitle_path, lang, name, prefix):
        """Extra "Legendas dentro do vídeo": põe a faixa no MP4 deste link."""
        media = self._current_media
        if not (self.embed and media and os.path.exists(media)) or self.excerpt:
            return  # com excerto, os tempos das legendas não batiam certo com o pedaço
        if not media.lower().endswith(".mp4"):
            self.ui.log(f"{prefix}    (as legendas só vão para dentro de vídeos .mp4)")
            return
        if not has_ffmpeg():
            self.ui.log(f"{prefix}⚠ Para pôr as legendas dentro do vídeo é preciso o ffmpeg.")
            return
        self.ui.status(f"{prefix}A pôr as legendas dentro do vídeo…")
        try:
            embed_subtitles(media, subtitle_path, lang, name)
            self.ui.log(f"{prefix}✓ Legendas dentro do vídeo (faixa «{name}»)")
        except Exception as e:
            self.ui.log(f"{prefix}⚠ Não foi possível pôr as legendas dentro do vídeo: {e}")

    def _audio_for_whisper(self, info, base):
        """Ficheiro de áudio/vídeo para o Whisper ouvir. Devolve (caminho, temporário?)."""
        # O vídeo/MP3 já descarregado (com excerto, só o pedaço cortado).
        if self._current_media and os.path.exists(self._current_media):
            return self._current_media, False
        # "Só transcrição": descarrega só o áudio, para uma pasta temporária.
        self._phase = "video"
        opts = self._base_options()
        opts.update({"format": "ba/b", "format_sort": [], "overwrites": True,
                     "outtmpl": base + ".audio_tmp.%(ext)s"})
        with _youtube_dl(opts) as ydl:
            ydl.process_ie_result(info, download=True)
        found = glob.glob(glob.escape(base) + ".audio_tmp.*")
        if not found:
            raise FriendlyError("Não foi possível descarregar o áudio para transcrever.")
        return found[0], True

    def _transcribe_locally(self, info, base, prefix):
        """Transcreve no PC com o faster-whisper. Devolve True se correu bem."""
        from app import transcricao_local as local
        if not local.is_available():
            self.ui.log(f"{prefix}⚠ A transcrição no PC precisa do faster-whisper "
                        "(python -m pip install faster-whisper).")
            return False
        if not local.model_is_downloaded() and not self.ui.confirm(
                "Modelo de voz",
                "Para transcrever no PC é preciso descarregar o modelo de voz da Hugging Face "
                f"(cerca de {local.MODEL_SIZE_MB} MB, só desta vez).\n\nDescarregar agora?"):
            self.ui.log(f"{prefix}Transcrição no PC ignorada (sem modelo de voz).")
            return False

        self.ui.status(f"{prefix}A preparar o áudio…")
        audio, is_temp = self._audio_for_whisper(info, base)
        temp_srt = base + ".whisper.tmp.srt"
        lang = None if self.language == transcript.AUTO else self.language.split("-")[0]
        self._phase = "local"
        self.ui.progress(None, None)  # barra a andar, sem número, até começar a escrever
        start = time.time()
        writing_since = []  # quando começou a escrever (para o tempo em falta)

        def on_stage(text):  # antes de começar: ler o áudio, carregar o modelo…
            self.ui.status(f"{prefix}Transcrição no PC: {text[0].lower()}{text[1:]}")

        def on_progress(fraction, position=None, total=None):
            if not writing_since:
                writing_since.append(time.time())
            elapsed = time.time() - writing_since[0]
            eta = elapsed * (1 - fraction) / fraction if fraction > 0.02 else None
            self.ui.status(f"{prefix}A transcrever no PC (pode demorar uns minutos)…")
            detail = {"kind": "transcrição no PC", "speed": None, "eta": eta}
            if total:  # "6:48 de 20:01": até onde já ouviu
                detail["position"] = f"{format_time(position)} de {format_time(total)}"
            self.ui.progress(fraction, detail)

        try:
            music = is_music(info)
            detected = local.transcribe(audio, temp_srt, lang, on_progress, self._cancel.is_set,
                                        music=music, on_stage=on_stage)
        except InterruptedError:
            raise Cancelled()
        except Exception as e:
            self.ui.log(f"{prefix}⚠ A transcrição no PC falhou: {e}")
            return False
        finally:
            if is_temp and os.path.exists(audio):
                os.remove(audio)
            if self._cancel.is_set() and os.path.exists(temp_srt):
                os.remove(temp_srt)

        srt_path, txt_path = f"{base}.{detected}.srt", f"{base}.{detected}.txt"
        os.replace(temp_srt, srt_path)
        transcript.write_text_file(srt_path, txt_path)
        self.ui.transcript_saved(txt_path)
        self._last_txt = txt_path
        minutes = (time.time() - start) / 60
        self.ui.log(f"{prefix}✓ Transcrição: feita no PC ({detected}, {minutes:.1f} min)")
        self.ui.log("    Nota: é automática, pode ter erros.")
        self._embed(srt_path, detected, "Transcrição", prefix)
        return True

    def _download_transcript(self, info, track, base, overwrite, prefix):
        """Descarrega a legenda (.srt) e cria o .txt limpo ao lado.
        Devolve True se correu bem."""
        self._phase = "transcript"
        self.ui.status(f"{prefix}A descarregar transcrição ({track['label']})…")
        try:
            with _youtube_dl(self._transcript_options(track, overwrite)) as ydl:
                ydl.process_ie_result(info, download=True)
        except Cancelled:
            raise
        except Exception as e:
            # Uma falha na transcrição não estraga o vídeo já descarregado.
            self.ui.log(f"{prefix}⚠ Transcrição falhou: {translate_error(e)}")
            return False

        key = track["key"]
        srt_path, vtt_path = f"{base}.{key}.srt", f"{base}.{key}.vtt"
        sub_path = srt_path if os.path.exists(srt_path) else vtt_path
        if not os.path.exists(sub_path):
            self.ui.log(f"{prefix}⚠ Não foi possível obter as legendas.")
            return False
        transcript.write_text_file(sub_path, f"{base}.{key}.txt")
        self.ui.transcript_saved(f"{base}.{key}.txt")
        self._last_txt = f"{base}.{key}.txt"

        note = " (sem ffmpeg ficou em .vtt)" if sub_path == vtt_path else ""
        self.ui.log(f"{prefix}✓ Transcrição: {track['label']}{note}")
        if track["auto"]:
            self.ui.log("    Nota: é automática, pode ter erros.")
        lang = key[:-len("-orig")] if key.endswith("-orig") else key
        self._embed(sub_path, lang, "Transcrição", prefix)
        return True

    def _remove_partial_files(self):
        """Apaga os restos de um download cancelado (.part, .ytdl, .fNNN)."""
        if not self._current_base:
            return
        base = glob.escape(self._current_base)
        patterns = [base + "*.part", base + "*.ytdl", base + ".f[0-9]*.*", base + "*.temp.*",
                    base + ".audio_tmp.*", base + ".whisper.tmp.srt", base + ".legendas.tmp.mp4"]
        for pattern in patterns:
            for path in glob.glob(pattern):
                try:
                    os.remove(path)
                except OSError:
                    pass
