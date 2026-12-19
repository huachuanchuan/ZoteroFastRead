# fastRead Packaging Guide

## Windows x64

Install Node.js and Windows x64 CPython 3.12. The build was verified with Python
3.12.5. From the repository root, run:

```powershell
node build-python.js
```

This creates a fresh virtual environment in `.fastread-build/`, installs wheels
from PyPI using `requirements-win.lock`, runs `pip check`, builds the windowless
PyInstaller backend, runs the BabelDOC CLI inside that executable, and writes
`fastRead-Python.xpi`. The lock includes the official BabelDOC 0.8.2 Windows
wheel, PyInstaller, and their transitive dependencies with SHA-256 hashes. If the Python launcher
cannot find x64 Python 3.12, set `FASTREAD_PYTHON` to its `python.exe`.

The Windows build downloads English and simplified Chinese OCR models and
their Apache license from [tessdata_fast 4.1.0](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0).
For an offline build, put `eng.traineddata`, `chi_sim.traineddata` and
`LICENSE` in `.fastread-build/tessdata/` alongside the separate wheelhouse.
The build checks all three SHA-256 hashes before bundling them. The Python
server uses this directory or `TESSDATA_PREFIX` when running from source.

Paragraph mode uses BabelDOC's verified cached layout model when available,
with PDF geometry as an offline fallback. It runs local OCR on pages without
text. Figures, tables and display equations are saved as local PNG crops in
the paragraph JSON. Regular aligned tables also have a selectable grid.
Only prose and captions, with placeholders for recognized inline scripts,
are sent to the translation provider. Old text-only translations remain
available in History. Starting a new paragraph translation regenerates the
layout and can incur provider usage. Paragraphs and reading history are stored
in the Zotero profile's `fastread` folder. Layout mode saves a translated
PDF next to the original. Linked PDFs use a source-specific filename.

To build only `bin/fastread-server.exe`, run `build_server.bat`. It invokes the
same build and CLI check. Close any process using that exact destination before
replacing it. The build can also consume a local wheelhouse.

```powershell
py -3.12 -m pip download --only-binary=:all: -r requirements-win.lock -d .fastread-build/wheelhouse
$env:FASTREAD_WHEELHOUSE = (Resolve-Path .fastread-build/wheelhouse).Path
node build-python.js
Get-FileHash fastRead-Python.xpi -Algorithm SHA256
```

The XPI allowlist contains the plugin files and `bin/fastread-server.exe`.
The included backend is for Windows x64. BabelDOC downloads and verifies its
public layout model, fonts and tokenizer assets on first use if they are absent
from its cache. For an offline deployment, prepare the assets with BabelDOC
0.8.2's upstream `--generate-offline-assets` and `--restore-offline-assets`
commands. Model API credentials come from the user's fastRead settings.

## Windows release packages

Run these commands from the repository root in PowerShell. Full uses the
isolated build described above. Lite requires Python for packaging but skips
PyInstaller. Keep the two XPI files and the generated installer together.

```powershell
$version = (Get-Content manifest.json -Raw | ConvertFrom-Json).version
$env:FASTREAD_XPI_OUTPUT = "fastRead-$version-Windows-Full.xpi"
node build-python.js
$env:FASTREAD_XPI_OUTPUT = "fastRead-$version-Windows-Lite.xpi"
node build.js --lite
Remove-Item Env:FASTREAD_XPI_OUTPUT
Get-FileHash "fastRead-$version-Windows-*.xpi", setup-lite.cmd -Algorithm SHA256
```

Lite ships the Python source and Windows lock in place of the executable.
The generated `setup-lite.cmd` embeds the runtime pins from that lock, skips
PyInstaller and its build helpers, and creates `%LOCALAPPDATA%\fastread\lite-312`.
It accepts the same Python and wheelhouse variables as the Full build.
It verifies the OCR models and license under the virtual environment's
`tessdata` directory. Close Zotero before running it. A successful setup
creates the `ready` marker used by the Lite launcher.

Check the two archives independently with a new Zotero profile. Verify
`/api/meta` reports `frozen` for Full and `python` for Lite. Set the version,
release URL and SHA-256 in `updates.json` (Full) and `updates-lite.json` (Lite)
from the final files. Both editions share the same add-on ID. Publish Full
as the default download and verify each public download against its manifest.

## Other targets

`node build.js` produces the base `Zotero-DeepRead.xpi` for use with a separate
translation server. The existing macOS backend script remains available
(`bash build_server_macos.sh`). The Windows backend and lock were validated on
Windows x64. macOS and Linux runtime compatibility require separate validation.
