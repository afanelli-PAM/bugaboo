"""
ui/about_dialog.py — About dialog with Help and Credits tabs.
"""

import os
import customtkinter
from PIL import Image


class AboutDialog(customtkinter.CTkToplevel):
    """Two-tab dialog: Help (usage guide) and Credits (author info)."""

    def __init__(self, master, assets_dir: str):
        super().__init__(master)
        self._assets_dir = assets_dir
        self.title("About Bugaboo")
        self.geometry("580x520")
        self.resizable(False, False)
        self.wm_attributes("-topmost", True)
        self.grab_set()  # modal-like behavior
        self._build()
        self._center()

    def _center(self) -> None:
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw - 580) // 2
        y = (sh - 520) // 2
        self.geometry(f"580x520+{x}+{y}")

    def _load_mascot(self, size: int):
        path = os.path.join(self._assets_dir, "flea_mascot.png")
        if os.path.exists(path):
            img = Image.open(path).convert("RGBA")
            return customtkinter.CTkImage(light_image=img, dark_image=img, size=(size, size))
        return None

    def _build(self) -> None:
        self.configure(fg_color="#1a1a2e")

        # ── Header ──
        header = customtkinter.CTkFrame(self, fg_color="#0f3460", corner_radius=0, height=62)
        header.pack(fill="x")
        header.pack_propagate(False)

        mascot_img = self._load_mascot(38)
        if mascot_img:
            icon_label = customtkinter.CTkLabel(header, image=mascot_img, text="")
            icon_label.pack(side="left", padx=(16, 8), pady=12)

        customtkinter.CTkLabel(
            header,
            text="About Bugaboo",
            font=customtkinter.CTkFont(size=18, weight="bold"),
            text_color="#e8e8e8",
        ).pack(side="left", pady=12)

        customtkinter.CTkLabel(
            header,
            text="v1.0",
            font=customtkinter.CTkFont(size=12),
            text_color="#5a6a7a",
        ).pack(side="right", padx=16, pady=12)

        # ── Tab view ──
        tabs = customtkinter.CTkTabview(
            self,
            fg_color="#16213e",
            segmented_button_fg_color="#0f3460",
            segmented_button_selected_color="#00d4aa",
            segmented_button_selected_hover_color="#00b894",
            segmented_button_unselected_color="#0f3460",
            segmented_button_unselected_hover_color="#1a3a60",
            text_color="#e8e8e8",
        )
        tabs.pack(fill="both", expand=True, padx=16, pady=(12, 0))
        tabs.add("Help")
        tabs.add("Credits")

        self._build_help_tab(tabs.tab("Help"))
        self._build_credits_tab(tabs.tab("Credits"))

        # ── Close button ──
        customtkinter.CTkButton(
            self,
            text="Close",
            width=110,
            height=34,
            corner_radius=8,
            fg_color="#0f3460",
            hover_color="#1a4a80",
            text_color="#e8e8e8",
            command=self.destroy,
        ).pack(pady=(8, 14))

    def _section_title(self, parent, text: str) -> None:
        customtkinter.CTkLabel(
            parent,
            text=text,
            font=customtkinter.CTkFont(size=13, weight="bold"),
            text_color="#00d4aa",
            anchor="w",
        ).pack(fill="x", padx=4, pady=(12, 2))
        # thin separator
        sep = customtkinter.CTkFrame(parent, height=1, fg_color="#0f3460")
        sep.pack(fill="x", padx=4, pady=(0, 6))

    def _body_text(self, parent, text: str) -> None:
        customtkinter.CTkLabel(
            parent,
            text=text,
            font=customtkinter.CTkFont(size=12),
            text_color="#aabbcc",
            anchor="w",
            justify="left",
            wraplength=490,
        ).pack(fill="x", padx=8, pady=(0, 4))

    def _build_help_tab(self, frame) -> None:
        scroll = customtkinter.CTkScrollableFrame(
            frame, fg_color="transparent", scrollbar_button_color="#0f3460"
        )
        scroll.pack(fill="both", expand=True)

        self._section_title(scroll, "Supported File Types")
        self._body_text(scroll, "Images:   JPG, JPEG, PNG, WEBP, BMP, GIF, TIFF")
        self._body_text(scroll, "Videos:   MP4, AVI, MOV, MKV, WEBM")
        self._body_text(scroll, "Audio:    WAV, MP3, FLAC, OGG, M4A")

        self._section_title(scroll, "How to Use Bugaboo")
        steps = [
            "1.  Click Browse or drag a media file into the drop zone.",
            "2.  Select the media type (or leave on Auto to detect automatically).",
            "3.  Click the Analyze button.",
            "4.  Wait for the result — analysis may take 5–60 seconds depending\n"
            "     on file size and whether models are cached.",
            "5.  View the verdict: REAL (human-created) or FAKE (AI-generated),\n"
            "     along with a confidence percentage.",
            "6.  Previous analyses are listed in the History panel on the right.",
        ]
        for s in steps:
            self._body_text(scroll, s)

        self._section_title(scroll, "Understanding Confidence Scores")
        self._body_text(
            scroll,
            "90–100%  High confidence — the model is strongly certain of its verdict.\n"
            "70–89%   Moderate confidence — likely correct but treat with some caution.\n"
            "50–69%   Low confidence — the result is uncertain; use as a hint only.\n\n"
            "No automated tool is perfect. Always use Bugaboo as one input among\n"
            "several when making important decisions about media authenticity.",
        )

        self._section_title(scroll, "Video Analysis")
        self._body_text(
            scroll,
            "For videos, Bugaboo samples 10–30 frames evenly distributed across the\n"
            "clip and analyses each one independently. The final verdict is based on\n"
            "the majority vote across all frames, weighted by temporal consistency.\n"
            "The per-frame bar chart shows which frames were classified as REAL (teal)\n"
            "or FAKE (red).",
        )

        self._section_title(scroll, "AI Models Used")
        self._body_text(
            scroll,
            "Image/Video:  prithivMLmods/Deep-Fake-Detector-v2-Model\n"
            "              Vision Transformer (ViT), ~92% accuracy\n\n"
            "Audio:        mo-thecreator/Deepfake-audio-detection\n"
            "              Wav2Vec2-based, ~98% accuracy\n\n"
            "Models are downloaded automatically on first use (~730 MB total)\n"
            "and cached locally at ~/.cache/huggingface.",
        )

    def _build_credits_tab(self, frame) -> None:
        inner = customtkinter.CTkFrame(frame, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=8, pady=8)

        # Mascot image
        mascot_img = self._load_mascot(90)
        if mascot_img:
            lbl = customtkinter.CTkLabel(inner, image=mascot_img, text="")
            lbl.pack(pady=(16, 6))

        customtkinter.CTkLabel(
            inner,
            text="Bugaboo",
            font=customtkinter.CTkFont(size=28, weight="bold"),
            text_color="#00d4aa",
        ).pack()

        customtkinter.CTkLabel(
            inner,
            text="Deepfake Detector",
            font=customtkinter.CTkFont(size=14),
            text_color="#8899aa",
        ).pack(pady=(0, 16))

        # Separator
        customtkinter.CTkFrame(inner, height=1, fg_color="#0f3460").pack(
            fill="x", padx=40, pady=(0, 14)
        )

        def credit_row(label: str, value: str, value_color: str = "#e8e8e8"):
            row = customtkinter.CTkFrame(inner, fg_color="transparent")
            row.pack(fill="x", padx=60, pady=3)
            customtkinter.CTkLabel(
                row,
                text=label,
                font=customtkinter.CTkFont(size=12),
                text_color="#5a6a7a",
                width=90,
                anchor="e",
            ).pack(side="left", padx=(0, 10))
            customtkinter.CTkLabel(
                row,
                text=value,
                font=customtkinter.CTkFont(size=12, weight="bold"),
                text_color=value_color,
                anchor="w",
            ).pack(side="left")

        credit_row("Author:", "Antonio Fanelli")
        credit_row("Contact:", "log2ins@gmail.com", "#00d4aa")
        credit_row("License:", "Creative Commons CC BY 4.0", "#aabbcc")
        credit_row("Version:", "1.0")

        customtkinter.CTkFrame(inner, height=1, fg_color="#0f3460").pack(
            fill="x", padx=40, pady=(16, 12)
        )

        customtkinter.CTkLabel(
            inner,
            text="AI Models (HuggingFace Hub)",
            font=customtkinter.CTkFont(size=11, weight="bold"),
            text_color="#5a6a7a",
        ).pack()

        customtkinter.CTkLabel(
            inner,
            text="prithivMLmods/Deep-Fake-Detector-v2-Model\n"
                 "mo-thecreator/Deepfake-audio-detection",
            font=customtkinter.CTkFont(size=11),
            text_color="#3a4a5a",
            justify="center",
        ).pack(pady=(4, 16))
