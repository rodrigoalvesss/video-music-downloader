"""Janela "Histórico": lista dos downloads, com mostrar na pasta e descarregar outra vez."""

import os
import subprocess
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from app import history
from app import style
from app.settings import bring_to_front, set_window_icon


class HistoryWindow(ctk.CTkToplevel):
    """`on_download_again(url)` é chamada com o link a pôr na caixa de links."""

    def __init__(self, master, on_download_again):
        super().__init__(master)
        self.on_download_again = on_download_again
        self.entries = history.load()

        self.title("Histórico")
        set_window_icon(self)
        self.geometry("720x520")
        self.minsize(520, 360)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build()
        self._fill()
        bring_to_front(self, master)

    def _build(self):
        P, G = style.PAD, style.GAP
        ctk.CTkLabel(self, text="Downloads (do mais recente para o mais antigo)", anchor="w",
                     font=ctk.CTkFont(weight="bold")).grid(row=0, column=0, sticky="ew",
                                                           padx=P, pady=(P, 6))

        # Uma Listbox do tkinter, com as cores do tema: é rápida mesmo com 200 linhas
        # (200 linhas com botões do CustomTkinter demoravam a abrir).
        theme = ctk.ThemeManager.theme
        color = self._apply_appearance_mode
        frame = ctk.CTkFrame(self)
        frame.grid(row=1, column=0, sticky="nsew", padx=P)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        # O tamanho vai em píxeis (negativo), ampliado como o resto da app (ecrãs a 150%, 200%…).
        font = ctk.CTkFont()
        size = -round(abs(font.cget("size")) * frame._get_widget_scaling())
        self.listbox = tk.Listbox(
            frame, activestyle="none", borderwidth=0, highlightthickness=0,
            font=(font.cget("family"), size),
            bg=color(theme["CTkFrame"]["fg_color"]),
            fg=color(theme["CTkLabel"]["text_color"]),
            selectbackground=color(theme["CTkSegmentedButton"]["selected_color"]),
            selectforeground="white")
        self.listbox.grid(row=0, column=0, sticky="nsew", padx=(10, 0), pady=10)
        scrollbar = ctk.CTkScrollbar(frame, command=self.listbox.yview)
        scrollbar.grid(row=0, column=1, sticky="ns", padx=4, pady=10)
        self.listbox.configure(yscrollcommand=scrollbar.set)
        self.listbox.bind("<<ListboxSelect>>", lambda _e: self._update_buttons())
        self.listbox.bind("<Double-Button-1>", lambda _e: self._show_in_folder())

        self.info = ctk.CTkLabel(self, text="", anchor="w", justify="left",
                                 text_color=style.muted())
        self.info.grid(row=2, column=0, sticky="ew", padx=P, pady=(6, 0))

        buttons = ctk.CTkFrame(self, fg_color="transparent", border_width=0)
        buttons.grid(row=3, column=0, sticky="ew", padx=P, pady=G)
        size = {"height": 38}  # os três botões com a mesma altura
        self.clear_btn = style.danger_button(buttons, text="Limpar histórico", width=150,
                                             command=self._clear, **size)
        self.clear_btn.pack(side="left")
        self.again_btn = style.primary_button(buttons, text="Descarregar outra vez", width=180,
                                              command=self._download_again, **size)
        self.again_btn.pack(side="right")
        self.show_btn = style.secondary_button(buttons, text="Mostrar na pasta", width=150,
                                               command=self._show_in_folder, **size)
        self.show_btn.pack(side="right", padx=10)

    def _fill(self):
        self.listbox.delete(0, "end")
        for entry in self.entries:
            # "2026-12-12 19:52" -> "12/12/2026 19:52"
            day, _, hour = entry["date"].partition(" ")
            date = "/".join(reversed(day.split("-"))) + " " + hour
            self.listbox.insert("end", f"  {date}   ·   {entry['title']}")
        if self.entries:
            self.listbox.selection_set(0)
        self._update_buttons()

    def _selected(self):
        chosen = self.listbox.curselection()
        return self.entries[chosen[0]] if chosen else None

    def _update_buttons(self):
        """Liga os botões que fazem sentido para a linha escolhida."""
        entry = self._selected()
        self.clear_btn.configure(state="normal" if self.entries else "disabled")
        self.again_btn.configure(state="normal" if entry else "disabled")
        if not self.entries:
            self.show_btn.configure(state="disabled")
            self.info.configure(text="Ainda não há downloads no histórico.")
        elif not entry:
            self.show_btn.configure(state="disabled")
            self.info.configure(text="Escolhe uma linha.")
        elif os.path.exists(entry["path"]):
            self.show_btn.configure(state="normal")
            self.info.configure(text=entry["path"])
        else:
            self.show_btn.configure(state="disabled")
            self.info.configure(text="O ficheiro já não existe (foi movido ou apagado).")

    def _show_in_folder(self):
        entry = self._selected()
        if entry and os.path.exists(entry["path"]):
            # O Explorador quer o caminho colado a "/select," e entre aspas.
            subprocess.Popen(f'explorer /select,"{os.path.normpath(entry["path"])}"')

    def _download_again(self):
        entry = self._selected()
        if entry:
            self.on_download_again(entry["url"])
            self.destroy()

    def _clear(self):
        if not messagebox.askyesno("Limpar histórico",
                                   "Apagar a lista de downloads?\n\n"
                                   "Os ficheiros descarregados não são apagados.", parent=self):
            return
        history.clear()
        self.entries = []
        self._fill()
