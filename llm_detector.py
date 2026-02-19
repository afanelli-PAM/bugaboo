"""
llm_detector.py — Deepfake detection via LLM Vision APIs.

Supports three providers:
  - openai   : GPT-4o / gpt-4-vision-preview  (BUGABOO_LLM_API_KEY + BUGABOO_LLM_PROVIDER=openai)
  - gemini   : Google Gemini 1.5 Pro vision   (BUGABOO_LLM_API_KEY + BUGABOO_LLM_PROVIDER=gemini)
  - anthropic: Claude 3.5 Sonnet / Opus       (BUGABOO_LLM_API_KEY + BUGABOO_LLM_PROVIDER=anthropic)

Environment variables:
  BUGABOO_LLM_PROVIDER  — one of "openai", "gemini", "anthropic"  (default: "openai")
  BUGABOO_LLM_API_KEY   — API key for the selected provider
  BUGABOO_LLM_MODEL     — optional model override

Key forensic signals extracted and sent to the LLM:
  • Filename patterns (known AI generator prefixes / naming conventions)
  • Pixel dimensions (AI generators use multiples of 64; no odd-size crops)
  • EXIF data presence / absence (real cameras always embed EXIF)
  • EXIF fields: Make, Model, Software, GPS, DateTime, ISO, FocalLength, etc.
  • Color profile / ICC presence
  • File format (WEBP at high resolution is common from AI generators)
"""

import os
import re
import base64
import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor, Future
from typing import Callable

# ─── KNOWN AI-GENERATOR FILENAME PATTERNS ────────────────────────────────────

_AI_FILENAME_PATTERNS = [
    # getimg.ai
    r"getimg[_-]ai",
    # Midjourney
    r"^\d{8}_\d{6}\.(?:png|webp|jpg)$",
    r"[a-z0-9]{8}-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{12}",
    # DALL-E / OpenAI
    r"(?i)DALL[_-]?E",
    r"(?i)dalle",
    # Stable Diffusion / ComfyUI / A1111
    r"(?i)stable[_-]diffusion",
    r"(?i)comfyui",
    r"(?i)_\d{5,}-\d{4,}-\d{4,}",  # SD seed patterns
    r"(?i)txt2img|img2img",
    # Runway / Pika / Sora
    r"(?i)runway",
    r"(?i)pika[_-]?labs",
    # Leonardo.ai
    r"(?i)leonardo",
    # NightCafe
    r"(?i)nightcafe",
    # Adobe Firefly
    r"(?i)firefly",
    # Generic AI export patterns
    r"(?i)ai[_-]img",
    r"(?i)ai[_-]gen",
    r"(?i)generated",
    r"(?i)synthetic",
]

# ─── AI-TYPICAL DIMENSION MULTIPLES ──────────────────────────────────────────

_AI_RESOLUTIONS = {
    # SD 1.x
    (512, 512), (512, 768), (768, 512), (768, 768),
    # SD XL / DALL-E 3 / Midjourney
    (1024, 1024), (1024, 1792), (1792, 1024),
    (1152, 896), (896, 1152), (1216, 832), (832, 1216),
    (1344, 768), (768, 1344), (1536, 640), (640, 1536),
    # Midjourney V6
    (1456, 816), (816, 1456), (1456, 1456),
    # getimg.ai / RunDiffusion
    (2048, 1152), (1152, 2048), (2048, 2048),
    # Flux
    (1440, 1440),
}


def _is_multiple_of_64(w: int, h: int) -> bool:
    return w % 64 == 0 and h % 64 == 0


def _classify_filename(fname: str) -> list[str]:
    """Return list of matched AI-generator pattern descriptions."""
    hits = []
    for pat in _AI_FILENAME_PATTERNS:
        if re.search(pat, fname):
            hits.append(pat)
    return hits


# ─── EXIF EXTRACTION ─────────────────────────────────────────────────────────

_EXIF_CAMERA_TAGS = {
    "Make", "Model", "Software", "DateTime", "DateTimeOriginal",
    "ISOSpeedRatings", "ExposureTime", "FNumber", "FocalLength",
    "FocalLengthIn35mmFilm", "Flash", "MeteringMode", "WhiteBalance",
    "LensModel", "LensMake", "GPSInfo",
}

def _extract_image_metadata(file_path: str) -> dict:
    """
    Return a dict with:
      width, height, format, mode,
      has_exif, exif_fields (dict of tag→value),
      has_gps, has_icc_profile,
      filename_ai_hits (list of matched patterns),
      is_known_ai_resolution, is_multiple_of_64,
      file_size_bytes
    """
    from PIL import Image as PILImage
    from PIL.ExifTags import TAGS

    meta = {
        "width": 0,
        "height": 0,
        "format": "unknown",
        "mode": "unknown",
        "has_exif": False,
        "exif_fields": {},
        "has_gps": False,
        "has_icc_profile": False,
        "filename_ai_hits": [],
        "is_known_ai_resolution": False,
        "is_multiple_of_64": False,
        "file_size_bytes": 0,
    }

    try:
        meta["file_size_bytes"] = os.path.getsize(file_path)
        fname = os.path.basename(file_path)
        meta["filename_ai_hits"] = _classify_filename(fname)

        img = PILImage.open(file_path)
        meta["width"]  = img.width
        meta["height"] = img.height
        meta["format"] = img.format or "unknown"
        meta["mode"]   = img.mode

        meta["is_known_ai_resolution"] = (img.width, img.height) in _AI_RESOLUTIONS
        meta["is_multiple_of_64"] = _is_multiple_of_64(img.width, img.height)
        meta["has_icc_profile"] = bool(img.info.get("icc_profile"))

        # Extract EXIF
        exif_raw = img.getexif() if hasattr(img, "getexif") else {}
        if exif_raw:
            meta["has_exif"] = True
            for tag_id, value in exif_raw.items():
                tag_name = TAGS.get(tag_id, str(tag_id))
                if tag_name in _EXIF_CAMERA_TAGS:
                    if tag_name == "GPSInfo":
                        meta["has_gps"] = True
                        meta["exif_fields"]["GPSInfo"] = "<present>"
                    else:
                        # Convert to string, truncate long values
                        sval = str(value)[:120]
                        meta["exif_fields"][tag_name] = sval
    except Exception as exc:
        meta["exif_error"] = str(exc)

    return meta


def _build_forensic_context(meta: dict) -> str:
    """
    Build a structured text block describing all forensic signals
    extracted from the image file. This is prepended to the visual prompt.
    """
    lines = ["=== FORENSIC FILE METADATA (analysed before vision) ==="]

    # Dimensions
    w, h = meta["width"], meta["height"]
    dim_flags = []
    if meta["is_known_ai_resolution"]:
        dim_flags.append("MATCHES KNOWN AI GENERATOR RESOLUTION")
    if meta["is_multiple_of_64"]:
        dim_flags.append("WIDTH AND HEIGHT ARE BOTH MULTIPLES OF 64 (strong AI indicator)")
    dim_note = f" ← {' | '.join(dim_flags)}" if dim_flags else ""
    lines.append(f"Dimensions  : {w} × {h} px{dim_note}")
    lines.append(f"Format      : {meta['format']}  |  Mode: {meta['mode']}")
    lines.append(f"File size   : {meta['file_size_bytes']:,} bytes")

    # Filename
    fname_hits = meta.get("filename_ai_hits", [])
    if fname_hits:
        lines.append(
            f"Filename    : ⚠ MATCHES AI GENERATOR NAMING PATTERN "
            f"(matched: {len(fname_hits)} pattern(s))"
        )
    else:
        lines.append("Filename    : No known AI generator naming pattern detected")

    # EXIF
    if meta.get("exif_error"):
        lines.append(f"EXIF        : Could not read ({meta['exif_error']})")
    elif meta["has_exif"]:
        lines.append("EXIF        : PRESENT")
        fields = meta["exif_fields"]
        if fields:
            for k, v in fields.items():
                lines.append(f"  {k:20s}: {v}")
        else:
            lines.append("  (No camera-identifying tags found despite EXIF block)")
        lines.append(f"  GPS data  : {'present' if meta['has_gps'] else 'absent'}")
    else:
        lines.append(
            "EXIF        : ⚠ ABSENT — genuine camera photos almost always contain EXIF. "
            "Missing EXIF is a strong indicator of AI generation or social-media re-upload."
        )

    # ICC profile
    lines.append(
        f"ICC profile : {'present' if meta['has_icc_profile'] else 'absent'}"
    )

    lines.append("")
    lines.append(
        "Use ALL of the above forensic signals TOGETHER with your visual analysis "
        "to reach the most accurate verdict. Missing EXIF + AI-typical dimensions "
        "+ AI filename pattern are individually strong signals; combined they are "
        "near-conclusive evidence of AI generation."
    )
    lines.append("=== END METADATA — BEGIN VISUAL ANALYSIS ===")
    return "\n".join(lines)


# ─── PROMPT TEMPLATES ─────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are an expert forensic media analyst specialising in deepfake and
AI-generated content detection. You combine:
  1. File forensics (EXIF absence, AI-typical dimensions, filename patterns)
  2. Visual analysis (GAN artifacts, diffusion synthesis signatures)
  3. Statistical reasoning (probability integration across all signals)

You must respond ONLY with a valid JSON object in the following format:
{
  "verdict": "REAL" | "FAKE" | "UNCERTAIN",
  "confidence": <float between 0.0 and 1.0>,
  "reasoning": "<concise explanation in 2-4 sentences covering both file metadata and visual clues>",
  "artifacts": ["<artifact1>", "<artifact2>", ...]
}

Verdict definitions:
- "REAL"      : The content is a genuine, unmanipulated, human-captured photograph or recording.
- "FAKE"      : The content is AI-generated, GAN/diffusion-synthesised, deepfake-swapped, or
                significantly digitally manipulated. This includes content from Midjourney,
                Stable Diffusion, DALL-E, Firefly, getimg.ai, Runway, Pika, Sora, and similar tools.
- "UNCERTAIN" : You genuinely cannot determine authenticity with ≥60% confidence.

Confidence scoring:
- 0.95–1.00 : Near-certain (multiple convergent forensic signals, e.g. AI filename + no EXIF + AI dims + visual artifacts)
- 0.80–0.94 : Very high confidence
- 0.60–0.79 : Moderate confidence
- Below 0.60: Reply UNCERTAIN

Critical forensic rules (apply these before visual analysis):
  • If EXIF is ABSENT on a high-res JPEG/WEBP AND dimensions are multiples of 64 → strong prior for FAKE
  • If the filename contains a known AI generator prefix (getimg_ai, dalle, stable_diffusion, etc.) → very strong prior for FAKE
  • If BOTH exif absent AND AI filename → prior ≥ 0.90 for FAKE; visual analysis can only adjust ±0.10
  • Real cameras (DSLR, mirrorless, smartphone) always embed Make/Model EXIF unless manually stripped
  • AI generators almost never embed genuine camera EXIF

The "artifacts" list should enumerate specific signals found (e.g. "missing EXIF", "filename matches getimg.ai pattern",
"dimensions are multiples of 64", "overly smooth skin texture", "unnatural iris reflections").

Do NOT add any text outside the JSON object.
"""

IMAGE_USER_PROMPT_TEMPLATE = """{forensic_context}

Now perform the visual analysis on the image above:
  • Facial anomalies: blurring, asymmetry, unnatural eyes/teeth/ears/hands
  • Hair or skin texture: AI-typical over-smoothness, lack of micro-pores
  • Background: artifacts, lighting mismatches, inconsistent blur
  • Compression or blending seams around faces/objects
  • Signs of diffusion synthesis: symmetrical features, "painterly" sharpness
  • Unnatural bokeh transitions or depth-of-field rendering
  • Lighting: mismatched shadows, impossible catch-lights in eyes

Integrate your visual findings with the forensic metadata above and respond with the JSON format."""

VIDEO_FRAME_PROMPT_TEMPLATE = """{forensic_context}

This is frame {frame_num} of {total_frames} sampled from the video.
Analyse this single frame for AI/deepfake indicators, then respond with the JSON format."""

AUDIO_USER_PROMPT = """I have converted an audio file into a mel-spectrogram image for analysis.
Analyse the spectrogram for signs of AI voice synthesis or deepfake audio:
  • Unnatural formant transitions
  • Missing or overly uniform noise floor
  • Repetitive harmonic patterns typical of vocoders
  • Abrupt spectrum discontinuities (splicing artefacts)
  • Absence of natural room acoustics / breathing

If the image is not a spectrogram, reply UNCERTAIN.

Respond with the JSON format described in the system instructions."""

# ─── TEXT PROMPTS ─────────────────────────────────────────────────────────────

TEXT_SYSTEM_PROMPT = """You are an expert forensic linguist specialised in detecting
AI-generated text versus human-written text. You combine statistical analysis,
stylometric profiling, and cognitive fingerprinting of large language models.

You must respond ONLY with a valid JSON object in the following format:
{
  "verdict": "REAL" | "FAKE" | "UNCERTAIN",
  "confidence": <float between 0.0 and 1.0>,
  "reasoning": "<concise explanation in 3-5 sentences covering the key linguistic signals>",
  "artifacts": ["<signal1>", "<signal2>", ...]
}

Verdict definitions:
- "REAL"      : The text was written by a human being with natural language variation.
- "FAKE"      : The text was generated by an AI system (ChatGPT, Claude, Gemini, GPT-4, etc.).
- "UNCERTAIN" : You cannot determine authorship with ≥60% confidence.

Confidence scoring:
- 0.95–1.00 : Near-certain (multiple convergent AI signals present)
- 0.80–0.94 : Very high confidence
- 0.60–0.79 : Moderate confidence
- Below 0.60: Reply UNCERTAIN

Key AI-generation indicators (apply weighted scoring):

  HIGH-WEIGHT SIGNALS (individually near-conclusive):
    • Structural perfection: every paragraph follows the same template
      (topic sentence → supporting points → concluding sentence)
    • Excessive hedging with identical stock phrases:
      "It is important to note", "It is worth mentioning", "Furthermore",
      "Moreover", "In addition", "It should be noted that"
    • Perfectly balanced arguments — every sub-point has equal depth
    • Absence of ANY grammatical errors, typos, informal contractions
    • "Listicle" writing: heavy bullets/numbered lists for content a human
      would write in flowing prose
    • Zero stylistic variation across the entire document

  MEDIUM-WEIGHT SIGNALS:
    • Formulaic transitions overused: "In conclusion", "To summarize",
      "In this regard", "With that said", "Having said that"
    • Generic vocabulary without domain-specific jargon or colloquialisms
    • No personal anecdotes, first-person voice, emotional tone shifts
    • No false starts, self-corrections, or conversational asides
    • Artificially high lexical diversity without specialised vocabulary depth
    • Key terms repeated verbatim across paragraphs (no elegant synonyms)

  LOW-WEIGHT SIGNALS:
    • Unusually uniform sentence length (no surprisingly short/long outliers)
    • Lack of culturally specific idioms or regional language markers
    • If the text claims human authorship while all other signals point to AI

Human writing signals (reduce FAKE confidence):
    • Typos, grammatical errors, dialect markers
    • Inconsistent register (formal paragraph → casual aside)
    • Incomplete thoughts, run-on sentences, em-dashes used informally
    • Strong personal voice with idiosyncratic word choices
    • Emotional language with unbalanced tone

The "artifacts" list should name specific signals found (e.g.,
"formulaic paragraph structure", "excessive hedging phrases",
"no stylistic variation across sections", "absence of contractions",
"uniform sentence length").

If you see [ESTRATTO: INIZIO/META/FINE DEL DOCUMENTO] markers, you are
reading a sampled excerpt from a longer document. Focus on consistent
style signals that appear across all three excerpts.

Do NOT add any text outside the JSON object.
"""

TEXT_USER_PROMPT_TEMPLATE = """{text_metadata_context}

Here is the text to analyse:
---
{text_content}
---

Perform a thorough forensic linguistic analysis for AI-generation indicators.
Focus especially on:
1. Paragraph and sentence structure regularity
2. Transitional phrase frequency and variety
3. Presence/absence of informal, human-like language features
4. Lexical diversity vs. vocabulary depth and specificity
5. Stylistic consistency across all sections of the excerpt

Respond ONLY with the JSON format described in the system instructions."""


class LLMDetector:
    """
    Wraps LLM Vision API calls for deepfake detection.
    Includes full forensic metadata extraction before vision API calls.
    Thread-safe: public analyze_*() methods submit work to a thread pool.
    """

    SUPPORTED_PROVIDERS = ("openai", "gemini", "anthropic")

    # Default models per provider
    DEFAULT_MODELS = {
        "openai": "gpt-4o",
        "gemini": "gemini-1.5-pro",
        "anthropic": "claude-opus-4-5",
    }

    # Available models per provider (shown in UI selector)
    AVAILABLE_MODELS = {
        "openai": [
            "gpt-4o",
            "gpt-4o-mini",
            "gpt-4-turbo",
            "o3",
            "o4-mini",
        ],
        "gemini": [
            "gemini-1.5-pro",
            "gemini-1.5-flash",
            "gemini-2.0-flash",
            "gemini-2.5-pro-preview-05-06",
        ],
        "anthropic": [
            "claude-opus-4-5",
            "claude-sonnet-4-5",
            "claude-3-5-haiku-latest",
            "claude-3-7-sonnet-latest",
        ],
    }

    MAX_IMAGE_DIM = 1280   # slightly larger for better detail detection
    MAX_VIDEO_FRAMES = 6

    def __init__(
        self,
        status_callback: Callable[[str, float], None] | None = None,
    ):
        self._status_callback = status_callback or (lambda msg, p: None)
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bugaboo_llm")
        self._lock = threading.Lock()

        self._provider   = os.environ.get("BUGABOO_LLM_PROVIDER", "openai").lower().strip()
        self._api_key    = os.environ.get("BUGABOO_LLM_API_KEY", "").strip()
        self._model      = os.environ.get(
            "BUGABOO_LLM_MODEL",
            self.DEFAULT_MODELS.get(self._provider, "gpt-4o"),
        ).strip()

        # Runtime model override set from UI (None = use env/default)
        self._model_override: str | None = None

    # ─── PUBLIC API ───────────────────────────────────────────────────────────

    def reload_config(self) -> None:
        """Re-read provider/key/model from env vars."""
        with self._lock:
            self._provider = os.environ.get("BUGABOO_LLM_PROVIDER", "openai").lower().strip()
            self._api_key  = os.environ.get("BUGABOO_LLM_API_KEY", "").strip()
            self._model    = os.environ.get(
                "BUGABOO_LLM_MODEL",
                self.DEFAULT_MODELS.get(self._provider, "gpt-4o"),
            ).strip()
            self._model_override = None  # reset override when config reloaded

    def set_model_override(self, model: str | None) -> None:
        """Override the model used for the next analysis (UI model selector)."""
        with self._lock:
            self._model_override = model.strip() if model else None

    def get_active_model(self) -> str:
        with self._lock:
            return self._model_override or self._model

    def is_configured(self) -> bool:
        return bool(self._api_key) and self._provider in self.SUPPORTED_PROVIDERS

    def get_config(self) -> dict:
        return {
            "provider": self._provider,
            "model": self.get_active_model(),
            "api_key_set": bool(self._api_key),
            "api_key_preview": (
                (self._api_key[:6] + "…" + self._api_key[-4:])
                if len(self._api_key) >= 12
                else ("*" * len(self._api_key) if self._api_key else "")
            ),
            "available_models": self.AVAILABLE_MODELS.get(self._provider, []),
        }

    def analyze_image(
        self,
        file_path: str,
        result_callback: Callable[[dict], None],
        error_callback: Callable[[Exception], None],
    ) -> Future:
        return self._executor.submit(
            self._safe_run, self._run_image_inference, file_path,
            result_callback, error_callback,
        )

    def analyze_video(
        self,
        file_path: str,
        result_callback: Callable[[dict], None],
        error_callback: Callable[[Exception], None],
        progress_callback: Callable[[float], None] | None = None,
    ) -> Future:
        return self._executor.submit(
            self._safe_run,
            lambda p: self._run_video_inference(p, progress_callback),
            file_path, result_callback, error_callback,
        )

    def analyze_audio(
        self,
        file_path: str,
        result_callback: Callable[[dict], None],
        error_callback: Callable[[Exception], None],
    ) -> Future:
        return self._executor.submit(
            self._safe_run, self._run_audio_inference, file_path,
            result_callback, error_callback,
        )

    def analyze_text(
        self,
        file_path: str,
        result_callback: Callable[[dict], None],
        error_callback: Callable[[Exception], None],
    ) -> Future:
        return self._executor.submit(
            self._safe_run, self._run_text_inference, file_path,
            result_callback, error_callback,
        )

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False)

    # ─── IMAGE INFERENCE ──────────────────────────────────────────────────────

    def _run_image_inference(self, file_path: str) -> dict:
        from PIL import Image as PILImage

        start = time.time()
        self._status_callback("Extracting file metadata…", 0.05)

        # 1. Extract forensic metadata
        meta = _extract_image_metadata(file_path)
        forensic_ctx = _build_forensic_context(meta)

        self._status_callback("Sending image to LLM API…", 0.2)

        # 2. Prepare image
        image = PILImage.open(file_path).convert("RGB")
        image = self._resize_image(image)
        b64 = self._image_to_base64(image, "JPEG")

        # 3. Build enriched prompt
        user_prompt = IMAGE_USER_PROMPT_TEMPLATE.format(forensic_context=forensic_ctx)

        # 4. Call API
        raw = self._call_api_vision(b64, "image/jpeg", user_prompt)
        result = self._parse_llm_response(raw)

        # 5. Inject metadata signals into artifacts list if not already there
        result = self._enrich_result_with_metadata(result, meta)

        duration_ms = int((time.time() - start) * 1000)
        result.update({
            "model": f"{self._provider}/{self.get_active_model()}",
            "media_type": "image",
            "duration_ms": duration_ms,
            "backend": "llm",
            "file_metadata": meta,
        })
        return result

    def _enrich_result_with_metadata(self, result: dict, meta: dict) -> dict:
        """
        Apply hard forensic rules to adjust confidence if strong metadata signals
        were overlooked by the visual model.
        """
        artifacts = list(result.get("artifacts", []))
        verdict    = result.get("verdict", "UNCERTAIN")
        confidence = result.get("confidence", 0.5)

        strong_ai_signals = []

        if meta.get("filename_ai_hits"):
            sig = "filename matches known AI generator naming pattern"
            strong_ai_signals.append(sig)
            if sig not in " ".join(artifacts).lower():
                artifacts.insert(0, sig)

        if not meta.get("has_exif") and not meta.get("exif_error"):
            sig = "no EXIF metadata (genuine cameras always embed EXIF)"
            strong_ai_signals.append(sig)
            if sig not in " ".join(artifacts).lower():
                artifacts.insert(0, sig)

        if meta.get("is_known_ai_resolution"):
            sig = f"resolution {meta['width']}×{meta['height']}px matches known AI generator output"
            strong_ai_signals.append(sig)
            if sig not in " ".join(artifacts).lower():
                artifacts.insert(0, sig)
        elif meta.get("is_multiple_of_64"):
            sig = f"dimensions {meta['width']}×{meta['height']}px are multiples of 64 (AI indicator)"
            strong_ai_signals.append(sig)
            if sig not in " ".join(artifacts).lower():
                artifacts.insert(0, sig)

        # Hard rule: ≥2 strong AI metadata signals → force FAKE with boosted confidence
        if len(strong_ai_signals) >= 2 and verdict != "FAKE":
            # Boost to FAKE but cap at the metadata-evidence ceiling
            new_conf = max(confidence, min(0.96, 0.75 + 0.07 * len(strong_ai_signals)))
            reasoning = result.get("reasoning", "")
            reasoning += (
                f" [Forensic override: {len(strong_ai_signals)} strong AI metadata signals "
                f"detected ({'; '.join(strong_ai_signals[:3])}), "
                f"confidence boosted to {new_conf:.0%}.]"
            )
            result["verdict"]    = "FAKE"
            result["confidence"] = new_conf
            result["reasoning"]  = reasoning

        result["artifacts"] = artifacts
        return result

    # ─── VIDEO INFERENCE ──────────────────────────────────────────────────────

    def _run_video_inference(
        self, file_path: str, progress_callback: Callable[[float], None] | None
    ) -> dict:
        import cv2
        from PIL import Image as PILImage

        start = time.time()
        self._status_callback("Extracting video frames…", 0.1)

        cap   = cv2.VideoCapture(file_path)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total <= 0:
            cap.release()
            raise ValueError("Could not read video or video has no frames.")

        n       = min(self.MAX_VIDEO_FRAMES, max(3, total // 60))
        indices = [int(i * total / n) for i in range(n)]

        frame_b64s = []
        for seq_i, fidx in enumerate(indices):
            cap.set(cv2.CAP_PROP_POS_FRAMES, fidx)
            ret, frame = cap.read()
            if not ret:
                continue
            rgb     = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            pil_img = PILImage.fromarray(rgb)
            pil_img = self._resize_image(pil_img)
            frame_b64s.append(self._image_to_base64(pil_img, "JPEG"))
            if progress_callback:
                progress_callback((seq_i + 1) / n * 0.5)
        cap.release()

        if not frame_b64s:
            raise ValueError("No frames could be extracted from video.")

        self._status_callback("Sending frames to LLM API…", 0.6)
        if progress_callback:
            progress_callback(0.7)

        frame_results = []
        total_frames  = len(frame_b64s)
        for i, b64 in enumerate(frame_b64s):
            frame_prompt = VIDEO_FRAME_PROMPT_TEMPLATE.format(
                forensic_context=(
                    "No per-frame file metadata available for video frames.\n"
                    "Perform visual-only analysis."
                ),
                frame_num=i + 1,
                total_frames=total_frames,
            )
            raw          = self._call_api_vision(b64, "image/jpeg", frame_prompt)
            frame_result = self._parse_llm_response(raw)
            frame_results.append({
                "frame_idx":  indices[i] if i < len(indices) else i,
                "verdict":    frame_result.get("verdict", "UNCERTAIN"),
                "confidence": frame_result.get("confidence", 0.5),
            })
            if progress_callback:
                progress_callback(0.7 + (i + 1) / total_frames * 0.28)

        duration_ms = int((time.time() - start) * 1000)
        aggregated  = self._aggregate_video_results(frame_results)
        aggregated.update({
            "model":           f"{self._provider}/{self.get_active_model()}",
            "media_type":      "video",
            "frames_analyzed": len(frame_results),
            "duration_ms":     duration_ms,
            "backend":         "llm",
        })
        return aggregated

    def _aggregate_video_results(self, frame_results: list) -> dict:
        n             = len(frame_results)
        fake_votes    = sum(1 for fr in frame_results if fr["verdict"] == "FAKE")
        real_votes    = sum(1 for fr in frame_results if fr["verdict"] == "REAL")
        uncertain_votes = n - fake_votes - real_votes

        if fake_votes > real_votes:
            majority = "FAKE"
        elif real_votes > fake_votes:
            majority = "REAL"
        else:
            majority = "UNCERTAIN" if uncertain_votes > n // 2 else "REAL"

        matching  = [fr for fr in frame_results if fr["verdict"] == majority] or frame_results
        avg_conf  = sum(fr["confidence"] for fr in matching) / len(matching)
        decisive  = max(fake_votes, real_votes)
        consistency  = decisive / n if n > 0 else 0.5
        final_conf   = min(1.0, avg_conf * (0.7 + 0.3 * consistency))

        if uncertain_votes > n * 0.4:
            final_conf = min(final_conf, 0.62)
            majority   = "UNCERTAIN"

        return {
            "verdict":              majority,
            "confidence":           final_conf,
            "frame_results":        frame_results,
            "fake_frame_ratio":     fake_votes / n,
            "temporal_consistency": consistency,
        }

    # ─── AUDIO INFERENCE ──────────────────────────────────────────────────────

    def _run_audio_inference(self, file_path: str) -> dict:
        import librosa
        import numpy as np
        from PIL import Image as PILImage

        start = time.time()
        self._status_callback("Generating audio spectrogram…", 0.15)

        audio_array, sr      = librosa.load(file_path, sr=16000, mono=True)
        audio_duration_s     = len(audio_array) / 16000
        audio_array          = audio_array[: 16000 * 30]

        mel    = librosa.feature.melspectrogram(y=audio_array, sr=sr, n_mels=128, fmax=8000)
        mel_db = librosa.power_to_db(mel, ref=np.max)

        mel_norm = ((mel_db - mel_db.min()) / (mel_db.max() - mel_db.min() + 1e-8) * 255).astype(np.uint8)
        mel_norm = np.flipud(mel_norm)
        h, w     = mel_norm.shape
        r = np.clip(mel_norm * 1.5, 0, 255).astype(np.uint8)
        g = np.clip(mel_norm * 0.8, 0, 255).astype(np.uint8)
        b = np.clip(255 - mel_norm, 0, 255).astype(np.uint8)
        pil_img = PILImage.fromarray(np.stack([r, g, b], axis=-1), "RGB")
        pil_img = self._resize_image(pil_img, max_dim=768)
        b64     = self._image_to_base64(pil_img, "PNG")

        self._status_callback("Sending spectrogram to LLM API…", 0.5)
        raw    = self._call_api_vision(b64, "image/png", AUDIO_USER_PROMPT)
        result = self._parse_llm_response(raw)

        if result.get("confidence", 0) < 0.60:
            result["verdict"] = "UNCERTAIN"

        duration_ms = int((time.time() - start) * 1000)
        result.update({
            "model":            f"{self._provider}/{self.get_active_model()}",
            "media_type":       "audio",
            "audio_duration_s": round(audio_duration_s, 2),
            "duration_ms":      duration_ms,
            "backend":          "llm",
        })
        return result

    # ─── TEXT INFERENCE ───────────────────────────────────────────────────────

    def _run_text_inference(self, file_path: str) -> dict:
        from text_extractor import extract_text, get_analysis_chunks, build_text_metadata

        start = time.time()
        self._status_callback("Estraendo testo dal documento…", 0.05)

        extraction = extract_text(file_path)
        if extraction.get("extraction_error"):
            raise RuntimeError(
                f"Estrazione testo fallita: {extraction['extraction_error']}"
            )
        raw_text = extraction["raw_text"]
        if not raw_text.strip():
            raise ValueError("Il documento non contiene testo estraibile.")

        self._status_callback("Calcolando metadati forensi…", 0.15)
        meta         = build_text_metadata(file_path, raw_text)
        meta_context = self._build_text_metadata_context(meta)

        self._status_callback("Preparando testo per l'analisi…", 0.25)
        chunks           = get_analysis_chunks(raw_text)
        text_for_analysis = chunks[0]

        user_prompt = TEXT_USER_PROMPT_TEMPLATE.format(
            text_metadata_context=meta_context,
            text_content=text_for_analysis,
        )

        self._status_callback("Inviando testo all'LLM API…", 0.40)
        raw    = self._call_api_text(user_prompt)
        result = self._parse_llm_response(raw)

        duration_ms = int((time.time() - start) * 1000)
        result.update({
            "model":        f"{self._provider}/{self.get_active_model()}",
            "media_type":   "text",
            "duration_ms":  duration_ms,
            "backend":      "llm",
            "char_count":   meta.get("char_count", 0),
            "word_count":   meta.get("word_count", 0),
            "truncated":    meta.get("truncated", False),
            "language":     extraction.get("language_hint", "unknown"),
        })
        return result

    def _build_text_metadata_context(self, meta: dict) -> str:
        lines = ["=== FORENSIC TEXT METADATA ==="]
        lines.append(f"Format           : {meta.get('format', 'unknown')}")
        lines.append(f"File size        : {meta.get('file_size_bytes', 0):,} bytes")
        lines.append(f"Character count  : {meta.get('char_count', 0):,}")
        lines.append(f"Word count       : {meta.get('word_count', 0):,}")
        lines.append(f"Line count       : {meta.get('line_count', 0):,}")

        lex_div = meta.get("lexical_diversity", 0.0)
        lines.append(f"Lexical diversity (type/token): {lex_div:.3f}")
        if lex_div > 0.80:
            lines.append("  ← Unusually high lexical diversity (potential AI signal)")

        avg_sent = meta.get("avg_sentence_length", 0.0)
        lines.append(f"Avg sentence length (words)  : {avg_sent:.1f}")
        if 18.0 <= avg_sent <= 24.0:
            lines.append("  ← Sentence length in typical AI-generated range (18–24 words)")

        rep_score = meta.get("repetition_score", 0.0)
        lines.append(f"Repetition score (top-10 freq): {rep_score:.3f}")
        if rep_score > 0.15:
            lines.append("  ← High key-term repetition (AI signal)")

        punct_den = meta.get("punctuation_density", 0.0)
        lines.append(f"Punctuation density           : {punct_den:.4f}")

        lines.append(f"Has URLs                      : {meta.get('has_urls', False)}")
        lines.append(f"Has code blocks               : {meta.get('has_code_blocks', False)}")
        lines.append(
            f"Truncated (sampled excerpt)   : "
            f"{'Yes — head+mid+tail sampling applied' if meta.get('truncated') else 'No — full text analysed'}"
        )
        lines.append("=== END METADATA — BEGIN LINGUISTIC ANALYSIS ===")
        return "\n".join(lines)

    # ─── LLM API CALLS ────────────────────────────────────────────────────────

    def _call_api_text(self, user_prompt: str) -> str:
        """Chiama la Text API (NON Vision) per l'analisi del testo."""
        with self._lock:
            provider = self._provider
            api_key  = self._api_key
            model    = self._model_override or self._model

        if not api_key:
            raise RuntimeError(
                "Nessuna chiave API configurata. Aprire Settings → LLM API."
            )
        if provider not in self.SUPPORTED_PROVIDERS:
            raise RuntimeError(
                f"Provider LLM sconosciuto: '{provider}'. "
                f"Scegliere: {self.SUPPORTED_PROVIDERS}"
            )

        if provider == "openai":
            return self._call_openai_text(api_key, model, user_prompt)
        elif provider == "gemini":
            return self._call_gemini_text(api_key, model, user_prompt)
        elif provider == "anthropic":
            return self._call_anthropic_text(api_key, model, user_prompt)
        raise RuntimeError(f"Provider '{provider}' non implementato.")

    def _call_openai_text(self, api_key: str, model: str, prompt: str) -> str:
        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError("openai non installato. Eseguire: pip install openai")
        client   = OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": TEXT_SYSTEM_PROMPT},
                {"role": "user",   "content": prompt},
            ],
            max_tokens=1024,
            temperature=0.1,
        )
        return response.choices[0].message.content or ""

    def _call_gemini_text(self, api_key: str, model: str, prompt: str) -> str:
        try:
            import google.generativeai as genai
        except ImportError:
            raise ImportError(
                "google-generativeai non installato. "
                "Eseguire: pip install google-generativeai"
            )
        genai.configure(api_key=api_key)
        gmodel   = genai.GenerativeModel(
            model_name=model, system_instruction=TEXT_SYSTEM_PROMPT
        )
        response = gmodel.generate_content(
            prompt,
            generation_config=genai.GenerationConfig(
                temperature=0.1, max_output_tokens=1024
            ),
        )
        return response.text or ""

    def _call_anthropic_text(self, api_key: str, model: str, prompt: str) -> str:
        try:
            import anthropic
        except ImportError:
            raise ImportError(
                "anthropic non installato. Eseguire: pip install anthropic"
            )
        client  = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(
            model=model,
            max_tokens=1024,
            system=TEXT_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )
        return message.content[0].text if message.content else ""

    def _call_api_vision(self, image_b64: str, mime_type: str, user_prompt: str) -> str:
        with self._lock:
            provider = self._provider
            api_key  = self._api_key
            model    = self._model_override or self._model

        if not api_key:
            raise RuntimeError(
                "Nessuna chiave API configurata. Aprire Settings → LLM API."
            )
        if provider not in self.SUPPORTED_PROVIDERS:
            raise RuntimeError(
                f"Provider LLM sconosciuto: '{provider}'. "
                f"Scegliere: {self.SUPPORTED_PROVIDERS}"
            )

        if provider == "openai":
            return self._call_openai(api_key, model, image_b64, mime_type, user_prompt)
        elif provider == "gemini":
            return self._call_gemini(api_key, model, image_b64, mime_type, user_prompt)
        elif provider == "anthropic":
            return self._call_anthropic(api_key, model, image_b64, mime_type, user_prompt)
        raise RuntimeError(f"Provider '{provider}' non implementato.")

    def _call_openai(
        self, api_key: str, model: str, image_b64: str, mime_type: str, prompt: str
    ) -> str:
        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError("openai non installato. Eseguire: pip install openai")

        client   = OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{mime_type};base64,{image_b64}",
                                "detail": "high",
                            },
                        },
                        {"type": "text", "text": prompt},
                    ],
                },
            ],
            max_tokens=768,
            temperature=0.1,
        )
        return response.choices[0].message.content or ""

    def _call_gemini(
        self, api_key: str, model: str, image_b64: str, mime_type: str, prompt: str
    ) -> str:
        try:
            import google.generativeai as genai
        except ImportError:
            raise ImportError(
                "google-generativeai non installato. "
                "Eseguire: pip install google-generativeai"
            )

        genai.configure(api_key=api_key)
        gmodel   = genai.GenerativeModel(model_name=model, system_instruction=SYSTEM_PROMPT)
        raw_bytes = base64.b64decode(image_b64)
        response = gmodel.generate_content(
            [{"mime_type": mime_type, "data": raw_bytes}, prompt],
            generation_config=genai.GenerationConfig(temperature=0.1, max_output_tokens=768),
        )
        return response.text or ""

    def _call_anthropic(
        self, api_key: str, model: str, image_b64: str, mime_type: str, prompt: str
    ) -> str:
        try:
            import anthropic
        except ImportError:
            raise ImportError(
                "anthropic non installato. Eseguire: pip install anthropic"
            )

        client  = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(
            model=model,
            max_tokens=768,
            system=SYSTEM_PROMPT,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": mime_type,
                                "data": image_b64,
                            },
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        )
        return message.content[0].text if message.content else ""

    # ─── PARSING ──────────────────────────────────────────────────────────────

    def _parse_llm_response(self, raw: str) -> dict:
        raw = raw.strip()
        for marker in ("```json", "```"):
            if marker in raw:
                start = raw.find(marker) + len(marker)
                end   = raw.find("```", start)
                raw   = raw[start:end].strip()
                break

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            verdict    = "UNCERTAIN"
            confidence = 0.5
            reasoning  = raw[:200]
            if '"verdict": "FAKE"' in raw or "'verdict': 'FAKE'" in raw:
                verdict    = "FAKE"
                confidence = 0.72
            elif '"verdict": "REAL"' in raw or "'verdict': 'REAL'" in raw:
                verdict    = "REAL"
                confidence = 0.72
            return {"verdict": verdict, "confidence": confidence,
                    "reasoning": reasoning, "artifacts": []}

        verdict    = str(data.get("verdict", "UNCERTAIN")).upper()
        if verdict not in ("REAL", "FAKE", "UNCERTAIN"):
            verdict = "UNCERTAIN"
        confidence = float(data.get("confidence", 0.5))
        confidence = max(0.0, min(1.0, confidence))

        return {
            "verdict":    verdict,
            "confidence": confidence,
            "reasoning":  str(data.get("reasoning", "")),
            "artifacts":  list(data.get("artifacts", [])),
        }

    # ─── IMAGE HELPERS ────────────────────────────────────────────────────────

    @staticmethod
    def _resize_image(image, max_dim: int = 1280):
        from PIL import Image as PILImage
        w, h    = image.size
        longest = max(w, h)
        if longest <= max_dim:
            return image
        scale = max_dim / longest
        return image.resize((int(w * scale), int(h * scale)), PILImage.LANCZOS)

    @staticmethod
    def _image_to_base64(image, fmt: str = "JPEG") -> str:
        import io
        buf = io.BytesIO()
        image.save(buf, format=fmt, quality=88 if fmt == "JPEG" else None)
        buf.seek(0)
        return base64.b64encode(buf.read()).decode("utf-8")

    # ─── UTILITIES ────────────────────────────────────────────────────────────

    def _safe_run(
        self,
        fn: Callable,
        file_path: str,
        result_callback: Callable[[dict], None],
        error_callback: Callable[[Exception], None],
    ) -> None:
        try:
            result = fn(file_path)
            result_callback(result)
        except Exception as exc:
            error_callback(exc)
