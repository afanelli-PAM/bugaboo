"""
text_extractor.py — Estrazione testo grezzo da documenti di vario formato.

Formati supportati:
  Testo semplice : .txt, .md, .rst, .csv
  Office         : .docx, .xlsx, .pptx
  PDF            : .pdf
  Codice         : .py, .js, .ts, .html, .css, .json, .xml, .yaml, .yml
  eBook          : .epub
  Rich text      : .rtf
"""

import os
import re

# Numero massimo di caratteri da inviare all'LLM (≈3000 token per gpt-4o)
MAX_CHARS = 12_000

# Tutti i formati supportati
TEXT_EXTENSIONS = {
    ".txt", ".md", ".rst", ".csv",
    ".py", ".js", ".ts", ".html", ".css",
    ".json", ".xml", ".yaml", ".yml",
    ".docx", ".xlsx", ".pptx",
    ".pdf", ".epub", ".rtf",
}

# ─── ESTRATTORI PER FORMATO ───────────────────────────────────────────────────

def _extract_plain(file_path: str) -> str:
    """Testo semplice e codice: prova vari encoding."""
    for enc in ("utf-8", "utf-8-sig", "latin-1", "cp1252"):
        try:
            with open(file_path, "r", encoding=enc) as fh:
                return fh.read()
        except UnicodeDecodeError:
            continue
    raise ValueError("Impossibile decodificare il file con encoding noti.")


def _extract_docx(file_path: str) -> str:
    try:
        from docx import Document
    except ImportError:
        raise ImportError("python-docx non installato. Eseguire: pip install python-docx")

    doc = Document(file_path)
    parts = []
    # Paragrafi principali
    for p in doc.paragraphs:
        if p.text.strip():
            parts.append(p.text)
    # Testo nelle tabelle
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append("\t".join(cells))
    return "\n\n".join(parts)


def _extract_xlsx(file_path: str) -> str:
    try:
        import openpyxl
    except ImportError:
        raise ImportError("openpyxl non installato. Eseguire: pip install openpyxl")

    wb   = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    rows = []
    for sheet in wb.worksheets:
        rows.append(f"[Foglio: {sheet.title}]")
        for row in sheet.iter_rows(values_only=True):
            cells = [str(c) for c in row if c is not None and str(c).strip()]
            if cells:
                rows.append("\t".join(cells))
    wb.close()
    return "\n".join(rows)


def _extract_pptx(file_path: str) -> str:
    try:
        from pptx import Presentation
    except ImportError:
        raise ImportError("python-pptx non installato. Eseguire: pip install python-pptx")

    prs   = Presentation(file_path)
    slides = []
    for i, slide in enumerate(prs.slides, 1):
        texts = []
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                texts.append(shape.text.strip())
        if texts:
            slides.append(f"[Slide {i}]\n" + "\n".join(texts))
    return "\n\n".join(slides)


def _extract_pdf(file_path: str) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ImportError("pypdf non installato. Eseguire: pip install pypdf")

    reader = PdfReader(file_path)
    pages  = []
    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        if text.strip():
            pages.append(f"[Pagina {i + 1}]\n{text}")
    return "\n\n".join(pages)


def _extract_epub(file_path: str) -> str:
    try:
        import ebooklib
        from ebooklib import epub
    except ImportError:
        raise ImportError("ebooklib non installato. Eseguire: pip install ebooklib")

    from html.parser import HTMLParser

    class _StripHTML(HTMLParser):
        def __init__(self):
            super().__init__()
            self._parts: list[str] = []
            self._in_skip = False

        def handle_starttag(self, tag, attrs):
            if tag in ("script", "style"):
                self._in_skip = True

        def handle_endtag(self, tag):
            if tag in ("script", "style"):
                self._in_skip = False

        def handle_data(self, data):
            if not self._in_skip and data.strip():
                self._parts.append(data.strip())

    book  = epub.read_epub(file_path)
    parts = []
    for item in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
        html_content = item.get_content().decode("utf-8", errors="replace")
        parser = _StripHTML()
        parser.feed(html_content)
        if parser._parts:
            parts.append(" ".join(parser._parts))
    return "\n\n".join(parts)


def _extract_rtf(file_path: str) -> str:
    try:
        from striprtf.striprtf import rtf_to_text
    except ImportError:
        raise ImportError("striprtf non installato. Eseguire: pip install striprtf")

    with open(file_path, "r", encoding="utf-8", errors="replace") as fh:
        return rtf_to_text(fh.read())


# ─── DISPATCHER ───────────────────────────────────────────────────────────────

_PLAIN_EXTS = {
    ".txt", ".md", ".rst", ".csv",
    ".py", ".js", ".ts", ".html", ".css",
    ".json", ".xml", ".yaml", ".yml",
}

def _dispatch(file_path: str) -> str:
    ext = os.path.splitext(file_path)[1].lower()
    if ext in _PLAIN_EXTS:
        return _extract_plain(file_path)
    if ext == ".docx":
        return _extract_docx(file_path)
    if ext == ".xlsx":
        return _extract_xlsx(file_path)
    if ext == ".pptx":
        return _extract_pptx(file_path)
    if ext == ".pdf":
        return _extract_pdf(file_path)
    if ext == ".epub":
        return _extract_epub(file_path)
    if ext == ".rtf":
        return _extract_rtf(file_path)
    # Fallback: prova come testo plain
    return _extract_plain(file_path)


# ─── FUNZIONI PUBBLICHE ───────────────────────────────────────────────────────

def extract_text(file_path: str) -> dict:
    """
    Estrae il testo grezzo dal documento e restituisce un dizionario con:
      raw_text, char_count, word_count, language_hint, format,
      extraction_error, truncated
    """
    ext    = os.path.splitext(file_path)[1].lower()
    result = {
        "raw_text":         "",
        "char_count":       0,
        "word_count":       0,
        "language_hint":    "unknown",
        "format":           ext.lstrip("."),
        "extraction_error": None,
        "truncated":        False,
    }
    try:
        raw = _dispatch(file_path)
        raw = raw.strip()
        result["raw_text"]   = raw
        result["char_count"] = len(raw)
        result["word_count"] = len(raw.split())
        result["language_hint"] = _guess_language(raw[:500])
    except Exception as exc:
        result["extraction_error"] = str(exc)
    return result


def get_analysis_chunks(raw_text: str, max_chars: int = MAX_CHARS) -> list:
    """
    Se il testo è <= max_chars: restituisce [raw_text].
    Altrimenti: strategia head + mid + tail per campionare il documento.
    """
    if len(raw_text) <= max_chars:
        return [raw_text]

    third     = max_chars // 3
    head      = raw_text[:third]
    mid_start = (len(raw_text) - third) // 2
    mid       = raw_text[mid_start: mid_start + third]
    tail      = raw_text[-third:]

    combined = (
        "[ESTRATTO: INIZIO DEL DOCUMENTO]\n" + head + "\n\n"
        "[ESTRATTO: META DEL DOCUMENTO]\n"   + mid  + "\n\n"
        "[ESTRATTO: FINE DEL DOCUMENTO]\n"   + tail
    )
    return [combined]


def build_text_metadata(file_path: str, raw_text: str) -> dict:
    """
    Calcola segnali forensi statistici sul testo estratto.
    """
    words      = raw_text.split()
    word_count = len(words)
    char_count = len(raw_text)
    lines      = raw_text.splitlines()

    # Lunghezza media delle frasi (parole)
    sentences  = re.split(r'[.!?]+', raw_text)
    sentences  = [s.strip() for s in sentences if s.strip()]
    avg_sent   = (
        sum(len(s.split()) for s in sentences) / len(sentences)
        if sentences else 0.0
    )

    # Diversità lessicale (type/token ratio)
    vocab      = set(w.lower().strip(".,;:!?\"'()[]{}") for w in words)
    lex_div    = len(vocab) / word_count if word_count > 0 else 0.0

    # Densità punteggiatura
    punct      = sum(1 for c in raw_text if c in ".,;:!?")
    punct_den  = punct / char_count if char_count > 0 else 0.0

    # Uppercase ratio
    upper_cnt  = sum(1 for c in raw_text if c.isupper())
    upper_rat  = upper_cnt / char_count if char_count > 0 else 0.0

    # Repetition score: frequenza delle 10 parole più comuni (escluse stopword)
    STOPWORDS  = {"the","a","an","and","or","but","in","on","at","to","for",
                  "of","with","is","are","was","were","il","la","lo","i","gli",
                  "le","un","una","e","di","da","in","con","su","per","tra","fra",
                  "che","non","si","del","della","dei","delle","degli"}
    freq: dict = {}
    for w in words:
        w_clean = w.lower().strip(".,;:!?\"'()[]{}—-")
        if w_clean and w_clean not in STOPWORDS and len(w_clean) > 2:
            freq[w_clean] = freq.get(w_clean, 0) + 1
    top10 = sorted(freq.values(), reverse=True)[:10]
    rep_score = (sum(top10) / word_count) if word_count > 0 and top10 else 0.0

    # URL e code block presenti?
    has_urls    = bool(re.search(r'https?://', raw_text))
    has_code    = bool(re.search(r'```|def |function |class |import |#include', raw_text))

    truncated   = char_count > MAX_CHARS
    ext         = os.path.splitext(file_path)[1].lower()

    return {
        "file_size_bytes":  os.path.getsize(file_path),
        "format":           ext.lstrip("."),
        "char_count":       char_count,
        "word_count":       word_count,
        "line_count":       len(lines),
        "avg_word_length":  (sum(len(w) for w in words) / word_count) if word_count else 0.0,
        "lexical_diversity": round(lex_div, 4),
        "punctuation_density": round(punct_den, 4),
        "uppercase_ratio":  round(upper_rat, 4),
        "avg_sentence_length": round(avg_sent, 2),
        "has_urls":         has_urls,
        "has_code_blocks":  has_code,
        "repetition_score": round(rep_score, 4),
        "truncated":        truncated,
    }


# ─── UTILITIES ────────────────────────────────────────────────────────────────

def _guess_language(sample: str) -> str:
    """Euristica leggera: conta parole chiave IT/EN/FR/DE/ES."""
    sample_l = sample.lower()
    scores   = {
        "it": sum(sample_l.count(w) for w in [" il "," la "," di "," che "," non "," per "]),
        "en": sum(sample_l.count(w) for w in [" the "," and "," of "," to "," in "," is "]),
        "fr": sum(sample_l.count(w) for w in [" le "," la "," de "," et "," en "," est "]),
        "de": sum(sample_l.count(w) for w in [" der "," die "," das "," und "," ist "," in "]),
        "es": sum(sample_l.count(w) for w in [" el "," la "," de "," que "," en "," es "]),
    }
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "unknown"
