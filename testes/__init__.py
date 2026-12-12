"""Testes automáticos (sem internet). Correr na pasta do projeto:

    python -m unittest discover -s testes -t .

Os testes usam uma pasta temporária em vez de %APPDATA%, para nunca mexerem
nas tuas definições verdadeiras.
"""

import os
import tempfile

# Tem de acontecer ANTES de importar qualquer módulo da app.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="testes_descarregador_")
