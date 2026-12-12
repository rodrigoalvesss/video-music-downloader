"""Ponto de entrada da app: python main.py   (ou: python main.py --autoteste)"""

import os
import sys

from app.settings import config_dir, migrate_old_files

# Move as definições antigas (que ficavam ao lado do .exe) para %APPDATA%.
migrate_old_files()

# Se o botão "Atualizar yt-dlp" instalou uma versão nova, usa-a em vez da que
# vem dentro do .exe. Tem de ser feito ANTES de importar qualquer módulo que
# use o yt_dlp.
_updated = os.path.join(config_dir(), "yt_dlp_atualizado")
if os.path.isdir(_updated):
    sys.path.insert(0, _updated)

if __name__ == "__main__":
    if "--autoteste" in sys.argv:
        from app.autotest import run_autotest  # noqa: E402
        sys.exit(run_autotest())

    from app.gui import App  # noqa: E402  (import depois de ajustar o sys.path)
    App().mainloop()
