"""
app.py — BugabooApp: orchestrates UI, detector, LLM detector and threading boundary.
All detector result callbacks are dispatched to the tkinter main thread
via root.after(0, ...).
"""

import os
import sys
import threading
import customtkinter
from PIL import Image, ImageTk

from detector import DeepfakeDetector
from llm_detector import LLMDetector
from logo_generator import FleaMascotGenerator
from ui.splash import SplashScreen
from ui.main_window import MainWindow
from ui.dnd_ctk import DnDAwareCTk
from ui.settings_dialog import load_dotenv


class BugabooApp:
    """
    Application entry object. Owns the CTk root window.
    Wires MainWindow callbacks to DeepfakeDetector / LLMDetector calls.
    """

    WINDOW_W = 1200
    WINDOW_H = 780
    MIN_W = 900
    MIN_H = 600

    def __init__(self):
        # Load .env first so API keys are available from the start
        load_dotenv()

        self._assets_dir = os.path.join(os.path.dirname(__file__), "assets")
        self._root = DnDAwareCTk()
        self._root.withdraw()

        self._detector: DeepfakeDetector | None = None
        self._llm_detector: LLMDetector | None = None
        self._main_window: MainWindow | None = None
        self._splash: SplashScreen | None = None

        # Cancellation flag — set to True to abort current analysis
        self._cancel_event = threading.Event()
        # Future of the currently running analysis (if any)
        self._current_future = None

    def start(self) -> None:
        """Entry point: generate assets, show splash, load models, run event loop."""
        try:
            FleaMascotGenerator.ensure_assets(self._assets_dir)
        except Exception as exc:
            print(f"[WARN] Asset generation failed: {exc}", file=sys.stderr)

        # Create detectors
        self._detector = DeepfakeDetector(
            status_callback=self._on_model_status,
        )
        self._llm_detector = LLMDetector(
            status_callback=self._on_llm_status,
        )

        # Show splash
        splash_bg = os.path.join(self._assets_dir, "splash_bg.png")
        self._splash = SplashScreen(
            master=self._root,
            splash_image_path=splash_bg,
            on_complete=self._on_splash_done,
        )

        # Start local model loading in background (LLM needs no preloading)
        self._detector.load_models_async(
            on_complete=self._splash.mark_ready,
            on_error=lambda e: self._root.after(0, lambda: self._on_model_error(e)),
        )

        self._root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._root.mainloop()

    # ─── SPLASH / STATUS ──────────────────────────────────────────────────────

    def _on_model_status(self, message: str, progress: float) -> None:
        if self._splash:
            self._root.after(0, lambda: self._splash.update_status(message, progress))

    def _on_llm_status(self, message: str, progress: float) -> None:
        if self._main_window:
            self._root.after(
                0, lambda: self._main_window._status_var.set(message)
            )

    def _on_model_error(self, error: Exception) -> None:
        if self._splash:
            self._splash.update_status(f"Error loading models: {error}", 0.0)
        self._root.after(4000, self._on_splash_done)

    def _on_splash_done(self) -> None:
        self._main_window = MainWindow(
            master=self._root,
            on_analyze=self._on_analyze_requested,
            on_cancel=self._on_cancel_requested,
            on_settings_saved=self._on_settings_saved,
            assets_dir=self._assets_dir,
        )

        self._root.title("Bugaboo — Deepfake Detector")
        self._root.geometry(f"{self.WINDOW_W}x{self.WINDOW_H}")
        self._root.minsize(self.MIN_W, self.MIN_H)
        self._root.configure(fg_color="#1a1a2e")

        icon_path = os.path.join(self._assets_dir, "flea_icon.png")
        if os.path.exists(icon_path):
            try:
                icon_img = Image.open(icon_path).convert("RGBA")
                self._icon_photo = ImageTk.PhotoImage(icon_img)
                self._root.iconphoto(True, self._icon_photo)
            except Exception:
                pass

        self._center_window()
        self._root.deiconify()

    def _center_window(self) -> None:
        self._root.update_idletasks()
        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        x = (sw - self.WINDOW_W) // 2
        y = max(0, (sh - self.WINDOW_H) // 2)
        self._root.geometry(f"{self.WINDOW_W}x{self.WINDOW_H}+{x}+{y}")

    # ─── ANALYSIS ORCHESTRATION ───────────────────────────────────────────────

    def _on_analyze_requested(self, file_path: str, media_type: str, backend: str) -> None:
        """Called by MainWindow when user clicks Analyze. backend='local'|'llm'."""
        # Reset cancel flag
        self._cancel_event.clear()

        result_cb = self._make_result_handler(file_path, media_type)
        error_cb  = self._make_error_handler(file_path)

        if backend == "llm":
            det = self._llm_detector
            if not det or not det.is_configured():
                self._root.after(
                    0,
                    lambda: self._on_analyze_error(
                        RuntimeError(
                            "Nessuna chiave API configurata.\n"
                            "Aprire Settings → LLM API e inserire la chiave."
                        ),
                        file_path,
                    ),
                )
                return
            if media_type == "image":
                future = det.analyze_image(file_path, result_cb, error_cb)
            elif media_type == "video":
                progress_cb = self._make_video_progress_handler()
                future = det.analyze_video(file_path, result_cb, error_cb, progress_cb)
            elif media_type == "audio":
                future = det.analyze_audio(file_path, result_cb, error_cb)
            elif media_type == "text":
                future = det.analyze_text(file_path, result_cb, error_cb)
            else:
                future = det.analyze_image(file_path, result_cb, error_cb)
        else:
            det = self._detector
            if not det:
                return
            if media_type == "text":
                # Local ViT non supporta testo → redirect automatico a LLM
                if self._llm_detector and self._llm_detector.is_configured():
                    future = self._llm_detector.analyze_text(
                        file_path, result_cb, error_cb
                    )
                else:
                    self._root.after(
                        0,
                        lambda: self._on_analyze_error(
                            RuntimeError(
                                "L'analisi di testo richiede il backend LLM API.\n"
                                "Aprire Settings e configurare una chiave API."
                            ),
                            file_path,
                        ),
                    )
                    return
            elif media_type == "image":
                future = det.analyze_image(file_path, result_cb, error_cb)
            elif media_type == "video":
                progress_cb = self._make_video_progress_handler()
                future = det.analyze_video(file_path, result_cb, error_cb, progress_cb)
            elif media_type == "audio":
                future = det.analyze_audio(file_path, result_cb, error_cb)
            else:
                future = det.analyze_image(file_path, result_cb, error_cb)

        self._current_future = future

    def _on_cancel_requested(self) -> None:
        """Called by MainWindow when user clicks Stop."""
        self._cancel_event.set()
        if self._current_future and not self._current_future.done():
            self._current_future.cancel()
        self._current_future = None
        if self._main_window:
            self._main_window._status_var.set("Analisi annullata.")
            self._main_window.show_cancelled()

    def _make_result_handler(self, file_path: str, media_type: str):
        def handler(result: dict) -> None:
            if self._cancel_event.is_set():
                return  # discarded — user cancelled
            self._root.after(
                0,
                lambda: self._on_result_received(result, file_path, media_type),
            )
        return handler

    def _on_result_received(self, result: dict, file_path: str, media_type: str) -> None:
        if not self._main_window:
            return
        verdict    = result.get("verdict", "UNKNOWN")
        confidence = result.get("confidence", 0.0)
        result["media_type"] = media_type
        self._main_window.show_result(verdict, confidence, result)

        # Use URL display name if the analysis came from a URL fetch
        url_result = getattr(self._main_window, "_current_url_result", None)
        if url_result is not None and url_result.local_path == file_path:
            display_name = url_result.display_name[:60]
        else:
            display_name = os.path.basename(file_path)

        self._main_window.add_history_entry(
            filename=display_name,
            verdict=verdict,
            confidence=confidence,
            media_type=media_type,
        )

    def _make_error_handler(self, file_path: str):
        def handler(error: Exception) -> None:
            if self._cancel_event.is_set():
                return  # ignore errors after cancel
            self._root.after(0, lambda: self._on_analyze_error(error, file_path))
        return handler

    def _on_analyze_error(self, error: Exception, file_path: str) -> None:
        fname = os.path.basename(file_path)
        msg   = f"Analisi fallita per '{fname}':\n{error}"
        print(f"[ERROR] {msg}", file=sys.stderr)
        if self._main_window:
            self._main_window._status_var.set(f"Errore: {error}")
            self._main_window.show_cancelled()   # re-enables button, clears spinner
        try:
            import tkinter.messagebox as mb
            mb.showerror("Errore di analisi", msg, parent=self._root)
        except Exception:
            pass

    def _make_video_progress_handler(self):
        def handler(progress: float) -> None:
            if self._cancel_event.is_set():
                return
            self._root.after(
                0,
                lambda: self._main_window.update_video_progress(progress)
                if self._main_window else None,
            )
        return handler

    # ─── SETTINGS ─────────────────────────────────────────────────────────────

    def _on_settings_saved(self) -> None:
        """Called after API key save or model change — reload LLM detector config."""
        if self._llm_detector:
            self._llm_detector.reload_config()
            # Apply model override from env (set by UI model selector)
            model_override = os.environ.get("BUGABOO_LLM_MODEL", "").strip()
            self._llm_detector.set_model_override(model_override if model_override else None)

    # ─── LIFECYCLE ────────────────────────────────────────────────────────────

    def _on_close(self) -> None:
        self._cancel_event.set()
        if self._detector:
            self._detector.shutdown()
        if self._llm_detector:
            self._llm_detector.shutdown()
        # Clean up any URL temp file
        if self._main_window:
            url_result = getattr(self._main_window, "_current_url_result", None)
            if url_result is not None:
                try:
                    url_result.cleanup()
                except Exception:
                    pass
        self._root.destroy()
