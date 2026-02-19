"""
ui/splash.py — Borderless splash screen shown during model loading.
"""

import time
import customtkinter
from PIL import Image, ImageTk


class SplashScreen(customtkinter.CTkToplevel):
    """
    Borderless splash window displayed during startup model initialization.
    Auto-dismisses and triggers on_complete callback when ready.
    """

    DISPLAY_DURATION_MS = 2800
    FADE_STEPS = 20

    def __init__(self, master, splash_image_path: str, on_complete):
        super().__init__(master)
        self._on_complete = on_complete
        self._models_ready = False
        self._start_time = time.time()
        self._fading = False

        # Borderless, always on top
        self.overrideredirect(True)
        self.wm_attributes("-topmost", True)
        self.wm_attributes("-alpha", 1.0)

        # Window size matches splash image
        self._splash_w = 600
        self._splash_h = 400
        self.geometry(f"{self._splash_w}x{self._splash_h}")
        self._center_on_screen()

        # Background image
        self._bg_image = Image.open(splash_image_path).convert("RGB")
        self._bg_photo = ImageTk.PhotoImage(self._bg_image)

        self._canvas = customtkinter.CTkCanvas(
            self,
            width=self._splash_w,
            height=self._splash_h,
            bg="#1a1a2e",
            highlightthickness=0,
        )
        self._canvas.pack(fill="both", expand=True)
        self._canvas.create_image(0, 0, anchor="nw", image=self._bg_photo)

        # Status label
        self._status_var = customtkinter.StringVar(value="Initializing...")
        self._status_label = customtkinter.CTkLabel(
            self._canvas,
            textvariable=self._status_var,
            font=customtkinter.CTkFont(size=13),
            text_color="#8899aa",
            bg_color="#1a1a2e",
        )
        self._canvas.create_window(
            self._splash_w // 2,
            self._splash_h - 58,
            window=self._status_label,
        )

        # Progress bar
        self._progress_bar = customtkinter.CTkProgressBar(
            self._canvas,
            width=460,
            height=8,
            corner_radius=4,
            fg_color="#0f3460",
            progress_color="#00d4aa",
            mode="indeterminate",
        )
        self._canvas.create_window(
            self._splash_w // 2,
            self._splash_h - 28,
            window=self._progress_bar,
        )
        self._progress_bar.start()
        self._progress_value = 0.0

        # Start ready-check loop
        self.after(100, self._check_ready)

    def _center_on_screen(self) -> None:
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw - self._splash_w) // 2
        y = (sh - self._splash_h) // 2
        self.geometry(f"{self._splash_w}x{self._splash_h}+{x}+{y}")

    def update_status(self, message: str, progress: float) -> None:
        """Thread-safe status update (call from any thread)."""
        self.after(0, lambda: self._apply_status(message, progress))

    def _apply_status(self, message: str, progress: float) -> None:
        self._status_var.set(message)
        self._progress_value = progress
        if progress > 0:
            self._progress_bar.stop()
            self._progress_bar.configure(mode="determinate")
            self._progress_bar.set(progress)

    def mark_ready(self) -> None:
        """Call from model-loading thread when all models are loaded."""
        self.after(0, self._on_models_loaded)

    def _on_models_loaded(self) -> None:
        self._models_ready = True
        self._apply_status("Models loaded. Starting...", 1.0)

    def show_error(self, error: Exception) -> None:
        """Call from model-loading thread on error."""
        self.after(0, lambda: self._apply_status(f"Error: {error}", 0.0))

    def _check_ready(self) -> None:
        if self._fading:
            return
        elapsed_ms = (time.time() - self._start_time) * 1000
        if self._models_ready and elapsed_ms >= self.DISPLAY_DURATION_MS:
            self._start_fade_out()
        elif self._models_ready:
            remaining = int(self.DISPLAY_DURATION_MS - elapsed_ms)
            self.after(max(50, remaining), self._start_fade_out)
        else:
            self.after(100, self._check_ready)

    def _start_fade_out(self) -> None:
        if self._fading:
            return
        self._fading = True
        self._progress_bar.stop()
        self._fade_step(1.0)

    def _fade_step(self, alpha: float) -> None:
        if alpha > 0:
            self.wm_attributes("-alpha", alpha)
            self.after(16, lambda: self._fade_step(alpha - 1.0 / self.FADE_STEPS))
        else:
            self.wm_attributes("-alpha", 0.0)
            self.destroy()
            self._on_complete()
