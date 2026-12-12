"""Janela "Letra da música": confirmar a música, pesquisar, rever e guardar."""

import os
import threading
import webbrowser
from tkinter import messagebox

import customtkinter as ctk

from app.settings import bring_to_front, set_window_icon

from app import lyrics
from app import style


class LyricsWindow(ctk.CTkToplevel):
    """Mostra, uma de cada vez, as músicas descarregadas (lista `items`)."""

    def __init__(self, master, items):
        super().__init__(master)
        self.items = items
        self.index = 0
        self.sources = {}       # rótulo -> texto da letra
        self._results = {}      # número da pesquisa -> resultado (vem de outra thread)
        self._search_id = 0     # número da pesquisa mais recente

        self.title("Letra da música")
        set_window_icon(self)
        self.geometry("720x660")
        self.minsize(580, 500)
        self.grid_columnconfigure(0, weight=1)
        self._build()
        self._load_item()
        bring_to_front(self, master)

    def _build(self):
        P, G, C = style.PAD, style.GAP, style.CARD
        self.header = ctk.CTkLabel(self, text="", anchor="w", font=ctk.CTkFont(weight="bold"))
        self.header.grid(row=0, column=0, sticky="ew", padx=P, pady=(P, 0))

        # Cartão com a música a pesquisar
        song = ctk.CTkFrame(self)
        song.grid(row=1, column=0, sticky="ew", padx=P, pady=(G - 4, 0))
        song.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(song, text="Artista:").grid(row=0, column=0, sticky="w", padx=(C, 8), pady=(C, 6))
        self.artist_entry = ctk.CTkEntry(song)
        self.artist_entry.grid(row=0, column=1, sticky="ew", pady=(C, 6))
        ctk.CTkLabel(song, text="Música:").grid(row=1, column=0, sticky="w", padx=(C, 8), pady=(0, C))
        self.track_entry = ctk.CTkEntry(song)
        self.track_entry.grid(row=1, column=1, sticky="ew", pady=(0, C))
        self.search_btn = style.secondary_button(song, text="Pesquisar", width=150,
                                                 command=self._search)
        self.search_btn.grid(row=0, column=2, padx=C, pady=(C, 6))
        style.secondary_button(song, text="Procurar no Genius", width=150,
                               command=self._open_genius).grid(row=1, column=2, padx=C, pady=(0, C))

        self.source_selector = ctk.CTkSegmentedButton(self, values=["—"],
                                                      command=self._on_source_chosen)
        self.source_selector.grid(row=2, column=0, sticky="w", padx=P, pady=(G, 6))
        # Na mesma linha, à direita: põe na caixa a letra que copiaste (ex.: do Genius).
        style.secondary_button(self, text="Colar letra", width=130,
                               command=self._paste).grid(row=2, column=0, sticky="e",
                                                         padx=P, pady=(G, 6))

        self.grid_rowconfigure(3, weight=1)
        self.textbox = ctk.CTkTextbox(self, wrap="word")
        self.textbox.grid(row=3, column=0, sticky="nsew", padx=P)

        self.status = ctk.CTkLabel(self, text="", anchor="w", justify="left",
                                   text_color=style.muted())
        self.status.grid(row=4, column=0, sticky="ew", padx=P, pady=(6, 0))

        buttons = ctk.CTkFrame(self, fg_color="transparent", border_width=0)
        buttons.grid(row=5, column=0, sticky="e", padx=P, pady=G)
        style.secondary_button(buttons, text="Ignorar", width=110,
                               command=self._next).pack(side="left", padx=(0, 10))
        style.primary_button(buttons, text="Guardar", width=140, height=38,
                             command=self._save).pack(side="left")

    # ----- música atual -----

    def _load_item(self):
        item = self.items[self.index]
        artist, track, origin = lyrics.detect_song(item["info"])
        reason = lyrics.music_reason(item["info"])
        music = f" · música ({reason})" if reason else ""
        self.header.configure(text=f"[{self.index + 1}/{len(self.items)}] "
                                   f"{os.path.basename(item['media_path'])}{music}")
        for entry, value in ((self.artist_entry, artist), (self.track_entry, track)):
            entry.delete(0, "end")
            entry.insert(0, value or "")
        self.sources = {}
        self.source_selector.configure(values=["—"])
        self.source_selector.set("—")
        self.textbox.delete("1.0", "end")
        self.status.configure(text=f"Campos preenchidos a partir dos {origin}. "
                                   "Confirma ou corrige e carrega em Pesquisar.")
        if track:
            self._search()  # pesquisa logo; se os campos estiverem errados, corrige e repete

    # ----- pesquisa (numa thread, para a janela não bloquear) -----

    def _search(self):
        artist, track = self.artist_entry.get().strip(), self.track_entry.get().strip()
        if not track:
            messagebox.showinfo("Falta a música", "Escreve pelo menos o nome da música.", parent=self)
            return
        self.search_btn.configure(state="disabled")
        self.status.configure(text="A pesquisar…")
        info = self.items[self.index]["info"]
        self._search_id += 1          # cada pesquisa tem um número; resultados antigos são ignorados
        search_id = self._search_id

        def work():
            desc, _report = lyrics.find_lyrics_in_description(info.get("description"))
            lrc = genius = None
            errors = []
            try:
                lrc = lyrics.search_lrclib(artist, track, info.get("duration"))
            except (OSError, ValueError) as e:  # sem internet ou resposta inválida
                errors.append(f"LRCLIB indisponível ({e.__class__.__name__}).")
            try:
                genius = lyrics.search_genius(artist, track)
            except (OSError, ValueError, KeyError) as e:  # bloqueado ou a página mudou
                errors.append(f"Genius indisponível ({e.__class__.__name__}); "
                              "usa Procurar no Genius e Colar letra.")
            self._results[search_id] = (desc, lrc, genius, " ".join(errors))

        threading.Thread(target=work, daemon=True).start()
        self.after(200, lambda: self._wait_result(search_id))

    def _wait_result(self, search_id):
        if not self.winfo_exists() or search_id != self._search_id:
            return  # janela fechada, ou já há uma pesquisa mais recente (ex.: outra música)
        result = self._results.pop(search_id, None)
        if result is None:
            self.after(200, lambda: self._wait_result(search_id))
            return
        desc, lrc, genius, error = result
        self.search_btn.configure(state="normal")

        # Ordem do seletor: a letra sincronizada primeiro (é a única que dá o .srt para o VLC).
        self.sources = {}
        if lrc and lrc["synced"]:
            self.sources["LRCLIB (sincronizada)"] = lrc["text"]
        if desc:
            self.sources[f"Descrição (pontuação {desc['score']})"] = desc["text"]
        if genius:
            self.sources["Genius"] = genius["text"]
        if lrc and not lrc["synced"]:
            self.sources["LRCLIB (simples)"] = lrc["text"]

        if not self.sources:
            self.source_selector.configure(values=["—"])
            self.source_selector.set("—")
            self.textbox.delete("1.0", "end")
            self.status.configure(text="Letra não encontrada. Para a pôr à mão: 1) Procurar no "
                                       "Genius  2) copia a letra no browser  3) Colar letra  "
                                       "4) Guardar." + (f"\n{error}" if error else ""))
            return

        labels = list(self.sources)
        self.source_selector.configure(values=labels)
        self.source_selector.set(labels[0])
        self._on_source_chosen(labels[0])
        text = "Escolhe a fonte acima. " if len(labels) > 1 else ""
        self.status.configure(text=text + "Revê e edita a letra antes de guardar."
                                          + (f"\n{error}" if error else ""))

    def _on_source_chosen(self, label):
        if label in self.sources:
            self.textbox.delete("1.0", "end")
            self.textbox.insert("1.0", self.sources[label])

    def _open_genius(self):
        url = lyrics.genius_search_url(self.artist_entry.get().strip(),
                                       self.track_entry.get().strip())
        webbrowser.open(url)
        self.status.configure(text="No browser, copia a letra (Ctrl+C) e depois carrega em "
                                   "«Colar letra».")

    def _paste(self):
        """Cola a letra copiada pelo utilizador, sem as linhas que não são letra."""
        try:
            copied = self.clipboard_get()
        except Exception:  # área de transferência vazia ou com uma imagem
            copied = ""
        text, removed = lyrics.clean_pasted_lyrics(copied)
        if not text:
            messagebox.showinfo("Nada para colar", "Copia primeiro a letra (Ctrl+C) no browser.",
                                parent=self)
            return
        self.textbox.delete("1.0", "end")
        self.textbox.insert("1.0", text)
        self.source_selector.configure(values=["Colada"])
        self.source_selector.set("Colada")
        note = f" Tirei {removed} linha(s) que não eram letra." if removed else ""
        self.status.configure(text=f"Letra colada.{note} Revê e carrega em Guardar.")

    # ----- guardar -----

    def _save(self):
        text = self.textbox.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo("Sem letra", "Não há letra para guardar.", parent=self)
            return
        item = self.items[self.index]
        path = lyrics.lyrics_path(item["media_path"], text)
        if os.path.exists(path) and not messagebox.askyesno(
                "Ficheiro já existe", f"{os.path.basename(path)} já existe. Substituir?", parent=self):
            return
        try:
            lyrics.save_lyrics(item["media_path"], text)
            if item["is_mp3"]:
                lyrics.embed_in_mp3(item["media_path"], self.artist_entry.get().strip(),
                                    self.track_entry.get().strip(), text)
        except Exception as e:
            messagebox.showerror("Erro ao guardar", f"Não foi possível guardar a letra:\n{e}",
                                 parent=self)
            return
        if item["is_mp3"]:
            extra = " e embebida no MP3"
        elif lyrics.is_synced(text):
            extra = " e em .srt (legendas para o VLC)"
            if item.get("embed"):  # extra "Legendas dentro do vídeo"
                from app.downloader import embed_subtitles
                srt_path = os.path.splitext(item["media_path"])[0] + ".srt"
                try:
                    embed_subtitles(item["media_path"], srt_path, "und", "Letra")
                    extra += " e dentro do vídeo (faixa «Letra»)"
                except Exception as e:
                    extra += f".\n\nNão foi possível pô-la dentro do vídeo: {e}"
        else:
            extra = ""
        messagebox.showinfo("Letra guardada", f"Guardada em {os.path.basename(path)}{extra}.",
                            parent=self)
        self._next()

    def _next(self):
        self.index += 1
        if self.index >= len(self.items):
            self.destroy()
        else:
            self._load_item()
