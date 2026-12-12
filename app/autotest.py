"""Autoteste sem janela:  VideoMusicDownloader.exe --autoteste

Descarrega "Me at the zoo" (vídeo + transcrição em inglês) para uma pasta
temporária, confirma que os ficheiros foram criados e apaga a pasta.

Como o .exe não tem consola, o resultado fica em
%APPDATA%\\VideoMusicDownloader\\autoteste.log e no código de saída
(0 = OK, 1 = erro). No PowerShell:
    Start-Process ".\\VideoMusicDownloader.exe" --autoteste -Wait -PassThru
"""

import os
import shutil
import tempfile
import time

from app.settings import config_dir

TEST_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"  # "Me at the zoo" (19 s)
LOG_FILE = os.path.join(config_dir(), "autoteste.log")


class _HeadlessUi:
    """Faz de janela: guarda as mensagens em vez de as mostrar."""

    def __init__(self):
        self.lines = []
        self.result = None

    def status(self, text):
        pass

    def progress(self, fraction, detail):
        pass

    def log(self, text):
        self.lines.append(text)

    def ask_overwrite(self, paths):
        return True  # a pasta é nova, mas se calhar substitui

    def confirm(self, title, text):
        return True

    def finished(self, ok, total, cancelled):
        self.result = (ok, total, cancelled)

    def transcript_saved(self, path):
        pass

    def file_saved(self, path):
        pass

    def lyrics_candidate(self, data):
        pass

    def history_add(self, title, url, path):
        pass  # o autoteste não mexe no histórico


def _test_local_transcript(folder, files, report):
    """Transcrição no PC (Whisper) do vídeo descarregado. Confirma que o .exe leva
    tudo o que é preciso. Se o modelo de voz não estiver no PC, salta o teste."""
    from app import transcricao_local as local
    if not local.is_available() or not local.model_is_downloaded():
        report.append("Transcrição no PC: saltada (sem faster-whisper ou sem modelo de voz)")
        return True
    video = os.path.join(folder, next(f for f in files if f.endswith(".mp4")))
    start = time.time()
    try:
        lang = local.transcribe(video, os.path.join(folder, "whisper.srt"))
    except Exception as e:
        report.append(f"Transcrição no PC: ERRO {type(e).__name__}: {e}")
        return False
    with open(os.path.join(folder, "whisper.srt"), encoding="utf-8") as f:
        text = f.read()
    report.append(f"Transcrição no PC: {lang}, {len(text)} caracteres, {time.time() - start:.0f} s")
    return lang == "en" and len(text) > 50


def _test_genius(report):
    """Procura uma letra no Genius. Sem internet ou com o Genius a bloquear, só avisa
    (não é um erro da app); outro erro (ex.: falta um módulo no .exe) conta como falha."""
    from app import lyrics
    try:
        found = lyrics.search_genius("Ana Moura", "Desfado")
    except OSError as e:
        report.append(f"Genius: indisponível ({type(e).__name__}), teste saltado")
        return True
    except Exception as e:
        report.append(f"Genius: ERRO {type(e).__name__}: {e}")
        return False
    if not found:
        report.append("Genius: sem resultado (a página pode ter mudado)")
        return True
    report.append(f"Genius: letra com {len(found['text'].splitlines())} linhas")
    return True


def run_autotest():
    """Corre o teste e devolve o código de saída (0 = OK, 1 = erro)."""
    from app.downloader import DownloadJob, has_deno, has_ffmpeg, ytdlp_version

    report = [f"Autoteste {time.strftime('%Y-%m-%d %H:%M:%S')}",
              f"yt-dlp {ytdlp_version()} | ffmpeg: {'sim' if has_ffmpeg() else 'NÃO'}"
              f" | Deno: {'sim' if has_deno() else 'NÃO'}"]
    folder = tempfile.mkdtemp(prefix="descarregador_autoteste_")
    ok = False
    try:
        ui = _HeadlessUi()
        job = DownloadJob([TEST_URL], folder, "720p", transcript_on=True,
                          only_transcript=False, language="en", ui=ui)
        job._run()  # corre já, sem thread, porque não há janela à espera
        report += ui.lines
        files = sorted(os.listdir(folder))
        report.append(f"Ficheiros criados: {', '.join(files) or '(nenhum)'}")
        has_video = any(f.endswith(".mp4") for f in files)
        has_text = any(f.endswith(".en.txt") for f in files)
        ok = ui.result is not None and ui.result[0] == 1 and has_video and has_text
        if not ok:
            report.append(f"Falhou: vídeo={has_video} transcrição={has_text} resultado={ui.result}")
        if ok:
            ok = _test_local_transcript(folder, files, report)
        if ok:
            ok = _test_genius(report)
    except Exception as e:  # qualquer erro inesperado fica no registo
        report.append(f"Erro: {type(e).__name__}: {e}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        report.append(f"Pasta temporária apagada: {not os.path.exists(folder)}")

    report.append("OK" if ok else "ERRO")
    text = "\n".join(report)
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    try:  # quando corre com "python main.py --autoteste" há consola
        print(text)
    except Exception:
        pass
    return 0 if ok else 1
