# 🐛 Bugaboo — Deepfake Detector

<p align="center">
  <img src="assets/flea_mascot.png" width="120" alt="Bugaboo mascot"/>
</p>

<p align="center">
  <b>Bugaboo</b> is a desktop application for detecting AI-generated or manipulated media.<br/>
  Supports images, videos, audio, text documents, and URLs (including YouTube).
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-blue?logo=python" />
  <img src="https://img.shields.io/badge/Platform-Windows-informational?logo=windows" />
  <img src="https://img.shields.io/badge/UI-CustomTkinter-blueviolet" />
  <img src="https://img.shields.io/badge/LLM-OpenAI%20%7C%20Gemini%20%7C%20Anthropic-orange" />
  <img src="https://img.shields.io/badge/license-MIT-green" />
</p>

---

## ✨ Features

| Feature | Details |
|---|---|
| 🖼 **Image analysis** | Detects AI-generated images (GAN, Stable Diffusion, Midjourney, DALL·E…) |
| 🎬 **Video analysis** | Frame-by-frame deepfake detection |
| 🎵 **Audio analysis** | Voice cloning & synthetic speech detection |
| 📝 **Text documents** | Analyzes `.txt`, `.pdf`, `.docx`, `.xlsx`, `.pptx`, `.epub`, `.rtf`, code files and more |
| 🌐 **URL support** | YouTube videos, online images, web pages, remote documents |
| 🔬 **Forensic metadata** | EXIF analysis, AI filename pattern matching, resolution fingerprinting |
| 🤖 **Dual backend** | Local ViT model (offline) + LLM Vision API (OpenAI / Gemini / Anthropic) |
| 🧠 **Model selector** | Switch between GPT-4o, Gemini 2.0 Flash, Claude 3.7 Sonnet and more from the UI |
| 🗂 **History** | In-session analysis history with verdicts and timestamps |

---

## 🖥 Screenshots

> Drop a file or paste a URL → click **Analyze** → get the verdict.

The UI features a dark theme with real-time status, confidence percentage, and detailed reasoning from the LLM.

---

## 🚀 Quick Start

### Option A — Windows Installer (recommended)

Download `Bugaboo-Setup.exe` from the [Releases](../../releases) page, run it, and launch Bugaboo from the Start Menu.
No Python required.

### Option B — Run from source

**Requirements:** Python 3.10 or newer, Windows 10/11

```bash
# 1. Clone the repository
git clone https://github.com/antoniofanelli/bugaboo.git
cd bugaboo

# 2. (Optional but recommended) Create a virtual environment
python -m venv .venv
.venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure your API key (see Configuration below)
copy .env.example .env
# Edit .env and add your key

# 5. Launch the app
python main.py
```

---

## ⚙️ Configuration

Bugaboo stores API credentials in a local `.env` file (never committed to git).

```ini
# .env
BUGABOO_LLM_PROVIDER="openai"      # openai | gemini | anthropic
BUGABOO_LLM_API_KEY="sk-..."       # your API key
```

You can also configure everything from the **⚙ Settings** dialog inside the app.

### Supported LLM providers

| Provider | Models |
|---|---|
| **OpenAI** | `gpt-4o`, `gpt-4o-mini`, `gpt-4-turbo`, `o3`, `o4-mini` |
| **Google Gemini** | `gemini-1.5-pro`, `gemini-2.0-flash`, `gemini-2.5-pro` |
| **Anthropic** | `claude-opus-4-5`, `claude-sonnet-4-5`, `claude-3-7-sonnet-20250219` |

> The **Local ViT** backend works completely offline — no API key needed.

---

## 📦 Building the Windows Installer

Requirements: `pip install pyinstaller` + [NSIS](https://nsis.sourceforge.io/) installed.

```bash
# Build the standalone .exe
build_windows.bat

# The installer will be created at:
# dist\Bugaboo-Setup.exe
```

---

## 📂 Project Structure

```
bugaboo/
├── main.py               # Entry point
├── app.py                # App orchestrator (UI ↔ detectors)
├── detector.py           # Local ViT / Wav2Vec2 deepfake detector
├── llm_detector.py       # LLM Vision API detector (OpenAI/Gemini/Anthropic)
├── text_extractor.py     # Text extraction from documents
├── url_fetcher.py        # URL/YouTube download & classification
├── requirements.txt      # Python dependencies
├── .env.example          # API key template
├── assets/
│   ├── flea_icon.png     # App icon
│   ├── flea_mascot.png   # Mascot graphic
│   └── splash_bg.png     # Splash screen background
└── ui/
    ├── main_window.py    # Main window layout
    ├── result_panel.py   # Verdict display panel
    ├── settings_dialog.py# API key & model settings
    ├── about_dialog.py   # About / Credits dialog
    ├── splash.py         # Splash screen
    └── dnd_ctk.py        # Drag-and-drop support
```

---

## 🔒 Privacy & Security

- API keys are stored **locally** in `.env` — never uploaded anywhere.
- Files are analyzed either locally (ViT model) or sent to your chosen LLM provider.
- URL temp files are automatically deleted after analysis.
- No telemetry, no analytics, no cloud sync.

---

## 🛠 Dependencies

- [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) — dark-theme UI
- [Pillow](https://python-pillow.org/) — image processing
- [OpenCV](https://opencv.org/) — video frame extraction
- [PyTorch](https://pytorch.org/) + [Transformers](https://huggingface.co/transformers/) — local ViT model
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — YouTube download
- [BeautifulSoup4](https://www.crummy.com/software/BeautifulSoup/) — web page text extraction
- [ffmpeg](https://ffmpeg.org/) — video merging (optional, auto-detected)

---

## 📝 Credits

Developed by **Antonio Fanelli**.
Built with ❤️ using Python and AI tools.

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.
