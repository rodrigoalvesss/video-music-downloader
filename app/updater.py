"""Instala uma versão nova da app (vinda das Releases do GitHub) por cima da atual.

Passos (só na app gerada, .exe; a partir do código usa-se o "git pull"):
1. descarrega o .zip da Release para uma pasta temporária;
2. confirma a impressão digital (SHA-256) que o GitHub publica para esse ficheiro;
3. extrai-o para uma pasta ao lado da app ("<pasta>.novo", no mesmo disco);
4. a app fecha-se e um pequeno script do PowerShell troca as pastas: espera que a
   app feche, afasta a antiga ("<pasta>.antigo"), põe a nova no lugar e abre-a.
   Se algo falhar, repõe a antiga e abre-a. Tudo fica escrito em atualizacao.log.

As definições, o histórico e o glossário estão em %APPDATA%: não são tocados.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

from app.settings import app_dir, config_dir

EXE_NAME = "VideoMusicDownloader.exe"
CHUNK = 256 * 1024  # o download é lido aos bocados, para mostrar o progresso
LOG_FILE = os.path.join(config_dir(), "atualizacao.log")


class UpdateError(Exception):
    """Erro com a mensagem já em português, pronta a mostrar."""


def can_self_update():
    """Só a app gerada (.exe) se instala sozinha, e só se puder escrever na pasta
    onde está (em "Program Files", por exemplo, não pode)."""
    if not getattr(sys, "frozen", False):
        return False
    parent = os.path.dirname(app_dir())
    try:
        with tempfile.TemporaryFile(dir=parent):
            pass
        return True
    except OSError:
        return False


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url, dest, on_progress, cancelled, user_agent):
    """Descarrega `url` para `dest`. on_progress(fração, bytes_por_segundo, segundos_em_falta).
    Lança InterruptedError se `cancelled()` ficar True, ou UpdateError se falhar."""
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    try:
        with urllib.request.urlopen(request, timeout=30) as response, open(dest, "wb") as f:
            total = int(response.headers.get("Content-Length") or 0)
            done, start = 0, time.time()
            while True:
                if cancelled():
                    raise InterruptedError()
                block = response.read(CHUNK)
                if not block:
                    break
                f.write(block)
                done += len(block)
                speed = done / max(time.time() - start, 0.001)
                eta = (total - done) / speed if total and speed else None
                on_progress(done / total if total else None, speed, eta)
    except OSError as e:
        raise UpdateError(f"O download da versão nova falhou: {e}")


def extract(zip_path, target):
    """Extrai o .zip para `target` e devolve a pasta da app lá dentro (a que tem o .exe).
    Lança UpdateError se o .zip não tiver a app."""
    if os.path.exists(target):
        remove_folder(target)
    try:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(target)  # o zipfile ignora caminhos perigosos ("..", "C:\")
    except (OSError, zipfile.BadZipFile) as e:
        raise UpdateError(f"Não foi possível extrair a versão nova: {e}")
    # O .zip tem uma pasta "VideoMusicDownloader" com a app lá dentro.
    for folder in (target, *[os.path.join(target, n) for n in os.listdir(target)]):
        if os.path.isfile(os.path.join(folder, EXE_NAME)):
            return folder
    raise UpdateError("O ficheiro descarregado não tem a app lá dentro.")


def remove_folder(folder):
    """Apaga uma pasta, mesmo com ficheiros só de leitura (o OneDrive põe alguns assim)."""
    def make_writable(func, path, _exc):
        os.chmod(path, 0o600)
        func(path)
    shutil.rmtree(folder, onexc=make_writable)


def _ps(text):
    """Texto entre plicas para o PowerShell (uma plica escreve-se duas vezes)."""
    return "'" + str(text).replace("'", "''") + "'"


def build_script(app_pid, app_folder, new_folder, version, log_file=LOG_FILE):
    """O script do PowerShell que troca as pastas depois de a app fechar."""
    old_folder = app_folder + ".antigo"
    return f"""# Gerado pela app Video & Music Downloader para instalar a versão {version}.
$pidApp = {int(app_pid)}
$app = {_ps(app_folder)}
$new = {_ps(new_folder)}
$box = {_ps(app_folder + ".novo")}
$old = {_ps(old_folder)}
$exe = {_ps(EXE_NAME)}
$log = {_ps(log_file)}

function Write-Log($text) {{
    Add-Content -Path $log -Encoding UTF8 -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $text)
}}
# Tenta várias vezes: o OneDrive ou o antivírus podem estar a usar algum ficheiro.
function Retry([scriptblock]$action) {{
    for ($i = 0; $i -lt 20; $i++) {{
        try {{ & $action; return }} catch {{ Start-Sleep -Milliseconds 500 }}
    }}
    & $action
}}

Write-Log 'Inicio da instalacao da versao {version}'
Wait-Process -Id $pidApp -Timeout 60 -ErrorAction SilentlyContinue

# 1. Afasta a versao antiga (se falhar, nada mudou: volta a abrir a antiga).
try {{
    if (Test-Path -LiteralPath $old) {{ Retry {{ Remove-Item -LiteralPath $old -Recurse -Force -ErrorAction Stop }} }}
    Retry {{ Rename-Item -LiteralPath $app -NewName (Split-Path $old -Leaf) -ErrorAction Stop }}
}} catch {{
    Write-Log ('Nao foi possivel afastar a versao antiga: ' + $_)
    Start-Process -FilePath (Join-Path $app $exe)
    exit 1
}}

# 2. Poe a versao nova no lugar e abre-a (se falhar, repoe a antiga).
try {{
    Retry {{ Move-Item -LiteralPath $new -Destination $app -ErrorAction Stop }}
    if (-not (Test-Path -LiteralPath (Join-Path $app $exe))) {{ throw 'a app nova nao ficou no lugar' }}
    Start-Process -FilePath (Join-Path $app $exe)
    Write-Log 'Versao {version} instalada.'
}} catch {{
    Write-Log ('Falhou, a repor a versao antiga: ' + $_)
    if (Test-Path -LiteralPath $app) {{ Remove-Item -LiteralPath $app -Recurse -Force -ErrorAction SilentlyContinue }}
    Rename-Item -LiteralPath $old -NewName (Split-Path $app -Leaf)
    Start-Process -FilePath (Join-Path $app $exe)
    if (Test-Path -LiteralPath $box) {{ Remove-Item -LiteralPath $box -Recurse -Force -ErrorAction SilentlyContinue }}
    exit 1
}}

# 3. Apaga a versao antiga e a pasta onde a nova foi extraida (se nao der agora,
#    nao faz mal: na proxima atualizacao sao apagadas antes de comecar).
try {{ Retry {{ Remove-Item -LiteralPath $old -Recurse -Force -ErrorAction Stop }} }}
catch {{ Write-Log ('Nao foi possivel apagar a versao antiga: ' + $_) }}
if (Test-Path -LiteralPath $box) {{ Remove-Item -LiteralPath $box -Recurse -Force -ErrorAction SilentlyContinue }}
# 4. Por fim, apaga a pasta temporaria deste script (se falhou antes, fica, para se ver o que aconteceu).
Remove-Item -LiteralPath (Split-Path $PSCommandPath) -Recurse -Force -ErrorAction SilentlyContinue
"""


def launch_script(script_text):
    """Grava o script numa pasta temporária e corre-o escondido, sem esperar por ele.
    (-ExecutionPolicy Bypass só vale para este script; não muda nada no Windows.)"""
    path = os.path.join(tempfile.mkdtemp(prefix="vmd_atualizar_"), "instalar.ps1")
    with open(path, "w", encoding="utf-8-sig") as f:  # com BOM: o PowerShell 5 lê os acentos
        f.write(script_text)
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                      "-WindowStyle", "Hidden", "-File", path],
                     creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
                     close_fds=True)
    return path


def prepare(release, on_progress, cancelled, user_agent):
    """Descarrega, confirma e extrai a versão nova. Devolve a pasta extraída, pronta
    para o script. Lança UpdateError (ou InterruptedError se for cancelado)."""
    if not release.get("zip_url") or not release.get("sha256"):
        raise UpdateError("A Release não tem o ficheiro da app ou a impressão digital.")
    zip_path = os.path.join(tempfile.mkdtemp(prefix="vmd_versao_"), "app.zip")
    try:
        download(release["zip_url"], zip_path, on_progress, cancelled, user_agent)
        if sha256_of(zip_path) != release["sha256"].lower():
            raise UpdateError("O ficheiro descarregado não é igual ao publicado no GitHub "
                              "(impressão digital diferente). Não foi instalado nada.")
        return extract(zip_path, app_dir() + ".novo")
    finally:
        shutil.rmtree(os.path.dirname(zip_path), ignore_errors=True)
