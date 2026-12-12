"""Transcrição no PC (faster-whisper), para vídeos que não têm legendas no site.

Corre no processador, sem internet e sem custos. O modelo de voz ("small", ~460 MB)
fica na pasta de cache da Hugging Face (%USERPROFILE%\\.cache\\huggingface) e só é
descarregado da primeira vez, depois de o utilizador confirmar.
"""

import importlib.util
import subprocess
import threading

MODEL = "small"                         # "base" é mais rápido, "medium" é mais certo
MODEL_REPO = "Systran/faster-whisper-small"
MODEL_SIZE_MB = 460

_model = None                 # o modelo demora uns segundos a carregar: guarda-se
_model_lock = threading.Lock()


def is_available():
    """True se o faster-whisper está instalado (sem o importar, que é lento)."""
    return importlib.util.find_spec("faster_whisper") is not None


def model_is_downloaded():
    try:
        from huggingface_hub import try_to_load_from_cache
        return isinstance(try_to_load_from_cache(MODEL_REPO, "model.bin"), str)
    except Exception:
        return False


def _load_model():
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel
            # int8: mais rápido no processador e com quase a mesma qualidade.
            _model = WhisperModel(MODEL, device="cpu", compute_type="int8")
        return _model


SAMPLE_RATE = 16000  # o Whisper ouve áudio mono a 16 kHz


def _load_audio(media_path):
    """Lê o áudio com o ffmpeg (mono, 16 kHz) e devolve-o como lista de números.

    O faster-whisper sabe ler ficheiros sozinho (com o PyAV), mas as versões novas
    do PyAV deixaram de aceitar uma opção que ele usa; o ffmpeg já é preciso na app.
    """
    import numpy as np
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", media_path, "-f", "s16le", "-ac", "1",
         "-ar", str(SAMPLE_RATE), "-"],
        capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode != 0 or not result.stdout:
        error = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError("o ffmpeg não conseguiu ler o áudio" + (f": {error[-1]}" if error else ""))
    return np.frombuffer(result.stdout, np.int16).astype(np.float32) / 32768.0


def _stamp(seconds):
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def transcribe(media_path, srt_path, language=None, on_progress=None, should_stop=None,
               music=False, on_stage=None):
    """Ouve o áudio de `media_path` e grava as legendas em `srt_path`.

    language: código como "pt" ou None (deteta sozinho).
    music: True para vídeos de música (ver as opções em baixo).
    on_progress(fração, posição, total): chamada à medida que avança (posição e
        total em segundos de áudio); a primeira vez com 0, quando começa a escrever.
    on_stage(texto): diz o que está a fazer antes disso ("A ler o áudio…").
    should_stop(): se devolver True, lança InterruptedError (botão Cancelar).
    Devolve o código do idioma falado (ex.: "en").
    """
    stage = on_stage or (lambda _text: None)
    stage("A ler o áudio…")
    audio = _load_audio(media_path)
    stage("A carregar o modelo de voz…")
    model = _load_model()
    stage("A procurar as partes com voz e o idioma…")
    # vad_filter: salta silêncios e música sem voz (menos texto inventado). Mas
    # também salta o canto, por isso fica desligado nas músicas; nelas também não
    # se usa o texto anterior como contexto (o Whisper repetia os refrões).
    segments, info = model.transcribe(audio, language=language, vad_filter=not music,
                                      condition_on_previous_text=not music)
    if on_progress and info.duration:
        on_progress(0.0, 0, info.duration)
    blocks = []
    for segment in segments:  # os segmentos vão sendo calculados um a um
        if should_stop and should_stop():
            raise InterruptedError()
        text = segment.text.strip()
        if text:
            blocks.append(f"{len(blocks) + 1}\n{_stamp(segment.start)} --> "
                          f"{_stamp(segment.end)}\n{text}\n")
        if on_progress and info.duration:
            position = min(segment.end, info.duration)
            on_progress(position / info.duration, position, info.duration)
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(blocks))
    return info.language
