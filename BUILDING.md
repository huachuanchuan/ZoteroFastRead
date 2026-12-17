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

## Other targets

`node build.js` produces the base `Zotero-DeepRead.xpi` for use with a separate
translation server. The existing macOS backend script remains available
(`bash build_server_macos.sh`). The Windows backend and lock were validated on
Windows x64. macOS and Linux runtime compatibility require separate validation.
