"""Janela da aplicação (CustomTkinter). Não contém lógica de download."""

import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox

import customtkinter as ctk

from app import downloader
from app import history
from app import style
from app import transcript
from app import lyrics
from app import transcricao_local
from app import updater
from app.range_slider import RangeSlider
from app.settings import APP_NAME, running_version, flash_taskbar, load_settings, save_settings, set_window_icon

# Idiomas do menu de transcrição -> código usado nas legendas do YouTube.
LANGUAGES = {
    "Automático": transcript.AUTO,  # o idioma falado no vídeo, sem traduções
    "Português (pt)": "pt",
    "English (en)": "en",
    "Español (es)": "es",
    "Français (fr)": "fr",
    "Deutsch (de)": "de",
}
OTHER_LANGUAGE = "Outro…"

# Opções para links de playlist
PLAYLIST_ONE = "Só este vídeo"
PLAYLIST_ALL = "Playlist inteira"

# O que descarregar (guardado nas definições como "transcript" e "only_transcript")
MODE_VIDEO = "Vídeo"
MODE_BOTH = "Vídeo + transcrição"
MODE_MUSIC = "Música (MP3)"
MODE_TEXT = "Só transcrição"

WINDOW_WIDTH = 780
LINKS_MIN_LINES, LINKS_MAX_LINES = 2, 6   # a caixa de links cresce entre estes limites
LOG_LINES = 3                             # altura do registo (depois tem scroll)
FOLDER_SUMMARY_MAX = 40                   # caminhos maiores mostram só a pasta final

# Links do YouTube dentro de um texto copiado (youtube.com, youtu.be, music.youtube.com…).
YOUTUBE_LINK = re.compile(r"https?://(?:[\w-]+\.)?(?:youtube\.com|youtu\.be)/[^\s\"'<>]+", re.I)


def youtube_links(text):
    """Devolve os links do YouTube que há no texto, sem repetidos e pela ordem."""
    return list(dict.fromkeys(YOUTUBE_LINK.findall(text or "")))


# --------------------------------------------------------------------------
# Formatação dos números do progresso
# --------------------------------------------------------------------------

def _format_speed(bytes_per_s):
    if not bytes_per_s:
        return ""
    for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
        if bytes_per_s < 1024 or unit == "GB/s":
            return f"{bytes_per_s:.1f} {unit}".replace(".", ",")
        bytes_per_s /= 1024


def _format_eta(seconds):
    if seconds is None:
        return ""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"faltam {hours}:{minutes:02}:{secs:02}" if hours else f"faltam {minutes:02}:{secs:02}"


def _work_area_height(window):
    """Altura útil do ecrã (sem a barra de tarefas), em píxeis reais."""
    try:
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0)  # SPI_GETWORKAREA
        return rect.bottom - rect.top
    except (AttributeError, OSError):  # fora do Windows
        return window.winfo_screenheight()


def _text_height(textbox, lines):
    """Altura (em unidades do CustomTkinter) de uma caixa de texto com `lines` linhas."""
    font = tkfont.Font(font=textbox._textbox.cget("font"))
    scale = textbox._get_widget_scaling()
    return round(lines * font.metrics("linespace") / scale) + 18  # + margens da caixa


# --------------------------------------------------------------------------
# Ponte entre a thread de download e a janela
# --------------------------------------------------------------------------

class _UiBridge:
    """O tkinter só pode ser mexido na thread principal. A thread de download
    chama estes métodos, que só põem mensagens numa fila; a janela lê a fila."""

    def __init__(self, q):
        self.q = q
        self.overwrite_choice = None  # resposta memorizada ("fazer o mesmo para os restantes")

    def status(self, text):
        self.q.put(("status", text))

    def progress(self, fraction, detail):
        self.q.put(("progress", fraction, detail))

    def log(self, text):
        self.q.put(("log", text))

    def finished(self, ok, total, cancelled):
        self.q.put(("finished", ok, total, cancelled))

    def transcript_saved(self, path):
        self.q.put(("transcript_saved", path))

    def file_saved(self, path):
        self.q.put(("file_saved", path))

    def lyrics_candidate(self, item):
        self.q.put(("lyrics_candidate", item))

    def history_add(self, title, url, path):
        self.q.put(("history_add", title, url, path))

    def ask_overwrite(self, paths):
        if self.overwrite_choice is not None:
            return self.overwrite_choice
        # Pede à janela que pergunte, e espera pela resposta.
        answer, done = {}, threading.Event()
        self.q.put(("ask", paths, answer, done))
        done.wait()
        if answer.get("remember"):
            self.overwrite_choice = answer.get("yes", False)
        return answer.get("yes", False)

    def confirm(self, title, text):
        answer, done = {}, threading.Event()
        self.q.put(("confirm", title, text, answer, done))
        done.wait()
        return answer.get("yes", False)


class _OverwriteDialog(ctk.CTkToplevel):
    """Pergunta se substitui ficheiros que já existem, com a opção de
    responder o mesmo para o resto do download (útil em playlists)."""

    def __init__(self, master, names):
        super().__init__(master)
        self.title("Ficheiro já existe")
        set_window_icon(self)
        self.resizable(False, False)
        self.yes = False
        P = style.PAD
        ctk.CTkLabel(self, text=f"Já existe(m) na pasta:\n\n{names}\n\nQueres substituir?",
                     justify="left", anchor="w").pack(padx=P, pady=(P, 12), fill="x")
        self.remember_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(self, text="Fazer o mesmo para os restantes ficheiros deste download",
                        variable=self.remember_var).pack(padx=P, pady=(0, 16), anchor="w")
        buttons = ctk.CTkFrame(self, fg_color="transparent", border_width=0)
        buttons.pack(padx=P, pady=(0, P), fill="x")
        style.primary_button(buttons, text="Substituir", width=120, height=36,
                             command=lambda: self._answer(True)).pack(side="right")
        style.secondary_button(buttons, text="Ignorar", width=110, height=36,
                               command=lambda: self._answer(False)).pack(side="right", padx=10)
        self.protocol("WM_DELETE_WINDOW", lambda: self._answer(False))
        self.transient(master)
        self.after(50, self.grab_set)

    def _answer(self, yes):
        self.yes = yes
        self.destroy()


# --------------------------------------------------------------------------
# Janela principal
# --------------------------------------------------------------------------

class App(ctk.CTk):
    def __init__(self):
        if not style.loaded:
            style.load()  # o tema tem de estar carregado antes de criar a janela
        super().__init__()
        self.settings = load_settings()
        ctk.set_appearance_mode("dark" if self.settings["dark_mode"] else "light")

        self.title(APP_NAME)
        set_window_icon(self)
        # Abre perto do topo do ecrã; a altura é ajustada ao conteúdo (_fit_height).
        self.geometry(f"{WINDOW_WIDTH}x560+60+20")
        self.minsize(660, 420)
        self.grid_columnconfigure(0, weight=1)

        self.queue = queue.Queue()
        self.job = None  # DownloadJob em curso (ou None)
        self.language = self.settings["language"]
        self.last_transcript = None  # última transcrição criada (para "Rever")
        self.last_file = None        # último ficheiro criado (para "Mostrar na pasta")
        self.lyrics_items = []       # músicas à espera da janela "Letra"
        self._links_lines = LINKS_MIN_LINES
        self._last_auto_paste = None  # texto já colado sozinho (não volta a colá-lo)
        # Excerto: o link a que se aplica, durações já lidas (link -> segundos ou None)
        self._excerpt_url = None
        self._durations = {}
        self._fetching = set()        # links cuja duração está a ser lida
        self._links_after = None      # espera depois de mexer nos links (ver _on_links_changed)
        self._syncing = False         # True enquanto a barra escreve nos campos (evita voltas)
        self._updating = False        # a descarregar a versão nova da app?
        self._update_cancel = None
        self._ytdlp_version = "…"     # chega do preload, numa thread
        self._new_release = None      # (versão, link) se houver uma Release mais nova

        self._build_widgets()
        self._update_mode()
        self._update_extras()
        self._apply_more()
        self._fit_height()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll_queue)
        self.after(400, self._check_tools)
        # Colar sozinho os links copiados: ao abrir e sempre que se volta à janela.
        self.after(600, self._auto_paste)
        self.bind("<FocusIn>", lambda _e: self._auto_paste())
        # O yt-dlp carrega numa thread depois de a janela abrir (arranque mais rápido).
        threading.Thread(target=lambda: self.queue.put(("version", downloader.preload())),
                         daemon=True).start()
        # Há uma versão nova da app no GitHub? (sem resposta, não mostra nada)
        threading.Thread(target=lambda: self.queue.put(
            ("new_release", downloader.newer_app_release(running_version()))), daemon=True).start()

    # ----- construção da interface -----

    def _build_widgets(self):
        P, G, C = style.PAD, style.GAP, style.CARD
        card = {"padx": P, "pady": (G - 4, 0)}        # cartões: margem e espaço entre eles
        plain = {"fg_color": "transparent", "border_width": 0}  # frames só para arrumar

        # Links
        links = ctk.CTkFrame(self)
        links.grid(row=0, column=0, sticky="ew", padx=P, pady=(P, 0))
        links.grid_columnconfigure(0, weight=1)
        title = ctk.CTkFrame(links, **plain)
        title.grid(row=0, column=0, sticky="w", padx=C, pady=(C - 4, 0))
        ctk.CTkLabel(title, text="Links (um por linha)").pack(side="left")
        # Ao lado do título, porque é sobre a caixa de links: colar sozinho o que copiares.
        self.auto_paste_var = tk.BooleanVar(value=self.settings["auto_paste"])
        paste_check = ctk.CTkCheckBox(title, text="colar sozinho ao copiar", variable=self.auto_paste_var,
                                      command=self._save, checkbox_width=18, checkbox_height=18,
                                      text_color=style.muted())
        paste_check.pack(side="left", padx=(16, 0))
        style.Tooltip(paste_check,
                      "Se a caixa estiver vazia e tiveres links do YouTube copiados,\n"
                      "a app cola-os sozinha ao abrir ou quando voltas à janela.")
        # Links de playlist: só o vídeo do link, ou a playlist toda.
        self.playlist_var = tk.StringVar(
            value=PLAYLIST_ALL if self.settings["playlist"] else PLAYLIST_ONE)
        ctk.CTkSegmentedButton(links, values=[PLAYLIST_ONE, PLAYLIST_ALL],
                               variable=self.playlist_var,
                               command=lambda _v: (self._save(), self._on_links_changed())).grid(
            row=0, column=0, columnspan=2, sticky="e", padx=C, pady=(C - 4, 0))
        self.links_box = ctk.CTkTextbox(links, wrap="none")
        self.links_box.configure(height=_text_height(self.links_box, LINKS_MIN_LINES))
        self.links_box.grid(row=1, column=0, rowspan=2, sticky="ew", padx=(C, 8), pady=(8, C - 2))
        self.links_box.bind("<KeyRelease>", lambda _e: self._resize_links())
        small = {"width": 88, "height": 28}
        style.secondary_button(links, text="Colar", command=self._paste, **small).grid(
            row=1, column=1, padx=(0, C), pady=(8, 4), sticky="n")
        style.secondary_button(links, text="Limpar", command=self._clear_links, **small).grid(
            row=2, column=1, padx=(0, C), pady=(0, C), sticky="n")

        # O que descarregar: modo, qualidade e idioma
        opts = ctk.CTkFrame(self)
        opts.grid(row=1, column=0, sticky="ew", **card)
        self.mode_var = tk.StringVar(value=self._initial_mode())
        ctk.CTkSegmentedButton(opts, values=[MODE_VIDEO, MODE_BOTH, MODE_MUSIC, MODE_TEXT],
                               variable=self.mode_var,
                               command=lambda _v: self._update_mode()).pack(
            anchor="w", padx=C, pady=(C - 2, 8))
        choices = ctk.CTkFrame(opts, **plain)
        choices.pack(fill="x", padx=C, pady=(0, C - 2))

        self.quality_box = ctk.CTkFrame(choices, **plain)
        ctk.CTkLabel(self.quality_box, text="Qualidade:").pack(side="left", padx=(0, 8))
        # Só as qualidades de vídeo: o MP3 é o modo "Música (MP3)".
        video_qualities = [q for q in downloader.QUALITIES if q != downloader.AUDIO_QUALITY]
        self.quality_var = tk.StringVar(value=self.settings["quality"]
                                        if self.settings["quality"] in video_qualities
                                        else "Melhor disponível")
        ctk.CTkOptionMenu(self.quality_box, values=video_qualities,
                          variable=self.quality_var, width=180,
                          command=lambda _v: self._save()).pack(side="left")

        # No modo Música não há qualidade nem idioma: fica uma frase a explicar o modo.
        self.music_note = ctk.CTkLabel(choices, text_color=style.muted(), anchor="w",
                                       text="MP3 com título, artista e capa. No fim, a app procura a letra.")

        self.language_box = ctk.CTkFrame(choices, **plain)
        ctk.CTkLabel(self.language_box, text="Idioma:").pack(side="left", padx=(0, 8))
        self.language_var = tk.StringVar(value=self._language_label(self.language))
        language_menu = ctk.CTkOptionMenu(self.language_box, values=list(LANGUAGES) + [OTHER_LANGUAGE],
                                          variable=self.language_var, width=160,
                                          command=self._on_language_chosen)
        language_menu.pack(side="left")
        style.Tooltip(language_menu, "Automático: a transcrição fica no idioma falado no vídeo.\n"
                                     "Escolhe outro idioma para uma tradução do YouTube.")

        # "Mais opções" (recolhível): pasta de destino, excerto e extras
        more = ctk.CTkFrame(self)
        more.grid(row=2, column=0, sticky="ew", **card)
        more.grid_columnconfigure(0, weight=1)
        self.more_var = tk.BooleanVar(value=self.settings["more_options"])
        self.more_btn = style.ghost_button(more, text="", anchor="w", command=self._toggle_more)
        self.more_btn.grid(row=0, column=0, sticky="ew", padx=6, pady=6)
        self.more_tip = style.Tooltip(self.more_btn)
        self.more_body = ctk.CTkFrame(more, **plain)

        # Uma grelha: rótulos à esquerda (Pasta, Excerto, Extras), alinhados, e o
        # conteúdo de cada linha à direita, todo a começar na mesma coluna.
        grid = ctk.CTkFrame(self.more_body, **plain)
        grid.pack(fill="x", padx=C - 3, pady=(2, C - 10))
        grid.grid_columnconfigure(1, weight=1)
        row_gap = {"pady": (0, 12)}

        ctk.CTkLabel(grid, text="Pasta:").grid(row=0, column=0, sticky="w", padx=(0, 12), **row_gap)
        folder = ctk.CTkFrame(grid, **plain)
        folder.grid(row=0, column=1, sticky="ew", **row_gap)
        folder.grid_columnconfigure(0, weight=1)
        self.folder_var = tk.StringVar(value=self.settings["folder"])
        self.folder_var.trace_add("write", lambda *_: self._update_more_header())
        ctk.CTkEntry(folder, textvariable=self.folder_var).grid(row=0, column=0, sticky="ew")
        style.secondary_button(folder, text="Alterar", width=88,
                               command=self._choose_folder).grid(row=0, column=1, padx=8)
        style.secondary_button(folder, text="Abrir pasta", width=104,
                               command=self._open_folder).grid(row=0, column=2)

        # Excerto: só um pedaço do vídeo. Não fica guardado (apaga-se ao fechar a app).
        # Cada link tem o seu excerto: só se escolhe com um link na caixa (ver _update_excerpt_area).
        ctk.CTkLabel(grid, text="Excerto:").grid(row=1, column=0, sticky="nw", padx=(0, 12),
                                                 pady=(0, 12))
        excerpt = ctk.CTkFrame(grid, **plain)
        excerpt.grid(row=1, column=1, sticky="ew", **row_gap)
        excerpt.grid_columnconfigure(0, weight=1)
        # Linha da barra (só aparece quando se sabe a duração):  0:00 ──●████●── 3:42
        self.excerpt_bar = ctk.CTkFrame(excerpt, **plain)
        self.excerpt_bar.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(self.excerpt_bar, text="0:00", text_color=style.muted()).grid(
            row=0, column=0, padx=(0, 10))
        self.range_slider = RangeSlider(self.excerpt_bar, command=self._on_slider_moved)
        self.range_slider.grid(row=0, column=1, sticky="ew")
        self.duration_label = ctk.CTkLabel(self.excerpt_bar, text="", text_color=style.muted())
        self.duration_label.grid(row=0, column=2, padx=(10, 0))
        # Linha dos campos: de [1:20] a [2:05]  (nota)
        self.excerpt_fields = fields = ctk.CTkFrame(excerpt, **plain)
        fields.grid(row=1, column=0, sticky="w")
        # Com vários links, os campos dão lugar a esta explicação.
        self.excerpt_several = ctk.CTkLabel(
            excerpt, text_color=style.muted(), justify="left", anchor="w",
            text="Com vários links, os vídeos descarregam-se inteiros.\n"
                 "Para cortar, cola um link de cada vez (podes juntá-los à fila).")
        self.excerpt_start_var = tk.StringVar()
        self.excerpt_end_var = tk.StringVar()
        for var in (self.excerpt_start_var, self.excerpt_end_var):
            var.trace_add("write", lambda *_: self._on_excerpt_typed())
        ctk.CTkLabel(fields, text="de").pack(side="left", padx=(0, 8))
        self.excerpt_start_entry = ctk.CTkEntry(fields, textvariable=self.excerpt_start_var, width=80)
        self.excerpt_start_entry.pack(side="left")
        ctk.CTkLabel(fields, text="a").pack(side="left", padx=8)
        self.excerpt_end_entry = ctk.CTkEntry(fields, textvariable=self.excerpt_end_var, width=80)
        self.excerpt_end_entry.pack(side="left")
        self.excerpt_note = ctk.CTkLabel(fields, text="vazio = vídeo inteiro",
                                         text_color=style.muted())
        self.excerpt_note.pack(side="left", padx=(12, 0))

        ctk.CTkLabel(grid, text="Extras:").grid(row=2, column=0, sticky="w", padx=(0, 12))
        extras = ctk.CTkFrame(grid, **plain)
        extras.grid(row=2, column=1, sticky="w")
        self.extra_review_var = tk.BooleanVar(value=self.settings["extra_review"])
        self.extra_embed_var = tk.BooleanVar(value=self.settings["extra_embed"])
        ctk.CTkSwitch(extras, text="Revisão da transcrição", variable=self.extra_review_var,
                      command=self._update_extras).pack(side="left", padx=(0, 16))
        embed_switch = ctk.CTkSwitch(extras, text="Legendas dentro do vídeo",
                                     variable=self.extra_embed_var, command=self._update_extras)
        embed_switch.pack(side="left")
        style.Tooltip(embed_switch,
                      "Põe a transcrição e a letra sincronizada dentro do .mp4, como faixas\n"
                      "de legendas (no VLC: menu Legendas). Os ficheiros soltos continuam a ser gravados.")
        # O resto é automático, vídeo a vídeo (ver downloader.is_music).
        auto_text = "Automático: nas músicas, a app procura a letra no fim."
        if transcricao_local.is_available():
            auto_text += "\nOs outros vídeos sem legendas são transcritos no PC."
        ctk.CTkLabel(grid, text=auto_text, text_color=style.muted(), anchor="w",
                     justify="left").grid(row=3, column=1, sticky="w", pady=(8, 0))

        # Botão principal (o único com a cor de destaque) e Cancelar, que só aparece
        # quando há alguma coisa para cancelar (ver _show_cancel)
        actions = ctk.CTkFrame(self, **plain)
        actions.grid(row=3, column=0, sticky="ew", padx=P, pady=(G, 0))
        actions.grid_columnconfigure(0, weight=1)
        self.download_btn = style.primary_button(actions, text="Descarregar",
                                                 command=self._start_download)
        self.download_btn.grid(row=0, column=0, sticky="ew")
        self.cancel_btn = style.danger_button(actions, text="Cancelar", width=130,
                                              command=self._cancel_download)

        # Progresso e, por baixo, uma linha: estado à esquerda, detalhes à direita
        self.progress = ctk.CTkProgressBar(self, height=6)
        self.progress.grid(row=4, column=0, sticky="ew", padx=P, pady=(G - 4, 0))
        self._progress_color = self.progress.cget("progress_color")
        self._set_progress(0)
        status = ctk.CTkFrame(self, **plain)
        status.grid(row=5, column=0, sticky="ew", padx=P, pady=(4, 0))
        status.grid_columnconfigure(0, weight=1)
        self.status_label = ctk.CTkLabel(status, text="Pronto.", anchor="w")
        self.status_label.grid(row=0, column=0, sticky="ew")
        self.detail_label = ctk.CTkLabel(status, text="", anchor="e", text_color=style.muted())
        self.detail_label.grid(row=0, column=1, sticky="e", padx=(12, 0))
        # Só aparece no fim de um download que criou ficheiros.
        self.show_btn = style.secondary_button(status, text="Mostrar na pasta", width=0, height=28,
                                               command=self._show_last_file)

        # Registo de resultados: baixo, com scroll (cresce se a janela crescer)
        self.grid_rowconfigure(6, weight=1)
        self.log_box = ctk.CTkTextbox(self, state="disabled")
        self.log_box.configure(height=_text_height(self.log_box, LOG_LINES))
        self.log_box.grid(row=6, column=0, sticky="nsew", padx=P, pady=(6, 0))
        # Frase discreta enquanto o registo está vazio (some com a primeira linha).
        self.log_hint = ctk.CTkLabel(self.log_box, text="O que for descarregado aparece aqui.",
                                     text_color=style.muted(), anchor="w")
        self._show_log_hint(True)

        # Rodapé
        footer = ctk.CTkFrame(self, **plain)
        footer.grid(row=7, column=0, sticky="ew", padx=P, pady=(G - 4, G - 2))
        footer.grid_columnconfigure(1, weight=1)
        self.update_btn = style.secondary_button(footer, text="Atualizar yt-dlp", width=140,
                                                 command=self._update_ytdlp)
        self.update_btn.grid(row=0, column=0)
        # Versões da app e do yt-dlp. Se houver uma Release nova no GitHub, passa a
        # ser um aviso que se pode clicar (ver _update_version_label).
        self.version_label = ctk.CTkLabel(footer, text="", text_color=style.muted())
        self.version_label.grid(row=0, column=1, padx=12, sticky="w")
        self.version_label.bind("<Button-1>", lambda _e: self._open_new_release())
        self.version_tip = style.Tooltip(self.version_label)
        self._update_version_label()
        style.secondary_button(footer, text="Histórico…", width=110,
                               command=self._open_history).grid(row=0, column=2)
        # Só aparece com o extra "Revisão da transcrição" ligado (ver _update_extras).
        self.review_btn = style.secondary_button(footer, text="Rever transcrição…", width=150,
                                                 command=self._open_review)
        self.dark_var = tk.BooleanVar(value=self.settings["dark_mode"])
        ctk.CTkSwitch(footer, text="Tema escuro", variable=self.dark_var,
                      command=self._toggle_theme).grid(row=0, column=4, padx=(12, 0))

    # ----- tamanho da janela -----

    def _set_progress(self, value):
        """Atualiza a barra. A 0% o CustomTkinter desenha um pontinho na ponta;
        para não aparecer, a parte cheia fica da cor do fundo da barra."""
        color = self.progress.cget("fg_color") if value <= 0 else self._progress_color
        if self.progress.cget("progress_color") != color:
            self.progress.configure(progress_color=color)
        self.progress.set(value)

    def _fit_height(self):
        """Ajusta a altura da janela ao conteúdo (sem passar do ecrã)."""
        if self.state() == "zoomed":
            return  # maximizada: não mexe no tamanho (senão deixava de estar maximizada)
        self.update_idletasks()
        scale = self._get_window_scaling()
        width = round(self.winfo_width() / scale) if self.winfo_width() > 100 else WINDOW_WIDTH
        height = round(self.winfo_reqheight() / scale)
        screen = round(_work_area_height(self) / scale) - 60  # menos a barra de título e o topo
        self.geometry(f"{width}x{min(height, screen)}")

    def _resize_links(self):
        """A caixa de links começa com 2 linhas e cresce até 6 (depois tem scroll)."""
        self._on_links_changed()  # o excerto depende dos links (ver _update_excerpt_area)
        lines = int(self.links_box.index("end-1c").split(".")[0])
        wanted = max(LINKS_MIN_LINES, min(LINKS_MAX_LINES, lines))
        if wanted != self._links_lines:
            self._links_lines = wanted
            self.links_box.configure(height=_text_height(self.links_box, wanted))
            self._fit_height()

    # ----- ações dos botões -----

    def _paste(self):
        try:
            text = self.clipboard_get().strip()
        except tk.TclError:
            return  # clipboard vazio ou sem texto
        current = self.links_box.get("1.0", "end").strip()
        self.links_box.insert("end", ("\n" if current else "") + text)
        self._resize_links()

    def _clear_links(self):
        self.links_box.delete("1.0", "end")
        self._resize_links()

    def _auto_paste(self):
        """Cola os links do YouTube copiados, se a caixa estiver vazia.
        O mesmo texto copiado só é colado uma vez (se o apagares, não volta)."""
        if not self.auto_paste_var.get() or self.links_box.get("1.0", "end").strip():
            return
        try:
            text = self.clipboard_get()
        except tk.TclError:
            return  # clipboard vazio ou sem texto
        links = youtube_links(text)
        if not links or text == self._last_auto_paste:
            return
        self._last_auto_paste = text
        self.links_box.insert("1.0", "\n".join(links))
        self._resize_links()
        self.status_label.configure(text="Link colado da área de transferência."
                                    if len(links) == 1 else
                                    f"{len(links)} links colados da área de transferência.")

    def _update_version_label(self):
        """Rodapé: "v1.3.0 · yt-dlp …", ou o aviso de versão nova (na cor de destaque)."""
        versions = f"v{running_version()} · yt-dlp {self._ytdlp_version}"
        if self._new_release:
            action = ("instalar" if updater.can_self_update()
                      else "abrir a página da Release no browser")
            self.version_label.configure(text=f"Versão nova disponível: {self._new_release['version']}",
                                         text_color=style.accent_text(), cursor="hand2")
            self.version_tip.set_text(f"Tens a {versions}.\nClica para {action}.")
        else:
            self.version_label.configure(text=versions, text_color=style.muted(), cursor="")
            self.version_tip.set_text("")

    def _open_new_release(self):
        """Clique no aviso de versão nova: instala-a (na app gerada) ou abre a página."""
        release = self._new_release
        if not release or self._updating:
            return
        has_files = release.get("zip_url") and release.get("sha256")
        if not updater.can_self_update() or not has_files:
            if getattr(sys, "frozen", False) and has_files:  # .exe numa pasta só de leitura
                messagebox.showinfo("Versão nova", "A app não consegue escrever na pasta onde "
                                    "está, por isso não se pode atualizar sozinha.\n\n"
                                    "Vou abrir a página da Release para a descarregares.")
            import webbrowser
            webbrowser.open(release["page"])
            return
        if self.job:
            messagebox.showinfo("Versão nova", "Espera que o download acabe e volta a carregar "
                                "em «Versão nova disponível».")
            return
        if not messagebox.askyesno(
                "Versão nova",
                f"Instalar a versão {release['version']}?\n\n"
                "A app descarrega cerca de 120 MB, fecha-se e volta a abrir já atualizada.\n"
                "As tuas definições e o histórico ficam como estão."):
            return
        self._updating = True
        self._update_cancel = threading.Event()
        self.download_btn.configure(state="disabled")
        self.update_btn.configure(state="disabled")
        self._show_cancel(True)
        self._set_progress(0)
        self.status_label.configure(text=f"A descarregar a versão {release['version']}…")

        def on_progress(fraction, speed, eta):
            self.queue.put(("progress", fraction, {"kind": "versão nova", "speed": speed, "eta": eta}))

        def work():  # numa thread: o resultado volta pela fila
            try:
                folder = updater.prepare(release, on_progress, self._update_cancel.is_set,
                                         lyrics.USER_AGENT)
                self.queue.put(("update_ready", folder))
            except InterruptedError:
                self.queue.put(("update_failed", None))
            except updater.UpdateError as e:
                self.queue.put(("update_failed", str(e)))
            except Exception as e:  # inesperado: mostra-o, a app continua como estava
                self.queue.put(("update_failed", f"Erro inesperado: {e}"))

        threading.Thread(target=work, daemon=True).start()

    def _finish_app_update(self, folder, error):
        """Fim do download da versão nova: troca as pastas (fechando a app) ou avisa do erro."""
        if folder:
            self.status_label.configure(text="A instalar… a app vai fechar e abrir de novo.")
            self.update_idletasks()
            try:
                updater.launch_script(updater.build_script(
                    os.getpid(), updater.app_dir(), folder, self._new_release["version"]))
            except OSError as e:
                error = f"Não foi possível começar a instalação: {e}"
            else:
                self._save()
                self.destroy()  # o script espera que a app feche para trocar as pastas
                return
        self._updating = False
        self._set_busy(False)
        self.detail_label.configure(text="")
        self._set_progress(0)
        if error:
            self.status_label.configure(text="A versão nova não foi instalada.")
            messagebox.showerror("Versão nova", error)
        else:
            self.status_label.configure(text="Instalação da versão nova cancelada.")

    def _open_history(self):
        from app.history_window import HistoryWindow  # só carrega quando é usado
        HistoryWindow(self, self._download_again)

    def _download_again(self, url):
        """Do histórico: põe o link na caixa de links (no fim, se já houver outros)."""
        current = self.links_box.get("1.0", "end").strip()
        self.links_box.insert("end", ("\n" if current else "") + url)
        self._resize_links()
        self.status_label.configure(text="Link do histórico na caixa. Carrega em Descarregar.")
        self.lift()
        self.focus_force()

    def _excerpt_text(self):
        """O excerto escrito, para o título de "Mais opções" ("" se vazio ou inválido)."""
        try:
            excerpt = downloader.parse_excerpt(self.excerpt_start_var.get(),
                                               self.excerpt_end_var.get())
        except downloader.FriendlyError:
            return ""
        return f"Excerto {downloader.excerpt_label(excerpt)}" if excerpt else ""

    # ----- excerto: barra, campos e duração do vídeo -----

    def _current_links(self):
        lines = self.links_box.get("1.0", "end").splitlines()
        return list(dict.fromkeys(l.strip() for l in lines if l.strip()))  # sem repetidos

    def _single_excerpt_link(self):
        """O link a que o excerto se aplica: só quando há um link (e não é uma playlist
        inteira). Com vários, cada um precisaria do seu, por isso não há excerto."""
        links = self._current_links()
        if len(links) != 1:
            return None
        if self.playlist_var.get() == PLAYLIST_ALL and re.search(r"[?&]list=|/playlist", links[0]):
            return None
        return links[0]

    def _on_links_changed(self):
        """Os links mudaram: atualiza o excerto meio segundo depois da última mudança
        (para não pedir a duração a cada letra escrita)."""
        if self._links_after:
            self.after_cancel(self._links_after)
        self._links_after = self.after(500, self._update_excerpt_area)

    def _update_excerpt_area(self):
        """Mostra a barra (um link, duração conhecida), só os campos, ou a nota de vários links."""
        self._links_after = None
        url = self._single_excerpt_link()
        if url != self._excerpt_url:  # outro link: volta ao vídeo inteiro
            self._excerpt_url = url
            self._set_excerpt_fields("", "")
            self.range_slider.duration = 0  # obriga a preparar a barra para este vídeo
        several = bool(self._current_links()) and url is None
        if several:  # sem campos: só a explicação
            self.excerpt_fields.grid_remove()
            self.excerpt_several.grid(row=1, column=0, sticky="w")
        else:
            self.excerpt_several.grid_remove()
            self.excerpt_fields.grid()
        duration = self._durations.get(url) if url else None
        if duration:
            if self.range_slider.duration != duration:
                self.range_slider.set_duration(duration)
                self.duration_label.configure(text=downloader.format_time(duration))
            self.excerpt_bar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
            self._on_excerpt_typed()  # põe as pegas onde os campos dizem
        else:
            self.excerpt_bar.grid_remove()
            if url and url not in self._durations and url not in self._fetching:
                self._fetching.add(url)
                threading.Thread(target=lambda: self.queue.put(
                    ("duration", url, downloader.get_duration(url))), daemon=True).start()
        if url in self._fetching:
            note = "A ler a duração do vídeo…"
        elif url and not duration:
            note = "vazio = vídeo inteiro (duração desconhecida)"
        else:
            note = self._excerpt_length_text() if duration else "vazio = vídeo inteiro"
        self.excerpt_note.configure(text=note)
        self._fit_height()

    def _excerpt_length_text(self):
        """Nota ao lado dos campos quando há barra: quanto dura o excerto escolhido."""
        start, end = self.range_slider.start, self.range_slider.end
        if (start, end) == (0, self.range_slider.duration):
            return "vídeo inteiro"
        length = end - start
        return f"{length} segundos" if length < 60 else f"{downloader.format_time(length)} de excerto"

    def _set_excerpt_fields(self, start_text, end_text):
        self._syncing = True  # a barra a escrever nos campos não deve mexer na barra
        self.excerpt_start_var.set(start_text)
        self.excerpt_end_var.set(end_text)
        self._syncing = False
        self._update_more_header()

    def _on_slider_moved(self, start, end):
        """A barra mexeu: escreve os tempos nos campos (vazios = vídeo inteiro)."""
        if (start, end) == (0, self.range_slider.duration):
            self._set_excerpt_fields("", "")
        else:
            self._set_excerpt_fields(downloader.format_time(start), downloader.format_time(end))
        self.excerpt_note.configure(text=self._excerpt_length_text())

    def _on_excerpt_typed(self):
        """Escreveram nos campos: as pegas da barra acompanham (se o tempo for válido)."""
        self._update_more_header()
        # (winfo_manager() é "" quando a barra está escondida com grid_remove)
        if self._syncing or not self.range_slider.duration or not self.excerpt_bar.winfo_manager():
            return
        try:
            excerpt = downloader.parse_excerpt(self.excerpt_start_var.get(), self.excerpt_end_var.get())
        except downloader.FriendlyError:
            return  # a meio de escrever: espera por um tempo válido
        duration = self.range_slider.duration
        start, end = excerpt if excerpt else (0, duration)
        self.range_slider.set_range(start, duration if end is None else end)
        self.excerpt_note.configure(text=self._excerpt_length_text())

    def _choose_folder(self):
        chosen = filedialog.askdirectory(initialdir=self.folder_var.get() or None,
                                         title="Escolher pasta de destino")
        if chosen:
            self.folder_var.set(os.path.normpath(chosen))
            self._save()

    def _open_folder(self):
        folder = self.folder_var.get()
        if os.path.isdir(folder):
            os.startfile(folder)
        else:
            messagebox.showerror("Pasta não encontrada", f"A pasta não existe:\n{folder}")

    def _show_last_file(self):
        """Abre o Explorador na pasta do último ficheiro, com o ficheiro selecionado."""
        path = self.last_file
        if path and os.path.exists(path):
            # O Explorador quer o caminho colado a "/select," e entre aspas.
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        else:
            self._open_folder()  # o ficheiro foi movido ou apagado: abre só a pasta

    def _toggle_theme(self):
        ctk.set_appearance_mode("dark" if self.dark_var.get() else "light")
        self._save()

    def _initial_mode(self):
        # "Só áudio (MP3)" era uma qualidade nas versões antigas: passa a ser o modo Música.
        if self.settings["music"] or self.settings["quality"] == downloader.AUDIO_QUALITY:
            return MODE_MUSIC
        if self.settings["only_transcript"]:
            return MODE_TEXT
        return MODE_BOTH if self.settings["transcript"] else MODE_VIDEO

    def _update_mode(self):
        """Qualidade só com vídeo; idioma só com transcrição. A música não precisa de nenhum."""
        mode = self.mode_var.get()
        self.quality_box.pack_forget()
        self.language_box.pack_forget()
        self.music_note.pack_forget()
        if mode == MODE_MUSIC:
            self.music_note.pack(side="left", pady=8)
        if mode in (MODE_VIDEO, MODE_BOTH):
            self.quality_box.pack(side="left", padx=(0, 28))
        if mode in (MODE_BOTH, MODE_TEXT):
            self.language_box.pack(side="left")
        self._save()

    def _toggle_more(self):
        self.more_var.set(not self.more_var.get())
        self._apply_more()
        self._save()
        self._fit_height()

    def _apply_more(self):
        """Mostra ou esconde o conteúdo de "Mais opções"."""
        if self.more_var.get():
            self.more_body.grid(row=1, column=0, sticky="ew", padx=3, pady=(0, 10))  # sem tapar o rebordo
        else:
            self.more_body.grid_remove()
        self._update_more_header()

    def _update_more_header(self):
        """Fechada, a secção mostra a pasta: completa se for curta, senão só a pasta
        final (o caminho completo aparece numa dica ao passar o rato)."""
        is_open = self.more_var.get()
        path = self.folder_var.get().strip()
        if len(path) > FOLDER_SUMMARY_MAX:
            shown = os.path.basename(os.path.normpath(path)) or path
        else:
            shown = path
        # O excerto aparece sempre no título, para não ficar esquecido.
        excerpt = getattr(self, "excerpt_start_var", None) and self._excerpt_text()
        excerpt = f"   ·   {excerpt}" if excerpt else ""
        if is_open:
            self.more_btn.configure(text=f"▾   Mais opções{excerpt}")
            self.more_tip.set_text("")
        else:
            self.more_btn.configure(text=f"▸   Mais opções   ·   Pasta: {shown}{excerpt}")
            self.more_tip.set_text(path)

    def _update_extras(self):
        """O botão "Rever transcrição…" (no rodapé) só aparece com o extra ligado."""
        if self.extra_review_var.get():
            self.review_btn.grid(row=0, column=3, padx=(10, 0))
        else:
            self.review_btn.grid_remove()
        self._save()

    def _open_review(self):
        from app.review_window import ReviewWindow  # só carrega quando é usado
        ReviewWindow(self, initial_path=self.last_transcript)

    def _language_label(self, code):
        for label, value in LANGUAGES.items():
            if value == code:
                return label
        return f"Outro ({code})"

    def _on_language_chosen(self, label):
        if label != OTHER_LANGUAGE:
            self.language = LANGUAGES[label]
            self._save()
            return
        dialog = ctk.CTkInputDialog(title="Outro idioma",
                                    text="Código do idioma (ex.: it, ja, pt-BR):")
        code = (dialog.get_input() or "").strip()
        if re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?", code):
            self.language = code
        elif code:
            messagebox.showerror("Código inválido",
                                 "Escreve um código de idioma como «it», «ja» ou «pt-BR».")
        self.language_var.set(self._language_label(self.language))
        self._save()

    # ----- download -----

    def _start_download(self):
        lines = self.links_box.get("1.0", "end").splitlines()
        urls = list(dict.fromkeys(l.strip() for l in lines if l.strip()))  # sem repetidos
        if not urls:
            messagebox.showinfo("Sem links", "Cola pelo menos um link de vídeo.")
            return
        # O excerto é deste link (só existe com um link na caixa).
        try:
            excerpt = downloader.parse_excerpt(self.excerpt_start_var.get(),
                                               self.excerpt_end_var.get())
        except downloader.FriendlyError as e:
            messagebox.showerror("Excerto", str(e))
            return
        if self._single_excerpt_link() is None:
            excerpt = None
        if self.job:
            # Já há um download a correr: os links entram na fila dele, com o seu excerto.
            if self.job.want_video is False:
                excerpt = None  # em "Só transcrição" não há vídeo para cortar
            added = self.job.add_urls(urls, excerpt)
            if added is not None:
                self._clear_links()  # (o excerto volta a vazio para o link seguinte)
                cut = f" (excerto {downloader.excerpt_label(excerpt)})" if excerpt and added else ""
                self._append_log(f"+ {added} link(s) na fila{cut}." if added else
                                 "Esses links já estavam na fila.")
                return
            # (o download acabou mesmo agora: começa um novo, como de costume)
        folder = self.folder_var.get().strip()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            messagebox.showerror("Pasta inválida", f"Não consigo usar a pasta:\n{folder}")
            return
        mode = self.mode_var.get()
        if mode == MODE_TEXT:
            excerpt = None  # em "Só transcrição" não há vídeo para cortar
        self._save()

        self._set_busy(True, downloading=True)
        self._clear_log()
        self._set_progress(0)
        self.lyrics_items = []
        self.last_file = None
        self.show_btn.grid_remove()
        music = mode == MODE_MUSIC
        self.job = downloader.DownloadJob(
            urls=urls, folder=folder,
            quality=downloader.AUDIO_QUALITY if music else self.quality_var.get(),
            transcript_on=mode in (MODE_BOTH, MODE_TEXT),
            only_transcript=mode == MODE_TEXT,
            language=self.language, ui=_UiBridge(self.queue),
            lyrics=True,  # automático: só nas músicas
            playlist=self.playlist_var.get() == PLAYLIST_ALL,
            whisper=transcricao_local.is_available(),  # automático: vídeos sem legendas
            embed=self.extra_embed_var.get(),
            music_mode=music,  # no modo Música, todos os links são tratados como músicas
            excerpt=excerpt)
        self.job.start()

    def _cancel_download(self):
        if self._updating:  # a descarregar a versão nova da app
            self._update_cancel.set()
            self.cancel_btn.configure(state="disabled")
            self.status_label.configure(text="A cancelar…")
            return
        if self.job:
            self.job.cancel()
            self.status_label.configure(text="A cancelar…")
            self.cancel_btn.configure(state="disabled")
            self.download_btn.configure(state="disabled")  # nada de juntar à fila

    def _set_busy(self, busy, downloading=False):
        """Durante um download o botão principal passa a "Adicionar à fila";
        durante a atualização do yt-dlp fica desligado."""
        if downloading:
            self.download_btn.configure(state="normal", text="Adicionar à fila")
        else:
            self.download_btn.configure(state="disabled" if busy else "normal", text="Descarregar")
        self.update_btn.configure(state="disabled" if busy else "normal")
        self._show_cancel(busy)

    def _show_cancel(self, visible):
        """«Cancelar» só se vê quando há algo para cancelar; sem ele, «Descarregar»
        ocupa a largura toda (um botão desligado e vermelho parecia um erro)."""
        if visible:
            self.cancel_btn.configure(state="normal")
            self.cancel_btn.grid(row=0, column=1, padx=(10, 0))
        else:
            self.cancel_btn.grid_remove()

    # ----- mensagens vindas da thread de download -----

    def _poll_queue(self):
        try:
            while True:
                self._handle_message(*self.queue.get_nowait())
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _handle_message(self, kind, *args):
        if kind == "status":
            self.status_label.configure(text=args[0])
        elif kind == "progress":
            fraction, detail = args
            if fraction is not None:
                self._set_progress(min(fraction, 1.0))
            if detail:
                head = detail["kind"].capitalize()
                if fraction is not None:
                    head += f" {fraction * 100:.0f}%"
                parts = [head, detail.get("position"),  # "6:48 de 20:01" (transcrição no PC)
                         _format_speed(detail["speed"]), _format_eta(detail["eta"])]
                self.detail_label.configure(text="  ·  ".join(p for p in parts if p))
            else:
                self.detail_label.configure(text="")
        elif kind == "log":
            self._append_log(args[0])
        elif kind == "ask":
            paths, answer, done = args
            dialog = _OverwriteDialog(self, "\n".join(os.path.basename(p) for p in paths))
            self.wait_window(dialog)  # espera pela resposta (a janela continua a desenhar-se)
            answer["yes"], answer["remember"] = dialog.yes, dialog.remember_var.get()
            done.set()
        elif kind == "confirm":
            title, text, answer, done = args
            answer["yes"] = messagebox.askyesno(title, text)
            done.set()
        elif kind == "transcript_saved":
            self.last_transcript = args[0]
            self.last_file = self.last_file or args[0]  # em "Só transcrição" não há vídeo
        elif kind == "file_saved":
            self.last_file = args[0]
        elif kind == "lyrics_candidate":
            self.lyrics_items.append(args[0])
        elif kind == "history_add":
            history.add(*args)
        elif kind == "version":
            self._ytdlp_version = args[0]
            self._update_version_label()
        elif kind == "duration":
            url, seconds = args
            self._durations[url] = seconds
            self._fetching.discard(url)
            if url == self._excerpt_url:
                self._update_excerpt_area()
        elif kind == "update_ready":
            self._finish_app_update(args[0], None)
        elif kind == "update_failed":
            self._finish_app_update(None, args[0])
        elif kind == "new_release":
            self._new_release = args[0]  # (versão, link) ou None
            self._update_version_label()
        elif kind == "update_done":
            ok, message = args
            self._set_busy(False)
            self.status_label.configure(text=message.splitlines()[0])
            (messagebox.showinfo if ok else messagebox.showerror)("Atualizar yt-dlp", message)
        elif kind == "finished":
            ok, total, cancelled = args
            self.job = None
            self._set_busy(False)
            self.detail_label.configure(text="")
            flash_taskbar(self)  # se estiveres noutra janela, o ícone pisca
            if cancelled:
                self._set_progress(0)
                self.status_label.configure(text="Download cancelado.")
            else:
                self._set_progress(1 if ok else 0)
                self.status_label.configure(text=f"Concluído: {ok} de {total} link(s).")
                if self.last_file:
                    self.show_btn.grid(row=0, column=2, sticky="e", padx=(8, 0))
                if self.lyrics_items:
                    from app.lyrics_window import LyricsWindow  # só carrega quando é usado
                    LyricsWindow(self, self.lyrics_items)
                    self.lyrics_items = []

    def _show_log_hint(self, visible):
        if visible:  # no canto de cima, onde começaria o texto
            self.log_hint.place(x=10, y=6)
        else:
            self.log_hint.place_forget()

    def _append_log(self, text):
        self._show_log_hint(False)
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")
        self._show_log_hint(True)

    # ----- arranque, atualização e fecho -----

    # Explicação de cada programa externo, para o aviso do arranque.
    TOOL_PROBLEMS = {
        "ffmpeg": ("• O ffmpeg não foi encontrado.\n"
                   "  Sem ele, o vídeo e o áudio ficam em ficheiros separados e não é\n"
                   "  possível converter para MP3."),
        "Deno": ("• O Deno não foi encontrado.\n"
                 "  O YouTube exige um runtime de JavaScript; sem ele podem faltar\n"
                 "  formatos ou o download pode falhar."),
    }

    def _check_tools(self):
        """No arranque: se faltar o ffmpeg ou o Deno, oferece-se para os instalar."""
        missing = downloader.missing_tools()
        if not missing:
            return
        problems = "\n\n".join(self.TOOL_PROBLEMS[name] for name in missing)

        if not downloader.has_winget():
            # Sem winget não há instalação automática: mostra os comandos.
            commands = "\n".join("  " + c for c in downloader.install_commands(missing))
            messagebox.showwarning(
                "Falta software",
                f"{problems}\n\nInstala com estes comandos numa janela do PowerShell\n"
                f"e reinicia a app:\n{commands}")
            return

        install = messagebox.askyesno(
            "Falta software",
            f"{problems}\n\nQueres que a app os instale agora?\n\n"
            "Abre-se uma janela do Windows que usa o winget. Pode pedir que\n"
            "aceites os termos ou que dês autorização ao Windows.")
        if not install:
            return
        try:
            downloader.open_install_window(missing)
        except OSError as error:
            messagebox.showerror("Falta software", f"Não foi possível abrir o winget:\n{error}")
            return
        messagebox.showinfo(
            "Falta software",
            "Quando a janela de instalação terminar, fecha a app e volta a abri-la.\n"
            "Só assim o Windows lhe mostra os programas novos.")

    def _update_ytdlp(self):
        self._set_busy(True)
        self._show_cancel(False)  # a atualização do yt-dlp não se pode cancelar
        self.status_label.configure(text="A atualizar o yt-dlp… (pode demorar um minuto)")

        def work():  # corre numa thread; o resultado volta pela fila
            self.queue.put(("update_done", *downloader.update_ytdlp()))

        threading.Thread(target=work, daemon=True).start()

    def _save(self):
        mode = self.mode_var.get()
        self.settings.update({
            "folder": self.folder_var.get(),
            "quality": self.quality_var.get(),
            "transcript": mode in (MODE_BOTH, MODE_TEXT),
            "only_transcript": mode == MODE_TEXT,
            "music": mode == MODE_MUSIC,
            "language": self.language,
            "dark_mode": self.dark_var.get(),
            "extra_review": self.extra_review_var.get(),
            "extra_embed": self.extra_embed_var.get(),
            "auto_paste": self.auto_paste_var.get(),
            "playlist": self.playlist_var.get() == PLAYLIST_ALL,
            "more_options": self.more_var.get(),
        })
        save_settings(self.settings)

    def _on_close(self):
        if self.job and not messagebox.askyesno("Sair", "Há um download em curso. Sair mesmo assim?"):
            return
        if self.job:
            self.job.cancel()
        if self._updating:
            self._update_cancel.set()  # pára o download da versão nova (não instala nada)
        self._save()
        self.destroy()
