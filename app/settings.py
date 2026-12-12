"""Leitura e gravação das definições da app num ficheiro JSON local.

Os ficheiros de configuração ficam em %APPDATA%\\VideoMusicDownloader, para o .exe
poder mudar de sítio sem perder nada (e para não irem para o OneDrive).
"""

import json
import os
import shutil
import sys

# Valores usados na primeira vez (ou se o ficheiro estiver estragado).
DEFAULTS = {
    "folder": os.path.join(os.path.expanduser("~"), "Videos"),
    "quality": "Melhor disponível",
    "transcript": False,       # caixa "Descarregar transcrição"
    "only_transcript": False,  # modo "Só transcrição"
    "music": False,            # modo "Música (MP3)"
    "language": "auto",        # idioma das legendas ("auto" = o idioma falado no vídeo)
    "dark_mode": True,
    # Extras (desligados por defeito). A letra das músicas e a transcrição no PC
    # são automáticas, por isso não têm definição.
    "extra_review": False,     # botão "Rever transcrição…"
    "extra_embed": False,      # pôr a transcrição e a letra dentro do MP4
    "auto_paste": True,        # colar sozinho os links do YouTube copiados
    "playlist": False,         # links de playlist: False = só o vídeo, True = playlist inteira
    "more_options": False,     # secção "Mais opções" aberta?
}


PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pasta do main.py


def app_dir():
    """Pasta onde a app está: ao lado do .exe, ou a pasta do projeto."""
    if getattr(sys, "frozen", False):  # a correr como .exe (PyInstaller)
        return os.path.dirname(sys.executable)
    return PROJECT_DIR


APP_NAME = "Video & Music Downloader"   # nome que se vê (janela, README)
APP_VERSION = "1.3.1"                    # mudar a cada Release nova no GitHub
GITHUB_REPO = "rodrigoalvesss/video-music-downloader"


def running_version():
    """Versão em uso. A variável de ambiente VMD_VERSAO só serve para testar a
    instalação de versões novas: faz a app fingir que é uma versão antiga."""
    return os.environ.get("VMD_VERSAO") or APP_VERSION
CONFIG_FOLDER = "VideoMusicDownloader"   # pasta em %APPDATA%
OLD_CONFIG_FOLDER = "DescarregadorVideos"  # nome antigo da app


def config_dir():
    """Pasta das definições: %APPDATA%\\VideoMusicDownloader (criada se não existir).
    Da primeira vez, copia as definições da pasta do nome antigo da app (que fica
    intacta, como cópia de segurança)."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, CONFIG_FOLDER)
    old = os.path.join(base, OLD_CONFIG_FOLDER)
    if not os.path.isdir(path) and os.path.isdir(old):
        try:
            shutil.copytree(old, path)
        except OSError:
            pass  # sem permissões: começa com valores por defeito
    os.makedirs(path, exist_ok=True)
    return path


def resource_path(name):
    """Caminho de um ficheiro da pasta "recursos" (no .exe, vai lá dentro)."""
    base = getattr(sys, "_MEIPASS", PROJECT_DIR)
    return os.path.join(base, "recursos", name)


def _set_sharp_icon(window, icon):
    """O Tk amplia a imagem mais pequena do .ico e o ícone fica desfocado na barra
    de tarefas. Aqui pede-se ao Windows a imagem do tamanho exato para o ecrã
    (ex.: 64 px na barra e 32 px no título, com o ecrã a 200%)."""
    import ctypes
    user32 = ctypes.windll.user32
    user32.LoadImageW.restype = ctypes.c_void_p
    user32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
    hwnd = user32.GetAncestor(window.winfo_id(), 2)       # 2 = GA_ROOT (a janela "a sério")
    dpi = user32.GetDpiForWindow(hwnd) or 96
    for kind, base_size in ((1, 32), (0, 16)):            # 1 = ícone grande, 0 = pequeno
        size = base_size * dpi // 96
        handle = user32.LoadImageW(None, icon, 1, size, size, 0x10)  # 1 = IMAGE_ICON, 0x10 = do ficheiro
        if handle:
            user32.SendMessageW(hwnd, 0x0080, kind, handle)  # 0x80 = WM_SETICON


def set_window_icon(window):
    """Põe o ícone da app numa janela. As janelas secundárias do CustomTkinter
    repõem o ícone delas ao fim de ~200 ms, por isso aplica-se outra vez depois."""
    icon = resource_path("icon.ico")
    if not os.path.exists(icon):
        return

    def apply():
        try:
            window.iconbitmap(icon)
            _set_sharp_icon(window, icon)
        except Exception:
            pass  # sem ícone (ou fora do Windows) não é grave

    apply()
    window.after(300, apply)


def flash_taskbar(window):
    """Faz piscar o ícone na barra de tarefas se a janela não estiver à frente
    (pisca até o utilizador voltar à app)."""
    try:
        import ctypes
        from ctypes import wintypes

        class FLASHWINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND),
                        ("dwFlags", wintypes.DWORD), ("uCount", wintypes.UINT),
                        ("dwTimeout", wintypes.DWORD)]

        user32 = ctypes.windll.user32
        hwnd = user32.GetAncestor(window.winfo_id(), 2)  # 2 = GA_ROOT
        if user32.GetForegroundWindow() == hwnd:
            return  # o utilizador já está a olhar para a app
        # 0x3 = piscar o título e o botão da barra; 0xC = até a janela vir para a frente
        info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x3 | 0xC, 0, 0)
        user32.FlashWindowEx(ctypes.byref(info))
    except (AttributeError, OSError):
        pass  # fora do Windows


def bring_to_front(window, master):
    """Abre uma janela secundária à frente. O CTkToplevel às vezes abre atrás da
    janela principal (ou de outros programas) e o utilizador não dá por ela.
    (Não se usa transient(): com a janela principal minimizada, o Windows às vezes
    deixava a secundária escondida.)"""

    def raise_window(tries_left):
        try:
            if master.state() == "iconic":  # janela principal minimizada: mostra-a também
                master.deiconify()
            window.deiconify()
            window.lift()
            window.attributes("-topmost", True)   # por instantes, à frente de tudo
            window.focus_force()
            window.after(400, lambda: window.attributes("-topmost", False))
            # O Windows pode demorar a voltar a mostrar a janela principal; tenta de novo.
            if tries_left and not window.winfo_viewable():
                window.after(300, lambda: raise_window(tries_left - 1))
        except Exception:
            pass  # a janela pode já ter sido fechada

    window.after(250, lambda: raise_window(5))  # depois de o CustomTkinter a preparar


# O que antes ficava ao lado da app e agora vive em config_dir().
_MOVED_ITEMS = ("settings.json", "glossario.json", "yt_dlp_atualizado")


def migrate_old_files():
    """Move as definições antigas (ao lado do .exe) para config_dir(), uma vez.
    Se já existir uma versão nova em config_dir(), a antiga fica onde está."""
    for name in _MOVED_ITEMS:
        old = os.path.join(app_dir(), name)
        new = os.path.join(config_dir(), name)
        if os.path.exists(old) and not os.path.exists(new):
            try:
                shutil.move(old, new)
            except OSError:
                pass  # sem permissões: continua a funcionar com valores por defeito


SETTINGS_FILE = os.path.join(config_dir(), "settings.json")


def load_settings():
    """Devolve as definições guardadas, completadas com os valores por defeito."""
    settings = dict(DEFAULTS)
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        # Só aceita chaves conhecidas, para ignorar lixo no ficheiro.
        settings.update({k: v for k, v in saved.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass  # ficheiro inexistente ou inválido: ficam os valores por defeito
    return settings


def save_settings(settings):
    """Grava as definições. Um erro aqui não deve fazer a app falhar."""
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
    except OSError:
        pass
