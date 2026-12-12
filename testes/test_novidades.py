"""Fila, playlists sem repetidos, transcrição no PC e legendas dentro do MP4.

Sem internet: um "yt-dlp a fingir" (FakeYDL) faz de YouTube.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from app import downloader, lyrics, transcricao_local


class FakeUi:
    """Faz de janela: guarda o registo e responde às perguntas."""

    def __init__(self, overwrite=True):
        self.lines, self.result, self.asked, self.overwrite = [], None, [], overwrite

    def log(self, text):
        self.lines.append(text)

    def ask_overwrite(self, paths):
        self.asked.append(paths)
        return self.overwrite

    def confirm(self, title, text):
        return True

    def finished(self, ok, total, cancelled):
        self.result = (ok, total, cancelled)

    def status(self, *a):
        pass

    progress = transcript_saved = file_saved = status

    def lyrics_candidate(self, item):
        self.songs = getattr(self, "songs", []) + [item]


def fake_youtube(folder, subtitles=None, categories=None):
    """Devolve uma classe que imita o YoutubeDL para um vídeo «Teste»."""

    class FakeYDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            return {"title": "Teste", "ext": "mp4", "id": url[-3:],
                    "subtitles": subtitles or {}, "automatic_captions": {},
                    "categories": categories or ["People & Blogs"]}

        def prepare_filename(self, info):
            return os.path.join(folder, "Teste.mp4")

        def process_ie_result(self, info, download=True):
            name = self.options["outtmpl"].replace("%(ext)s", "m4a")
            if "%(title)s" in name:
                name = os.path.join(folder, "Teste.mp4")
            with open(name, "w") as f:
                f.write("vídeo")

    return FakeYDL


def make_job(folder, ui, **kw):
    options = dict(urls=["https://youtu.be/abc"], folder=folder, quality="720p",
                   transcript_on=False, only_transcript=False, language="auto", ui=ui)
    options.update(kw)
    return downloader.DownloadJob(**options)


class Queue(unittest.TestCase):
    def test_acrescentar_sem_repetidos(self):
        job = make_job(tempfile.mkdtemp(), FakeUi())
        self.assertEqual(job.add_urls(["https://youtu.be/abc", "https://youtu.be/def"]), 1)
        self.assertEqual(list(job._pending), ["https://youtu.be/abc", "https://youtu.be/def"])

    def test_depois_de_acabar_recusa(self):
        job = make_job(tempfile.mkdtemp(), FakeUi(), urls=[])
        job._run()
        self.assertIsNone(job.add_urls(["https://youtu.be/xyz"]))

    def test_links_da_fila_sao_descarregados(self):
        folder, ui = tempfile.mkdtemp(), FakeUi()
        job = make_job(folder, ui)
        job.add_urls(["https://youtu.be/def"])
        with mock.patch.object(downloader, "_youtube_dl", fake_youtube(folder)):
            job._run()
        self.assertEqual(ui.result[1], 2)  # os dois links foram tratados


class PlaylistSkip(unittest.TestCase):
    def test_playlist_salta_o_que_existe(self):
        folder, ui = tempfile.mkdtemp(), FakeUi()
        open(os.path.join(folder, "Teste.mp4"), "w").close()
        job = make_job(folder, ui, playlist=True)
        with mock.patch.object(downloader, "_youtube_dl", fake_youtube(folder)):
            job._run()
        self.assertEqual(ui.asked, [])  # não perguntou
        self.assertTrue(any("Saltado (já existe)" in l for l in ui.lines))

    def test_fora_da_playlist_pergunta(self):
        folder, ui = tempfile.mkdtemp(), FakeUi(overwrite=False)
        open(os.path.join(folder, "Teste.mp4"), "w").close()
        with mock.patch.object(downloader, "_youtube_dl", fake_youtube(folder)):
            make_job(folder, ui)._run()
        self.assertEqual(len(ui.asked), 1)


class LocalTranscript(unittest.TestCase):
    def fake_transcribe(self, media, srt_path, language=None, on_progress=None, should_stop=None,
                        music=False):
        self.heard = media
        on_progress(0.5)
        with open(srt_path, "w", encoding="utf-8") as f:
            f.write("1\n00:00:00,000 --> 00:00:02,000\nolá do whisper\n")
        return "pt"

    def run_job(self, categories=None, **kw):
        folder, ui = tempfile.mkdtemp(), FakeUi()
        with mock.patch.object(downloader, "_youtube_dl", fake_youtube(folder, categories=categories)), \
                mock.patch.object(transcricao_local, "is_available", lambda: True), \
                mock.patch.object(transcricao_local, "model_is_downloaded", lambda: True), \
                mock.patch.object(transcricao_local, "transcribe", self.fake_transcribe):
            make_job(folder, ui, **kw)._run()
        return folder, ui

    def test_sem_legendas_transcreve_no_pc(self):
        folder, ui = self.run_job(transcript_on=True, whisper=True)
        self.assertTrue(os.path.exists(os.path.join(folder, "Teste.pt.srt")))
        with open(os.path.join(folder, "Teste.pt.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), "olá do whisper")
        self.assertTrue(self.heard.endswith("Teste.mp4"))  # ouviu o vídeo descarregado

    def test_so_transcricao_apaga_o_audio(self):
        folder, ui = self.run_job(transcript_on=True, only_transcript=True, whisper=True)
        self.assertIn("audio_tmp", self.heard)
        self.assertEqual(sorted(os.listdir(folder)), ["Teste.pt.srt", "Teste.pt.txt"])

    def test_cancelar_a_meio_limpa_tudo(self):
        def interrupted(media, srt_path, *a, **k):
            self.heard = media
            open(srt_path, "w").close()
            raise InterruptedError()
        self.fake_transcribe = interrupted
        folder, ui = self.run_job(transcript_on=True, only_transcript=True, whisper=True)
        self.assertTrue(ui.result[2])           # terminou como cancelado
        self.assertEqual(os.listdir(folder), [])  # sem áudio temporário nem .srt a meio

    def test_extra_desligado_nao_transcreve(self):
        self.heard = None
        folder, ui = self.run_job(transcript_on=True, whisper=False)
        self.assertIsNone(self.heard)
        self.assertTrue(any("faster-whisper" in l for l in ui.lines))

    def test_musica_sem_legendas_vai_para_a_letra(self):
        self.heard = None
        folder, ui = self.run_job(categories=["Music"], transcript_on=True, whisper=True)
        self.assertIsNone(self.heard)                       # não usa o Whisper no canto
        self.assertEqual(len(ui.songs), 1)                  # janela Letra no fim
        self.assertTrue(any("Música detetada" in l for l in ui.lines))

    def test_video_normal_nao_abre_a_letra(self):
        folder, ui = self.run_job(transcript_on=True, whisper=True)
        self.assertFalse(getattr(ui, "songs", []))

    def test_modo_musica_abre_sempre_a_letra(self):
        # Modo "Música (MP3)": mesmo sem a categoria Music, conta como música.
        folder, ui = self.run_job(music_mode=True)
        self.assertEqual(len(ui.songs), 1)
        self.assertTrue(any("modo Música" in l for l in ui.lines))


class MusicDetection(unittest.TestCase):
    def test_categoria_ou_metadados(self):
        self.assertTrue(downloader.is_music({"categories": ["Music"]}))
        self.assertTrue(downloader.is_music({"track": "Desfado", "artist": "Ana Moura"}))
        self.assertFalse(downloader.is_music({"categories": ["People & Blogs"]}))
        self.assertFalse(downloader.is_music({"track": "Só o nome"}))

    def test_videoclipe_noutra_categoria(self):
        # Caso real: canal pequeno, categoria "People & Blogs", créditos na descrição.
        info = {"title": "VSP AST - I'M SORRY", "categories": ["People & Blogs"], "duration": 181,
                "description": "Musica:\n\nLetra: VSP AST , Timóteo\nProdução Executiva: VSP AST, Bege"
                               "\nBeat: Cozy ; Jetleg\nMix & Master : Cozy"}
        self.assertEqual(lyrics.music_reason(info), "créditos na descrição")

    def test_sinais_de_musica(self):
        self.assertEqual(lyrics.music_reason({"title": "X - Y (Official Video)", "duration": 200}), "título")
        self.assertEqual(lyrics.music_reason({"title": "Y", "channel": "Artista - Topic"}),
                         "canal do YouTube Music")

    def test_nao_confunde_com_vlogs_e_videos_longos(self):
        vlog = {"title": "O meu dia em Braga", "categories": ["People & Blogs"], "duration": 600,
                "description": "Edição: Ana\nFilmagem: Rui\nMúsica: Epidemic Sound"}
        self.assertIsNone(lyrics.music_reason(vlog))
        podcast = {"title": "Podcast #12 (Official Video)", "duration": 3600,
                   "description": "Beat: X\nMix: Y"}
        self.assertIsNone(lyrics.music_reason(podcast))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "precisa do ffmpeg")
class EmbedSubtitles(unittest.TestCase):
    def test_faixas_com_nome_e_sem_duplicar(self):
        folder = tempfile.mkdtemp()
        video, srt = os.path.join(folder, "v.mp4"), os.path.join(folder, "a.srt")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        "testsrc=duration=2:size=160x120:rate=5", "-c:v", "libx264", video],
                       check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        with open(srt, "w", encoding="utf-8") as f:
            f.write("1\n00:00:00,000 --> 00:00:01,000\nolá\n")
        downloader.embed_subtitles(video, srt, "pt", "Transcrição")
        downloader.embed_subtitles(video, srt, "und", "Letra")
        downloader.embed_subtitles(video, srt, "und", "Letra")  # guardar outra vez
        self.assertEqual(downloader._subtitle_names(video), ["Transcrição", "Letra"])
        self.assertEqual(os.listdir(folder).count("v.legendas.tmp.mp4"), 0)


if __name__ == "__main__":
    unittest.main()
