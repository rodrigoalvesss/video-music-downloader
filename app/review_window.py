"""Janela "Rever transcrição": três passos independentes sobre o mesmo texto."""

import os
import threading
from tkinter import filedialog, messagebox

import customtkinter as ctk

from app.settings import bring_to_front, set_window_icon

from app import review
from app import style
from app import transcript


class ReviewWindow(ctk.CTkToplevel):
    def __init__(self, master, initial_path=None):
        super().__init__(master)
        self.path = None
        self.original = ""
        self._ai_result = None

        self.title("Rever transcrição")
        set_window_icon(self)
        self.geometry("820x660")
        self.minsize(640, 480)
        self.grid_columnconfigure(0, weight=1)
        self._build()
        if initial_path and os.path.exists(initial_path):
            self._load(initial_path)
        bring_to_front(self, master)

    def _build(self):
        P, G, C = style.PAD, style.GAP, style.CARD
        top = ctk.CTkFrame(self, fg_color="transparent", border_width=0)
        top.grid(row=0, column=0, sticky="ew", padx=P, pady=(P, 0))
        top.grid_columnconfigure(0, weight=1)
        self.file_label = ctk.CTkLabel(top, text="Nenhum ficheiro aberto.", anchor="w",
                                       font=ctk.CTkFont(weight="bold"))
        self.file_label.grid(row=0, column=0, sticky="ew")
        style.secondary_button(top, text="Abrir…", width=96,
                               command=self._choose_file).grid(row=0, column=1)

        # Cartão com os três passos (independentes) e as ferramentas
        steps = ctk.CTkFrame(self)
        steps.grid(row=1, column=0, sticky="ew", padx=P, pady=(G - 4, 0))
        style.secondary_button(steps, text="1. Limpeza", width=110, command=self._clean).pack(
            side="left", padx=(C, 8), pady=C)
        style.secondary_button(steps, text="2. Glossário", width=110,
                               command=self._glossary).pack(side="left", padx=(0, 8))
        self.ai_btn = style.secondary_button(steps, text="3. Rever com IA", width=130,
                                             command=self._ai_review)
        style.secondary_button(steps, text="Chave da API…", width=116,
                               command=self._edit_key).pack(side="right", padx=(8, C))
        style.secondary_button(steps, text="Editar glossário", width=126,
                               command=self._edit_glossary).pack(side="right")
        self._update_ai_button()

        self.grid_rowconfigure(2, weight=1)
        self.textbox = ctk.CTkTextbox(self, wrap="word")
        self.textbox.grid(row=2, column=0, sticky="nsew", padx=P, pady=(G, 0))

        self.status = ctk.CTkLabel(self, text="Cada passo é independente: usa só os que quiseres.",
                                   anchor="w", justify="left", wraplength=760,
                                   text_color=style.muted())
        self.status.grid(row=3, column=0, sticky="ew", padx=P, pady=(6, 0))

        bottom = ctk.CTkFrame(self, fg_color="transparent", border_width=0)
        bottom.grid(row=4, column=0, sticky="e", padx=P, pady=G)
        style.secondary_button(bottom, text="Repor original", width=130,
                               command=self._reset).pack(side="left", padx=(0, 10))
        style.primary_button(bottom, text="Guardar revisto", width=160, height=38,
                             command=self._save).pack(side="left")

    # ----- texto -----

    def _get_text(self):
        return self.textbox.get("1.0", "end").strip()

    def _set_text(self, text):
        self.textbox.delete("1.0", "end")
        self.textbox.insert("1.0", text)

    def _choose_file(self):
        path = filedialog.askopenfilename(parent=self, title="Escolher transcrição",
                                          filetypes=[("Transcrições", "*.txt *.srt *.vtt"),
                                                     ("Todos", "*.*")])
        if path:
            self._load(path)

    def _load(self, path):
        try:
            if path.lower().endswith((".srt", ".vtt")):
                text = transcript.subtitles_to_text(path)
            else:
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read()
        except OSError as e:
            messagebox.showerror("Erro", f"Não foi possível abrir o ficheiro:\n{e}", parent=self)
            return
        self.path, self.original = path, text
        self.file_label.configure(text=os.path.basename(path))
        self._set_text(text)
        self.status.configure(text="Ficheiro aberto. Aplica os passos que quiseres e guarda.")

    def _reset(self):
        self._set_text(self.original)
        self.status.configure(text="Texto original reposto.")

    # ----- passo 1: regras -----

    def _clean(self):
        self._set_text(review.clean_rules(self._get_text()))
        self.status.configure(text="Limpeza aplicada: marcas removidas, repetições juntas, "
                                   "maiúsculas e parágrafos.")

    # ----- passo 2: glossário -----

    def _glossary(self):
        text, changes = review.apply_glossary(self._get_text(), review.load_glossary())
        self._set_text(text)
        if changes:
            listed = ", ".join(f"{a} → {b}" for a, b in changes[:12])
            more = f" (+{len(changes) - 12})" if len(changes) > 12 else ""
            self.status.configure(text=f"{len(changes)} correção(ões): {listed}{more}")
        else:
            self.status.configure(text="O glossário não encontrou nada para corrigir.")

    def _edit_glossary(self):
        GlossaryDialog(self)

    # ----- passo 3: IA -----

    def _update_ai_button(self):
        """O botão "Rever com IA" só aparece quando há uma chave guardada."""
        if review.get_api_key():
            self.ai_btn.pack(side="left", padx=(0, 8))
        else:
            self.ai_btn.pack_forget()

    def _edit_key(self):
        ApiKeyDialog(self, on_change=self._update_ai_button)

    def _ai_review(self):
        text = self._get_text()
        key = review.get_api_key()
        if not text or not key:
            return
        if not messagebox.askyesno(
                "Enviar para a API",
                f"O texto ({len(text)} caracteres) vai ser ENVIADO para a API da Anthropic "
                f"(modelo {review.REVIEW_MODEL}) para revisão.\nIsto tem custos na tua conta.\n\n"
                "Continuar?", parent=self):
            return
        self.ai_btn.configure(state="disabled")
        self.status.configure(text="A rever com IA… (pode demorar um pouco)")

        def work():
            try:
                self._ai_result = ("ok", review.review_with_ai(text, key, review.load_glossary()))
            except review.AIReviewError as e:
                self._ai_result = ("erro", str(e))
            except Exception as e:  # nada da IA pode fazer a app falhar
                self._ai_result = ("erro", f"Erro inesperado: {e}")

        threading.Thread(target=work, daemon=True).start()
        self.after(300, self._wait_ai)

    def _wait_ai(self):
        if self._ai_result is None:
            self.after(300, self._wait_ai)
            return
        kind, value = self._ai_result
        self._ai_result = None
        self.ai_btn.configure(state="normal")
        if kind == "ok":
            self._set_text(value)
            self.status.configure(text="Revisão com IA aplicada. Confirma o texto antes de guardar.")
        else:
            self.status.configure(text=f"A revisão com IA falhou: {value}")
            messagebox.showerror("Rever com IA", value, parent=self)

    # ----- guardar -----

    def _save(self):
        text = self._get_text()
        if not text:
            return
        if self.path:
            base = os.path.splitext(self.path)[0]
            if base.endswith(".revisto"):
                base = base[:-len(".revisto")]
            path = base + ".revisto.txt"
        else:
            path = filedialog.asksaveasfilename(parent=self, defaultextension=".txt",
                                                filetypes=[("Texto", "*.txt")])
            if not path:
                return
        if os.path.exists(path) and not messagebox.askyesno(
                "Ficheiro já existe", f"{os.path.basename(path)} já existe. Substituir?", parent=self):
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        self.status.configure(text=f"Guardado em {os.path.basename(path)} (o original não foi alterado).")


class GlossaryDialog(ctk.CTkToplevel):
    """Editar o glossario.json: uma linha "errado -> certo" por termo."""

    def __init__(self, master):
        super().__init__(master)
        self.title("Editar glossário")
        set_window_icon(self)
        self.geometry("460x420")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(self, text="Uma correção por linha:  errado -> certo\n"
                                f"Acrescenta {review.EXACT_TAG} no fim para só corrigir quando "
                                "aparecer igual\n(mesmas maiúsculas e acentos).",
                     anchor="w", justify="left").grid(row=0, column=0, sticky="ew",
                                                      padx=style.PAD, pady=(style.PAD, 8))
        self.textbox = ctk.CTkTextbox(self)
        self.textbox.grid(row=1, column=0, sticky="nsew", padx=style.PAD)
        self.textbox.insert("1.0", review.glossary_to_text(review.load_glossary()))
        style.primary_button(self, text="Guardar", width=120, height=38, command=self._save).grid(
            row=2, column=0, sticky="e", padx=style.PAD, pady=style.GAP)
        bring_to_front(self, master)
        self.grab_set()

    def _save(self):
        glossary = review.glossary_from_text(self.textbox.get("1.0", "end"))
        review.save_glossary(glossary)
        messagebox.showinfo("Glossário", f"Glossário guardado ({len(glossary)} termos).", parent=self)
        self.destroy()


class ApiKeyDialog(ctk.CTkToplevel):
    """Guardar ou apagar a chave da API (no Gestor de Credenciais do Windows)."""

    def __init__(self, master, on_change):
        super().__init__(master)
        self.on_change = on_change
        self.title("Chave da API da Anthropic")
        set_window_icon(self)
        self.geometry("480x220")
        self.grid_columnconfigure(0, weight=1)
        has_key = bool(review.get_api_key())
        info = ("Há uma chave guardada." if has_key else "Ainda não há chave guardada.") + (
            "\nFica no Gestor de Credenciais do Windows, nunca em ficheiros da app.\n"
            "Com chave, o botão \"Rever com IA\" envia o texto para a API da Anthropic.")
        P = style.PAD
        ctk.CTkLabel(self, text=info, justify="left", anchor="w").grid(
            row=0, column=0, columnspan=2, sticky="ew", padx=P, pady=(P, 8))
        self.entry = ctk.CTkEntry(self, show="•", placeholder_text="sk-ant-…")
        self.entry.grid(row=1, column=0, columnspan=2, sticky="ew", padx=P, pady=6)
        style.danger_button(self, text="Apagar chave", width=130, height=36,
                            command=self._delete).grid(row=2, column=0, sticky="w", padx=P, pady=P)
        style.primary_button(self, text="Guardar", width=120, height=36, command=self._save).grid(
            row=2, column=1, sticky="e", padx=P, pady=P)
        bring_to_front(self, master)
        self.grab_set()

    def _save(self):
        key = self.entry.get().strip()
        if not key:
            return
        try:
            review.set_api_key(key)
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível guardar a chave:\n{e}", parent=self)
            return
        self.on_change()
        self.destroy()

    def _delete(self):
        review.delete_api_key()
        self.on_change()
        self.destroy()
