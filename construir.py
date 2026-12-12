"""Gera a app com um só comando:   python construir.py

1. Corre os testes automáticos (se algum falhar, para aqui).
2. Gera a pasta dist\\VideoMusicDownloader\\ com o PyInstaller; a app abre-se
   com o VideoMusicDownloader.exe que está lá dentro (faz um atalho para ele).
3. Apaga os ficheiros temporários (pasta build e o .spec).

Formato em pasta (e não num só .exe): o .exe único descompactava-se todo de cada
vez que abria, e com o Whisper o arranque passava para ~3 s.
"""

import os
import shutil
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "VideoMusicDownloader"
APP_FOLDER = os.path.join(HERE, "dist", NAME)
EXE = os.path.join(APP_FOLDER, NAME + ".exe")
# Versões antigas da app (nome e formato antigos), apagadas depois de gerar a nova.
OLD_BUILDS = [os.path.join(HERE, "dist", "Descarregador de Videos"),
              os.path.join(HERE, "dist", "Descarregador de Videos.exe")]


def run(cmd):
    print(">", " ".join(cmd))
    return subprocess.run(cmd, cwd=HERE).returncode == 0


def app_is_running():
    """True se a app está aberta (procura o .exe na lista de programas do Windows).
    Os ficheiros de uma app aberta não podem ser apagados nem substituídos."""
    # /FO CSV: em tabela, o tasklist corta os nomes compridos.
    result = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {NAME}.exe", "/NH", "/FO", "CSV"],
                            capture_output=True, text=True, errors="replace")
    return f"{NAME}.exe".lower() in result.stdout.lower()


def remove_folder(folder):
    """Apaga uma pasta (a app antiga ou a build). O OneDrive às vezes marca pastas como
    "só de leitura", e aí o Windows recusa apagá-las: tira essa marca e tenta outra vez."""
    def clear_readonly(func, path, _error):
        os.chmod(path, stat.S_IWRITE)
        func(path)
    if os.path.exists(folder):
        shutil.rmtree(folder, onexc=clear_readonly)


def folder_size_mb(folder):
    return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(folder) for f in fs) / 1e6


def main():
    if not os.path.exists(os.path.join(HERE, "recursos", "icon.ico")):
        run([sys.executable, os.path.join("ferramentas", "criar_icone.py")])

    print("\n1) Testes")
    if not run([sys.executable, "-m", "unittest", "discover", "-s", "testes", "-t", "."]):
        sys.exit("Há testes a falhar: a app não foi gerada.")

    if app_is_running():
        sys.exit(f"Fecha a app ({NAME}) e volta a correr este comando.")

    print("\n2) PyInstaller")
    remove_folder(APP_FOLDER)
    ok = run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed",
              "--name", NAME,
              "--icon", os.path.join("recursos", "icon.ico"),
              "--add-data", "recursos" + os.pathsep + "recursos",   # ícone e tema
              "--collect-all", "customtkinter",
              "--collect-all", "yt_dlp_ejs",
              "--collect-all", "faster_whisper",   # transcrição no PC (inclui o filtro de voz)
              "--collect-all", "ctranslate2",
              "--log-level", "WARN",
              "main.py"])

    print("\n3) Limpeza")
    try:
        remove_folder(os.path.join(HERE, "build"))
    except OSError as e:
        print(f"Aviso: não consegui apagar a pasta build ({e}). Podes apagá-la à mão.")
    spec = os.path.join(HERE, NAME + ".spec")
    if os.path.exists(spec):
        os.remove(spec)
    for root, dirs, _files in os.walk(HERE):
        if "__pycache__" in dirs:
            shutil.rmtree(os.path.join(root, "__pycache__"), ignore_errors=True)

    if not ok:
        sys.exit("O PyInstaller falhou (vê as mensagens acima).")
    for old in OLD_BUILDS:  # para não haver duas versões da app
        try:
            if os.path.isdir(old):
                remove_folder(old)
            elif os.path.exists(old):
                os.remove(old)
            else:
                continue
            print(f"Apagada a versão antiga: {old}")
        except OSError:
            print(f"Aviso: não consegui apagar a versão antiga (está aberta?): {old}")
    print(f"\nPronto: {EXE}\n(pasta com {folder_size_mb(APP_FOLDER):.0f} MB)")


if __name__ == "__main__":
    main()
