"""
ui/settings_dialog.py — LLM API key settings dialog.

Allows the user to choose the LLM provider, enter their API key,
optionally select a custom model, and save everything to:
  - The current process environment  (in-memory, immediate effect)
  - A .env file in the project root  (persistent across restarts)
"""

import os
import customtkinter


# Env-var names used by llm_detector.py
ENV_PROVIDER = "BUGABOO_LLM_PROVIDER"
ENV_API_KEY  = "BUGABOO_LLM_API_KEY"
ENV_MODEL    = "BUGABOO_LLM_MODEL"

# Project-root .env path
_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOTENV_PATH = os.path.join(_HERE, ".env")

# Provider → (display name, default model, placeholder hint)
PROVIDERS = {
    "openai": (
        "OpenAI (GPT-4o)",
        "gpt-4o",
        "sk-…",
    ),
    "gemini": (
        "Google Gemini 1.5 Pro",
        "gemini-1.5-pro",
        "AIza…",
    ),
    "anthropic": (
        "Anthropic Claude",
        "claude-opus-4-5",
        "sk-ant-…",
    ),
}


def load_dotenv() -> None:
    """Read .env and inject into os.environ (simple parser, no dependency)."""
    if not os.path.isfile(DOTENV_PATH):
        return
    with open(DOTENV_PATH, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value


def save_dotenv(entries: dict) -> None:
    """
    Write / update key=value pairs in the .env file.
    Preserves existing unrelated lines; removes entries with empty values.
    """
    existing: dict[str, str] = {}
    if os.path.isfile(DOTENV_PATH):
        with open(DOTENV_PATH, encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if "=" in stripped:
                    k, _, v = stripped.partition("=")
                    existing[k.strip()] = v.strip().strip('"').strip("'")

    for k, v in entries.items():
        if v:
            existing[k] = v
        elif k in existing:
            del existing[k]

    with open(DOTENV_PATH, "w", encoding="utf-8") as fh:
        fh.write("# Bugaboo — LLM API configuration\n")
        for k, v in existing.items():
            fh.write(f'{k}="{v}"\n')


class SettingsDialog(customtkinter.CTkToplevel):
    """Modal settings dialog for LLM API key configuration."""

    BG     = "#1a1a2e"
    PANEL  = "#16213e"
    CARD   = "#0f3460"
    ACCENT = "#00d4aa"
    TEXT   = "#e8e8e8"
    MUTED  = "#8899aa"
    ERR    = "#e94560"

    def __init__(self, master, on_saved: "Callable[[], None] | None" = None):
        super().__init__(master)
        self._on_saved = on_saved
        self.title("Settings — LLM API")
        self.geometry("540x540")
        self.resizable(False, False)
        self.wm_attributes("-topmost", True)
        self.grab_set()
        self._build()
        self._load_current_values()
        self._center()

    def _center(self) -> None:
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw - 540) // 2
        y = (sh - 540) // 2
        self.geometry(f"540x540+{x}+{y}")

    # ─── BUILD UI ─────────────────────────────────────────────────────────────

    def _build(self) -> None:
        self.configure(fg_color=self.BG)

        # Header
        header = customtkinter.CTkFrame(self, fg_color=self.CARD, corner_radius=0, height=58)
        header.pack(fill="x")
        header.pack_propagate(False)
        customtkinter.CTkLabel(
            header,
            text="⚙  LLM API Settings",
            font=customtkinter.CTkFont(size=17, weight="bold"),
            text_color=self.TEXT,
        ).pack(side="left", padx=18, pady=14)
        customtkinter.CTkLabel(
            header,
            text="Override built-in models with a Vision LLM",
            font=customtkinter.CTkFont(size=11),
            text_color=self.MUTED,
        ).pack(side="right", padx=18, pady=14)

        body = customtkinter.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=22, pady=14)

        # ── Provider selector ──
        self._section(body, "LLM Provider")
        self._provider_var = customtkinter.StringVar(value="openai")
        provider_frame = customtkinter.CTkFrame(body, fg_color=self.PANEL, corner_radius=8)
        provider_frame.pack(fill="x", pady=(0, 12))

        for key, (label, _, _) in PROVIDERS.items():
            rb = customtkinter.CTkRadioButton(
                provider_frame,
                text=label,
                variable=self._provider_var,
                value=key,
                font=customtkinter.CTkFont(size=13),
                text_color=self.TEXT,
                fg_color=self.ACCENT,
                hover_color="#00b894",
                command=self._on_provider_changed,
            )
            rb.pack(anchor="w", padx=16, pady=(8, 6))

        # ── API Key ──
        self._section(body, "API Key")
        key_row = customtkinter.CTkFrame(body, fg_color="transparent")
        key_row.pack(fill="x", pady=(0, 8))
        key_row.grid_columnconfigure(0, weight=1)

        self._key_var = customtkinter.StringVar()
        self._key_entry = customtkinter.CTkEntry(
            key_row,
            textvariable=self._key_var,
            placeholder_text="Enter your API key here…",
            show="•",
            height=36,
            corner_radius=8,
            fg_color=self.CARD,
            border_color="#2a4a6a",
            text_color=self.TEXT,
            font=customtkinter.CTkFont(size=12),
        )
        self._key_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self._show_key_var = customtkinter.BooleanVar(value=False)
        customtkinter.CTkCheckBox(
            key_row,
            text="Show",
            variable=self._show_key_var,
            width=60,
            font=customtkinter.CTkFont(size=11),
            text_color=self.MUTED,
            fg_color=self.ACCENT,
            hover_color="#00b894",
            command=self._toggle_key_visibility,
        ).grid(row=0, column=1)

        self._key_hint = customtkinter.CTkLabel(
            body, text="", font=customtkinter.CTkFont(size=11),
            text_color=self.MUTED, anchor="w",
        )
        self._key_hint.pack(fill="x", pady=(0, 10))

        # ── Model override ──
        self._section(body, "Model (optional — leave blank for default)")
        self._model_var = customtkinter.StringVar()
        self._model_entry = customtkinter.CTkEntry(
            body,
            textvariable=self._model_var,
            placeholder_text="e.g. gpt-4o, gemini-1.5-pro, claude-opus-4-5",
            height=36,
            corner_radius=8,
            fg_color=self.CARD,
            border_color="#2a4a6a",
            text_color=self.TEXT,
            font=customtkinter.CTkFont(size=12),
        )
        self._model_entry.pack(fill="x", pady=(0, 12))

        # ── Status label ──
        self._status_label = customtkinter.CTkLabel(
            body, text="", font=customtkinter.CTkFont(size=12),
            text_color=self.ACCENT, wraplength=460, justify="left",
        )
        self._status_label.pack(fill="x", pady=(0, 4))

        # ── Buttons ──
        btn_row = customtkinter.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=22, pady=(0, 16))

        customtkinter.CTkButton(
            btn_row,
            text="Test Connection",
            width=150,
            height=36,
            corner_radius=8,
            fg_color=self.CARD,
            hover_color="#1a4a80",
            text_color=self.TEXT,
            font=customtkinter.CTkFont(size=12),
            command=self._test_connection,
        ).pack(side="left")

        customtkinter.CTkButton(
            btn_row,
            text="Cancel",
            width=90,
            height=36,
            corner_radius=8,
            fg_color="#2a2a3e",
            hover_color="#3a3a5a",
            text_color=self.MUTED,
            font=customtkinter.CTkFont(size=12),
            command=self.destroy,
        ).pack(side="right", padx=(8, 0))

        customtkinter.CTkButton(
            btn_row,
            text="💾  Save",
            width=110,
            height=36,
            corner_radius=8,
            fg_color=self.ACCENT,
            hover_color="#00b894",
            text_color="#000000",
            font=customtkinter.CTkFont(size=13, weight="bold"),
            command=self._save,
        ).pack(side="right")

    def _section(self, parent, title: str) -> None:
        customtkinter.CTkLabel(
            parent,
            text=title,
            font=customtkinter.CTkFont(size=12, weight="bold"),
            text_color=self.ACCENT,
            anchor="w",
        ).pack(fill="x", pady=(6, 4))

    # ─── LOGIC ────────────────────────────────────────────────────────────────

    def _load_current_values(self) -> None:
        provider = os.environ.get(ENV_PROVIDER, "openai").lower()
        if provider not in PROVIDERS:
            provider = "openai"
        self._provider_var.set(provider)
        self._key_var.set(os.environ.get(ENV_API_KEY, ""))
        self._model_var.set(os.environ.get(ENV_MODEL, ""))
        self._update_key_hint()

    def _on_provider_changed(self) -> None:
        self._update_key_hint()

    def _update_key_hint(self) -> None:
        p = self._provider_var.get()
        _, default_model, placeholder = PROVIDERS.get(p, ("", "", ""))
        hint = f"Key format: {placeholder}   |   Default model: {default_model}"
        self._key_hint.configure(text=hint)
        if not self._model_var.get():
            self._model_entry.configure(placeholder_text=f"default: {default_model}")

    def _toggle_key_visibility(self) -> None:
        if self._show_key_var.get():
            self._key_entry.configure(show="")
        else:
            self._key_entry.configure(show="•")

    def _set_status(self, msg: str, color: str = "#00d4aa") -> None:
        self._status_label.configure(text=msg, text_color=color)

    def _save(self) -> None:
        provider = self._provider_var.get()
        api_key  = self._key_var.get().strip()
        model    = self._model_var.get().strip()

        if not api_key:
            self._set_status("⚠  API key cannot be empty.", self.ERR)
            return

        # Update in-memory env vars immediately
        os.environ[ENV_PROVIDER] = provider
        os.environ[ENV_API_KEY]  = api_key
        if model:
            os.environ[ENV_MODEL] = model
        elif ENV_MODEL in os.environ:
            del os.environ[ENV_MODEL]

        # Persist to .env file
        save_dotenv({
            ENV_PROVIDER: provider,
            ENV_API_KEY:  api_key,
            ENV_MODEL:    model,
        })

        self._set_status(f"✔  Saved — provider: {provider}, key ends with …{api_key[-4:]}", self.ACCENT)

        # Notify the app to reload LLM config
        if self._on_saved:
            self._on_saved()

        # Auto-close after a moment
        self.after(1200, self.destroy)

    def _test_connection(self) -> None:
        provider = self._provider_var.get()
        api_key  = self._key_var.get().strip()
        model    = self._model_var.get().strip()

        if not api_key:
            self._set_status("⚠  Enter an API key first.", self.ERR)
            return

        self._set_status("⏳  Testing connection…", self.MUTED)
        self.update()

        # Write temp env vars for the test
        os.environ[ENV_PROVIDER] = provider
        os.environ[ENV_API_KEY]  = api_key
        if model:
            os.environ[ENV_MODEL] = model

        try:
            from llm_detector import LLMDetector
            detector = LLMDetector()
            detector.reload_config()

            # Tiny 1×1 white pixel test image
            import base64
            WHITE_1PX_JPEG = (
                "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRof"
                "Hh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwh"
                "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAB"
                "AAEDASIAAhEBAxEB/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/"
                "xAAUAQEAAAAAAAAAAAAAAAAAAAAA/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8A"
                "JQAB/9k="
            )
            raw = detector._call_api_vision(WHITE_1PX_JPEG, "image/jpeg", "Reply with exactly: {\"verdict\":\"REAL\",\"confidence\":0.5,\"reasoning\":\"test\",\"artifacts\":[]}")
            self._set_status(f"✔  Connection OK ({provider})", self.ACCENT)
        except Exception as exc:
            short = str(exc)[:180]
            self._set_status(f"✗  Error: {short}", self.ERR)
