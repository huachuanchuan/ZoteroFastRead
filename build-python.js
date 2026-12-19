const { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync } = require("node:fs");
const { join, resolve } = require("node:path");
const { spawnSync } = require("node:child_process");
const { homedir } = require("node:os");

const root = __dirname;
const windows = process.platform === "win32";
const backendOnly = process.argv[2] === "--backend-only";
const output = resolve(root, process.env.FASTREAD_XPI_OUTPUT || "fastRead-Python.xpi");
const baseFiles = ["manifest.json", "bootstrap.js", "reader-script.js", "sidebar.js", "server.py", "bg.svg",
  "locale/en-US/fastread.ftl", "locale/zh-CN/fastread.ftl"];
const windowsEntry = "bin/fastread-server.exe";
const babeldocFlag = "--fastread-babeldoc";

function run(command, args, options = {}) {
  const result = spawnSync(command, args, { cwd: root, stdio: "inherit", ...options });
  if (result.status !== 0) {
    throw new Error(result.error?.message || `${command} failed (exit ${result.status}).`);
  }
  return result.stdout;
}

function resolvePython() {
  const configured = process.env.FASTREAD_PYTHON;
  const candidates = configured ? [[configured]]
    : windows ? [
      ["py", "-3.12"],
      [join(homedir(), "AppData", "Local", "Programs", "Python", "Python312", "python.exe")],
      ["python"],
    ] : [["python3"], ["python"]];
  const probe = windows
    ? "import sys,sysconfig; sys.exit(not (sys.version_info[:2] == (3, 12) and sysconfig.get_platform() == 'win-amd64'))"
    : "import sys";
  for (const [command, ...args] of candidates) {
    const result = spawnSync(command, [...args, "-I", "-c", probe], { stdio: "ignore" });
    if (result.status === 0) {
      return [command, ...args];
    }
  }
  throw new Error(windows
    ? "Windows x64 CPython 3.12 is required. Set FASTREAD_PYTHON to its python.exe if needed."
    : "Python 3 is required to create the XPI.");
}

function ocrAssets(python) {
  const directory = join(root, ".fastread-build", "tessdata");
  mkdirSync(directory, { recursive: true });
  const hashes = {
    "eng.traineddata": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "chi_sim.traineddata": "a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730",
    LICENSE: "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
  };
  return Object.entries(hashes).flatMap(([name, digest]) => {
    const file = join(directory, name);
    if (!existsSync(file)) {
      run(python, ["-I", "-c", [
        "import requests, sys, pathlib, hashlib",
        "r = requests.get('https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/' + sys.argv[1], timeout=90)",
        "r.raise_for_status()",
        "if hashlib.sha256(r.content).hexdigest() != sys.argv[3]: raise ValueError('OCR asset digest mismatch')",
        "pathlib.Path(sys.argv[2]).write_bytes(r.content)",
      ].join("\n"), name, file, digest]);
    }
    if (require("node:crypto").createHash("sha256").update(readFileSync(file)).digest("hex") !== digest) {
      throw new Error(`Invalid OCR resource: ${file}`);
    }
    return ["--add-data", `${file}:tessdata`];
  });
}

function buildWindowsBackend(python, work) {
  const venv = join(work, "venv");
  run(python[0], [...python.slice(1), "-I", "-m", "venv", venv]);
  const isolatedPython = join(venv, "Scripts", "python.exe");
  const wheelhouse = process.env.FASTREAD_WHEELHOUSE;
  const source = wheelhouse
    ? ["--no-index", "--find-links", resolve(wheelhouse)]
    : ["--index-url", "https://pypi.org/simple"];
  const pip = ["-I", "-m", "pip", "--isolated", "--disable-pip-version-check"];
  run(isolatedPython, [...pip, "install", ...source, "--only-binary=:all:", "--require-hashes", "-r", "requirements-win.lock"]);
  run(isolatedPython, [...pip, "check"]);
  run(isolatedPython, ["-I", "-c", "import babeldoc._rust_il, win32job"]);

  const dist = join(work, "dist");
  const sitePackages = join(venv, "Lib", "site-packages");
  run(isolatedPython, [
    "-I", "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--noconsole",
    "--name", "fastread-server", "--specpath", work, "--distpath", dist, "--workpath", join(work, "pyinstaller"),
    "--collect-all", "babeldoc", "--copy-metadata", "babeldoc",
    ...ocrAssets(isolatedPython),
    // Delvewheel stores these DLLs beside the package that loads them.
    "--add-binary", `${join(sitePackages, "hyperscan.libs", "*.dll")}:hyperscan.libs`,
    "--add-binary", `${join(sitePackages, "onnx.libs", "*.dll")}:onnx.libs`,
    "--collect-all", "tiktoken", "--collect-all", "tiktoken_ext",
    "--collect-all", "skimage", "--collect-all", "sklearn",
    "--collect-submodules", "scipy._external", "server.py",
  ], { env: { ...process.env, PYINSTALLER_CONFIG_DIR: join(work, "pyinstaller-config") } });

  const binary = join(dist, "fastread-server.exe");
  const log = join(work, "babeldoc-version.log");
  // Run the upstream CLI in the actual frozen executable. /health alone cannot
  // detect missing native extensions, library imports, or a stale BabelDOC.
  try {
    run(isolatedPython, ["-I", "-c",
      "import os,subprocess,sys; subprocess.run(sys.argv[1:], env=os.environ, check=True, timeout=90)",
      binary, babeldocFlag, "--version",
    ], { env: {
      ...process.env,
      USERPROFILE: join(work, "smoke-home"),
      FASTREAD_BABELDOC_LOG: log,
      FASTREAD_DATA_DIR: join(work, "smoke-data"),
    } });
  }
  catch (error) {
    if (existsSync(log)) {
      console.error(readFileSync(log, "utf8").trim());
    }
    throw error;
  }
  const expected = readFileSync(join(root, "requirements-win.lock"), "utf8").match(/^babeldoc==(\S+)/mi)?.[1];
  if (!expected || readFileSync(log, "utf8").trim() !== `babeldoc ${expected}`) {
    throw new Error("The bundled BabelDOC CLI did not report the version pinned in requirements-win.lock.");
  }
  console.log(`Verified frozen BabelDOC CLI ${expected}.`);
  return binary;
}

function packageXpi(python, backend) {
  const script = [
    "import os, pathlib, sys, tempfile, zipfile",
    "output = pathlib.Path(sys.argv[1])",
    "members = list(zip(sys.argv[2::2], sys.argv[3::2]))",
    "with tempfile.NamedTemporaryFile(dir=output.parent, suffix='.xpi.tmp', delete=False) as f:",
    "    temporary = pathlib.Path(f.name)",
    "try:",
    "    with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED) as zf:",
    "        for source, entry in members:",
    "            zf.write(source, arcname=entry)",
    "    with zipfile.ZipFile(temporary) as zf:",
    "        if zf.namelist() != [entry for _, entry in members] or zf.testzip():",
    "            raise SystemExit('XPI failed archive validation')",
    "    os.replace(temporary, output)",
    "finally:",
    "    temporary.unlink(missing_ok=True)",
  ].join("\n");
  const members = baseFiles.flatMap((file) => [file, file]);
  if (backend) {
    members.push(backend, windowsEntry);
  }
  run(python[0], [...python.slice(1), "-I", "-c", script, output, ...members]);
  console.log(`Built ${output}${backend ? ` with ${windowsEntry}` : ""}.`);
}

try {
  const python = resolvePython();
  if (windows) {
    const workRoot = join(root, ".fastread-build");
    mkdirSync(workRoot, { recursive: true });
    const work = mkdtempSync(join(workRoot, "windows-"));
    try {
      const backend = buildWindowsBackend(python, work);
      if (backendOnly) {
        const target = join(root, windowsEntry);
        mkdirSync(join(root, "bin"), { recursive: true });
        const staged = join(root, "bin", `fastread-server-${process.pid}.tmp`);
        try {
          copyFileSync(backend, staged);
          renameSync(staged, target);
        }
        finally {
          rmSync(staged, { force: true });
        }
        console.log(`Built ${target}.`);
      }
      else {
        packageXpi(python, backend);
      }
    }
    finally {
      rmSync(work, { recursive: true, force: true });
    }
  }
  else {
    if (backendOnly) {
      throw new Error("Use build_server_macos.sh on macOS.");
    }
    const prebuilt = join(root, windowsEntry);
    if (!existsSync(prebuilt)) {
      if (process.env.FASTREAD_STRICT_UNIVERSAL === "1") {
        throw new Error("A prebuilt Windows backend is required in strict mode.");
      }
      console.warn("No prebuilt Windows backend found. The XPI will contain only the plugin files.");
    }
    packageXpi(python, existsSync(prebuilt) ? prebuilt : null);
  }
}
catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
