"""Definições (settings.json), tema (theme.json) e mensagens de erro."""

import json
import os
import tempfile
import unittest
import unittest.mock

from customtkinter import ThemeManager

from app import downloader, settings, style


class Settings(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.old_file = settings.SETTINGS_FILE
        settings.SETTINGS_FILE = os.path.join(self.folder, "settings.json")

    def tearDown(self):
        settings.SETTINGS_FILE = self.old_file

    def write(self, text):
        with open(settings.SETTINGS_FILE, "w", encoding="utf-8") as f:
            f.write(text)

    def test_ficheiro_antigo_completa_com_valores_por_defeito(self):
        self.write(json.dumps({"quality": "720p", "dark_mode": False}))
        s = settings.load_settings()
        self.assertEqual(s["quality"], "720p")
        self.assertFalse(s["more_options"])           # chave nova, vem dos valores por defeito

    def test_ficheiro_estragado_e_chaves_desconhecidas(self):
        self.write("{ isto não é json")
        self.assertEqual(settings.load_settings(), settings.DEFAULTS)
        self.write(json.dumps({"lixo": 1}))
        self.assertNotIn("lixo", settings.load_settings())

    def test_gravar_e_ler(self):
        s = dict(settings.DEFAULTS, language="en", playlist=True)
        settings.save_settings(s)
        self.assertEqual(settings.load_settings(), s)

    def test_recursos_existem(self):
        self.assertTrue(os.path.exists(settings.resource_path("icon.ico")))
        self.assertTrue(os.path.exists(settings.resource_path("theme.json")))


class RenamedConfigFolder(unittest.TestCase):
    def test_copia_as_definicoes_do_nome_antigo(self):
        base = tempfile.mkdtemp()
        old = os.path.join(base, settings.OLD_CONFIG_FOLDER)
        os.makedirs(old)
        with open(os.path.join(old, "settings.json"), "w", encoding="utf-8") as f:
            f.write('{"language": "pt"}')
        with unittest.mock.patch.dict(os.environ, {"APPDATA": base}):
            path = settings.config_dir()
        self.assertEqual(os.path.basename(path), settings.CONFIG_FOLDER)
        self.assertTrue(os.path.exists(os.path.join(path, "settings.json")))
        self.assertTrue(os.path.exists(os.path.join(old, "settings.json")))  # a antiga fica


class Theme(unittest.TestCase):
    def setUp(self):
        self.old_user_theme = style.USER_THEME
        style.USER_THEME = os.path.join(tempfile.mkdtemp(), "theme.json")

    def tearDown(self):
        style.USER_THEME = self.old_user_theme

    def test_primeira_vez_copia_o_tema(self):
        style.load()
        self.assertTrue(os.path.exists(style.USER_THEME))

    def test_cor_editada_e_chaves_em_falta(self):
        with open(style.USER_THEME, "w") as f:
            json.dump({"PrimaryButton": {"fg_color": ["#AA0000", "#AA0000"]}}, f)
        style.load()
        self.assertEqual(ThemeManager.theme["PrimaryButton"]["fg_color"], ["#AA0000", "#AA0000"])
        self.assertEqual(ThemeManager.theme["PrimaryButton"]["height"], 46)  # veio do original

    def test_json_com_erro_usa_o_original(self):
        with open(style.USER_THEME, "w") as f:
            f.write("{ estragado")
        style.load()
        self.assertEqual(ThemeManager.theme["PrimaryButton"]["fg_color"], ["#336A8F", "#3373A3"])


class ErrorMessages(unittest.TestCase):
    def test_traducoes(self):
        t = downloader.translate_error
        self.assertIn("demasiados pedidos", t(Exception("HTTP Error 429: Too Many Requests")))
        self.assertIn("privado", t(Exception("ERROR: [youtube] abc: Private video")))
        self.assertIn("Gyan.FFmpeg", t(Exception("ffmpeg not found")))
        self.assertTrue(t(Exception("ERROR: [youtube] abc: coisa nova")).startswith("Erro inesperado"))


if __name__ == "__main__":
    unittest.main()
