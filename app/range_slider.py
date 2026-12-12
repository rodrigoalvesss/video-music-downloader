"""Barra com duas pegas (início e fim), para escolher o excerto de um vídeo.

O CustomTkinter só tem barras com uma pega, por isso esta é desenhada num
Canvas do tkinter, com as cores do tema (as mesmas da CTkSlider).

- Arrastar uma pega muda o início ou o fim.
- Arrastar a parte colorida move o excerto inteiro, sem mudar o tamanho.
- Clicar fora das pegas leva a pega mais próxima até ali.
"""

import tkinter as tk

import customtkinter as ctk

MIN_LENGTH = 1  # o excerto tem pelo menos 1 segundo


def value_to_x(value, duration, left, width):
    """Segundos -> posição na barra (em píxeis)."""
    if duration <= 0:
        return left
    return left + value / duration * width


def x_to_value(x, duration, left, width):
    """Posição na barra -> segundos (inteiros, entre 0 e a duração)."""
    if width <= 0 or duration <= 0:
        return 0
    fraction = min(max((x - left) / width, 0.0), 1.0)
    return round(fraction * duration)


def drag_range(kind, value, start, end, duration, offset=0):
    """Novo (início, fim) depois de arrastar `kind` ("start", "end" ou "move") até `value`.
    Em "move", `offset` é a distância (em segundos) entre o clique e o início."""
    if kind == "start":
        return max(0, min(value, end - MIN_LENGTH)), end
    if kind == "end":
        return start, min(duration, max(value, start + MIN_LENGTH))
    length = end - start  # "move": o tamanho fica igual
    new_start = min(max(value - offset, 0), duration - length)
    return new_start, new_start + length


class RangeSlider(ctk.CTkFrame):
    """`command(início, fim)` é chamada sempre que o utilizador arrasta."""

    def __init__(self, master, command=None, height=26, **kw):
        super().__init__(master, fg_color="transparent", border_width=0, height=height, **kw)
        self.command = command
        self.duration = 0
        self.start = self.end = 0
        self._drag = None    # "start", "end", "move" ou None
        self._offset = 0     # em "move": segundos entre o clique e o início
        scale = self._get_widget_scaling()
        self._radius = round(8 * scale)       # raio das pegas
        self._track = round(6 * scale)        # espessura da barra
        self.canvas = tk.Canvas(self, height=round(height * scale), highlightthickness=0, bd=0,
                                cursor="hand2")
        self.canvas.pack(fill="x", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self._redraw())
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)

    # ----- valores -----

    def set_duration(self, duration):
        """Novo vídeo: a barra vai de 0 à duração, com as pegas nas pontas."""
        self.duration = max(int(duration), MIN_LENGTH)
        self.start, self.end = 0, self.duration
        self._redraw()

    def set_range(self, start, end):
        """Muda as pegas (ex.: quando se escreve nos campos). Não chama `command`."""
        start = max(0, min(int(start), self.duration - MIN_LENGTH))
        end = min(self.duration, max(int(end), start + MIN_LENGTH))
        self.start, self.end = start, end
        self._redraw()

    # ----- desenho -----

    def _geometry(self):
        """(esquerda, largura, meio) da barra dentro do canvas."""
        left = self._radius + 2
        width = max(self.canvas.winfo_width() - 2 * left, 1)
        return left, width, self.canvas.winfo_height() / 2

    def _color(self, key):
        return self._apply_appearance_mode(ctk.ThemeManager.theme["CTkSlider"][key])

    def _redraw(self):
        c = self.canvas
        c.delete("all")
        c.configure(bg=self._apply_appearance_mode(self._detect_color_of_master()))
        left, width, mid = self._geometry()
        t, r = self._track / 2, self._radius
        c.create_line(left, mid, left + width, mid, width=self._track, capstyle="round",
                      fill=self._color("fg_color"))
        x1 = value_to_x(self.start, self.duration, left, width)
        x2 = value_to_x(self.end, self.duration, left, width)
        c.create_rectangle(x1, mid - t, x2, mid + t, width=0, fill=self._color("progress_color"))
        for x in (x1, x2):
            c.create_oval(x - r, mid - r, x + r, mid + r, width=0, fill=self._color("button_color"))

    def _set_appearance_mode(self, mode_string):
        super()._set_appearance_mode(mode_string)
        self._redraw()  # tema claro/escuro: redesenha com as cores novas

    # ----- rato -----

    def _press(self, event):
        if not self.duration:
            return
        left, width, _mid = self._geometry()
        x1 = value_to_x(self.start, self.duration, left, width)
        x2 = value_to_x(self.end, self.duration, left, width)
        value = x_to_value(event.x, self.duration, left, width)
        near = self._radius * 1.6
        if abs(event.x - x2) <= near and abs(event.x - x2) <= abs(event.x - x1):
            self._drag = "end"
        elif abs(event.x - x1) <= near:
            self._drag = "start"
        elif x1 < event.x < x2:
            self._drag, self._offset = "move", value - self.start
        else:  # fora das pegas: a mais próxima salta para ali
            self._drag = "start" if abs(event.x - x1) < abs(event.x - x2) else "end"
            self._motion(event)

    def _motion(self, event):
        if not self._drag:
            return
        left, width, _mid = self._geometry()
        value = x_to_value(event.x, self.duration, left, width)
        new = drag_range(self._drag, value, self.start, self.end, self.duration, self._offset)
        if new != (self.start, self.end):
            self.start, self.end = new
            self._redraw()
            if self.command:
                self.command(self.start, self.end)

    def _release(self, _event):
        self._drag = None
