"""Escolha da faixa de legendas e criação do texto limpo."""

import os
import tempfile
import unittest

from app import transcript

TRANSLATION = [{"url": "https://x/api/timedtext?lang=en&tlang=pt", "name": "Portuguese"}]
ORIGINAL = [{"url": "https://x/api/timedtext?lang=en", "name": "English"}]


class ChooseTrack(unittest.TestCase):
    def test_manual_prefere_pt_pt(self):
        info = {"subtitles": {"pt-BR": [{}], "pt-PT": [{}], "en": [{}]}}
        self.assertEqual(transcript.choose_track(info, "pt")["key"], "pt-PT")

    def test_automatica_no_idioma_original(self):
        info = {"automatic_captions": {"pt-orig": ORIGINAL, "en": TRANSLATION}}
        track = transcript.choose_track(info, "pt")
        self.assertEqual(track["key"], "pt-orig")
        self.assertTrue(track["auto"])

    def test_traducao_como_ultimo_recurso(self):
        info = {"automatic_captions": {"en-orig": ORIGINAL, "pt-PT": TRANSLATION}}
        track = transcript.choose_track(info, "pt")
        self.assertEqual(track["key"], "pt-PT")
        self.assertIn("tradução", track["label"])

    def test_live_chat_nao_conta(self):
        # O chat das estreias aparece como "legenda" live_chat (ex.: vídeos de música).
        info = {"subtitles": {"live_chat": [{}]}, "automatic_captions": {}}
        self.assertIsNone(transcript.choose_track(info, "pt"))
        self.assertEqual(transcript.available_languages(info), [])


class AutoLanguage(unittest.TestCase):
    def test_usa_idioma_do_video_e_nao_traduz(self):
        # Como o vídeo bhfZ-GUJEI4: inglês, só legendas automáticas, 155 traduções.
        info = {"language": "en", "automatic_captions": {
            "en-orig": ORIGINAL, "en": ORIGINAL, "pt-PT": TRANSLATION}}
        track = transcript.choose_track(info, transcript.AUTO)
        self.assertTrue(track["key"].startswith("en"))
        self.assertNotIn("tradução", track["label"])

    def test_manuais_primeiro(self):
        info = {"language": "pt-PT", "subtitles": {"pt-PT": [{}]},
                "automatic_captions": {"pt-orig": ORIGINAL}}
        self.assertEqual(transcript.choose_track(info, transcript.AUTO)["key"], "pt-PT")

    def test_sem_idioma_indicado_usa_orig(self):
        info = {"automatic_captions": {"fr-orig": ORIGINAL, "en": TRANSLATION}}
        self.assertEqual(transcript.video_language(info), "fr")
        self.assertEqual(transcript.choose_track(info, transcript.AUTO)["key"], "fr-orig")

    def test_idioma_detetado_sem_legendas_usa_outro(self):
        info = {"language": "pt", "subtitles": {"en": [{}]}}
        self.assertEqual(transcript.choose_track(info, transcript.AUTO)["key"], "en")

    def test_sem_legendas(self):
        info = {"language": "en", "subtitles": {"live_chat": [{}]}}
        self.assertIsNone(transcript.choose_track(info, transcript.AUTO))


class SubtitlesToText(unittest.TestCase):
    def test_tira_tempos_etiquetas_e_repeticoes(self):
        vtt = ("WEBVTT\nKind: captions\n\n00:00:01.000 --> 00:00:02.000\n<c>olá</c> mundo\n\n"
               "00:00:02.000 --> 00:00:03.000\nolá mundo\n\n00:00:03.000 --> 00:00:04.000\nadeus\n")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.vtt")
            with open(path, "w", encoding="utf-8") as f:
                f.write(vtt)
            self.assertEqual(transcript.subtitles_to_text(path), "olá mundo adeus")


if __name__ == "__main__":
    unittest.main()
