"""
main.py — Bugaboo application entry point.

Usage:
    python main.py
"""

import customtkinter
from app import BugabooApp


def main() -> None:
    customtkinter.set_appearance_mode("dark")
    customtkinter.set_default_color_theme("blue")

    app = BugabooApp()
    app.start()


if __name__ == "__main__":
    main()
