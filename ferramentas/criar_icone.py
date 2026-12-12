"""Gera recursos/icon.ico (quadrado azul arredondado com uma seta de download).

Só usa a biblioteca padrão do Python. Corre uma vez:  python ferramentas\\criar_icone.py
Para mudar as cores, altera BG_TOP / BG_BOTTOM / FG.
"""

import os
import struct
import zlib

SIZES = (16, 24, 32, 48, 64, 128, 256)
BG_TOP = (70, 136, 180)      # azul-acinzentado do tema (topo do degradê)
BG_BOTTOM = (43, 94, 130)    # mais escuro (fundo do degradê)
FG = (255, 255, 255)         # seta
SUPER = 4                    # sobreamostragem para bordas suaves


def _inside(x, y):
    """Devolve 'bg', 'fg' ou None para um ponto em coordenadas 0..1."""
    # quadrado de cantos arredondados (raio 0.22)
    r, m = 0.22, 0.04
    cx = min(max(x, m + r), 1 - m - r)
    cy = min(max(y, m + r), 1 - m - r)
    if (x - cx) ** 2 + (y - cy) ** 2 > r * r or not (m <= x <= 1 - m and m <= y <= 1 - m):
        return None
    # haste da seta
    if 0.43 <= x <= 0.57 and 0.20 <= y <= 0.52:
        return "fg"
    # ponta da seta (triângulo)
    if 0.46 <= y <= 0.70 and abs(x - 0.5) <= (0.70 - y) * 1.05:
        return "fg"
    # barra por baixo
    if 0.25 <= x <= 0.75 and 0.76 <= y <= 0.84:
        return "fg"
    return "bg"


def _pixels(size):
    rows = []
    n = SUPER * SUPER
    for py in range(size):
        row = bytearray()
        for px in range(size):
            acc = [0, 0, 0, 0]
            for sy in range(SUPER):
                for sx in range(SUPER):
                    x = (px + (sx + 0.5) / SUPER) / size
                    y = (py + (sy + 0.5) / SUPER) / size
                    kind = _inside(x, y)
                    if kind is None:
                        continue
                    if kind == "fg":
                        c = FG
                    else:
                        c = tuple(int(a + (b - a) * y) for a, b in zip(BG_TOP, BG_BOTTOM))
                    for i in range(3):
                        acc[i] += c[i]
                    acc[3] += 1
            alpha = acc[3]
            if alpha:
                row += bytes((acc[0] // alpha, acc[1] // alpha, acc[2] // alpha, 255 * alpha // n))
            else:
                row += bytes(4)
        rows.append(bytes(row))
    return rows


def _png(size):
    raw = b"".join(b"\x00" + r for r in _pixels(size))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # RGBA de 8 bits
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def _bmp(size):
    """Imagem no formato clássico do .ico (BMP de 32 bits + máscara), que todas as
    partes do Windows leem bem. As linhas vão de baixo para cima."""
    rows = _pixels(size)
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    color = bytearray()
    for r in reversed(rows):
        for i in range(0, len(r), 4):
            red, green, blue, alpha = r[i:i + 4]
            color += bytes((blue, green, red, alpha))          # o BMP guarda BGRA
    mask_row = ((size + 31) // 32) * 4                         # cada linha da máscara: múltiplo de 4 bytes
    mask = bytes(mask_row * size)                              # tudo 0: a transparência vem do alfa
    return header + bytes(color) + mask


def make_ico(path=None):
    # Por defeito escreve em ../recursos/icon.ico (ao lado do theme.json).
    if path is None:
        here = os.path.dirname(os.path.abspath(__file__))
        path = os.path.normpath(os.path.join(here, os.pardir, "recursos", "icon.ico"))
    # BMP até 128 px; PNG só no de 256 px (assim o ficheiro fica pequeno).
    images = [_png(s) if s >= 256 else _bmp(s) for s in SIZES]
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for size, data in zip(SIZES, images):
        dim = 0 if size >= 256 else size  # 0 significa 256 no formato ICO
        out += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    with open(path, "wb") as f:
        f.write(out + b"".join(images))
    return path


if __name__ == "__main__":
    print("Criado:", make_ico())
