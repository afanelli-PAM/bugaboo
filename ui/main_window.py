"""
ui/main_window.py — Primary application window layout.
"""

import os
import threading
import datetime
import customtkinter
from PIL import Image
from tkinter import filedialog

from ui.result_panel import ResultPanel
from ui.about_dialog import AboutDialog
from ui.settings_dialog import SettingsDialog, load_dotenv


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tiff", ".tif"}
VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a"}
TEXT_EXTS  = {
    ".txt", ".md", ".rst", ".csv",
    ".py", ".js", ".ts", ".html", ".css",
    ".json", ".xml", ".yaml", ".yml",
    ".docx", ".xlsx", ".pptx",
    ".pdf", ".epub", ".rtf",
}

_TEXT_GLOB = ("*.txt *.md *.rst *.csv *.pdf *.docx *.xlsx *.pptx "
              "*.py *.js *.ts *.html *.css *.json *.xml *.yaml *.yml "
              "*.epub *.rtf")

ALL_FILETYPES = [
    ("All supported",
     "*.jpg *.jpeg *.png *.webp *.bmp *.gif *.tiff *.tif "
     "*.mp4 *.avi *.mov *.mkv *.webm "
     "*.wav *.mp3 *.flac *.ogg *.m4a " + _TEXT_GLOB),
    ("Images",    "*.jpg *.jpeg *.png *.webp *.bmp *.gif *.tiff *.tif"),
    ("Videos",    "*.mp4 *.avi *.mov *.mkv *.webm"),
    ("Audio",     "*.wav *.mp3 *.flac *.ogg *.m4a"),
    ("Documents", _TEXT_GLOB),
    ("All files", "*.*"),
]


class MainWindow(customtkinter.CTkFrame):
    """
    Primary application frame. Contains: header, drop zone, media type selector,
    backend selector, file info, analyze/stop button, result panel, history log.
    """

    BG     = "#1a1a2e"
    PANEL  = "#16213e"
    CARD   = "#0f3460"
    ACCENT = "#00d4aa"
    REAL_COLOR = "#00d4aa"
    FAKE_COLOR = "#e94560"
    TEXT   = "#e8e8e8"
    MUTED  = "#8899aa"

    def __init__(
        self,
        master,
        on_analyze,
        assets_dir: str,
        on_cancel=None,
        on_settings_saved=None,
        **kwargs,
    ):
        kwargs.setdefault("fg_color", self.BG)
        super().__init__(master, **kwargs)
        self._on_analyze        = on_analyze
        self._on_cancel         = on_cancel
        self._on_settings_saved = on_settings_saved
        self._assets_dir        = assets_dir

        self._current_file: str | None = None
        self._current_media_type: str  = "auto"
        self._history_entries = []
        self._about_dialog    = None
        self._settings_dialog = None
        self._analyzing       = False  # True while a job is running
        self._current_url_result = None  # URLFetchResult | None

        # Load .env so keys are available before building the UI
        load_dotenv()

        self.pack(fill="both", expand=True)
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(2, weight=0)

        self._build_header()
        self._build_left_panel()
        self._build_right_panel()
        self._build_status_bar()

        # Drag-and-drop
        self._dnd_available = False
        try:
            self.master.drop_target_register("DND_Files")   # type: ignore
            self.master.dnd_bind("<<Drop>>", self._on_drop) # type: ignore
            self._dnd_available = True
        except Exception:
            pass

        # Set default backend based on configured API key
        self._set_default_backend()

    # ─── HEADER ───────────────────────────────────────────────────────────────

    def _build_header(self) -> None:
        header = customtkinter.CTkFrame(
            self, fg_color=self.CARD, corner_radius=0, height=70
        )
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.pack_propagate(False)
        header.grid_propagate(False)

        # Logo
        logo_path = os.path.join(self._assets_dir, "flea_icon.png")
        if os.path.exists(logo_path):
            img = Image.open(logo_path).convert("RGBA")
            ctk_img = customtkinter.CTkImage(
                light_image=img, dark_image=img, size=(46, 46)
            )
            customtkinter.CTkLabel(header, image=ctk_img, text="").pack(
                side="left", padx=(18, 0), pady=12
            )

        # App name
        title_frame = customtkinter.CTkFrame(header, fg_color="transparent")
        title_frame.pack(side="left", padx=(12, 0), pady=12)
        customtkinter.CTkLabel(
            title_frame,
            text="Bugaboo",
            font=customtkinter.CTkFont(size=22, weight="bold"),
            text_color=self.ACCENT,
        ).pack(anchor="w")
        customtkinter.CTkLabel(
            title_frame,
            text="Deepfake Detector",
            font=customtkinter.CTkFont(size=11),
            text_color=self.MUTED,
        ).pack(anchor="w")

        # Right-side buttons: About | Settings
        customtkinter.CTkButton(
            header,
            text="About",
            width=82, height=32,
            corner_radius=8,
            fg_color="#1a3a60", hover_color="#1a4a80",
            text_color=self.TEXT,
            font=customtkinter.CTkFont(size=12),
            command=self._open_about,
        ).pack(side="right", padx=(6, 18), pady=19)

        customtkinter.CTkButton(
            header,
            text="⚙  Settings",
            width=100, height=32,
            corner_radius=8,
            fg_color="#1a3a60", hover_color="#1a4a80",
            text_color=self.TEXT,
            font=customtkinter.CTkFont(size=12),
            command=self._open_settings,
        ).pack(side="right", padx=(0, 6), pady=19)

    # ─── LEFT PANEL ───────────────────────────────────────────────────────────

    def _build_left_panel(self) -> None:
        left = customtkinter.CTkFrame(self, fg_color=self.BG, width=520)
        left.grid(row=1, column=0, sticky="nsew", padx=(14, 7), pady=10)
        left.grid_propagate(False)
        left.grid_columnconfigure(0, weight=1)
        # row 0 = drop zone (weight=1), rows 1-6 fixed
        left.grid_rowconfigure(0, weight=1)

        self._build_drop_zone(left)           # row 0
        self._build_url_bar(left)             # row 1
        self._build_media_type_selector(left) # row 2
        self._build_backend_selector(left)    # row 3
        self._build_file_info(left)           # row 4 (+ model_frame at 4b)
        self._build_action_buttons(left)      # row 6  (Analyze + Stop)

    def _build_drop_zone(self, parent) -> None:
        zone_outer = customtkinter.CTkFrame(
            parent, fg_color=self.PANEL, corner_radius=12
        )
        zone_outer.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        zone_outer.grid_columnconfigure(0, weight=1)
        zone_outer.grid_rowconfigure(0, weight=1)

        self._drop_canvas = customtkinter.CTkCanvas(
            zone_outer,
            bg=self.PANEL,
            highlightthickness=0,
            cursor="hand2",
        )
        self._drop_canvas.grid(row=0, column=0, sticky="nsew", padx=2, pady=2)
        self._drop_canvas.bind("<Configure>", self._redraw_drop_zone)
        self._drop_canvas.bind("<Button-1>", self._on_browse_click)
        self._drop_canvas.bind(
            "<Enter>", lambda e: self._drop_canvas.configure(bg="#1e2a4a")
        )
        self._drop_canvas.bind(
            "<Leave>", lambda e: self._drop_canvas.configure(bg=self.PANEL)
        )

        try:
            self._drop_canvas.drop_target_register("DND_Files")   # type: ignore
            self._drop_canvas.dnd_bind("<<Drop>>", self._on_drop) # type: ignore
        except Exception:
            pass

    def _redraw_drop_zone(self, event=None) -> None:
        c = self._drop_canvas
        c.delete("all")
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 4 or h < 4:
            return

        c.create_rectangle(
            6, 6, w - 6, h - 6,
            outline="#2a4a6a", width=2, dash=(8, 6),
        )

        if self._current_file:
            # Use URL display name if available, otherwise basename
            if self._current_url_result is not None:
                fname     = self._current_url_result.display_name
                type_text = f"{self._current_url_result.media_type.capitalize()} from URL"
            else:
                fname = os.path.basename(self._current_file)
                ext   = os.path.splitext(fname)[1].lower()
                type_text = (
                    "Image file selected"    if ext in IMAGE_EXTS else
                    "Video file selected"    if ext in VIDEO_EXTS else
                    "Audio file selected"    if ext in AUDIO_EXTS else
                    "Text document selected" if ext in TEXT_EXTS  else
                    "File selected"
                )
            c.create_text(
                w // 2, h // 2 - 14,
                text=fname[:60] + ("…" if len(fname) > 60 else ""),
                fill=self.TEXT,
                font=("Segoe UI", 12, "bold"),
                width=w - 40,
            )
            c.create_text(w // 2, h // 2 + 12, text=type_text,
                          fill=self.ACCENT, font=("Segoe UI", 11))
            c.create_text(w // 2, h // 2 + 34, text="Click to change file",
                          fill="#3a4a5a", font=("Segoe UI", 10))
        else:
            c.create_text(w // 2, h // 2 - 22, text="⬆",
                          fill="#2a4a6a", font=("Segoe UI", 32))
            c.create_text(w // 2, h // 2 + 12,
                          text="Drop a file here or click to browse",
                          fill="#3a5a7a", font=("Segoe UI", 13))
            hint = "Drag & drop supported" if self._dnd_available else "Click to browse files"
            c.create_text(w // 2, h // 2 + 34, text=hint,
                          fill="#2a3a4a", font=("Segoe UI", 10))

    def _build_url_bar(self, parent) -> None:
        """Row 1: URL input bar with Fetch button."""
        url_frame = customtkinter.CTkFrame(parent, fg_color=self.PANEL, corner_radius=10)
        url_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        url_frame.grid_columnconfigure(1, weight=1)

        customtkinter.CTkLabel(
            url_frame, text="🌐",
            font=customtkinter.CTkFont(size=16),
            text_color=self.MUTED,
        ).grid(row=0, column=0, padx=(12, 6), pady=10)

        self._url_var = customtkinter.StringVar()
        self._url_entry = customtkinter.CTkEntry(
            url_frame,
            textvariable=self._url_var,
            placeholder_text="Incolla un URL (YouTube, immagine, documento, pagina web…)",
            height=34,
            corner_radius=8,
            fg_color=self.CARD,
            border_color="#2a4a6a",
            text_color=self.TEXT,
            font=customtkinter.CTkFont(size=12),
        )
        self._url_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=10)
        self._url_entry.bind("<Return>", lambda e: self._on_url_fetch_click())

        self._fetch_btn = customtkinter.CTkButton(
            url_frame,
            text="Fetch",
            width=72, height=34,
            corner_radius=8,
            fg_color="#1a4a80",
            hover_color="#1a5a90",
            text_color=self.TEXT,
            font=customtkinter.CTkFont(size=12),
            command=self._on_url_fetch_click,
        )
        self._fetch_btn.grid(row=0, column=2, padx=(0, 12), pady=10)

    def _build_media_type_selector(self, parent) -> None:
        seg_frame = customtkinter.CTkFrame(parent, fg_color=self.PANEL, corner_radius=10)
        seg_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))

        customtkinter.CTkLabel(
            seg_frame, text="Media Type",
            font=customtkinter.CTkFont(size=12),
            text_color=self.MUTED,
        ).pack(side="left", padx=(14, 8), pady=10)

        self._media_type_var = customtkinter.StringVar(value="Auto")
        customtkinter.CTkSegmentedButton(
            seg_frame,
            values=["Auto", "Image", "Video", "Audio", "Text"],
            variable=self._media_type_var,
            fg_color=self.CARD,
            selected_color=self.ACCENT,
            selected_hover_color="#00b894",
            unselected_color=self.CARD,
            unselected_hover_color="#1a3a60",
            text_color=self.TEXT,
            font=customtkinter.CTkFont(size=12),
            command=self._on_media_type_changed,
        ).pack(side="left", padx=(0, 14), pady=10)

    def _build_backend_selector(self, parent) -> None:
        # Row 3a: Backend toggle
        backend_frame = customtkinter.CTkFrame(parent, fg_color=self.PANEL, corner_radius=10)
        backend_frame.grid(row=3, column=0, sticky="ew", pady=(0, 4))

        customtkinter.CTkLabel(
            backend_frame, text="Backend",
            font=customtkinter.CTkFont(size=12),
            text_color=self.MUTED,
        ).pack(side="left", padx=(14, 8), pady=10)

        self._backend_var = customtkinter.StringVar(value="Local ViT")
        self._backend_seg = customtkinter.CTkSegmentedButton(
            backend_frame,
            values=["Local ViT", "LLM API"],
            variable=self._backend_var,
            fg_color=self.CARD,
            selected_color=self.ACCENT,
            selected_hover_color="#00b894",
            unselected_color=self.CARD,
            unselected_hover_color="#1a3a60",
            text_color=self.TEXT,
            font=customtkinter.CTkFont(size=12),
            command=self._on_backend_changed,
        )
        self._backend_seg.pack(side="left", padx=(0, 8), pady=10)

        self._llm_status_label = customtkinter.CTkLabel(
            backend_frame, text="",
            font=customtkinter.CTkFont(size=10),
            text_color=self.MUTED,
        )
        self._llm_status_label.pack(side="right", padx=(0, 12), pady=10)

        # Row 3b: Model selector (hidden when "Local ViT" selected)
        self._model_frame = customtkinter.CTkFrame(parent, fg_color=self.PANEL, corner_radius=10)
        self._model_frame.grid(row=4, column=0, sticky="ew", pady=(0, 6))
        # initially hidden — shown only when LLM API active
        self._model_frame.grid_remove()

        customtkinter.CTkLabel(
            self._model_frame, text="Modello",
            font=customtkinter.CTkFont(size=12),
            text_color=self.MUTED,
        ).pack(side="left", padx=(14, 8), pady=8)

        self._model_var = customtkinter.StringVar(value="gpt-4o")
        self._model_menu = customtkinter.CTkOptionMenu(
            self._model_frame,
            variable=self._model_var,
            values=["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "o3", "o4-mini"],
            fg_color=self.CARD,
            button_color="#1a4a80",
            button_hover_color="#1a5a90",
            dropdown_fg_color=self.PANEL,
            dropdown_hover_color=self.CARD,
            text_color=self.TEXT,
            font=customtkinter.CTkFont(size=12),
            width=180,
            command=self._on_model_changed,
        )
        self._model_menu.pack(side="left", padx=(0, 8), pady=8)

        # "Altro" entry for custom model name
        self._custom_model_var = customtkinter.StringVar()
        self._custom_model_entry = customtkinter.CTkEntry(
            self._model_frame,
            textvariable=self._custom_model_var,
            placeholder_text="oppure digita un modello…",
            width=170,
            height=30,
            corner_radius=6,
            fg_color=self.CARD,
            border_color="#2a4a6a",
            text_color=self.TEXT,
            font=customtkinter.CTkFont(size=11),
        )
        self._custom_model_entry.pack(side="left", padx=(0, 10), pady=8)
        self._custom_model_entry.bind("<Return>", self._on_custom_model_commit)
        self._custom_model_entry.bind("<FocusOut>", self._on_custom_model_commit)

    def _build_file_info(self, parent) -> None:
        info_frame = customtkinter.CTkFrame(parent, fg_color=self.PANEL, corner_radius=10)
        info_frame.grid(row=5, column=0, sticky="ew", pady=(0, 10))
        info_frame.grid_columnconfigure(1, weight=1)

        self._info_vars = {}
        for i, key in enumerate(["Filename", "Size", "Type"]):
            customtkinter.CTkLabel(
                info_frame,
                text=f"{key}:",
                font=customtkinter.CTkFont(size=11),
                text_color="#5a6a7a",
                anchor="e", width=72,
            ).grid(
                row=i, column=0,
                padx=(12, 6),
                pady=(6 if i == 0 else 2, 6 if i == 2 else 2),
                sticky="e",
            )
            var = customtkinter.StringVar(value="—")
            self._info_vars[key] = var
            customtkinter.CTkLabel(
                info_frame,
                textvariable=var,
                font=customtkinter.CTkFont(size=11),
                text_color=self.TEXT,
                anchor="w", wraplength=360,
            ).grid(
                row=i, column=1,
                padx=(0, 12),
                pady=(6 if i == 0 else 2, 6 if i == 2 else 2),
                sticky="ew",
            )

    def _build_action_buttons(self, parent) -> None:
        """Row 6: Analyze button + Stop button side by side."""
        btn_frame = customtkinter.CTkFrame(parent, fg_color="transparent")
        btn_frame.grid(row=6, column=0, sticky="ew", pady=(0, 6))
        btn_frame.grid_columnconfigure(0, weight=1)

        self._analyze_btn = customtkinter.CTkButton(
            btn_frame,
            text="▶  Analyze",
            height=46,
            corner_radius=10,
            fg_color=self.ACCENT,
            hover_color="#00b894",
            text_color="#000000",
            font=customtkinter.CTkFont(size=16, weight="bold"),
            state="disabled",
            command=self._on_analyze_click,
        )
        self._analyze_btn.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self._stop_btn = customtkinter.CTkButton(
            btn_frame,
            text="⏹",
            width=46, height=46,
            corner_radius=10,
            fg_color="#2a1a1a",
            hover_color="#5a1a1a",
            text_color="#e94560",
            font=customtkinter.CTkFont(size=18),
            state="disabled",
            command=self._on_stop_click,
        )
        self._stop_btn.grid(row=0, column=1)

    # ─── RIGHT PANEL ──────────────────────────────────────────────────────────

    def _build_right_panel(self) -> None:
        right = customtkinter.CTkFrame(self, fg_color=self.BG)
        right.grid(row=1, column=1, sticky="nsew", padx=(7, 14), pady=10)
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(0, weight=2)
        right.grid_rowconfigure(1, weight=1)

        self._result_panel = ResultPanel(right)
        self._result_panel.grid(row=0, column=0, sticky="nsew", pady=(0, 8))

        # History
        history_outer = customtkinter.CTkFrame(right, fg_color=self.PANEL, corner_radius=12)
        history_outer.grid(row=1, column=0, sticky="nsew")
        history_outer.grid_columnconfigure(0, weight=1)
        history_outer.grid_rowconfigure(1, weight=1)

        customtkinter.CTkLabel(
            history_outer, text="History",
            font=customtkinter.CTkFont(size=13, weight="bold"),
            text_color=self.MUTED, anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))

        self._history_scroll = customtkinter.CTkScrollableFrame(
            history_outer,
            fg_color="transparent",
            scrollbar_button_color=self.CARD,
        )
        self._history_scroll.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))
        self._history_scroll.grid_columnconfigure(0, weight=1)

        self._history_empty_label = customtkinter.CTkLabel(
            self._history_scroll,
            text="No analyses yet",
            font=customtkinter.CTkFont(size=11),
            text_color="#2a3a4a",
        )
        self._history_empty_label.grid(row=0, column=0, pady=12)

    # ─── STATUS BAR ───────────────────────────────────────────────────────────

    def _build_status_bar(self) -> None:
        bar = customtkinter.CTkFrame(
            self, fg_color=self.CARD, corner_radius=0, height=28
        )
        bar.grid(row=2, column=0, columnspan=2, sticky="ew")
        bar.pack_propagate(False)

        self._status_var = customtkinter.StringVar(value="Pronto")
        customtkinter.CTkLabel(
            bar, textvariable=self._status_var,
            font=customtkinter.CTkFont(size=11),
            text_color="#5a6a7a", anchor="w",
        ).pack(side="left", padx=12)

        customtkinter.CTkLabel(
            bar, text="ViT + Wav2Vec2 + LLM  |  v1.0",
            font=customtkinter.CTkFont(size=11),
            text_color="#3a4a5a", anchor="e",
        ).pack(side="right", padx=12)

    # ─── EVENT HANDLERS ───────────────────────────────────────────────────────

    def _on_browse_click(self, event=None) -> None:
        if self._analyzing:
            return
        path = filedialog.askopenfilename(
            title="Seleziona un file multimediale",
            filetypes=ALL_FILETYPES,
        )
        if path:
            self._load_file(path)

    def _on_drop(self, event) -> None:
        if self._analyzing:
            return
        data = event.data  # type: ignore
        if data.startswith("{") and data.endswith("}"):
            data = data[1:-1]
        paths = data.split("} {")
        path = paths[0].strip("{}")
        if path and os.path.isfile(path):
            self._load_file(path)

    def _on_url_fetch_click(self) -> None:
        """Start fetching the URL entered in the URL bar."""
        url = self._url_var.get().strip()
        if not url:
            return
        if self._analyzing:
            return

        self._fetch_btn.configure(state="disabled", text="…")
        self._status_var.set(f"Recupero URL: {url[:60]}…")

        def _run():
            try:
                from url_fetcher import fetch_url
                result = fetch_url(url, progress_callback=self._on_url_fetch_progress)
                self.master.after(0, lambda: self._on_url_fetched(result))
            except Exception as exc:
                self.master.after(0, lambda e=exc: self._on_url_fetch_error(e))

        t = threading.Thread(target=_run, daemon=True)
        t.start()

    def _on_url_fetch_progress(self, fraction: float, text: str) -> None:
        """Called from fetch thread — marshalled to main thread."""
        self.master.after(
            0,
            lambda: self._status_var.set(f"🌐 {text}") if hasattr(self, "_status_var") else None,
        )

    def _on_url_fetched(self, result) -> None:
        """Called on main thread when URL fetch succeeds."""
        self._fetch_btn.configure(state="normal", text="Fetch")

        # Clean up any previous URL temp file
        if self._current_url_result is not None:
            try:
                self._current_url_result.cleanup()
            except Exception:
                pass

        self._current_url_result = result
        self._current_file = result.local_path

        # Update file-info panel
        display = result.display_name
        media_type = result.media_type
        size_bytes = os.path.getsize(result.local_path) if os.path.exists(result.local_path) else 0
        size_str   = self._format_size(size_bytes)
        type_map   = {
            "image": "Image (URL)", "video": "Video (URL)",
            "audio": "Audio (URL)", "text": "Web text (URL)",
        }
        self._info_vars["Filename"].set(display[:80])
        self._info_vars["Size"].set(size_str)
        self._info_vars["Type"].set(type_map.get(media_type, "File (URL)"))

        # Auto-select media type
        type_to_seg = {"image": "Image", "video": "Video", "audio": "Audio", "text": "Text"}
        seg_val = type_to_seg.get(media_type, "Auto")
        self._media_type_var.set(seg_val)
        self._on_media_type_changed(seg_val)

        self._analyze_btn.configure(state="normal")
        self._status_var.set(f"✔ URL recuperato: {display[:60]}")
        self._redraw_drop_zone()

    def _on_url_fetch_error(self, error: Exception) -> None:
        """Called on main thread when URL fetch fails."""
        self._fetch_btn.configure(state="normal", text="Fetch")
        self._status_var.set(f"⚠ Errore URL: {error}")
        try:
            import tkinter.messagebox as mb
            mb.showerror(
                "Errore URL",
                f"Impossibile recuperare il contenuto dall'URL:\n\n{error}",
                parent=self.master,
            )
        except Exception:
            pass

    def _load_file(self, path: str) -> None:
        # Clean up URL result when loading a local file
        if self._current_url_result is not None:
            try:
                self._current_url_result.cleanup()
            except Exception:
                pass
            self._current_url_result = None

        if not os.path.isfile(path):
            return
        self._current_file = path
        fname = os.path.basename(path)
        size_str = self._format_size(os.path.getsize(path))
        ext = os.path.splitext(fname)[1].lower()
        media_type = self._detect_media_type(path)

        type_map = {
            "image": "Image file", "video": "Video file",
            "audio": "Audio file", "text": "Text document",
            "unknown": "Unknown type",
        }
        self._info_vars["Filename"].set(fname)
        self._info_vars["Size"].set(size_str)
        self._info_vars["Type"].set(f"{type_map.get(media_type, 'File')} ({ext.lstrip('.')})")

        self._analyze_btn.configure(state="normal")
        self._status_var.set(f"File caricato: {fname}")
        self._redraw_drop_zone()

    def _on_media_type_changed(self, value: str) -> None:
        self._current_media_type = value.lower()
        if value == "Text":
            # Il testo richiede sempre LLM — disabilita il toggle
            self._backend_seg.configure(state="disabled")
            self._backend_var.set("LLM API")
            self._on_backend_changed("LLM API")
        else:
            self._backend_seg.configure(state="normal")

    def _detect_media_type(self, path: str) -> str:
        ext = os.path.splitext(path)[1].lower()
        if ext in IMAGE_EXTS:  return "image"
        if ext in VIDEO_EXTS:  return "video"
        if ext in AUDIO_EXTS:  return "audio"
        if ext in TEXT_EXTS:   return "text"
        return "unknown"

    def _on_analyze_click(self) -> None:
        if not self._current_file or self._analyzing:
            return
        sel = self._media_type_var.get().lower()
        media_type = self._detect_media_type(self._current_file) if sel == "auto" else sel

        # Il testo richiede sempre il backend LLM
        if media_type == "text":
            backend = "llm"
            if self._backend_var.get() != "LLM API":
                self._backend_var.set("LLM API")
                self._on_backend_changed("LLM API")
        else:
            backend = "llm" if self._backend_var.get() == "LLM API" else "local"

        self._start_analyzing(media_type, backend)
        self._on_analyze(self._current_file, media_type, backend)

    def _on_stop_click(self) -> None:
        if self._on_cancel:
            self._on_cancel()

    def _start_analyzing(self, media_type: str, backend: str) -> None:
        """Switch UI to 'analyzing' state."""
        self._analyzing = True
        if self._current_url_result is not None:
            fname = self._current_url_result.display_name[:60]
        else:
            fname = os.path.basename(self._current_file or "")
        backend_label = "LLM API" if backend == "llm" else "Local ViT"
        self._result_panel.set_analyzing(fname)
        self._analyze_btn.configure(state="disabled")
        self._stop_btn.configure(state="normal")
        self._status_var.set(f"Analisi in corso: {fname} [{backend_label}]…")

    def _on_backend_changed(self, value: str) -> None:
        if value == "LLM API":
            api_key  = os.environ.get("BUGABOO_LLM_API_KEY", "")
            provider = os.environ.get("BUGABOO_LLM_PROVIDER", "openai")
            if api_key:
                preview = api_key[:4] + "…" if len(api_key) > 4 else "set"
                self._llm_status_label.configure(
                    text=f"✔ {provider} ({preview})", text_color="#00d4aa"
                )
            else:
                self._llm_status_label.configure(
                    text="⚠ Nessuna chiave — apri Settings", text_color="#f0c040"
                )
            # Show model selector and populate models for current provider
            self._model_frame.grid()
            self._refresh_model_list(provider)
        else:
            self._llm_status_label.configure(text="")
            self._model_frame.grid_remove()
        # Notify app so LLMDetector model override is updated
        self._notify_model_override()

    def _refresh_model_list(self, provider: str) -> None:
        """Update the model dropdown with the available models for the given provider."""
        from llm_detector import LLMDetector
        models = LLMDetector.AVAILABLE_MODELS.get(provider, ["gpt-4o"])
        self._model_menu.configure(values=models)
        # Set current value to env override or first in list
        current = os.environ.get("BUGABOO_LLM_MODEL", models[0])
        if current not in models:
            current = models[0]
        self._model_var.set(current)

    def _on_model_changed(self, value: str) -> None:
        """Called when user picks a model from the dropdown."""
        # Clear custom entry if dropdown was used
        self._custom_model_var.set("")
        self._notify_model_override()

    def _on_custom_model_commit(self, event=None) -> None:
        """Called when user types a custom model name and presses Enter/Tab."""
        custom = self._custom_model_var.get().strip()
        if custom:
            self._model_var.set(custom)
            self._notify_model_override()

    def _notify_model_override(self) -> None:
        """Tell the app (and through it LLMDetector) what model to use."""
        if self._backend_var.get() != "LLM API":
            return
        custom = self._custom_model_var.get().strip()
        model  = custom if custom else self._model_var.get()
        if self._on_settings_saved:
            # Re-use the settings_saved hook but carry the model name
            # The hook is wired to app._on_settings_saved which calls llm_detector.reload_config()
            # We need a separate callback; store model in env temporarily
            os.environ["BUGABOO_LLM_MODEL"] = model
            self._on_settings_saved()

    def _open_settings(self) -> None:
        if self._settings_dialog and self._settings_dialog.winfo_exists():
            self._settings_dialog.focus()
            return
        self._settings_dialog = SettingsDialog(
            self.master, on_saved=self._on_settings_saved_handler
        )

    def _on_settings_saved_handler(self) -> None:
        # Auto-switch to LLM API if key was just added
        if os.environ.get("BUGABOO_LLM_API_KEY", ""):
            self._backend_var.set("LLM API")
        self._on_backend_changed(self._backend_var.get())
        if self._on_settings_saved:
            self._on_settings_saved()

    def _open_about(self) -> None:
        if self._about_dialog and self._about_dialog.winfo_exists():
            self._about_dialog.focus()
            return
        self._about_dialog = AboutDialog(self.master, self._assets_dir)

    def _set_default_backend(self) -> None:
        """If an API key is already configured, default to LLM API."""
        if os.environ.get("BUGABOO_LLM_API_KEY", ""):
            self._backend_var.set("LLM API")
            self._on_backend_changed("LLM API")
        # else model_frame stays hidden (Local ViT default)

    # ─── PUBLIC METHODS ───────────────────────────────────────────────────────

    def show_analyzing(self, filename: str = "") -> None:
        self._result_panel.set_analyzing(filename)

    def update_video_progress(self, progress: float) -> None:
        self._result_panel.set_video_progress(progress)

    def show_result(self, verdict: str, confidence: float, details: dict) -> None:
        """Called by app.py on the main thread when analysis completes."""
        self._analyzing = False
        self._result_panel.set_result(verdict, confidence, details)

        if self._current_url_result is not None:
            fname = self._current_url_result.display_name[:60]
        else:
            fname = os.path.basename(self._current_file or "")
        backend = details.get("backend", "local")
        if backend == "llm":
            model_tag = details.get("model", "LLM")
            backend_label = f"[{model_tag}]"
        else:
            backend_label = "[Local ViT]"

        self._status_var.set(
            f"Completato — {fname}: {verdict.upper()} "
            f"({confidence * 100:.1f}%) {backend_label}"
        )
        self._analyze_btn.configure(state="normal")
        self._stop_btn.configure(state="disabled")

    def show_cancelled(self) -> None:
        """Restore UI after a cancellation or error."""
        self._analyzing = False
        self._result_panel.set_idle()
        self._analyze_btn.configure(
            state="normal" if self._current_file else "disabled"
        )
        self._stop_btn.configure(state="disabled")

    def add_history_entry(
        self, filename: str, verdict: str, confidence: float, media_type: str
    ) -> None:
        if self._history_empty_label.winfo_ismapped():
            self._history_empty_label.grid_forget()

        is_fake  = verdict.upper() == "FAKE"
        v_color  = self.FAKE_COLOR if is_fake else self.REAL_COLOR
        ts       = datetime.datetime.now().strftime("%H:%M:%S")

        entry = customtkinter.CTkFrame(
            self._history_scroll, fg_color=self.CARD, corner_radius=8,
        )
        for child in self._history_scroll.winfo_children():
            if child != self._history_empty_label:
                info = child.grid_info()
                if info:
                    child.grid(
                        row=int(info["row"]) + 1, column=0,
                        sticky="ew", pady=2, padx=2,
                    )
        entry.grid(row=0, column=0, sticky="ew", pady=2, padx=2)

        inner = customtkinter.CTkFrame(entry, fg_color="transparent")
        inner.pack(fill="x", padx=8, pady=6)

        type_icon = {"image": "🖼", "video": "🎬", "audio": "🎵", "text": "📝"}.get(media_type, "📄")
        customtkinter.CTkLabel(
            inner, text=type_icon, font=customtkinter.CTkFont(size=16),
        ).pack(side="left", padx=(0, 8))

        name_frame = customtkinter.CTkFrame(inner, fg_color="transparent")
        name_frame.pack(side="left", fill="x", expand=True)
        customtkinter.CTkLabel(
            name_frame,
            text=filename[:38] + ("…" if len(filename) > 38 else ""),
            font=customtkinter.CTkFont(size=11),
            text_color=self.TEXT, anchor="w",
        ).pack(anchor="w")
        customtkinter.CTkLabel(
            name_frame, text=ts,
            font=customtkinter.CTkFont(size=10),
            text_color="#3a4a5a", anchor="w",
        ).pack(anchor="w")

        badge = customtkinter.CTkFrame(
            inner, fg_color=v_color, corner_radius=6, width=62, height=22
        )
        badge.pack(side="right")
        badge.pack_propagate(False)
        customtkinter.CTkLabel(
            badge,
            text=f"{verdict.upper()} {confidence * 100:.0f}%",
            font=customtkinter.CTkFont(size=10, weight="bold"),
            text_color="#000000" if not is_fake else "#ffffff",
        ).place(relx=0.5, rely=0.5, anchor="center")

        self._history_entries.append(entry)

    # ─── HELPERS ──────────────────────────────────────────────────────────────

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        if size_bytes < 1024:
            return f"{size_bytes} B"
        elif size_bytes < 1024 ** 2:
            return f"{size_bytes / 1024:.1f} KB"
        elif size_bytes < 1024 ** 3:
            return f"{size_bytes / 1024 ** 2:.1f} MB"
        return f"{size_bytes / 1024 ** 3:.2f} GB"
