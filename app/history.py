"""Histórico dos downloads, guardado num ficheiro JSON local.

Fica em %APPDATA%\\VideoMusicDownloader\\historico.json (só no teu PC).
Cada entrada: {"date": "2026-12-12 19:52", "title": ..., "url": ..., "path": ...}.
"""

import json
import os
from datetime import datetime

from app.settings import config_dir

MAX_ENTRIES = 200  # as mais antigas vão saindo


def history_file():
    return os.path.join(config_dir(), "historico.json")


def load():
    """Devolve a lista de entradas, da mais recente para a mais antiga.
    Se o ficheiro não existir ou estiver estragado, devolve uma lista vazia."""
    try:
        with open(history_file(), encoding="utf-8") as f:
            entries = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(entries, list):
        return []
    # Só aceita entradas com os campos esperados (ignora lixo no ficheiro).
    keys = ("date", "title", "url", "path")
    return [e for e in entries
            if isinstance(e, dict) and all(isinstance(e.get(k), str) for k in keys)]


def _save(entries):
    """Grava a lista. Um erro aqui não deve fazer a app falhar."""
    try:
        with open(history_file(), "w", encoding="utf-8") as f:
            json.dump(entries, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def add(title, url, path):
    """Acrescenta um download ao início do histórico."""
    entry = {"date": datetime.now().strftime("%Y-%m-%d %H:%M"),
             "title": title, "url": url, "path": path}
    _save([entry] + load()[:MAX_ENTRIES - 1])


def clear():
    _save([])
