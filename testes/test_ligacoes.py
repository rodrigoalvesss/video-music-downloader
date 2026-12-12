"""Confirma que a janela e o autoteste têm todos os métodos que o download usa.

O download chama self.ui.<método>(...). Se a janela não tiver esse método, só se
dá pelo erro a meio de um download real (aconteceu com "file_saved").
"""

import inspect
import re
import unittest

from app import autotest, downloader, gui


def methods_used_by_download():
    source = inspect.getsource(downloader)
    return set(re.findall(r"\bself\.ui\.([a-z_]+)\s*\(", source))


class UiConnections(unittest.TestCase):
    def test_download_usa_metodos(self):
        self.assertIn("file_saved", methods_used_by_download())  # o próprio teste funciona

    def test_janela_tem_todos(self):
        missing = {m for m in methods_used_by_download() if not hasattr(gui._UiBridge, m)}
        self.assertEqual(missing, set(), "faltam na janela (gui._UiBridge)")

    def test_autoteste_tem_todos(self):
        missing = {m for m in methods_used_by_download() if not hasattr(autotest._HeadlessUi, m)}
        self.assertEqual(missing, set(), "faltam no autoteste (_HeadlessUi)")


if __name__ == "__main__":
    unittest.main()
