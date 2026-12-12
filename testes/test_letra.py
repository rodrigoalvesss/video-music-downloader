"""Extra "Letra da música": deteção da música e ficheiros de saída (sem internet)."""

import unittest

from app import lyrics


class DetectSong(unittest.TestCase):
    def test_titulo_artista_musica(self):
        info = {"title": "ProfJam - SOZINHO", "uploader": "ProfJam6"}
        self.assertEqual(lyrics.detect_song(info), ("ProfJam", "SOZINHO", "título"))

    def test_tira_ruido_do_titulo(self):
        info = {"title": "Imagine Dragons - Sharks (Official Music Video)"}
        self.assertEqual(lyrics.detect_song(info)[:2], ("Imagine Dragons", "Sharks"))

    def test_metadados_tem_prioridade(self):
        info = {"title": "qualquer coisa", "artist": "Ana Moura", "track": "Desfado"}
        self.assertEqual(lyrics.detect_song(info), ("Ana Moura", "Desfado", "metadados"))

    def test_descricao_sem_letra(self):
        desc = "SOZINHO\nÚltimo single antes do álbum\nLetra & Voz: ProfJam\nMix: Fulano"
        self.assertIsNone(lyrics.find_lyrics_in_description(desc)[0])


class LyricsPath(unittest.TestCase):
    def test_sincronizada_vai_para_lrc(self):
        text = "[00:01.00] linha um\n[00:02.50] linha dois"
        self.assertEqual(lyrics.lyrics_path(r"C:\Música\a.b\Canção.mp3", text),
                         r"C:\Música\a.b\Canção.lrc")

    def test_simples_vai_para_letra_txt(self):
        self.assertEqual(lyrics.lyrics_path(r"C:\x\Canção.mp4", "linha um\nlinha dois"),
                         r"C:\x\Canção.letra.txt")

    def test_lrc_para_srt(self):
        lrc = "[ar:ProfJam]\n[00:01.50] linha um\n[00:03.00] linha dois\n[00:20.00]\n[01:02.25] fim"
        self.assertEqual(lyrics.lrc_to_srt(lrc),
                         "1\n00:00:01,500 --> 00:00:03,000\nlinha um\n\n"
                         "2\n00:00:03,000 --> 00:00:11,000\nlinha dois\n\n"   # pausa: no máximo 8 s
                         "3\n00:01:02,250 --> 00:01:10,250\nfim\n")

    def test_video_grava_tambem_srt(self):
        import os
        import tempfile
        folder = tempfile.mkdtemp()
        video = os.path.join(folder, "Slow J - Fogo.mp4")
        lyrics.save_lyrics(video, "[00:01.00] a\n[00:02.00] b")
        self.assertTrue(os.path.exists(os.path.join(folder, "Slow J - Fogo.lrc")))
        self.assertTrue(os.path.exists(os.path.join(folder, "Slow J - Fogo.srt")))
        lyrics.save_lyrics(os.path.join(folder, "x.mp3"), "[00:01.00] a\n[00:02.00] b")
        self.assertFalse(os.path.exists(os.path.join(folder, "x.srt")))  # MP3: só .lrc

    def test_limpa_letra_colada(self):
        copied = ("57 Contributors\nTranslations\nEnglish\nSOZINHO Lyrics\n[Intro]\n"
                  "Ainda 'tás comigo?\nYou might also like\n[Refrão]\nSozinho, sozinho\n"
                  "See ProfJam Live\nGet tickets as low as $45\nÚltima linha42Embed")
        text, removed = lyrics.clean_pasted_lyrics(copied)
        self.assertEqual(text, "[Intro]\nAinda 'tás comigo?\n[Refrão]\nSozinho, sozinho\n"
                               "Última linha")
        self.assertEqual(removed, 7)

    def test_letra_colada_sem_lixo_fica_igual(self):
        text = "linha um\nlinha dois\n\nlinha três"
        self.assertEqual(lyrics.clean_pasted_lyrics(text), (text, 0))

    def test_genius_endereco_de_pesquisa(self):
        self.assertEqual(lyrics.genius_search_url("ProfJam", "SOZINHO"),
                         "https://genius.com/search?q=ProfJam+SOZINHO")


# Página de exemplo com a mesma estrutura da do Genius (letra inventada).
GENIUS_PAGE = """<html><body><div class="Header">Cabeçalho da página</div>
<div data-lyrics-container="true" class="Lyrics__Container">
  <div data-exclude-from-selection="true"><button><span>12 Contributors</span></button>
    <h2>Canção Teste Lyrics</h2></div>
  [Verso 1]<br>Primeira linha &amp; companhia<br><a href="/x"><span>Linha com anotação</span></a><br>
  <br>[Refrão]<br>Lá-lá-lá<img src="x.png"></div>
<div class="Publicidade">You might also like</div>
<div data-lyrics-container="true">Última linha<br>Fim</div></body></html>"""

GENIUS_SEARCH = {"response": {"sections": [
    {"type": "top_hit", "hits": []},
    {"type": "song", "hits": [
        {"result": {"title": "Outra Canção", "artist_names": "Artista Teste",
                    "primary_artist": {"name": "Artista Teste"}, "url": "https://genius.com/errada"}},
        {"result": {"title": "Canção Teste (Remix)", "artist_names": "Artista Teste & Amigo",
                    "primary_artist": {"name": "Artista Teste"}, "url": "https://genius.com/certa"}},
    ]}]}}


class Genius(unittest.TestCase):
    def test_tira_so_a_letra_da_pagina(self):
        self.assertEqual(lyrics.lyrics_from_genius_page(GENIUS_PAGE),
                         "[Verso 1]\nPrimeira linha & companhia\nLinha com anotação\n\n"
                         "[Refrão]\nLá-lá-lá\nÚltima linha\nFim")

    def test_nomes_iguais_com_apostrofos_diferentes(self):
        # Caso real: o vídeo diz "I'M SORRY" e o Genius "I’M SORRY".
        self.assertTrue(lyrics._same_name("I'M SORRY", "I’M SORRY"))
        self.assertTrue(lyrics._same_name("Canção", "cancao (Remix)"))
        self.assertFalse(lyrics._same_name("Fogo", "Água"))

    def test_pagina_sem_letra(self):
        self.assertEqual(lyrics.lyrics_from_genius_page("<html><p>Nada</p></html>"), "")

    def test_escolhe_o_resultado_certo(self):
        import json
        from unittest import mock
        pages = {"https://genius.com/certa": GENIUS_PAGE}

        def fake_get(url):
            return pages.get(url) or json.dumps(GENIUS_SEARCH)

        with mock.patch.object(lyrics, "_genius_get", fake_get):
            found = lyrics.search_genius("artista teste", "cancao teste")
            self.assertEqual(found["url"], "https://genius.com/certa")
            self.assertTrue(found["text"].startswith("[Verso 1]"))
            self.assertIsNone(lyrics.search_genius("Outro Artista", "Canção Teste"))


if __name__ == "__main__":
    unittest.main()
