"""
logo_generator.py — Flea mascot and app assets generator for Bugaboo.
All assets are drawn programmatically using only Pillow. No external files needed.
"""

import os
from PIL import Image, ImageDraw, ImageFont


class FleaMascotGenerator:
    """
    Draws a cute cartoon flea on a 512x512 RGBA transparent canvas using Pillow.
    Generates three PNG assets into the assets/ directory.
    """

    BODY_COLOR = (60, 190, 110)
    BODY_HIGHLIGHT = (100, 230, 150)
    HEAD_COLOR = (75, 210, 125)
    OUTLINE_COLOR = (20, 90, 50)
    EYE_WHITE = (255, 255, 255)
    EYE_PUPIL = (30, 30, 50)
    EYE_SHINE = (255, 255, 255)
    LEG_COLOR = (20, 100, 55)
    ANTENNA_COLOR = (20, 100, 55)
    ANTENNA_TIP = (60, 190, 110)
    BLUSH_COLOR = (255, 160, 160, 120)

    def __init__(self, canvas_size: int = 512):
        self.size = canvas_size

    def _get_font(self, size: int):
        font_paths = [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/calibri.ttf",
            "C:/Windows/Fonts/verdana.ttf",
        ]
        for fp in font_paths:
            if os.path.exists(fp):
                try:
                    return ImageFont.truetype(fp, size)
                except Exception:
                    continue
        return ImageFont.load_default()

    def _get_bold_font(self, size: int):
        font_paths = [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/calibrib.ttf",
            "C:/Windows/Fonts/verdanab.ttf",
        ]
        for fp in font_paths:
            if os.path.exists(fp):
                try:
                    return ImageFont.truetype(fp, size)
                except Exception:
                    continue
        return self._get_font(size)

    def _draw_mascot(self, draw: ImageDraw.ImageDraw, s: int) -> None:
        """Draw the full flea mascot scaled to canvas size s."""
        # Scale factor
        f = s / 512

        def sc(v):
            return int(v * f)

        # ── BODY (main oval) ──
        draw.ellipse(
            [sc(60), sc(230), sc(370), sc(370)],
            fill=self.BODY_COLOR,
            outline=self.OUTLINE_COLOR,
            width=sc(5),
        )
        # body highlight
        draw.ellipse(
            [sc(90), sc(245), sc(260), sc(295)],
            fill=self.BODY_HIGHLIGHT,
            outline=None,
        )

        # ── HEAD ──
        draw.ellipse(
            [sc(320), sc(195), sc(465), sc(320)],
            fill=self.HEAD_COLOR,
            outline=self.OUTLINE_COLOR,
            width=sc(5),
        )
        # head highlight
        draw.ellipse(
            [sc(335), sc(205), sc(415), sc(245)],
            fill=self.BODY_HIGHLIGHT,
            outline=None,
        )

        # ── ANTENNAE ──
        # Left antenna
        draw.line(
            [sc(370), sc(200), sc(345), sc(155), sc(320), sc(110)],
            fill=self.ANTENNA_COLOR,
            width=sc(4),
        )
        draw.ellipse(
            [sc(310), sc(100), sc(332), sc(122)],
            fill=self.ANTENNA_TIP,
            outline=self.OUTLINE_COLOR,
            width=sc(2),
        )
        # Right antenna
        draw.line(
            [sc(420), sc(200), sc(445), sc(155), sc(468), sc(110)],
            fill=self.ANTENNA_COLOR,
            width=sc(4),
        )
        draw.ellipse(
            [sc(458), sc(100), sc(480), sc(122)],
            fill=self.ANTENNA_TIP,
            outline=self.OUTLINE_COLOR,
            width=sc(2),
        )

        # ── EYES ──
        # Left eye
        draw.ellipse(
            [sc(337), sc(215), sc(385), sc(268)],
            fill=self.EYE_WHITE,
            outline=self.OUTLINE_COLOR,
            width=sc(3),
        )
        draw.ellipse(
            [sc(349), sc(227), sc(378), sc(258)],
            fill=self.EYE_PUPIL,
        )
        draw.ellipse(
            [sc(353), sc(230), sc(363), sc(240)],
            fill=self.EYE_SHINE,
        )

        # Right eye
        draw.ellipse(
            [sc(400), sc(215), sc(448), sc(268)],
            fill=self.EYE_WHITE,
            outline=self.OUTLINE_COLOR,
            width=sc(3),
        )
        draw.ellipse(
            [sc(412), sc(227), sc(441), sc(258)],
            fill=self.EYE_PUPIL,
        )
        draw.ellipse(
            [sc(416), sc(230), sc(426), sc(240)],
            fill=self.EYE_SHINE,
        )

        # ── BLUSH CIRCLES (cute effect) ──
        blush_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        blush_draw = ImageDraw.Draw(blush_layer)
        blush_draw.ellipse(
            [sc(327), sc(262), sc(355), sc(283)],
            fill=self.BLUSH_COLOR,
        )
        blush_draw.ellipse(
            [sc(438), sc(262), sc(466), sc(283)],
            fill=self.BLUSH_COLOR,
        )

        # ── SMILE ──
        draw.arc(
            [sc(347), sc(258), sc(445), sc(305)],
            start=10,
            end=170,
            fill=self.OUTLINE_COLOR,
            width=sc(5),
        )

        # ── LEGS (3 pairs) ──
        leg_positions = [sc(130), sc(200), sc(275)]
        for lx in leg_positions:
            ly = sc(335)
            # left leg
            draw.line(
                [(lx, ly), (lx - sc(35), ly + sc(30)), (lx - sc(55), ly + sc(60))],
                fill=self.LEG_COLOR,
                width=sc(5),
            )
            # right leg
            draw.line(
                [(lx, ly), (lx + sc(35), ly + sc(30)), (lx + sc(55), ly + sc(60))],
                fill=self.LEG_COLOR,
                width=sc(5),
            )

        return blush_layer

    def generate(self, output_path: str, final_size: tuple = (256, 256)) -> str:
        """Generate the main mascot PNG with transparent background."""
        canvas = Image.new("RGBA", (self.size, self.size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        blush_layer = self._draw_mascot(draw, self.size)
        canvas = Image.alpha_composite(canvas, blush_layer)
        canvas = canvas.resize(final_size, Image.LANCZOS)
        canvas.save(output_path, "PNG")
        return output_path

    def generate_icon(self, output_path: str, size: tuple = (64, 64)) -> str:
        """Generate small icon version."""
        return self.generate(output_path, final_size=size)

    def generate_splash_background(
        self, output_path: str, mascot_path: str, width: int = 600, height: int = 400
    ) -> str:
        """
        Generate full splash screen background:
        - Dark navy gradient background
        - Centered mascot
        - 'Bugaboo' title text
        - 'Deepfake Detector' subtitle
        """
        # Draw gradient background
        img = Image.new("RGB", (width, height))
        draw = ImageDraw.Draw(img)
        top_color = (26, 26, 46)
        bot_color = (13, 17, 23)
        for y in range(height):
            t = y / height
            r = int(top_color[0] + (bot_color[0] - top_color[0]) * t)
            g = int(top_color[1] + (bot_color[1] - top_color[1]) * t)
            b = int(top_color[2] + (bot_color[2] - top_color[2]) * t)
            draw.line([(0, y), (width, y)], fill=(r, g, b))

        # Composite mascot centered
        mascot = Image.open(mascot_path).convert("RGBA")
        mascot_w, mascot_h = 160, 160
        mascot = mascot.resize((mascot_w, mascot_h), Image.LANCZOS)
        mascot_x = (width - mascot_w) // 2
        mascot_y = 28
        img_rgba = img.convert("RGBA")
        img_rgba.paste(mascot, (mascot_x, mascot_y), mascot)
        img = img_rgba.convert("RGB")
        draw = ImageDraw.Draw(img)

        # Separator line
        sep_y = 202
        draw.line([(60, sep_y), (width - 60, sep_y)], fill=(0, 212, 170), width=2)

        # Title "Bugaboo"
        title_font = self._get_bold_font(58)
        title_text = "Bugaboo"
        bbox = draw.textbbox((0, 0), title_text, font=title_font)
        tw = bbox[2] - bbox[0]
        draw.text(
            ((width - tw) // 2, 212),
            title_text,
            fill=(0, 212, 170),
            font=title_font,
        )

        # Subtitle
        sub_font = self._get_font(22)
        sub_text = "Deepfake Detector"
        bbox2 = draw.textbbox((0, 0), sub_text, font=sub_font)
        sw = bbox2[2] - bbox2[0]
        draw.text(
            ((width - sw) // 2, 278),
            sub_text,
            fill=(136, 153, 170),
            font=sub_font,
        )

        # Loading text hint
        hint_font = self._get_font(14)
        hint_text = "Loading models, please wait..."
        bbox3 = draw.textbbox((0, 0), hint_text, font=hint_font)
        hw = bbox3[2] - bbox3[0]
        draw.text(
            ((width - hw) // 2, 316),
            hint_text,
            fill=(80, 100, 120),
            font=hint_font,
        )

        img.save(output_path, "PNG")
        return output_path

    @classmethod
    def ensure_assets(cls, assets_dir: str) -> dict:
        """
        Generate all assets if they don't already exist.
        Returns dict with paths to: mascot, icon, splash_bg.
        """
        os.makedirs(assets_dir, exist_ok=True)
        mascot_path = os.path.join(assets_dir, "flea_mascot.png")
        icon_path = os.path.join(assets_dir, "flea_icon.png")
        splash_path = os.path.join(assets_dir, "splash_bg.png")

        gen = cls(canvas_size=512)

        if not os.path.exists(mascot_path):
            gen.generate(mascot_path, final_size=(256, 256))

        if not os.path.exists(icon_path):
            gen.generate_icon(icon_path, size=(64, 64))

        if not os.path.exists(splash_path):
            gen.generate_splash_background(splash_path, mascot_path)

        return {
            "mascot": mascot_path,
            "icon": icon_path,
            "splash_bg": splash_path,
        }


if __name__ == "__main__":
    # Quick test: regenerate all assets
    import sys

    assets_dir = os.path.join(os.path.dirname(__file__), "assets")
    # Force regeneration
    for fname in ["flea_mascot.png", "flea_icon.png", "splash_bg.png"]:
        p = os.path.join(assets_dir, fname)
        if os.path.exists(p):
            os.remove(p)
    paths = FleaMascotGenerator.ensure_assets(assets_dir)
    print("Assets generated:")
    for k, v in paths.items():
        print(f"  {k}: {v}")
