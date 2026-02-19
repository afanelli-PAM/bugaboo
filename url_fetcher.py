"""
url_fetcher.py — Fetch remote media from a URL and return a local temp file.

Supports:
  - YouTube / Vimeo / other yt-dlp-supported video platforms
  - Direct image/audio/video binaries (http/https)
  - Online documents (PDF, DOCX, XLSX, …)
  - Web pages (HTML → plain-text saved as .txt)

Returns a URLFetchResult dataclass that acts as a context manager so the
caller can clean up temp files after analysis:

    result = fetch_url("https://…", progress_callback=cb)
    try:
        app.analyze(result.local_path, result.media_type)
    finally:
        result.cleanup()
"""

from __future__ import annotations

import ipaddress
import os
import re
import socket
import tempfile
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MAX_DIRECT_BYTES      = 200 * 1024 * 1024   # 200 MB cap for direct downloads
MAX_PARTIAL_VIDEO_MB  = 50                   # MB of video to download partially
CONNECT_TIMEOUT       = 15                   # seconds
READ_TIMEOUT          = 60                   # seconds for full binary download
CHUNK_SIZE            = 64 * 1024            # 64 KB read chunks

ALLOWED_SCHEMES       = {"http", "https"}

# Extensions recognised as direct-fetch binaries
IMAGE_EXTS   = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tiff", ".tif", ".avif"}
VIDEO_EXTS   = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".flv", ".m4v"}
AUDIO_EXTS   = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".opus"}
DOC_EXTS     = {
    ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt",
    ".txt", ".md", ".rst", ".csv",
    ".py", ".js", ".ts", ".html", ".css",
    ".json", ".xml", ".yaml", ".yml",
    ".epub", ".rtf",
}

# Regex patterns for YouTube / other video platform URLs
_YOUTUBE_RE = re.compile(
    r"(?:https?://)?(?:www\.|m\.)?"
    r"(?:youtube\.com/(?:watch\?v=|shorts/|embed/|v/)|youtu\.be/)"
    r"[\w\-]{11}",
    re.IGNORECASE,
)
_VIDEO_PLATFORM_DOMAINS = {
    "youtube.com", "www.youtube.com", "youtu.be",
    "m.youtube.com", "vimeo.com", "www.vimeo.com",
    "dailymotion.com", "www.dailymotion.com",
    "twitch.tv", "www.twitch.tv",
    "tiktok.com", "www.tiktok.com",
}


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class URLFetchResult:
    """Holds the result of a URL fetch operation."""
    local_path:   str
    media_type:   str            # "image" | "video" | "audio" | "text"
    original_url: str
    display_name: str            # Human-readable name for UI
    is_temp:      bool = True
    error:        Optional[str] = None
    meta:         dict = field(default_factory=dict)
    _tmp_dir:     Optional[str] = field(default=None, repr=False)

    def cleanup(self) -> None:
        """Delete the temporary file (and yt-dlp working dir if any)."""
        try:
            if self.local_path and self.is_temp and os.path.exists(self.local_path):
                os.remove(self.local_path)
        except OSError:
            pass
        try:
            if self._tmp_dir and os.path.isdir(self._tmp_dir):
                import shutil
                shutil.rmtree(self._tmp_dir, ignore_errors=True)
        except OSError:
            pass

    # Context-manager support
    def __enter__(self) -> "URLFetchResult":
        return self

    def __exit__(self, *_) -> None:
        self.cleanup()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def fetch_url(
    url: str,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> URLFetchResult:
    """
    Download the resource at *url* to a local temp file and return a
    URLFetchResult.  Raises ValueError for invalid/unsafe URLs or
    RuntimeError for network/download failures.

    progress_callback(fraction: float, status_text: str) is called
    periodically if provided.
    """
    url = url.strip()
    _validate_url(url)

    url_type = _classify_url(url)

    if url_type == "youtube":
        return _fetch_youtube(url, progress_callback)
    elif url_type == "video_platform":
        return _fetch_youtube(url, progress_callback)  # yt-dlp handles both
    elif url_type in ("image", "audio", "document"):
        return _fetch_direct_binary(url, url_type, progress_callback)
    elif url_type == "video":
        return _fetch_video_partial(url, progress_callback)
    else:  # webpage / unknown → fetch HTML → save as text
        return _fetch_webpage_text(url, progress_callback)


# ---------------------------------------------------------------------------
# URL validation & classification
# ---------------------------------------------------------------------------

def _validate_url(url: str) -> None:
    """Raise ValueError if URL is invalid or targets a private network."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ALLOWED_SCHEMES:
        raise ValueError(
            f"Schema non supportato: '{parsed.scheme}'. "
            "Sono accettati solo http e https."
        )
    host = parsed.hostname
    if not host:
        raise ValueError("URL non valido: hostname mancante.")

    # Resolve hostname to IP and check it's not private/loopback
    try:
        ip_str = socket.getaddrinfo(host, None)[0][4][0]
        ip = ipaddress.ip_address(ip_str)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError(
                f"Accesso a indirizzi di rete privata non consentito ({host})."
            )
    except socket.gaierror:
        raise ValueError(f"Impossibile risolvere il hostname: {host}")


def _classify_url(url: str) -> str:
    """
    Return one of: "youtube" | "video_platform" | "image" | "video" |
                   "audio" | "document" | "webpage"
    """
    parsed = urllib.parse.urlparse(url)
    host   = (parsed.hostname or "").lower().lstrip("www.")

    # Video platforms
    if _YOUTUBE_RE.match(url) or host in {d.lstrip("www.") for d in _VIDEO_PLATFORM_DOMAINS}:
        if "youtube" in host or "youtu.be" in host:
            return "youtube"
        return "video_platform"

    # Check path extension
    path = urllib.parse.unquote(parsed.path)
    ext  = Path(path).suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in DOC_EXTS:
        return "document"

    # Peek at Content-Type via a quick HEAD request
    try:
        import requests
        resp = requests.head(
            url,
            timeout=CONNECT_TIMEOUT,
            allow_redirects=True,
            headers={"User-Agent": _user_agent()},
        )
        ct = resp.headers.get("Content-Type", "").lower()
        if "image/" in ct:
            return "image"
        if "video/" in ct:
            return "video"
        if "audio/" in ct:
            return "audio"
        if "pdf" in ct or "word" in ct or "spreadsheet" in ct or "presentation" in ct:
            return "document"
        if "text/plain" in ct or "text/csv" in ct:
            return "document"
    except Exception:
        pass

    return "webpage"


# ---------------------------------------------------------------------------
# Fetchers
# ---------------------------------------------------------------------------

def _find_ffmpeg() -> Optional[str]:
    """
    Return the path to ffmpeg.exe, or None if not found.
    Checks: system PATH, common WinGet install dirs, common manual install dirs.
    """
    import shutil

    # 1. System PATH (works after shell restart)
    found = shutil.which("ffmpeg")
    if found:
        return found

    # 2. WinGet per-user package location (Gyan build)
    winget_base = os.path.join(
        os.environ.get("LOCALAPPDATA", ""),
        "Microsoft", "WinGet", "Packages",
    )
    if os.path.isdir(winget_base):
        for entry in os.listdir(winget_base):
            if "ffmpeg" in entry.lower() or "gyan" in entry.lower():
                candidate = os.path.join(winget_base, entry)
                for root, _dirs, files in os.walk(candidate):
                    if "ffmpeg.exe" in files:
                        return os.path.join(root, "ffmpeg.exe")

    # 3. Common manual install paths
    common = [
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe",
        os.path.join(os.environ.get("USERPROFILE", ""), "ffmpeg", "bin", "ffmpeg.exe"),
    ]
    for p in common:
        if os.path.isfile(p):
            return p

    return None


def _fetch_youtube(
    url: str,
    progress_callback: Optional[Callable] = None,
) -> URLFetchResult:
    """Download best available video+audio using yt-dlp.

    Strategy (cascading format preference):
    1. If ffmpeg is available: merge best video ≤1080p + best audio → mp4
    2. No ffmpeg: best pre-merged progressive mp4 ≤1080p
    3. No ffmpeg fallback: best single-file format available
    """
    try:
        import yt_dlp  # type: ignore
    except ImportError:
        raise RuntimeError(
            "yt-dlp non è installato. Esegui:\n  pip install yt-dlp"
        )

    tmp_dir      = tempfile.mkdtemp(prefix="bugaboo_ytdlp_")
    out_template = os.path.join(tmp_dir, "%(title).60s.%(ext)s")
    title_holder: list[str] = ["video"]

    ffmpeg_path = _find_ffmpeg()

    # Build format string depending on ffmpeg availability
    if ffmpeg_path:
        # Can merge separate streams → best quality
        fmt = (
            "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]"
            "/bestvideo[height<=1080]+bestaudio"
            "/best[height<=1080]"
            "/best"
        )
    else:
        # No merge possible → only pre-muxed (progressive) streams
        fmt = (
            "best[height<=1080][ext=mp4]"
            "/best[height<=1080]"
            "/best[ext=mp4]"
            "/best"
        )

    class _ProgressHook:
        def __call__(self_, d: dict) -> None:
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 1
                done  = d.get("downloaded_bytes", 0)
                frac  = min(done / total, 0.99) if total else 0.0
                speed = d.get("_speed_str", "")
                eta   = d.get("_eta_str", "")
                text  = f"Download… {int(frac * 100)}%"
                if speed:
                    text += f"  {speed}"
                if eta:
                    text += f"  ETA {eta}"
                if progress_callback:
                    progress_callback(frac * 0.9, text)
            elif d.get("status") == "finished":
                if progress_callback:
                    progress_callback(0.95, "Elaborazione…")

    ydl_opts: dict = {
        "format": fmt,
        "outtmpl": out_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [_ProgressHook()],
        "writethumbnail": False,
        "writeinfojson": False,
        # Abort on merge error only if ffmpeg present; else skip merge
        "abort_on_error": False,
    }

    if ffmpeg_path:
        ydl_opts["ffmpeg_location"] = os.path.dirname(ffmpeg_path)
        ydl_opts["merge_output_format"] = "mp4"

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            video_title = info.get("title", "video") if info else "video"
            title_holder[0] = video_title
    except Exception as exc:
        import shutil as _shutil
        _shutil.rmtree(tmp_dir, ignore_errors=True)
        raise RuntimeError(f"yt-dlp: impossibile scaricare il video.\n{exc}")

    # Find the largest downloaded file in tmp_dir (skip json/thumbnail)
    local_path = None
    best_size  = -1
    for fname in os.listdir(tmp_dir):
        fpath = os.path.join(tmp_dir, fname)
        if not os.path.isfile(fpath):
            continue
        ext = os.path.splitext(fname)[1].lower()
        if ext in (".json", ".jpg", ".png", ".webp", ".part"):
            continue
        sz = os.path.getsize(fpath)
        if sz > best_size:
            best_size  = sz
            local_path = fpath

    if not local_path:
        import shutil as _shutil
        _shutil.rmtree(tmp_dir, ignore_errors=True)
        raise RuntimeError("yt-dlp: nessun file video trovato nella directory temp.")

    if progress_callback:
        progress_callback(1.0, "Download completato")

    display_name = f"{title_holder[0][:60]} [YouTube]"
    return URLFetchResult(
        local_path=local_path,
        media_type="video",
        original_url=url,
        display_name=display_name,
        is_temp=True,
        _tmp_dir=tmp_dir,
        meta={
            "title": title_holder[0],
            "source": "yt-dlp",
            "ffmpeg_used": ffmpeg_path is not None,
        },
    )


def _fetch_direct_binary(
    url: str,
    media_type: str,
    progress_callback: Optional[Callable] = None,
) -> URLFetchResult:
    """Stream-download a direct binary resource (image / audio / document)."""
    try:
        import requests
    except ImportError:
        raise RuntimeError(
            "requests non è installato. Esegui:\n  pip install requests"
        )

    parsed   = urllib.parse.urlparse(url)
    filename = Path(urllib.parse.unquote(parsed.path)).name or "file"
    ext      = Path(filename).suffix.lower() or _ext_for_media_type(media_type)

    if progress_callback:
        progress_callback(0.05, f"Connessione a {parsed.hostname}…")

    try:
        resp = requests.get(
            url,
            stream=True,
            timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
            headers={"User-Agent": _user_agent()},
        )
        resp.raise_for_status()
    except Exception as exc:
        raise RuntimeError(f"Errore di rete: {exc}")

    total = int(resp.headers.get("Content-Length", 0)) or 0
    if total > MAX_DIRECT_BYTES:
        raise RuntimeError(
            f"Il file è troppo grande ({total // (1024*1024)} MB). "
            f"Limite: {MAX_DIRECT_BYTES // (1024*1024)} MB."
        )

    # Detect media_type from actual Content-Type if we only had "document"
    ct = resp.headers.get("Content-Type", "").lower()
    if "image/" in ct:
        media_type = "image"
        if not ext:
            ext = "." + ct.split("/")[-1].split(";")[0].strip()
    elif "audio/" in ct:
        media_type = "audio"

    suffix  = ext if ext else _ext_for_media_type(media_type)
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=suffix, prefix="bugaboo_url_")
    os.close(tmp_fd)

    downloaded = 0
    try:
        with open(tmp_path, "wb") as fh:
            for chunk in resp.iter_content(CHUNK_SIZE):
                if not chunk:
                    continue
                fh.write(chunk)
                downloaded += len(chunk)
                if total and progress_callback:
                    frac = min(downloaded / total, 1.0)
                    progress_callback(
                        frac,
                        f"Scaricamento… {downloaded // 1024} KB / {total // 1024} KB",
                    )
    except Exception as exc:
        os.remove(tmp_path)
        raise RuntimeError(f"Errore durante il download: {exc}")

    if progress_callback:
        progress_callback(1.0, "Download completato")

    display_name = filename[:80]
    return URLFetchResult(
        local_path=tmp_path,
        media_type=media_type,
        original_url=url,
        display_name=display_name,
        is_temp=True,
        meta={"content_type": ct, "size_bytes": downloaded},
    )


def _fetch_video_partial(
    url: str,
    progress_callback: Optional[Callable] = None,
) -> URLFetchResult:
    """
    Download the first MAX_PARTIAL_VIDEO_MB of a direct-link video via
    HTTP Range request — enough for the deepfake detector to sample frames.
    """
    try:
        import requests
    except ImportError:
        raise RuntimeError(
            "requests non è installato. Esegui:\n  pip install requests"
        )

    parsed   = urllib.parse.urlparse(url)
    filename = Path(urllib.parse.unquote(parsed.path)).name or "video"
    ext      = Path(filename).suffix.lower() or ".mp4"
    limit    = MAX_PARTIAL_VIDEO_MB * 1024 * 1024

    if progress_callback:
        progress_callback(0.05, f"Connessione a {parsed.hostname}…")

    headers = {
        "User-Agent": _user_agent(),
        "Range": f"bytes=0-{limit - 1}",
    }
    try:
        resp = requests.get(
            url,
            stream=True,
            timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
            headers=headers,
        )
        # Accept 200 or 206 (partial content)
        if resp.status_code not in (200, 206):
            resp.raise_for_status()
    except Exception as exc:
        raise RuntimeError(f"Errore di rete: {exc}")

    suffix  = ext if ext else ".mp4"
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=suffix, prefix="bugaboo_url_")
    os.close(tmp_fd)

    downloaded = 0
    try:
        with open(tmp_path, "wb") as fh:
            for chunk in resp.iter_content(CHUNK_SIZE):
                if not chunk:
                    continue
                fh.write(chunk)
                downloaded += len(chunk)
                if downloaded >= limit:
                    break
                if progress_callback:
                    frac = min(downloaded / limit, 0.99)
                    progress_callback(
                        frac,
                        f"Scaricamento parziale… {downloaded // 1024} KB / {MAX_PARTIAL_VIDEO_MB} MB",
                    )
    except Exception as exc:
        os.remove(tmp_path)
        raise RuntimeError(f"Errore durante il download: {exc}")

    if progress_callback:
        progress_callback(1.0, "Download completato (parziale)")

    display_name = f"{filename[:60]} [partial]"
    return URLFetchResult(
        local_path=tmp_path,
        media_type="video",
        original_url=url,
        display_name=display_name,
        is_temp=True,
        meta={"partial": True, "size_bytes": downloaded},
    )


def _fetch_webpage_text(
    url: str,
    progress_callback: Optional[Callable] = None,
) -> URLFetchResult:
    """
    Download an HTML page, extract visible text with BeautifulSoup4,
    and save as a UTF-8 .txt temp file for text analysis.
    """
    try:
        import requests
    except ImportError:
        raise RuntimeError(
            "requests non è installato. Esegui:\n  pip install requests"
        )

    try:
        from bs4 import BeautifulSoup  # type: ignore
    except ImportError:
        raise RuntimeError(
            "beautifulsoup4 non è installato. Esegui:\n  pip install beautifulsoup4"
        )

    parsed = urllib.parse.urlparse(url)
    if progress_callback:
        progress_callback(0.1, f"Scaricamento pagina da {parsed.hostname}…")

    try:
        resp = requests.get(
            url,
            timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
            headers={"User-Agent": _user_agent()},
        )
        resp.raise_for_status()
        resp.encoding = resp.apparent_encoding or "utf-8"
        html = resp.text
    except Exception as exc:
        raise RuntimeError(f"Errore durante il download della pagina: {exc}")

    if progress_callback:
        progress_callback(0.5, "Estrazione testo…")

    soup    = BeautifulSoup(html, "html.parser")
    title   = soup.title.string.strip() if soup.title and soup.title.string else parsed.hostname

    # Remove noise tags
    for tag in soup(["script", "style", "noscript", "nav", "footer",
                     "header", "aside", "form", "button", "meta", "link"]):
        tag.decompose()

    # Extract paragraphs, headings, list items
    blocks: list[str] = []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "blockquote", "pre", "td"]):
        text = el.get_text(separator=" ", strip=True)
        if len(text) > 20:
            blocks.append(text)

    # Fallback: get_text on the full body
    if not blocks:
        body = soup.body or soup
        blocks = [body.get_text(separator="\n", strip=True)]

    full_text = f"URL: {url}\nTitle: {title}\n\n" + "\n\n".join(blocks)

    if progress_callback:
        progress_callback(0.9, "Salvataggio…")

    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".txt", prefix="bugaboo_url_")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
            fh.write(full_text)
    except Exception as exc:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise RuntimeError(f"Errore durante il salvataggio del testo: {exc}")

    if progress_callback:
        progress_callback(1.0, "Estrazione completata")

    display_name = f"{title[:60]} [{parsed.hostname}]"
    return URLFetchResult(
        local_path=tmp_path,
        media_type="text",
        original_url=url,
        display_name=display_name,
        is_temp=True,
        meta={
            "title": title,
            "hostname": parsed.hostname,
            "char_count": len(full_text),
        },
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _user_agent() -> str:
    return (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )


def _ext_for_media_type(media_type: str) -> str:
    return {
        "image":    ".jpg",
        "video":    ".mp4",
        "audio":    ".mp3",
        "document": ".pdf",
        "text":     ".txt",
    }.get(media_type, "")
