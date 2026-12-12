"""Transcrições: escolher a faixa de legendas e criar o .txt limpo."""

import html
import re
import textwrap

# Variantes preferidas para alguns idiomas (a primeira é a favorita).
PREFERRED_VARIANTS = {
    "pt": ["pt-PT", "pt", "pt-BR"],
    "en": ["en", "en-GB", "en-US"],
    "es": ["es", "es-ES", "es-419"],
}


def _matching_keys(tracks, lang):
    """Chaves de `tracks` que correspondem ao idioma, pela ordem de preferência.

    Ex.: para "pt" aceita "pt-PT", "pt" e "pt-BR", mas não "pt-PT-en"
    (isso é uma tradução automática a partir do inglês).
    """
    lang = lang.strip()
    preferred = PREFERRED_VARIANTS.get(lang.lower(), [lang])
    keys = [k for k in preferred if k in tracks]
    # Outras variantes "lang-XX" (só duas partes, para não apanhar traduções).
    for key in tracks:
        parts = key.split("-")
        if parts[0].lower() == lang.lower() and len(parts) <= 2 and key not in keys:
            keys.append(key)
    return keys


def _is_translation(formats):
    """As traduções automáticas do YouTube têm "tlang=" no endereço
    (em versões antigas, um nome do tipo "Portuguese from English")."""
    return any("tlang=" in (f.get("url") or "") or " from " in (f.get("name") or "")
               for f in formats)


def _original_lang(key):
    """As legendas automáticas originais vêm como "en-orig"; devolve "en"."""
    return key[:-len("-orig")] if key.endswith("-orig") else key


AUTO = "auto"  # "Automático (idioma do vídeo)" no menu


def video_language(info):
    """Idioma falado no vídeo (ex.: "en"), ou None se não se souber.

    Primeiro o que o YouTube indica; senão, o das legendas automáticas originais
    ("en-orig"); senão, o das legendas manuais.
    """
    if info.get("language"):
        return info["language"].split("-")[0]
    for key in info.get("automatic_captions") or {}:
        if key.endswith("-orig"):
            return _original_lang(key).split("-")[0]
    manual = [k for k in (info.get("subtitles") or {}) if k != "live_chat"]
    return manual[0].split("-")[0] if manual else None


def choose_track(info, lang):
    """Escolhe a melhor faixa de legendas para `lang` (ou AUTO).

    Ordem: legendas manuais > automáticas no idioma original > tradução automática.
    Com AUTO usa o idioma do vídeo e nunca traduções (se o idioma detetado não tiver
    legendas, experimenta os outros idiomas com legendas reais).
    Devolve um dicionário {"key", "auto", "label"} ou None se não houver nenhuma.
    """
    if lang == AUTO:
        candidates = [video_language(info)] + available_languages(info)
        for code in dict.fromkeys(c for c in candidates if c):  # sem repetidos, pela ordem
            track = _choose(info, code, translate=False)
            if track:
                return track
        return None
    return _choose(info, lang)


def _choose(info, lang, translate=True):
    manual = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat"}
    auto = info.get("automatic_captions") or {}

    # 1) Legendas manuais (feitas por pessoas).
    keys = _matching_keys(manual, lang)
    if keys:
        return {"key": keys[0], "auto": False, "label": f"legendas manuais ({keys[0]})"}

    # 2) Legendas automáticas no idioma falado no vídeo.
    originals = {_original_lang(k): k for k, v in auto.items() if not _is_translation(v)}
    keys = _matching_keys(originals, lang)
    if keys:
        key = originals[keys[0]]
        return {"key": key, "auto": True, "label": f"legendas automáticas ({keys[0]})"}

    # 3) Último recurso: tradução automática feita pelo YouTube.
    if not translate:
        return None
    translations = {k: v for k, v in auto.items() if _is_translation(v)}
    keys = _matching_keys(translations, lang) or [
        k for k in translations if k.lower().startswith(lang.lower() + "-")]
    if keys:
        name = translations[keys[0]][0].get("name") or keys[0]
        return {"key": keys[0], "auto": True,
                "label": f"tradução automática do YouTube para {name}"}
    return None


def available_languages(info):
    """Lista curta dos idiomas com legendas reais (sem contar traduções)."""
    manual = [k for k in (info.get("subtitles") or {}) if k != "live_chat"]
    auto = [_original_lang(k) for k, v in (info.get("automatic_captions") or {}).items()
            if not _is_translation(v)]
    return sorted(set(manual + auto))


def subtitles_to_text(path):
    """Lê um .srt ou .vtt e devolve texto corrido, sem tempos nem repetições."""
    with open(path, encoding="utf-8", errors="replace") as f:
        raw_lines = f.read().splitlines()

    lines = []
    for line in raw_lines:
        line = line.strip()
        # Ignora cabeçalhos, números de bloco, tempos e linhas vazias.
        if (not line or line.isdigit() or "-->" in line
                or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE"))):
            continue
        line = re.sub(r"<[^>]+>", "", line)            # tira etiquetas <c>, <i>, ...
        line = html.unescape(line).replace("​", "")
        line = re.sub(r"\s+", " ", line).strip()
        # As legendas automáticas repetem a linha anterior no bloco seguinte.
        if line and (not lines or line != lines[-1]):
            lines.append(line)

    text = " ".join(lines)
    return textwrap.fill(text, width=100)  # linhas de ~100 caracteres para ler bem


def write_text_file(subtitle_path, text_path):
    """Cria o .txt limpo a partir do ficheiro de legendas."""
    with open(text_path, "w", encoding="utf-8") as f:
        f.write(subtitles_to_text(subtitle_path) + "\n")
