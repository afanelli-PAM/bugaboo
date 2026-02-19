"""
ui/result_panel.py — Detection result display panel with verdict, confidence gauge,
and per-frame chart for video analysis.
"""

import math
import customtkinter


class ResultPanel(customtkinter.CTkFrame):
    """
    Shows detection results. Three states: idle, analyzing, result.
    """

    ACCENT = "#00d4aa"
    REAL_COLOR = "#00d4aa"
    FAKE_COLOR = "#e94560"
    UNCERTAIN_COLOR = "#f0c040"  # giallo per verdetti incerti
    BG = "#0f3460"
    PANEL = "#16213e"

    def __init__(self, master, **kwargs):
        kwargs.setdefault("fg_color", self.PANEL)
        kwargs.setdefault("corner_radius", 12)
        super().__init__(master, **kwargs)
        self._state = "idle"
        self._build()

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # ── IDLE state ──
        self._idle_frame = customtkinter.CTkFrame(self, fg_color="transparent")
        self._idle_icon = customtkinter.CTkLabel(
            self._idle_frame,
            text="🔍",
            font=customtkinter.CTkFont(size=52),
            text_color="#3a4a5a",
        )
        self._idle_icon.pack(pady=(30, 8))
        self._idle_label = customtkinter.CTkLabel(
            self._idle_frame,
            text="Load a file to begin analysis",
            font=customtkinter.CTkFont(size=15),
            text_color="#3a4a5a",
        )
        self._idle_label.pack()
        self._idle_sublabel = customtkinter.CTkLabel(
            self._idle_frame,
            text="Supported: images, videos, audio",
            font=customtkinter.CTkFont(size=12),
            text_color="#2a3a4a",
        )
        self._idle_sublabel.pack(pady=(4, 30))

        # ── ANALYZING state ──
        self._analyzing_frame = customtkinter.CTkFrame(self, fg_color="transparent")
        self._analyzing_title = customtkinter.CTkLabel(
            self._analyzing_frame,
            text="Analyzing...",
            font=customtkinter.CTkFont(size=18, weight="bold"),
            text_color="#8899aa",
        )
        self._analyzing_title.pack(pady=(30, 6))
        self._analyzing_file_label = customtkinter.CTkLabel(
            self._analyzing_frame,
            text="",
            font=customtkinter.CTkFont(size=12),
            text_color="#5a6a7a",
            wraplength=320,
        )
        self._analyzing_file_label.pack(pady=(0, 18))
        self._analyzing_bar = customtkinter.CTkProgressBar(
            self._analyzing_frame,
            width=300,
            height=10,
            corner_radius=5,
            fg_color="#0f3460",
            progress_color="#00d4aa",
            mode="indeterminate",
        )
        self._analyzing_bar.pack(pady=(0, 8))
        self._analyzing_hint = customtkinter.CTkLabel(
            self._analyzing_frame,
            text="This may take a few moments on first run\nwhile models load from cache.",
            font=customtkinter.CTkFont(size=11),
            text_color="#3a4a5a",
            justify="center",
        )
        self._analyzing_hint.pack(pady=(8, 30))

        # ── RESULT state ──
        self._result_frame = customtkinter.CTkFrame(self, fg_color="transparent")
        self._verdict_label = customtkinter.CTkLabel(
            self._result_frame,
            text="",
            font=customtkinter.CTkFont(size=52, weight="bold"),
            text_color=self.REAL_COLOR,
        )
        self._verdict_label.pack(pady=(22, 0))

        self._verdict_sub = customtkinter.CTkLabel(
            self._result_frame,
            text="",
            font=customtkinter.CTkFont(size=13),
            text_color="#8899aa",
        )
        self._verdict_sub.pack(pady=(0, 12))

        # Confidence bar row
        conf_row = customtkinter.CTkFrame(self._result_frame, fg_color="transparent")
        conf_row.pack(fill="x", padx=24, pady=(0, 4))
        customtkinter.CTkLabel(
            conf_row,
            text="Confidence",
            font=customtkinter.CTkFont(size=12),
            text_color="#8899aa",
        ).pack(side="left")
        self._conf_pct_label = customtkinter.CTkLabel(
            conf_row,
            text="",
            font=customtkinter.CTkFont(size=12, weight="bold"),
            text_color="#e8e8e8",
        )
        self._conf_pct_label.pack(side="right")

        self._conf_bar = customtkinter.CTkProgressBar(
            self._result_frame,
            width=310,
            height=12,
            corner_radius=6,
            fg_color="#0f3460",
            progress_color="#00d4aa",
            mode="determinate",
        )
        self._conf_bar.set(0)
        self._conf_bar.pack(padx=24, pady=(0, 12))

        # Gauge canvas (arc meter)
        self._gauge_canvas = customtkinter.CTkCanvas(
            self._result_frame,
            width=200,
            height=110,
            bg="#16213e",
            highlightthickness=0,
        )
        self._gauge_canvas.pack(pady=(0, 8))

        # Per-frame chart (video only)
        self._chart_label = customtkinter.CTkLabel(
            self._result_frame,
            text="Frame analysis",
            font=customtkinter.CTkFont(size=11),
            text_color="#5a6a7a",
        )
        self._frame_chart = customtkinter.CTkCanvas(
            self._result_frame,
            width=310,
            height=50,
            bg="#16213e",
            highlightthickness=0,
        )

        # LLM Reasoning (shown only for LLM backend)
        self._reasoning_label = customtkinter.CTkLabel(
            self._result_frame,
            text="",
            font=customtkinter.CTkFont(size=11),
            text_color="#8899aa",
            wraplength=320,
            justify="left",
            anchor="w",
        )

        # Duration label
        self._duration_label = customtkinter.CTkLabel(
            self._result_frame,
            text="",
            font=customtkinter.CTkFont(size=11),
            text_color="#3a4a5a",
        )
        self._duration_label.pack(pady=(0, 16))

        # Show idle by default
        self.set_idle()

    def _show_frame(self, frame: customtkinter.CTkFrame) -> None:
        for f in (self._idle_frame, self._analyzing_frame, self._result_frame):
            f.grid_forget()
        frame.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)

    def set_idle(self) -> None:
        if self._state == "analyzing":
            self._analyzing_bar.stop()
        self._state = "idle"
        self._show_frame(self._idle_frame)

    def set_analyzing(self, filename: str = "") -> None:
        self._state = "analyzing"
        self._analyzing_file_label.configure(text=filename)
        self._analyzing_bar.configure(mode="indeterminate")
        self._analyzing_bar.start()
        self._show_frame(self._analyzing_frame)

    def set_video_progress(self, progress: float) -> None:
        """Update progress bar during video frame analysis (0.0–1.0)."""
        if self._state == "analyzing":
            self._analyzing_bar.stop()
            self._analyzing_bar.configure(mode="determinate")
            self._analyzing_bar.set(progress)
            self._analyzing_title.configure(
                text=f"Analyzing frames... {int(progress * 100)}%"
            )

    def set_result(self, verdict: str, confidence: float, details: dict) -> None:
        if self._state == "analyzing":
            self._analyzing_bar.stop()
        self._state = "result"

        v = verdict.upper()
        if v == "FAKE":
            color = self.FAKE_COLOR
        elif v == "REAL":
            color = self.REAL_COLOR
        else:
            color = self.UNCERTAIN_COLOR
        is_fake = v == "FAKE"

        # Per UNCERTAIN mostra "?" invece della label vuota
        display_verdict = "UNCERTAIN" if v == "UNCERTAIN" else verdict.upper()
        self._verdict_label.configure(text=display_verdict, text_color=color)
        self._conf_bar.configure(progress_color=color)

        media_type = details.get("media_type", "image")
        model_name = details.get("model", "")
        sub_parts  = [f"Media: {media_type}"]
        if media_type == "text":
            wc = details.get("word_count", 0)
            cc = details.get("char_count", 0)
            trunc = details.get("truncated", False)
            if wc:
                trunc_note = " (campionato)" if trunc else ""
                sub_parts.append(f"{wc:,} parole · {cc:,} caratteri{trunc_note}")
        if model_name:
            sub_parts.append(f"Model: {model_name}")
        if v == "UNCERTAIN":
            sub_parts.append("Confidenza insufficiente")
        self._verdict_sub.configure(text="  |  ".join(sub_parts))

        pct = confidence * 100
        self._conf_pct_label.configure(text=f"{pct:.1f}%")
        self._conf_bar.set(confidence)

        self._draw_gauge(confidence, color)

        # LLM reasoning / artifacts
        reasoning = details.get("reasoning", "")
        artifacts = details.get("artifacts", [])
        if reasoning or artifacts:
            lines = []
            if reasoning:
                lines.append(f"💡 {reasoning}")
            if artifacts:
                art_str = ", ".join(artifacts[:5])
                lines.append(f"🔍 Artifact: {art_str}")
            self._reasoning_label.configure(text="\n".join(lines))
            self._reasoning_label.pack(padx=24, pady=(0, 8), fill="x")
        else:
            self._reasoning_label.pack_forget()

        duration_ms = details.get("duration_ms", 0)
        if duration_ms:
            self._duration_label.configure(text=f"Analyzed in {duration_ms}ms")

        # Per-frame chart (video)
        frame_results = details.get("frame_results", [])
        if frame_results:
            self._chart_label.pack(pady=(0, 2))
            self._frame_chart.pack(pady=(0, 8))
            self._draw_frame_chart(frame_results)
        else:
            self._chart_label.pack_forget()
            self._frame_chart.pack_forget()

        self._show_frame(self._result_frame)
        # Animate verdict label font size
        self._animate_verdict(12)

    def _animate_verdict(self, size: int) -> None:
        if size <= 52:
            self._verdict_label.configure(
                font=customtkinter.CTkFont(size=size, weight="bold")
            )
            self.after(14, lambda: self._animate_verdict(size + 4))

    def _draw_gauge(self, confidence: float, color: str) -> None:
        c = self._gauge_canvas
        c.delete("all")
        cx, cy = 100, 100
        r = 78

        # Background arc (full 180°)
        c.create_arc(
            cx - r, cy - r, cx + r, cy + r,
            start=0, extent=180,
            style="arc", outline="#0f3460", width=16,
        )

        # Colored arc representing confidence
        extent = confidence * 180
        # Interpolate color: red → yellow → green
        arc_color = self._interp_gauge_color(confidence)
        if extent > 0:
            c.create_arc(
                cx - r, cy - r, cx + r, cy + r,
                start=0, extent=extent,
                style="arc", outline=arc_color, width=16,
            )

        # Needle
        angle_deg = confidence * 180
        angle_rad = math.radians(180 - angle_deg)
        nx = cx + int((r - 8) * math.cos(angle_rad))
        ny = cy - int((r - 8) * math.sin(angle_rad))
        c.create_line(cx, cy, nx, ny, fill="#e8e8e8", width=3)
        c.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, fill="#e8e8e8", outline="")

        # Percentage text
        c.create_text(
            cx, cy - 20,
            text=f"{int(confidence * 100)}%",
            fill=color,
            font=("Segoe UI", 16, "bold"),
        )

    def _interp_gauge_color(self, t: float) -> str:
        """Interpolate color: 0=red, 0.5=yellow, 1=green."""
        if t < 0.5:
            r = 255
            g = int(255 * (t / 0.5))
            b = 0
        else:
            r = int(255 * (1 - (t - 0.5) / 0.5))
            g = 220
            b = 0
        return f"#{r:02x}{g:02x}{b:02x}"

    def _draw_frame_chart(self, frame_results: list) -> None:
        c = self._frame_chart
        c.delete("all")
        n = len(frame_results)
        if n == 0:
            return
        w, h = 310, 50
        bar_w = max(2, w // n - 1)
        for i, fr in enumerate(frame_results):
            x0 = i * (bar_w + 1)
            x1 = x0 + bar_w
            conf = fr.get("confidence", 0.5)
            bar_h = int(conf * (h - 8))
            v = fr.get("verdict", "REAL").upper()
            if v == "FAKE":
                color = self.FAKE_COLOR
            elif v == "UNCERTAIN":
                color = self.UNCERTAIN_COLOR
            else:
                color = self.REAL_COLOR
            c.create_rectangle(x0, h - bar_h, x1, h, fill=color, outline="")
