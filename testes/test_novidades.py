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

    transcript_saved = file_saved = status

    def progress(self, fraction, detail):
        self.progresses = getattr(self, "progresses", []) + [(fraction, detail)]

    def lyrics_candidate(self, item):
        self.songs = getattr(self, "songs", []) + [item]

    def history_add(self, title, url, path):
        self.history = getattr(self, "history", []) + [(title, url, path)]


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
            if "%(title)s" in name:  # ex.: "%(title)s (0m10s-0m20s).%(ext)s" com excerto
                name = os.path.join(folder, os.path.basename(
                    self.options["outtmpl"]).replace("%(title)s", "Teste").replace("%(ext)s", "mp4"))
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
                        music=False, on_stage=None):
        self.heard = media
        on_stage("A ler o áudio…")
        on_progress(0.0, 0, 120)
        on_progress(0.5, 60, 120)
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
        # o progresso diz até onde já ouviu
        self.assertIn("1:00 de 2:00", [d.get("position") for _f, d in ui.progresses if d])

    def test_com_excerto_ouve_so_o_pedaco(self):
        with mock.patch.object(downloader, "has_ffmpeg", return_value=True):
            folder, ui = self.run_job(transcript_on=True, whisper=True, excerpt=(10, 20))
        self.assertTrue(self.heard.endswith("Teste (0m10s-0m20s).mp4"))  # não o vídeo inteiro
        self.assertTrue(os.path.exists(os.path.join(folder, "Teste (0m10s-0m20s).pt.srt")))
        self.assertTrue(any("o excerto vai ser transcrito no PC" in l for l in ui.lines))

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


class Excerpt(unittest.TestCase):
    """Descarregar só um pedaço do vídeo."""

    def test_tempos(self):
        self.assertEqual(downloader.parse_time("80"), 80)
        self.assertEqual(downloader.parse_time("1:20"), 80)
        self.assertEqual(downloader.parse_time(" 1:02:03 "), 3723)
        self.assertIsNone(downloader.parse_time(""))
        for wrong in ("1:75", "abc", "1:2:3:4", "-5", "1,5"):
            with self.assertRaises(ValueError):
                downloader.parse_time(wrong)

    def test_excerto(self):
        self.assertIsNone(downloader.parse_excerpt("", ""))
        self.assertEqual(downloader.parse_excerpt("1:20", "2:05"), (80, 125))
        self.assertEqual(downloader.parse_excerpt("", "30"), (0, 30))       # do início
        self.assertEqual(downloader.parse_excerpt("1:00", ""), (60, None))  # até ao fim
        with self.assertRaises(downloader.FriendlyError):
            downloader.parse_excerpt("2:00", "1:00")  # fim antes do início
        with self.assertRaises(downloader.FriendlyError):
            downloader.parse_excerpt("1:7x", "")

    def test_rotulos(self):
        self.assertEqual(downloader.excerpt_label((80, 125)), "1:20–2:05")
        self.assertEqual(downloader.excerpt_label((80, 125), for_file=True), "1m20s-2m05s")
        self.assertEqual(downloader.excerpt_label((3723, None), for_file=True), "1h02m03s-fim")

    def test_opcoes_do_yt_dlp(self):
        job = make_job(tempfile.mkdtemp(), FakeUi(), excerpt=(80, 125))
        opts = job._video_options(overwrite=False)
        self.assertTrue(opts["force_keyframes_at_cuts"])
        self.assertIn("(1m20s-2m05s).%(ext)s", opts["outtmpl"])
        ranges = list(opts["download_ranges"]({}, None))
        self.assertEqual((ranges[0]["start_time"], ranges[0]["end_time"]), (80, 125))
        # Sem excerto, nada disto aparece.
        self.assertNotIn("download_ranges", make_job(tempfile.mkdtemp(), FakeUi())._video_options(False))

    def test_musica_com_excerto_sem_letra_e_no_historico(self):
        folder, ui = tempfile.mkdtemp(), FakeUi()
        with mock.patch.object(downloader, "_youtube_dl", fake_youtube(folder, categories=["Music"])), \
             mock.patch.object(downloader, "has_ffmpeg", return_value=True):
            make_job(folder, ui, excerpt=(10, 20))._run()
        self.assertFalse(getattr(ui, "songs", []))  # sem janela Letra
        self.assertTrue(any("Excerto 0:10–0:20" in l for l in ui.lines))
        title, url, path = ui.history[0]
        self.assertEqual((title, url), ("Teste", "https://youtu.be/abc"))
        self.assertTrue(path.endswith("Teste (0m10s-0m20s).mp4"))


class ExcerptPerLink(unittest.TestCase):
    """Cada link da fila tem o seu excerto."""

    def test_links_da_fila_com_excertos_diferentes(self):
        folder, ui = tempfile.mkdtemp(), FakeUi()
        job = make_job(folder, ui, urls=["https://youtu.be/aaa"], excerpt=(10, 20))
        job.add_urls(["https://youtu.be/bbb"])              # sem excerto: vídeo inteiro
        job.add_urls(["https://youtu.be/ccc"], (30, 45))    # com o seu excerto
        with mock.patch.object(downloader, "_youtube_dl", fake_youtube(folder)), \
             mock.patch.object(downloader, "has_ffmpeg", return_value=True):
            job._run()
        paths = [os.path.basename(p) for _t, _u, p in ui.history]
        self.assertEqual(paths, ["Teste (0m10s-0m20s).mp4", "Teste.mp4", "Teste (0m30s-0m45s).mp4"])


class SiteName(unittest.TestCase):
    def test_nome_do_site(self):
        self.assertEqual(downloader.site_name({"extractor_key": "Youtube"}), "YouTube")
        self.assertEqual(downloader.site_name({"extractor_key": "TwitchVod"}), "Twitch")
        self.assertEqual(downloader.site_name({"extractor_key": "Odysee",
                                               "webpage_url_domain": "odysee.com"}), "odysee.com")
        self.assertEqual(downloader.site_name({}), "site")


class RangeSliderMath(unittest.TestCase):
    """As contas da barra do excerto (posição <-> tempo e o arrastar)."""

    def test_posicao_e_tempo(self):
        from app import range_slider as rs
        self.assertEqual(rs.value_to_x(60, 240, left=10, width=400), 110)
        self.assertEqual(rs.x_to_value(110, 240, left=10, width=400), 60)
        self.assertEqual(rs.x_to_value(-50, 240, left=10, width=400), 0)     # antes do início
        self.assertEqual(rs.x_to_value(9999, 240, left=10, width=400), 240)  # depois do fim

    def test_arrastar(self):
        from app import range_slider as rs
        self.assertEqual(rs.drag_range("start", 50, 0, 100, 200), (50, 100))
        self.assertEqual(rs.drag_range("start", 150, 0, 100, 200), (99, 100))  # não passa o fim
        self.assertEqual(rs.drag_range("end", 10, 20, 100, 200), (20, 21))     # nem o início
        self.assertEqual(rs.drag_range("move", 80, 20, 50, 200, offset=10), (70, 100))
        self.assertEqual(rs.drag_range("move", 195, 20, 50, 200, offset=0), (170, 200))  # fica dentro


class Updater(unittest.TestCase):
    """Instalação de versões novas (sem internet nem trocas a sério)."""

    def test_script_com_os_caminhos_e_a_reposicao(self):
        from app import updater
        script = updater.build_script(1234, r"C:\Apps\O'Neil\VideoMusicDownloader",
                                      r"C:\Apps\O'Neil\VideoMusicDownloader.novo\VideoMusicDownloader",
                                      "1.4.0", log_file=r"C:\log.txt")
        self.assertIn("$pidApp = 1234", script)
        self.assertIn(r"$app = 'C:\Apps\O''Neil\VideoMusicDownloader'", script)  # plica duplicada
        self.assertIn(r"$old = 'C:\Apps\O''Neil\VideoMusicDownloader.antigo'", script)
        self.assertIn("Falhou, a repor a versao antiga", script)
        self.assertIn("Wait-Process -Id $pidApp", script)

    def test_impressao_digital_errada_nao_instala(self):
        from app import updater

        def fake_download(url, dest, on_progress, cancelled, user_agent):
            with open(dest, "wb") as f:
                f.write(b"conteudo falso")

        release = {"zip_url": "https://z/app.zip", "sha256": "0" * 64}
        with mock.patch.object(updater, "download", fake_download), \
             mock.patch.object(updater, "extract") as extract:
            with self.assertRaises(updater.UpdateError):
                updater.prepare(release, None, lambda: False, "teste")
        extract.assert_not_called()

    def test_extrai_e_encontra_a_app(self):
        import zipfile
        from app import updater
        folder = tempfile.mkdtemp()
        zip_path = os.path.join(folder, "app.zip")
        with zipfile.ZipFile(zip_path, "w") as z:
            z.writestr("VideoMusicDownloader/VideoMusicDownloader.exe", "exe")
            z.writestr("VideoMusicDownloader/_internal/base.dll", "dll")
        found = updater.extract(zip_path, os.path.join(folder, "destino"))
        self.assertTrue(os.path.isfile(os.path.join(found, "VideoMusicDownloader.exe")))
        with zipfile.ZipFile(zip_path, "w") as z:
            z.writestr("outra_coisa.txt", "x")
        with self.assertRaises(updater.UpdateError):
            updater.extract(zip_path, os.path.join(folder, "destino2"))

    def test_a_partir_do_codigo_nao_se_instala_sozinha(self):
        from app import updater
        self.assertFalse(updater.can_self_update())  # nos testes não é o .exe


class History(unittest.TestCase):
    """Histórico em historico.json (numa pasta temporária, nunca a real)."""

    def setUp(self):
        from app import history
        self.history = history
        patcher = mock.patch.dict(os.environ, {"APPDATA": tempfile.mkdtemp()})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_acrescenta_no_inicio_e_limpa(self):
        self.history.add("A", "https://youtu.be/a", "C:/a.mp4")
        self.history.add("B", "https://youtu.be/b", "C:/b.mp4")
        self.assertEqual([e["title"] for e in self.history.load()], ["B", "A"])
        self.history.clear()
        self.assertEqual(self.history.load(), [])

    def test_limite_de_entradas(self):
        with mock.patch.object(self.history, "MAX_ENTRIES", 3):
            for n in range(5):
                self.history.add(str(n), "u", "p")
        self.assertEqual([e["title"] for e in self.history.load()], ["4", "3", "2"])

    def test_ficheiro_estragado(self):
        with open(self.history.history_file(), "w", encoding="utf-8") as f:
            f.write("{ isto não é JSON")
        self.assertEqual(self.history.load(), [])
        with open(self.history.history_file(), "w", encoding="utf-8") as f:
            f.write('[{"title": "sem os outros campos"}, 5]')
        self.assertEqual(self.history.load(), [])


class AutoPaste(unittest.TestCase):
    def test_links_do_youtube_no_texto(self):
        from app.gui import youtube_links
        text = ("vê isto https://www.youtube.com/watch?v=abc123&list=X e também\n"
                "https://youtu.be/xyz https://music.youtube.com/watch?v=m1 "
                "https://exemplo.pt/video https://youtu.be/xyz")
        self.assertEqual(youtube_links(text), ["https://www.youtube.com/watch?v=abc123&list=X",
                                               "https://youtu.be/xyz",
                                               "https://music.youtube.com/watch?v=m1"])
        self.assertEqual(youtube_links("só texto"), [])
        self.assertEqual(youtube_links(None), [])


class UpdateYtdlp(unittest.TestCase):
    """Botão "Atualizar yt-dlp" (sem internet: o PyPI e o pip são falsos)."""

    def run_update(self, current, latest, pip_output="Successfully installed yt-dlp"):
        pip = mock.Mock(return_value=mock.Mock(returncode=0, stdout=pip_output, stderr=""))
        with mock.patch.object(downloader, "_installed_now", None), \
             mock.patch.object(downloader, "ytdlp_version", return_value=current), \
             mock.patch.object(downloader, "latest_ytdlp_version", return_value=latest), \
             mock.patch.object(downloader.subprocess, "run", pip):
            ok, message = downloader.update_ytdlp()
        return ok, message, pip

    def test_versoes_comparadas_como_numeros(self):
        self.assertEqual(downloader._version_tuple("2026.12.06"), downloader._version_tuple("2026.12.6"))
        self.assertGreater(downloader._version_tuple("2026.12.10"), downloader._version_tuple("2026.12.9"))

    def test_ja_tem_a_mais_recente(self):
        ok, message, pip = self.run_update("2026.12.06", "2026.12.6")
        self.assertTrue(ok)
        self.assertIn("Já tens a versão mais recente do yt-dlp (2026.12.06)", message)
        pip.assert_not_called()  # não descarrega nada

    def test_versao_nova(self):
        ok, message, pip = self.run_update("2026.12.06", "2026.12.20")
        pip.assert_called_once()
        self.assertIn("atualizado de 2026.12.06 para 2026.12.20", message)

    def test_pypi_sem_resposta_usa_o_pip(self):
        ok, message, pip = self.run_update("2026.12.06", None, pip_output="Requirement already satisfied")
        pip.assert_called_once()
        self.assertIn("Já tens a versão mais recente", message)


class NewAppRelease(unittest.TestCase):
    """Aviso de versão nova da app (o GitHub é falso: nada vai à internet)."""

    def check(self, current, answer=None, error=None):
        import io
        import json

        def fake_urlopen(request, timeout=None):
            if error:
                raise error
            self.url = request.full_url
            return io.BytesIO(json.dumps(answer).encode())

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            return downloader.newer_app_release(current)

    def test_ha_versao_nova(self):
        page = "https://github.com/x/y/releases/tag/v1.4.0"
        answer = {"tag_name": "v1.4.0", "html_url": page, "assets": [
            {"name": "notas.txt", "browser_download_url": "x", "digest": "sha256:00"},
            {"name": "VideoMusicDownloader-windows.zip", "browser_download_url": "https://z/app.zip",
             "digest": "sha256:ABCDEF"}]}
        self.assertEqual(self.check("1.3.0", answer),
                         {"version": "1.4.0", "page": page, "zip_url": "https://z/app.zip",
                          "sha256": "abcdef"})
        self.assertTrue(self.url.endswith("/releases/latest"))
        # Sem o .zip (ou sem impressão digital): avisa na mesma, mas sem dados para instalar.
        release = self.check("1.3.0", {"tag_name": "v1.4.0", "html_url": page})
        self.assertEqual((release["zip_url"], release["sha256"]), (None, None))

    def test_mesma_versao_ou_mais_antiga(self):
        self.assertIsNone(self.check("1.3.0", {"tag_name": "v1.3.0", "html_url": "u"}))
        self.assertIsNone(self.check("1.3.0", {"tag_name": "v1.2.1", "html_url": "u"}))
        self.assertIsNone(self.check("1.10.0", {"tag_name": "v1.9.0", "html_url": "u"}))

    def test_sem_resposta_ou_resposta_estranha(self):
        self.assertIsNone(self.check("1.3.0", error=OSError("sem internet")))
        self.assertIsNone(self.check("1.3.0", {"message": "Not Found"}))


class InstallTools(unittest.TestCase):
    """Oferta para instalar o ffmpeg e o Deno (nada é instalado nestes testes)."""

    def missing(self, ffmpeg, deno):
        with mock.patch.object(downloader, "has_ffmpeg", return_value=ffmpeg), \
             mock.patch.object(downloader, "has_deno", return_value=deno):
            return downloader.missing_tools()

    def test_lista_o_que_falta(self):
        self.assertEqual(self.missing(True, True), [])
        self.assertEqual(self.missing(False, True), ["ffmpeg"])
        self.assertEqual(self.missing(True, False), ["Deno"])
        self.assertEqual(self.missing(False, False), ["ffmpeg", "Deno"])

    def test_comandos_winget(self):
        self.assertEqual(downloader.install_commands(["ffmpeg", "Deno"]),
                         ["winget install --id Gyan.FFmpeg -e",
                          "winget install --id DenoLand.Deno -e"])

    def test_janela_so_instala_o_que_falta(self):
        with mock.patch.object(downloader.subprocess, "Popen") as popen:
            downloader.open_install_window(["Deno"])
        command = popen.call_args.args[0]
        self.assertTrue(command.startswith("cmd /c "))
        self.assertIn("winget install --id DenoLand.Deno -e", command)
        self.assertNotIn("FFmpeg", command)
        self.assertTrue(command.endswith("pause"))  # a janela espera antes de fechar
        self.assertEqual(popen.call_args.kwargs["creationflags"],
                         subprocess.CREATE_NEW_CONSOLE)


class CheckToolsDialog(unittest.TestCase):
    """O aviso do arranque, com as caixas de mensagem substituídas por falsas."""

    def run_check(self, missing, winget=True, answer=True):
        from app import gui
        fake_app = mock.Mock(TOOL_PROBLEMS=gui.App.TOOL_PROBLEMS)
        with mock.patch.object(downloader, "missing_tools", return_value=missing), \
             mock.patch.object(downloader, "has_winget", return_value=winget), \
             mock.patch.object(downloader, "open_install_window") as install, \
             mock.patch.object(gui, "messagebox") as box:
            box.askyesno.return_value = answer
            gui.App._check_tools(fake_app)
        return box, install

    def test_nada_em_falta_nao_mostra_nada(self):
        box, install = self.run_check([])
        self.assertFalse(box.method_calls)
        install.assert_not_called()

    def test_sim_abre_a_instalacao(self):
        box, install = self.run_check(["ffmpeg", "Deno"], answer=True)
        install.assert_called_once_with(["ffmpeg", "Deno"])
        self.assertIn("instale agora", box.askyesno.call_args.args[1])
        box.showinfo.assert_called_once()  # lembra de reabrir a app

    def test_nao_deixa_como_esta(self):
        box, install = self.run_check(["Deno"], answer=False)
        install.assert_not_called()
        box.showinfo.assert_not_called()

    def test_sem_winget_mostra_os_comandos(self):
        box, install = self.run_check(["ffmpeg"], winget=False)
        install.assert_not_called()
        box.askyesno.assert_not_called()
        self.assertIn("winget install --id Gyan.FFmpeg -e", box.showwarning.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
