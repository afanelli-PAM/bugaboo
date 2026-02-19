"""
detector.py — Deepfake detection logic wrapping HuggingFace models.
All public analyze_*() methods run in a ThreadPoolExecutor and invoke
callbacks on completion. Callers MUST dispatch those callbacks to the
tkinter main thread via root.after(0, ...).
"""

import os
import time
import threading
from concurrent.futures import ThreadPoolExecutor, Future
from typing import Callable, Any

import torch
import torch.nn.functional as F


class DeepfakeDetector:
    """
    Wraps all HuggingFace inference. Models are lazy-loaded on first use.
    Thread-safe: public analyze_*() methods submit work to a thread pool.
    """

    IMAGE_MODEL_ID = "prithivMLmods/Deep-Fake-Detector-v2-Model"
    AUDIO_MODEL_ID = "mo-thecreator/Deepfake-audio-detection"

    # Video sampling
    MIN_FRAMES = 8
    MAX_FRAMES = 24

    # Soglia minima di confidenza: sotto questa soglia il verdetto è "UNCERTAIN"
    CONFIDENCE_THRESHOLD = 0.65

    def __init__(
        self,
        status_callback: Callable[[str, float], None] | None = None,
        cache_dir: str | None = None,
    ):
        self._status_callback = status_callback or (lambda msg, p: None)
        self._cache_dir = cache_dir
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bugaboo")
        self._models_loaded = False
        self._load_lock = threading.Lock()

        self._image_processor = None
        self._image_model = None
        self._audio_feature_extractor = None
        self._audio_model = None

    # ─── MODEL LOADING ────────────────────────────────────────────────────────

    def load_models_async(
        self,
        on_complete: Callable[[], None],
        on_error: Callable[[Exception], None],
    ) -> Future:
        return self._executor.submit(self._load_all_models, on_complete, on_error)

    def _load_all_models(
        self,
        on_complete: Callable[[], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        try:
            self._load_image_model()
            self._load_audio_model()
            with self._load_lock:
                self._models_loaded = True
            self._status_callback("All models loaded.", 1.0)
            on_complete()
        except Exception as exc:
            on_error(exc)

    def _load_image_model(self) -> None:
        from transformers import ViTForImageClassification, ViTImageProcessor

        self._status_callback("Downloading image model (first run: ~350 MB)...", 0.05)
        kwargs = {}
        if self._cache_dir:
            kwargs["cache_dir"] = self._cache_dir

        self._image_processor = ViTImageProcessor.from_pretrained(
            self.IMAGE_MODEL_ID, **kwargs
        )
        self._status_callback("Image processor ready...", 0.25)

        self._image_model = ViTForImageClassification.from_pretrained(
            self.IMAGE_MODEL_ID, **kwargs
        )
        self._image_model.eval()
        self._status_callback("Image model loaded.", 0.50)

    def _load_audio_model(self) -> None:
        from transformers import AutoFeatureExtractor, AutoModelForAudioClassification

        self._status_callback("Downloading audio model (first run: ~380 MB)...", 0.55)
        kwargs = {}
        if self._cache_dir:
            kwargs["cache_dir"] = self._cache_dir

        self._audio_feature_extractor = AutoFeatureExtractor.from_pretrained(
            self.AUDIO_MODEL_ID, **kwargs
        )
        self._status_callback("Audio feature extractor ready...", 0.75)

        self._audio_model = AutoModelForAudioClassification.from_pretrained(
            self.AUDIO_MODEL_ID, **kwargs
        )
        self._audio_model.eval()
        self._status_callback("Audio model loaded.", 0.95)

    # ─── IMAGE ANALYSIS ───────────────────────────────────────────────────────

    def analyze_image(
        self,
        file_path: str,
        result_callback: Callable[[dict], None],
        error_callback: Callable[[Exception], None],
    ) -> Future:
        return self._executor.submit(
            self._safe_run, self._run_image_inference, file_path,
            result_callback, error_callback
        )

    def _run_image_inference(self, file_path: str) -> dict:
        from PIL import Image as PILImage

        self._ensure_models_loaded()
        start = time.time()

        image = PILImage.open(file_path).convert("RGB")
        inputs = self._image_processor(images=image, return_tensors="pt")

        with torch.no_grad():
            logits = self._image_model(**inputs).logits

        scores = F.softmax(logits, dim=1)[0]

        # Lookup robusto per nome label: trova gli indici per REAL e FAKE
        # indipendentemente dall'ordine nel config (evita falsi positivi da label invertiti)
        id2label = self._image_model.config.id2label
        print(f"[DEBUG] Image model id2label: {id2label}")
        print(f"[DEBUG] Softmax scores: { {id2label[i]: float(scores[i].item()) for i in range(len(scores))} }")

        fake_idx = next(
            (i for i, lbl in id2label.items() if self._normalize_label(lbl) == "FAKE"), 1
        )
        real_idx = next(
            (i for i, lbl in id2label.items() if self._normalize_label(lbl) == "REAL"), 0
        )

        score_fake = float(scores[fake_idx].item())
        score_real = float(scores[real_idx].item())

        if score_fake > score_real:
            raw_verdict = "FAKE"
            confidence = score_fake
        else:
            raw_verdict = "REAL"
            confidence = score_real

        # Applica soglia: sotto CONFIDENCE_THRESHOLD il verdetto è UNCERTAIN
        verdict = raw_verdict if confidence >= self.CONFIDENCE_THRESHOLD else "UNCERTAIN"

        label_scores = {
            "REAL": score_real,
            "FAKE": score_fake,
        }

        print(f"[DEBUG] Verdict: {verdict} (raw: {raw_verdict}, confidence: {confidence:.3f})")
        duration_ms = int((time.time() - start) * 1000)
        return {
            "verdict": verdict,
            "confidence": confidence,
            "label_scores": label_scores,
            "model": self.IMAGE_MODEL_ID.split("/")[-1],
            "media_type": "image",
            "duration_ms": duration_ms,
        }

    # ─── VIDEO ANALYSIS ───────────────────────────────────────────────────────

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
            file_path,
            result_callback,
            error_callback,
        )

    def _run_video_inference(
        self, file_path: str, progress_callback: Callable[[float], None] | None
    ) -> dict:
        import cv2
        from PIL import Image as PILImage

        self._ensure_models_loaded()
        start = time.time()

        cap = cv2.VideoCapture(file_path)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames <= 0:
            cap.release()
            raise ValueError("Could not read video or video has no frames.")

        n_sample = max(self.MIN_FRAMES, min(self.MAX_FRAMES, total_frames // 30))
        indices = [int(i * total_frames / n_sample) for i in range(n_sample)]

        # Pre-calcola indici REAL/FAKE per nome (robusto a label invertiti)
        id2label = self._image_model.config.id2label
        fake_idx = next(
            (i for i, lbl in id2label.items() if self._normalize_label(lbl) == "FAKE"), 1
        )
        real_idx = next(
            (i for i, lbl in id2label.items() if self._normalize_label(lbl) == "REAL"), 0
        )

        frame_results = []
        for seq_i, frame_idx in enumerate(indices):
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ret, frame = cap.read()
            if not ret:
                continue
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            pil_img = PILImage.fromarray(rgb)

            inputs = self._image_processor(images=pil_img, return_tensors="pt")
            with torch.no_grad():
                logits = self._image_model(**inputs).logits
            scores = F.softmax(logits, dim=1)[0]

            score_fake = float(scores[fake_idx].item())
            score_real = float(scores[real_idx].item())

            if score_fake > score_real:
                raw_verdict = "FAKE"
                conf = score_fake
            else:
                raw_verdict = "REAL"
                conf = score_real

            # Usa UNCERTAIN per frame con bassa confidenza
            verdict = raw_verdict if conf >= self.CONFIDENCE_THRESHOLD else "UNCERTAIN"

            frame_results.append({
                "frame_idx": frame_idx,
                "verdict": verdict,
                "confidence": conf,
            })

            if progress_callback:
                progress_callback((seq_i + 1) / n_sample)

        cap.release()

        if not frame_results:
            raise ValueError("No frames could be analysed.")

        aggregated = self._aggregate_video_results(frame_results)
        aggregated["model"] = self.IMAGE_MODEL_ID.split("/")[-1]
        aggregated["media_type"] = "video"
        aggregated["frames_analyzed"] = len(frame_results)
        aggregated["duration_ms"] = int((time.time() - start) * 1000)
        return aggregated

    def _aggregate_video_results(self, frame_results: list) -> dict:
        n = len(frame_results)
        fake_votes = sum(1 for fr in frame_results if fr["verdict"] == "FAKE")
        real_votes = sum(1 for fr in frame_results if fr["verdict"] == "REAL")
        uncertain_votes = sum(1 for fr in frame_results if fr["verdict"] == "UNCERTAIN")

        # Determina il verdetto di maggioranza (UNCERTAIN non vota)
        if fake_votes > real_votes:
            majority_verdict = "FAKE"
        elif real_votes > fake_votes:
            majority_verdict = "REAL"
        else:
            # Parità: se troppi UNCERTAIN, verdetto UNCERTAIN
            majority_verdict = "UNCERTAIN" if uncertain_votes > n // 2 else "REAL"

        matching = [fr for fr in frame_results if fr["verdict"] == majority_verdict]
        if not matching:
            matching = frame_results  # fallback

        avg_confidence = sum(fr["confidence"] for fr in matching) / len(matching)
        decisive_votes = max(fake_votes, real_votes)
        temporal_consistency = decisive_votes / n if n > 0 else 0.5
        final_confidence = avg_confidence * (0.7 + 0.3 * temporal_consistency)
        final_confidence = min(1.0, final_confidence)

        # Se troppi frame UNCERTAIN, abbassa la confidenza finale
        if uncertain_votes > n * 0.4:
            final_confidence = min(final_confidence, 0.62)
            majority_verdict = "UNCERTAIN"

        return {
            "verdict": majority_verdict,
            "confidence": final_confidence,
            "frame_results": frame_results,
            "fake_frame_ratio": fake_votes / n,
            "temporal_consistency": temporal_consistency,
        }

    # ─── AUDIO ANALYSIS ───────────────────────────────────────────────────────

    def analyze_audio(
        self,
        file_path: str,
        result_callback: Callable[[dict], None],
        error_callback: Callable[[Exception], None],
    ) -> Future:
        return self._executor.submit(
            self._safe_run, self._run_audio_inference, file_path,
            result_callback, error_callback
        )

    def _run_audio_inference(self, file_path: str) -> dict:
        import librosa

        self._ensure_models_loaded()
        start = time.time()

        audio_array, sr = librosa.load(file_path, sr=16000, mono=True)
        audio_duration_s = len(audio_array) / 16000

        # Clip to 30 seconds to prevent OOM
        audio_array = audio_array[: 16000 * 30]

        inputs = self._audio_feature_extractor(
            audio_array,
            sampling_rate=16000,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=16000 * 30,
        )

        with torch.no_grad():
            logits = self._audio_model(**inputs).logits

        scores = F.softmax(logits, dim=1)[0]
        predicted_idx = int(scores.argmax().item())
        label = self._audio_model.config.id2label[predicted_idx]
        confidence = float(scores[predicted_idx].item())
        verdict = self._normalize_label(label)

        label_scores = {
            self._normalize_label(self._audio_model.config.id2label[i]): float(scores[i].item())
            for i in range(len(scores))
        }

        duration_ms = int((time.time() - start) * 1000)
        return {
            "verdict": verdict,
            "confidence": confidence,
            "label_scores": label_scores,
            "model": self.AUDIO_MODEL_ID.split("/")[-1],
            "media_type": "audio",
            "audio_duration_s": round(audio_duration_s, 2),
            "duration_ms": duration_ms,
        }

    # ─── UTILITIES ────────────────────────────────────────────────────────────

    def _normalize_label(self, label: str) -> str:
        """Normalize HuggingFace label variants to 'REAL' or 'FAKE'."""
        lower = label.lower().strip()
        if lower in ("fake", "deepfake", "spoof", "spoofed", "ai", "ai-generated",
                     "artificial", "generated", "manipulated"):
            return "FAKE"
        if lower in ("real", "realism", "genuine", "bonafide", "bona-fide",
                     "authentic", "human", "original"):
            return "REAL"
        # Fallback: if the label index 1 is predicted and we're unsure, treat as FAKE
        return "FAKE" if "fake" in lower or "deep" in lower or "spoof" in lower else "REAL"

    def _ensure_models_loaded(self) -> None:
        with self._load_lock:
            if not self._models_loaded:
                raise RuntimeError(
                    "Models are not loaded yet. "
                    "Wait for load_models_async() to complete before analyzing."
                )

    def _safe_run(
        self,
        fn: Callable,
        file_path: str,
        result_callback: Callable[[dict], None],
        error_callback: Callable[[Exception], None],
    ) -> None:
        """Runs fn(file_path), calls result_callback or error_callback."""
        try:
            result = fn(file_path)
            result_callback(result)
        except Exception as exc:
            error_callback(exc)

    def get_model_info(self) -> dict:
        return {
            "image_model": self.IMAGE_MODEL_ID,
            "audio_model": self.AUDIO_MODEL_ID,
            "models_loaded": self._models_loaded,
        }

    def shutdown(self) -> None:
        """Gracefully shut down the thread pool."""
        self._executor.shutdown(wait=False)
