"""Revisão de transcrições, em três passos independentes:

  1. clean_rules()     limpeza por regras (sem internet);
  2. apply_glossary()  correções do glossario.json, com correspondência aproximada;
  3. review_with_ai()  revisão opcional com a API da Anthropic (envia o texto).

Só lógica, sem interface.
"""

import json
import os
import re
import unicodedata

from app.settings import config_dir

# --------------------------------------------------------------------------
# 1) Limpeza por regras
# --------------------------------------------------------------------------

PARAGRAPH_SENTENCES = 4     # frases por parágrafo
PARAGRAPH_MAX_WORDS = 120   # corta um parágrafo sem pontuação ao fim de N palavras

# Marcas como [Música], [Aplausos], [Risos], [Music], ♪ (até 30 caracteres).
TAG_PATTERN = re.compile(r"\[[^\]\n]{1,30}\]|\((?:música|music|aplausos|applause|risos|laughter)\)|♪+",
                         re.I)


def clean_rules(text):
    """Limpeza sem IA: marcas, repetições, maiúsculas e parágrafos."""
    # Junta as linhas partidas (o .txt vem com ~100 caracteres por linha).
    text = re.sub(r"\s*\n\s*", " ", text)
    text = TAG_PATTERN.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()

    # Frase ou expressão repetida logo a seguir (comum nas legendas automáticas):
    # "vamos lá vamos lá" -> "vamos lá". Só para repetições com 2+ palavras.
    text = re.sub(r"\b(\w+(?:\W+\w+){1,11})(?:\W+\1\b)+", r"\1", text, flags=re.I)

    # Maiúscula no início do texto e depois de . ! ?
    text = re.sub(r"(^|[.!?]\s+)(\w)", lambda m: m.group(1) + m.group(2).upper(), text)

    return "\n\n".join(_paragraphs(text))


def _paragraphs(text):
    sentences = re.split(r"(?<=[.!?])\s+", text)
    paragraphs, current, words = [], [], 0
    for sentence in sentences:
        current.append(sentence)
        words += len(sentence.split())
        if len(current) >= PARAGRAPH_SENTENCES or words >= PARAGRAPH_MAX_WORDS:
            paragraphs.append(" ".join(current))
            current, words = [], 0
    if current:
        paragraphs.append(" ".join(current))

    # Parágrafos enormes sem pontuação: corta por número de palavras.
    result = []
    for p in paragraphs:
        w = p.split()
        for i in range(0, len(w), PARAGRAPH_MAX_WORDS * 2):
            result.append(" ".join(w[i:i + PARAGRAPH_MAX_WORDS * 2]))
    return result


# --------------------------------------------------------------------------
# 2) Glossário
# --------------------------------------------------------------------------

GLOSSARY_FILE = os.path.join(config_dir(), "glossario.json")

# Cada entrada: errado -> certo, ou errado -> {"certo": ..., "exato": True}.
# "exato" = só substitui se aparecer igual, com as mesmas maiúsculas e acentos.
# "Júpiter notebook" (e não só "Júpiter") para não trocar o planeta pelo programa.
DEFAULT_GLOSSARY = {
    "Park": "Spark",
    "Júpiter notebook": "Jupyter notebook",
    "Kagle": "Kaggle",
    "Rot": "Rotten Tomatoes",
    "Rotan Tomatoes": "Rotten Tomatoes",
    "Ócars": "Oscars",
    "F Silva": "Silver",
}

FUZZY_THRESHOLD = 90   # semelhança mínima (0-100) para substituir
SHORT_TERM_LEN = 6     # termos com até 6 letras só mudam se forem exatamente iguais
EXACT_TAG = "[exato]"  # marca usada na caixa "Editar glossário"

WORD = re.compile(r"\w+(?:['’-]\w+)*")


def _entry(value):
    """Normaliza uma entrada do JSON para (certo, exato)."""
    if isinstance(value, dict):
        return str(value.get("certo", "")), bool(value.get("exato", False))
    return str(value), False


def load_glossary():
    """Lê o glossário; cria-o com a lista inicial se ainda não existir."""
    if not os.path.exists(GLOSSARY_FILE):
        save_glossary(DEFAULT_GLOSSARY)
        return dict(DEFAULT_GLOSSARY)
    try:
        with open(GLOSSARY_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return {str(k): v for k, v in data.items() if str(k).strip() and _entry(v)[0]}
    except (OSError, ValueError, AttributeError):
        return dict(DEFAULT_GLOSSARY)


def save_glossary(glossary):
    with open(GLOSSARY_FILE, "w", encoding="utf-8") as f:
        json.dump(glossary, f, ensure_ascii=False, indent=2)


def glossary_to_text(glossary):
    """Formato da caixa de edição: "errado -> certo", com "[exato]" no fim se for exato."""
    lines = []
    for wrong, value in glossary.items():
        right, exact = _entry(value)
        lines.append(f"{wrong} -> {right}" + (f" {EXACT_TAG}" if exact else ""))
    return "\n".join(lines)


def glossary_from_text(text):
    glossary = {}
    for line in text.splitlines():
        if "->" not in line:
            continue
        exact = line.rstrip().lower().endswith(EXACT_TAG)
        if exact:
            line = line.rstrip()[:-len(EXACT_TAG)]
        wrong, right = (s.strip() for s in line.split("->", 1))
        if wrong and right:
            glossary[wrong] = {"certo": right, "exato": True} if exact else right
    return glossary


def _normalize(s):
    """Minúsculas, sem acentos e sem pontuação, para comparar."""
    s = unicodedata.normalize("NFKD", s.casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^\w\s]", "", s).strip()


def apply_glossary(text, glossary, threshold=FUZZY_THRESHOLD):
    """Aplica o glossário. Devolve (texto_novo, lista de (encontrado, substituto)).

    Só compara palavras inteiras (ou grupos de palavras inteiras), nunca pedaços
    de palavras: "Park" não mexe em "Sparkling" nem em "parque".
    """
    from rapidfuzz import fuzz

    words = list(WORD.finditer(text))
    used = set()            # índices de palavras já substituídas
    replacements = []       # (início, fim, substituto, encontrado)

    # Termos mais compridos primeiro ("Rotan Tomatoes" antes de "Rot").
    for wrong, value in sorted(glossary.items(), key=lambda kv: (-len(kv[0].split()), -len(kv[0]))):
        right, exact = _entry(value)
        n = len(WORD.findall(wrong))
        if n == 0:
            continue
        target, right_norm = _normalize(wrong), _normalize(right)
        # Termos curtos e entradas marcadas como exatas: só correspondência exata.
        short = exact or len(target.replace(" ", "")) <= SHORT_TERM_LEN

        for i in range(len(words) - n + 1):
            if any(j in used for j in range(i, i + n)):
                continue
            start, end = words[i].start(), words[i + n - 1].end()
            found = text[start:end]
            norm = _normalize(found)
            if norm == right_norm:
                continue  # já está certo
            # Se o termo certo começa aqui (ex.: "Rotten Tomatoes"), não tocar.
            if _normalize(text[start:start + len(right)]) == right_norm:
                continue
            if short:
                # igual, incluindo maiúsculas e acentos (espaços extra não contam)
                match = re.sub(r"\s+", " ", found) == wrong
            else:
                match = fuzz.ratio(norm, target) >= threshold
            if match:
                replacements.append((start, end, right, found))
                used.update(range(i, i + n))

    # Substitui do fim para o início para não estragar as posições.
    for start, end, right, _ in sorted(replacements, reverse=True):
        text = text[:start] + right + text[end:]
    changes = [(found, right) for start, _, right, found in sorted(replacements)]
    return text, changes


# --------------------------------------------------------------------------
# 3) Revisão com IA (Anthropic)
# --------------------------------------------------------------------------

# Modelo usado na revisão. O Sonnet é um bom equilíbrio entre qualidade e preço.
# Opção mais barata: "claude-haiku-5-5". Mais capaz (e mais caro): "claude-opus-5-5".
REVIEW_MODEL = "claude-sonnet-5-5"
KEYRING_SERVICE = "DescarregadorDeVideos"  # nome antigo da app: mudar perdia as chaves guardadas
KEYRING_USER = "anthropic_api_key"

AI_SYSTEM_PROMPT = (
    "És um revisor de transcrições automáticas de vídeos. Corrige apenas erros de "
    "reconhecimento de fala (palavras mal ouvidas, nomes próprios e termos técnicos), "
    "pontuação e maiúsculas. Mantém o idioma, o sentido, a ordem e o estilo do orador: "
    "não resumas, não acrescentes informação e não traduzas. Mantém a divisão em "
    "parágrafos. Responde apenas com o texto revisto, sem comentários."
)


class AIReviewError(Exception):
    """Erro da revisão com IA, já com mensagem em português."""


# A chave fica no Gestor de Credenciais do Windows (via keyring), nunca no
# código nem no settings.json (que está numa pasta sincronizada pelo OneDrive).

def get_api_key():
    try:
        import keyring
        return keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
    except Exception:
        return None


def set_api_key(key):
    import keyring
    keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key.strip())


def delete_api_key():
    try:
        import keyring
        keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
    except Exception:
        pass


def review_with_ai(text, api_key, glossary=None):
    """Envia o texto para a API da Anthropic e devolve o texto revisto.
    Lança AIReviewError com uma mensagem clara se alguma coisa falhar."""
    import anthropic

    prompt = text
    if glossary:  # o glossário ajuda o modelo com os termos certos
        terms = ", ".join(sorted({_entry(v)[0] for v in glossary.values()}))
        prompt = f"Termos que podem aparecer no texto: {terms}\n\n<transcricao>\n{text}\n</transcricao>"
    else:
        prompt = f"<transcricao>\n{text}\n</transcricao>"

    # Se o modelo recusar, a API tenta automaticamente outro modelo.
    # (O Haiku não tem esta opção, por isso só se pede nos outros modelos.)
    extra = {}
    if "haiku" not in REVIEW_MODEL:
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}

    client = anthropic.Anthropic(api_key=api_key)
    try:
        # Streaming evita limites de tempo em textos longos.
        with client.beta.messages.stream(
            model=REVIEW_MODEL,
            max_tokens=64000,
            output_config={"effort": "medium"},
            **extra,
            system=AI_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            message = stream.get_final_message()
    except anthropic.AuthenticationError:
        raise AIReviewError("A chave da API é inválida ou foi revogada.")
    except anthropic.PermissionDeniedError:
        raise AIReviewError("A chave da API não tem permissão para usar este modelo.")
    except anthropic.RateLimitError:
        raise AIReviewError("Limite de pedidos da API atingido. Tenta daqui a pouco.")
    except anthropic.APIStatusError as e:
        raise AIReviewError(f"A API devolveu um erro ({e.status_code}). Tenta mais tarde.")
    except anthropic.APIConnectionError:
        raise AIReviewError("Sem ligação à API da Anthropic. Verifica a internet.")

    if message.stop_reason == "refusal":
        raise AIReviewError("O modelo recusou rever este texto.")
    result = "".join(b.text for b in message.content if b.type == "text").strip()
    if message.stop_reason == "max_tokens":
        raise AIReviewError("O texto é demasiado longo para uma só revisão.")
    if not result:
        raise AIReviewError("A API não devolveu texto.")
    return result
