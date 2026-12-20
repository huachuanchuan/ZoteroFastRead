<p align="center"><img src="bg.svg" width="84" alt="fastRead"></p>
<h1 align="center">fastRead for Zotero</h1>
<p align="center"><a href="README.md">English</a> · <a href="README_CN.md">简体中文</a></p>
<p align="center">
  <a href="https://github.com/huachuanchuan/ZoteroFastRead/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/huachuanchuan/ZoteroFastRead?label=Release&color=3355cc"></a>
  <img alt="Windows x64" src="https://img.shields.io/badge/Windows-x64-1575bc">
  <a href="LICENSE"><img alt="AGPL-3.0-only" src="https://img.shields.io/badge/License-AGPL--3.0--only-23836b"></a>
</p>

Read a paper in two languages inside Zotero. Click a translation to find the corresponding passage, or generate a separate translated PDF for printing and sharing.

**[Download Full for Windows x64](https://github.com/huachuanchuan/ZoteroFastRead/releases/download/v0.5.7/fastRead-0.5.7-Windows-Full.xpi)** · [All downloads and checksums](https://github.com/huachuanchuan/ZoteroFastRead/releases/tag/v0.5.7)

![Original paper beside translated text, a numbered equation and a selectable table in Zotero](readme-assets/paragraph-reading.png)

## Choose a reading mode

| | Layout-preserving PDF (原版排版) | Paragraph view (段落对照) |
|---|---|---|
| Best for | Keeping page layout and viewing a standalone translation | Reading across columns, adjusting text size and checking the original |
| Output | A translated PDF beside the source file | A reading view with locally saved paragraphs and source positions |
| Navigation | Side-by-side PDFs with synchronized scrolling | Click translated passages to locate the original, or hide either side |
| Figures and math | BabelDOC lays out the translated pages | Figures and display equations use original crops. Regular tables can be selected or viewed as images |

Paragraph view uses local OCR for pages without a text layer. The supplied recognition data covers English and Simplified Chinese. Check complex tables, symbols and reading order against the original.

## Install one edition

The two editions share a plugin ID and offer the same reading modes. **Full is the easiest installation.** This release was tested on Windows x64 with Zotero 10.0.11.

| Edition | Download | Setup |
|---|---|---|
| Full | [Windows Full XPI](https://github.com/huachuanchuan/ZoteroFastRead/releases/download/v0.5.7/fastRead-0.5.7-Windows-Full.xpi) | Includes Python, BabelDOC 0.8.2 and OCR data. No separate Python installation. |
| Lite | [Windows Lite XPI](https://github.com/huachuanchuan/ZoteroFastRead/releases/download/v0.5.7/fastRead-0.5.7-Windows-Lite.xpi) and [setup-lite.cmd](https://github.com/huachuanchuan/ZoteroFastRead/releases/download/v0.5.7/setup-lite.cmd) | Requires 64-bit CPython 3.12. Close Zotero, run the setup script and wait for “fastRead Lite is ready”. |

Lite installs pinned dependencies and OCR files in `%LOCALAPPDATA%\fastread\lite-312`. The XPI is smaller, but the dependencies still take disk space. If setup cannot find Python, set `FASTREAD_PYTHON` to the full path of your Python 3.12 executable and run the script again.

1. In Zotero, open **Tools → Plugins**, select the gear menu, and choose **Install Plugin From File**. Select the XPI and restart Zotero.
2. Select a PDF and open **fastRead** in the right sidebar. In **Settings (设置)**, enter your provider endpoint, model name and API key. Test the connection.
3. Under **Translate (翻译)** choose a mode, languages and model. Click **Start translation (开始翻译)**, or use **Batch selection (批量选择)** to choose several PDFs.
4. Follow progress or cancel a job in **Tasks (任务)**. Use **History (历史)** to reopen an existing translation.

![Selecting a translation mode in the fastRead sidebar](readme-assets/translation-modes.png)

The screenshots use synthetic papers and a local mock service. The sidebar currently uses Chinese labels.

## Common questions

**Do I need an API key?** Both editions need a configured translation provider. The backend runs locally and sends text to your provider. Check the provider's fees and data policy before translating confidential documents. Initial layout translation can also download models, fonts and tokenizer assets.

**Where are my translations?** Layout mode writes a translated PDF next to your original. Paragraph records and history are in the Zotero profile's `fastread` folder. Use History before creating a new translation, as a different model or configuration can incur new charges.

**When does the backend stop?** On Windows, fastRead closes its own local backend after 60 seconds of inactivity and removes the temporary program. A new task restarts it automatically. Your saved translations and reading history stay available.

**How do I upgrade?** Install the official XPI manually once if you used 0.4.3 or a 0.5.6 test build. Full and Lite use separate update feeds. To switch editions, install the other XPI over the current one. Run Lite setup first when switching to Lite.

**Having trouble?** Check the model connection, wait for first-use downloads and make sure the PDF is available locally. For Lite, verify the setup finished successfully. [Report an issue](https://github.com/huachuanchuan/ZoteroFastRead/issues) with your Zotero version, edition and steps to reproduce. Remove keys and private document content.

## Development and credits

See [BUILDING.md](BUILDING.md) for reproducible Windows builds. Other platforms and Zotero versions were not tested for this release. The integration tests use a local model simulator.

Built with [BabelDOC](https://github.com/funstory-ai/BabelDOC), [PyMuPDF](https://github.com/pymupdf/PyMuPDF) and [Tesseract OCR data](https://github.com/tesseract-ocr/tessdata_fast). Thanks to [NeoRead](https://github.com/cynicalight/NeoRead) for inspiring the paragraph reading experience.

[GNU AGPL v3.0 only](LICENSE)
