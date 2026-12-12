"""Estilo visual da app, lido de theme.json (cores, cantos, fontes e espaçamentos).

O theme.json editável fica em %APPDATA%\\VideoMusicDownloader. Na primeira execução
é copiado para lá o tema que vem com a app. Se o ficheiro editado tiver um erro,
a app usa o tema original; chaves que faltem no ficheiro editado vêm do original.

Além das secções normais do CustomTkinter, o tema tem secções próprias:
  App              -> padding, gap, card_padding, muted_text, tooltip
  PrimaryButton    -> o botão principal ("Descarregar"), o único com a cor de destaque
  SecondaryButton  -> botões discretos (Colar, Alterar, Ignorar…)
  GhostButton      -> botão sem fundo (cabeçalho "Mais opções")
  DangerButton     -> Cancelar
"""

import json
import os
import shutil
import tkinter as tk

import customtkinter as ctk
from customtkinter import ThemeManager

from app.settings import config_dir, resource_path

THEME_NAME = "theme.json"
BUILTIN_THEME = resource_path(THEME_NAME)              # o que vem com a app
USER_THEME = os.path.join(config_dir(), THEME_NAME)    # o que podes editar

PAD = 24      # margem da janela
GAP = 16      # espaço entre cartões
CARD = 16     # margem dentro de cada cartão
loaded = False


def _platform_value(section):
    """As fontes têm valores por sistema operativo; fica-se com o do Windows."""
    if isinstance(section, dict) and "Windows" in section:
        return section["Windows"]
    return section


def load():
    """Carrega o tema. Tem de ser chamado antes de criar a primeira janela."""
    global PAD, GAP, CARD, loaded
    try:
        ctk.set_default_color_theme(BUILTIN_THEME)
    except (OSError, ValueError):
        ctk.set_default_color_theme("blue")  # último recurso: tema de origem do CustomTkinter

    # Copia o tema para %APPDATA% (só da primeira vez) e aplica o que lá estiver.
    try:
        if not os.path.exists(USER_THEME) and os.path.exists(BUILTIN_THEME):
            shutil.copyfile(BUILTIN_THEME, USER_THEME)
        with open(USER_THEME, encoding="utf-8") as f:
            user = json.load(f)
        for name, section in user.items():
            section = _platform_value(section)
            if isinstance(section, dict):
                ThemeManager.theme.setdefault(name, {}).update(section)
    except (OSError, ValueError, AttributeError):
        pass  # ficheiro em falta ou com erro: fica o tema original

    app = ThemeManager.theme.get("App", {})
    PAD = app.get("padding", PAD)
    GAP = app.get("gap", GAP)
    CARD = app.get("card_padding", CARD)
    loaded = True


def muted():
    """Cor do texto secundário (versão, detalhes do progresso, resumos)."""
    return ThemeManager.theme.get("App", {}).get("muted_text", ["gray45", "gray60"])


def accent_text():
    """Cor de texto de destaque (ex.: o aviso de versão nova, que se pode clicar).
    Mais clara no tema escuro, para se ler bem sobre o fundo."""
    return ThemeManager.theme.get("App", {}).get("accent_text", ["#1F6AA5", "#6CB4EE"])


# ----- botões -----

def _button(role, master, **kw):
    opts = dict(ThemeManager.theme.get(role, {}))
    size = opts.pop("font_size", None)
    weight = opts.pop("font_weight", "normal")
    if size:
        opts["font"] = ctk.CTkFont(size=size, weight=weight)
    opts.update(kw)  # o código acrescenta o texto, a largura, o comando…
    return ctk.CTkButton(master, **opts)


def primary_button(master, **kw):
    return _button("PrimaryButton", master, **kw)


def secondary_button(master, **kw):
    return _button("SecondaryButton", master, **kw)


def ghost_button(master, **kw):
    return _button("GhostButton", master, **kw)


def danger_button(master, **kw):
    return _button("DangerButton", master, **kw)


# ----- dica (tooltip) -----

class Tooltip:
    """Mostra um texto pequeno junto ao rato, ao fim de meio segundo por cima do widget."""

    def __init__(self, widget, text=""):
        self.widget, self.text = widget, text
        self._tip = self._job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def set_text(self, text):
        self.text = text

    def _schedule(self, _event=None):
        self._hide()
        if self.text:
            self._job = self.widget.after(500, self._show)

    def _show(self):
        colors = ThemeManager.theme.get("App", {}).get("tooltip", {})
        dark = ctk.get_appearance_mode() == "Dark"
        pick = lambda c, default: (c[1] if dark else c[0]) if isinstance(c, list) else (c or default)
        # O tkinter simples não acompanha a ampliação do ecrã (ex.: 200 %), por isso a letra
        # e as margens são multiplicadas pela escala da janela, como no resto da app.
        scale = ctk.ScalingTracker.get_widget_scaling(self.widget)
        font = (ctk.CTkFont().cget("family"), -round(12 * scale))  # negativo = em píxeis
        self._tip = tk.Toplevel(self.widget)
        self._tip.withdraw()                 # escondida até saber onde a pôr
        self._tip.wm_overrideredirect(True)  # sem barra de título
        tk.Label(self._tip, text=self.text, justify="left",
                 padx=round(8 * scale), pady=round(5 * scale),
                 bg=pick(colors.get("fg_color"), "#333333"),
                 fg=pick(colors.get("text_color"), "#FFFFFF"),
                 font=font).pack()
        # Junto ao rato, mas sem sair do ecrã (à direita ou em baixo).
        self._tip.update_idletasks()
        width, height = self._tip.winfo_reqwidth(), self._tip.winfo_reqheight()
        x = self.widget.winfo_pointerx() + round(12 * scale)
        y = self.widget.winfo_pointery() + round(18 * scale)
        x = max(0, min(x, self._tip.winfo_screenwidth() - width - 4))
        if y + height > self._tip.winfo_screenheight():
            y = self.widget.winfo_pointery() - height - 4
        self._tip.wm_geometry(f"+{x}+{y}")
        self._tip.deiconify()

    def _hide(self, _event=None):
        if self._job:
            self.widget.after_cancel(self._job)
            self._job = None
        if self._tip:
            self._tip.destroy()
            self._tip = None
