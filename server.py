from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path


def _resolve_startup_log_path() -> Path:
    if os.environ.get("FASTREAD_DATA_DIR"):
        return Path(os.environ["FASTREAD_DATA_DIR"]) / "startup.log"
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / "fastread" / "data" / "startup.log"
        return Path.home() / "AppData" / "Local" / "fastread" / "data" / "startup.log"
    return Path(__file__).resolve().parent / "data" / "startup.log"


def _startup_log(message: str) -> None:
    try:
        path = _resolve_startup_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).isoformat()
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{timestamp} {message}\n")
    except Exception:
        pass


_startup_log("module import start")

import asyncio
import base64
import functools
import hashlib
import logging
import multiprocessing as mp
import json
import re
import signal
import shutil
import socket
import tempfile
import textwrap
import traceback
import uuid
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import PackageNotFoundError, version
from contextlib import asynccontextmanager, chdir
from typing import Any, Dict, List, Optional

_startup_log("stdlib imports complete")

import requests
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from pypdf import PdfReader

_startup_log("web/pdf imports complete")

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

_startup_log("reportlab imports complete")


if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")


ROOT = Path(__file__).resolve().parent


def resolve_data_dir() -> Path:
    if os.environ.get("FASTREAD_DATA_DIR"):
        return Path(os.environ["FASTREAD_DATA_DIR"]).resolve()
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "fastread" / "data"
        return Path.home() / "AppData" / "Local" / "fastread" / "data"
    return ROOT / "data"


DATA_DIR = resolve_data_dir()
UPLOAD_DIR = DATA_DIR / "uploads"
OUTPUT_DIR = DATA_DIR / "outputs"

DEFAULT_MODEL = "deepseek-chat"
DEFAULT_ENDPOINT = "https://api.deepseek.com/v1/chat/completions"
DEFAULT_SYSTEM_PROMPT = (
    "You are a professional academic translator. Translate the given text accurately and naturally "
    "into the target language. Keep technical terms precise and preserve list structure when present."
)
MAX_PAGE_CHARS = 6000

_BABELDOC_CHAT_COMPLETIONS_SUFFIX = "/chat/completions"
_ANTHROPIC_MESSAGES_SUFFIX = "/messages"
BACKEND_API_VERSION = "0.5.0"
# Bump when the bridge changes output or cache semantics.
CACHE_VERSION = 2
PARAGRAPH_CACHE_VERSION = 4
logger = logging.getLogger(__name__)


def babeldoc_version() -> str:
    try:
        return version("BabelDOC")
    except PackageNotFoundError:
        return "unavailable"



class TaskInfo(BaseModel):
    id: str
    status: str
    created_at: str
    updated_at: str
    document_name: str
    taskType: str = "translation"
    paragraphOutputUrl: Optional[str] = None
    dualOutputUrl: Optional[str] = None
    monoOutputUrl: Optional[str] = None
    dualOutputPath: Optional[str] = None
    monoOutputPath: Optional[str] = None
    cacheKey: Optional[str] = None
    error: Optional[str] = None


class ProviderTestRequest(BaseModel):
    engine: str = "openai"
    providerConfigId: Optional[str] = None
    modelConfig: Dict[str, Any] = Field(default_factory=dict)
    sourceLang: str = "en"
    targetLang: str = "zh"
    text: str = "This is a fastRead provider connectivity test."


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    _startup_log("lifespan startup begin")
    ensure_dirs()
    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    except Exception:
        # Continue with fallback font if CID font registration fails.
        pass
    _app.state.translation_slots = asyncio.Semaphore(2)
    _startup_log("lifespan startup complete")
    try:
        yield
    finally:
        active = list(TASK_RUNNERS)
        for task_id in active:
            stop_task(TASKS[task_id])
        await asyncio.gather(*(TASK_RUNNERS[task_id] for task_id in active), return_exceptions=True)


app = FastAPI(title="fastRead Local Translation Bridge", version="0.2.0", lifespan=lifespan)
TASKS: Dict[str, TaskInfo] = {}
TASK_KEY_CACHE: Dict[str, str] = {}
_translate_pool = ThreadPoolExecutor(max_workers=5)
TASK_RUNNERS: dict[str, asyncio.Task] = {}
TASK_SUBSCRIBERS: dict[str, set[str]] = {}

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Accept-Ranges", "Content-Length", "Content-Range", "Content-Type"],
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_dirs() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def trim_trailing_slash(value: str) -> str:
    return str(value or "").strip().rstrip("/")


def normalize_local_host(host: str) -> str:
    normalized = str(host or "").strip()
    if not normalized:
        return ""

    if ":" in normalized:
        name, port = normalized.rsplit(":", 1)
        if name.lower() == "localhost":
            return f"127.0.0.1:{port}"
        return normalized

    if normalized.lower() == "localhost":
        return "127.0.0.1"
    return normalized


def resolve_public_base_url(request: Request) -> str:
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").strip()
    forwarded_host = (request.headers.get("x-forwarded-host") or "").strip()
    host = normalize_local_host(forwarded_host or (request.headers.get("host") or "").strip())
    proto = forwarded_proto or request.url.scheme or "http"

    if host:
        return trim_trailing_slash(f"{proto}://{host}")

    return "http://127.0.0.1:8000"


def parse_model_config(value: Optional[str]) -> Dict[str, Any]:
    raw = (value or "").strip()
    if not raw:
        return {}

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}

    if isinstance(parsed, dict):
        return parsed
    return {}


def read_api_key(request: Request, model_config: Dict[str, Any]) -> str:
    auth_header = (request.headers.get("Authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token

    x_api_key = (request.headers.get("X-API-Key") or "").strip()
    if x_api_key:
        return x_api_key

    for key_name in ("apiKey", "api_key", "deepseekApiKey", "deepseek_api_key"):
        maybe = str(model_config.get(key_name) or "").strip()
        if maybe:
            return maybe

    env_key = os.environ.get("FASTREAD_DEEPSEEK_API_KEY", "").strip()
    if env_key:
        return env_key

    return ""


def resolve_endpoint(model_config: Dict[str, Any]) -> str:
    for key_name in ("endpoint", "apiBase", "api_base", "baseURL", "base_url"):
        value = str(model_config.get(key_name) or "").strip()
        if value:
            normalized = value.rstrip("/")
            lower = normalized.lower()
            if lower.endswith("/apps/anthropic/v1"):
                return f"{normalized}{_ANTHROPIC_MESSAGES_SUFFIX}"
            if lower.endswith(_ANTHROPIC_MESSAGES_SUFFIX):
                return normalized
            if normalized.endswith("/chat/completions"):
                return normalized
            return f"{normalized}/chat/completions"
    return DEFAULT_ENDPOINT


def resolve_endpoint_protocol(endpoint: str) -> str:
    normalized = str(endpoint or "").strip().rstrip("/").lower()
    if not normalized:
        return "openai"
    if normalized.endswith("/apps/anthropic/v1/messages"):
        return "anthropic"
    if "/anthropic/" in normalized and normalized.endswith(_ANTHROPIC_MESSAGES_SUFFIX):
        return "anthropic"
    return "openai"


def resolve_openai_base_url(endpoint: str) -> str:
    normalized = str(endpoint or "").strip().rstrip("/")
    if normalized.lower().endswith(_BABELDOC_CHAT_COMPLETIONS_SUFFIX):
        return normalized[: -len(_BABELDOC_CHAT_COMPLETIONS_SUFFIX)]
    return normalized


def build_task_cache_key(
    pdf_hash: str, source_lang: str, target_lang: str, engine: str,
    provider_config_id: Optional[str], model_config: Dict[str, Any], api_key: str,
    task_type: str = "translation",
) -> str:
    qps = resolve_babeldoc_qps()
    settings = [
        PARAGRAPH_CACHE_VERSION if task_type == "paragraph" else CACHE_VERSION,
        BACKEND_API_VERSION, babeldoc_version(), task_type,
        pdf_hash, source_lang, target_lang, engine, provider_config_id,
        resolve_model(engine, model_config), resolve_endpoint(model_config), model_config,
        hashlib.sha256(api_key.encode()).hexdigest(),
        _is_true_env("FASTREAD_ENABLE_BABELDOC", True),
        _is_true_env("FASTREAD_ALLOW_PLAIN_FALLBACK", False),
        qps, resolve_babeldoc_pool_workers(qps),
        os.environ.get("FASTREAD_BABELDOC_MAX_PAGES_PER_PART"),
        should_skip_babeldoc_scanned_detection(),
    ]
    return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()


def resolve_babeldoc_qps() -> str:
    raw = str(os.environ.get("FASTREAD_BABELDOC_QPS", "")).strip()
    if raw.isdigit() and int(raw) > 0:
        return raw
    return "8"


def resolve_babeldoc_pool_workers(qps: str) -> str:
    raw = str(os.environ.get("FASTREAD_BABELDOC_POOL_WORKERS", "")).strip()
    if raw.isdigit() and int(raw) > 0:
        return raw

    if str(qps).isdigit() and int(qps) > 0:
        return str(qps)
    return "8"


def resolve_babeldoc_max_pages_per_part(page_count: int) -> Optional[str]:
    raw = str(os.environ.get("FASTREAD_BABELDOC_MAX_PAGES_PER_PART", "")).strip()
    if raw.isdigit() and int(raw) > 0:
        return raw

    if page_count >= 60:
        return "30"
    if page_count >= 30:
        return "20"
    return None


def should_skip_babeldoc_scanned_detection() -> bool:
    raw = str(os.environ.get("FASTREAD_BABELDOC_SKIP_SCANNED_DETECTION", "")).strip().lower()
    return raw in {"1", "true", "yes", "on"}


async def run_blocking_in_thread(func, /, *args, **kwargs):
    if hasattr(asyncio, "to_thread"):
        return await asyncio.to_thread(func, *args, **kwargs)

    loop = asyncio.get_running_loop()
    bound = functools.partial(func, *args, **kwargs)
    return await loop.run_in_executor(None, bound)


def is_frozen_runtime() -> bool:
    return bool(getattr(sys, "frozen", False) or hasattr(sys, "_MEIPASS"))


def _resolve_babeldoc_outputs(output_dir: Path, target_lang: str) -> Dict[str, Path]:
    outputs = {}
    for kind in ("mono", "dual"):
        candidates = sorted(output_dir.glob(f"*.{kind}.pdf"))
        if len(candidates) != 1:
            raise RuntimeError(f"BabelDOC did not produce exactly one {target_lang} {kind} PDF.")
        outputs[kind] = candidates[0]
    return outputs


def run_babeldoc_translation(
    *,
    input_pdf: Path,
    output_dir: Path,
    source_lang: str,
    target_lang: str,
    api_key: str,
    model: str,
    endpoint: str,
) -> Dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        page_count = len(PdfReader(str(input_pdf)).pages)
    except Exception:
        page_count = 0

    openai_base_url = resolve_openai_base_url(endpoint)
    if not openai_base_url:
        raise RuntimeError("BabelDOC failed: invalid OpenAI base URL.")

    qps_value = resolve_babeldoc_qps()
    pool_workers_value = resolve_babeldoc_pool_workers(qps_value)

    command_tail = [
        "--files", str(input_pdf),
        "--openai",
        "--openai-model", model,
        "--openai-base-url", openai_base_url,
        "--openai-api-key", api_key,
        "--lang-in", source_lang,
        "--lang-out", target_lang,
        "--output", str(output_dir),
        "--working-dir", str(output_dir / "work"),
        "--watermark-output-mode", "no_watermark",
        "--enhance-compatibility",
        "--ignore-cache",
        "--qps", qps_value,
        "--pool-max-workers", pool_workers_value,
        "--min-text-length", "1",
    ]
    max_pages_per_part = resolve_babeldoc_max_pages_per_part(page_count)
    if max_pages_per_part:
        command_tail.extend(["--max-pages-per-part", max_pages_per_part])
    if should_skip_babeldoc_scanned_detection():
        command_tail.append("--skip-scanned-detection")

    # This entry point runs in a dedicated process, so argv and logging are local.
    from babeldoc.main import cli

    sys.argv = ["babeldoc", *command_tail]
    cli()
    return _resolve_babeldoc_outputs(output_dir, target_lang)


def cached_layout_model():
    """Use BabelDOC's verified local model without initiating a first-run download."""
    try:
        from babeldoc.assets.assets import verify_file
        from babeldoc.assets.embedding_assets_metadata import DOCLAYOUT_YOLO_DOCSTRUCTBENCH_IMGSZ1024ONNX_SHA3_256
        from babeldoc.const import get_cache_file_path
        from babeldoc.docvision.base_doclayout import DocLayoutModel

        path = get_cache_file_path("doclayout_yolo_docstructbench_imgsz1024.onnx", "models")
        if verify_file(path, DOCLAYOUT_YOLO_DOCSTRUCTBENCH_IMGSZ1024ONNX_SHA3_256):
            return DocLayoutModel.load_onnx()
    except Exception:
        logger.warning("Layout model unavailable, using PDF geometry", exc_info=True)
    return None


def page_regions(page, model, lines):
    import pymupdf

    regions = []
    def add(kind, box):
        box = box & page.rect
        if box.is_empty:
            return
        for existing, other in regions:
            if (box & other).get_area() > .5 * min(box.get_area(), other.get_area()):
                if existing == kind and box.get_area() < other.get_area() * 1.5:
                    other.include_rect(box)
                return
        regions.append((kind, box))

    if model:
        import numpy as np

        scale = 1024 / max(page.rect.width, page.rect.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), annots=False)
        image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        try:
            result = model.predict(image)[0]
            detections = result.boxes
        except Exception:
            logger.warning("Layout inference failed on page %s, using PDF geometry", page.number + 1, exc_info=True)
            detections = []
        for box in detections:
            kind = result.names[int(box.cls)]
            if kind in ("figure", "table", "isolate_formula") and box.conf >= .5:
                add("formula" if kind == "isolate_formula" else kind,
                    pymupdf.Rect([float(v) / scale for v in box.xyxy]))

    # Embedded rasters, excluding scanner backgrounds and small decorative icons.
    for info in page.get_image_info():
        rect = pymupdf.Rect(info["bbox"]) * page.rotation_matrix
        if rect.width > 55 and rect.height > 35 and rect.get_area() < .78 * page.rect.get_area():
            add("figure", rect)

    # Three horizontal rules of equal width are common in scientific tables.
    rules = {}
    paths = page.get_drawings()
    for path in paths:
        for item in path["items"]:
            if item[0] == "re":
                rect = item[1] * page.rotation_matrix
                if rect.width > 70:
                    key = (round(rect.x0), round(rect.x1))
                    rules.setdefault(key, set()).update([round(rect.y0), round(rect.y1)])
            if item[0] != "l":
                continue
            a, b = (pt * page.rotation_matrix for pt in item[1:3])
            if abs(a.y - b.y) < 1 and abs(a.x - b.x) > 70:
                key = (round(min(a.x, b.x)), round(max(a.x, b.x)))
                rules.setdefault(key, set()).add(round(a.y))
    for (x, end), ys in rules.items():
        points = sorted(ys)
        for top, middle, bottom in zip(points, points[1:], points[2:]):
            if 5 <= middle - top <= 35 and 8 <= bottom - middle < page.rect.height / 2:
                box = pymupdf.Rect(x, top, end, bottom)
                header = [r for r, _ in lines if x <= r.x0 < end and top < (r.y0 + r.y1)/2 < middle]
                body = [r for r, _ in lines if x <= r.x0 < end and middle < (r.y0 + r.y1)/2 < bottom]
                if len(header) >= 2 and len(body) >= 2 and not any(r.height > 38 for r in header):
                    add("table", box)

    # Vector drawings lack a single image object. Include tick labels and subfigure letters.
    for cluster in page.cluster_drawings(drawings=paths) if paths else []:
        box = cluster * page.rotation_matrix
        if box.width < 80 or box.height < 45 or box.get_area() > .65 * page.rect.get_area():
            continue
        if any(box.intersects(other) for _, other in regions):
            continue
        around = box + (-38, -10, 12, 50)
        labels = [r for r, text in lines if around.contains(r) and len(text) <= 24]
        if len(labels) >= 3:
            for label in labels:
                box |= label
            add("figure", box)

    for rect, text in lines:
        if len(text) < 140 and re.search(r"[=≈≔∑∫≤≥]", text) and (
            re.search(r"\(\d+[a-z]?\)\s*$", text) or
            not re.search(r"[A-Za-z]{5,}", text) and not re.search(r"[\u4e00-\u9fff]", text)
        ):
            add("formula", rect)
    for kind, box in regions:
        # Extend to the actual glyphs, including separately detected equation numbers.
        for rect, text in lines:
            if kind == "formula" and re.fullmatch(r"\(\d+(?:\.\d+)*[a-z]?\)", text):
                if abs((box.y0 + box.y1 - rect.y0 - rect.y1) / 2) < 8 and 0 <= rect.x0 - box.x1 < page.rect.width * .33:
                    box |= rect
            if (rect & box).get_area() > rect.get_area() * .55:
                box |= rect
        yield kind, (box + (-2, -2, 2, 2)) & page.rect


def table_cells(page, box):
    """Only rebuild a grid if every row has the same aligned cell boundaries."""
    words = page.get_text("words", clip=box)
    rows = []
    for word in sorted(words, key=lambda w: w[1]):
        if not rows or word[1] - rows[-1][0][1] > 2:
            rows.append([])
        rows[-1].append(word)
    if len(rows) < 2 or not 2 <= len(rows[0]) <= 16:
        return None
    for row in rows:
        row.sort(key=lambda w: w[0])
        if len(row) != len(rows[0]) or any(abs(a[0]-b[0]) > 4 for a, b in zip(row, rows[0])):
            return None
    # A flattened subscript in a header would change the meaning. Use the crop instead.
    if any(abs(w[1] - row[0][1]) > 1 or abs(w[3] - row[0][3]) > 1 for row in rows for w in row):
        return None
    return [[w[4] for w in row] for row in rows]


def inline_scripts(spans, inline):
    """Protect reduced glyphs offset from the baseline using local placeholders."""
    result = ""
    for i, span in enumerate(spans):
        text = span["text"]
        prev = spans[i-1]
        if i and text.strip() and span["size"] < prev["size"] * .9 and not text.startswith(" "):
            delta = span["origin"][1] - prev["origin"][1]
            base = re.search(r"[\wΔδθαβγ]+$", result)
            if base and abs(delta) > prev["size"] * .1 and len(text) <= 20:
                script = "sub" if delta > 0 else "sup"
                result = result[:base.start()] + f"[[FR{len(inline)}]]"
                inline.append({"base": base[0], script: text.strip()})
                continue
        result += text
    return result.strip()


def paragraph_blocks(page, blocks, regions):
    """Separate lines that MuPDF grouped across a central gutter before translation."""
    import pymupdf

    width = page.rect.width
    for block in blocks:
        if block["type"] != 0:
            continue
        lines = []
        for line in block["lines"]:
            text = "".join(span["text"] for span in line["spans"]).strip()
            if text and text.strip("\ufffd"):
                rect = pymupdf.Rect(line["bbox"]) * page.rotation_matrix
                if any((box & rect).get_area() > .5 * rect.get_area() for _, box in regions):
                    continue
                lines.append((rect, line["spans"]))
        if not lines:
            continue
        left = [entry for entry in lines if entry[0].x1 <= width * 0.5]
        right = [entry for entry in lines if entry[0].x0 >= width * 0.5]
        groups = [lines]
        if left and right and len(left) + len(right) == len(lines):
            gap = min(r.x0 for r, _ in right) - max(r.x1 for r, _ in left)
            top = max(min(r.y0 for r, _ in side) for side in (left, right))
            bottom = min(max(r.y1 for r, _ in side) for side in (left, right))
            if gap >= width * 0.02 and top < bottom:
                groups = [left, right]
        for group in groups:
            bounds = pymupdf.Rect()
            for rect, _ in group:
                bounds |= rect
            inline = []
            source = "\n".join(inline_scripts(spans, inline) for _, spans in group)
            yield bounds & page.rect, source, inline


def join_title_lines(rows):
    """Translate a wrapped, centered first-page title as a single semantic unit."""
    top = sorted((r for r in rows if r["page"] == 1 and r["rect"][1] < .25), key=lambda r: r["rect"][1])
    for i, first in enumerate(top):
        x, y, end, bottom = first["rect"]
        if end - x < .5 or abs(x + end - 1) > .1 or first.get("kind") or first.get("inline"):
            continue
        height = bottom - y
        if height < .017 or "\n" in first["source"]:
            return
        for line in top[i + 1:i + 3]:
            a, b, c, d = line["rect"]
            if (line.get("kind") or line.get("inline") or abs(a + c - 1) > .1
                    or not -.4 * height < b - bottom < .5 * height or not .8 * height <= d - b <= 1.2 * height
                    or re.search(r"[\n@]|^(abstract|keywords|摘要|关键词)\b", line["source"], re.I)):
                break
            first["source"] += " " + line["source"]
            first["isTitle"] = True
            first["rect"] = [min(x, a), y, max(end, c), d]
            x, end, bottom = first["rect"][0], first["rect"][2], d
            rows.remove(line)
        return


def extract_paragraphs(upload_path: Path, source_lang: str) -> list[dict]:
    import pymupdf

    tessdata = ROOT / "tessdata" if is_frozen_runtime() else Path(
        os.environ.get("TESSDATA_PREFIX", ROOT / ".fastread-build" / "tessdata")
    )
    if not is_frozen_runtime() and (Path(sys.prefix) / "tessdata").is_dir():
        tessdata = Path(sys.prefix) / "tessdata"
    language = "chi_sim+eng" if source_lang.lower().startswith(("zh", "auto")) else "eng"
    paragraphs = []
    model = cached_layout_model()
    with pymupdf.open(upload_path) as document:
        for page in document:
            blocks = page.get_text("dict", flags=pymupdf.TEXTFLAGS_BLOCKS)["blocks"]
            scanned = not any(b["type"] == 0 and b["lines"] for b in blocks)
            if scanned:
                dpi = max(1, min(220, int(4000 * 72 / max(page.rect.width, page.rect.height))))
                # Tesseract on Windows cannot reliably open non-ASCII absolute paths.
                # This phase runs in a dedicated worker before starting its translation threads.
                with chdir(tessdata):
                    textpage = page.get_textpage_ocr(language=language, full=True, dpi=dpi, tessdata=".")
                blocks = textpage.extractDICT()["blocks"]
            lines = [(pymupdf.Rect(line["bbox"]) * page.rotation_matrix,
                      "".join(span["text"] for span in line["spans"]).strip())
                     for block in blocks if block["type"] == 0 for line in block["lines"]]
            regions = list(page_regions(page, model, lines))

            def append_row(rect, source, **extra):
                paragraphs.append({
                    "page": page.number + 1, "source": source, "ocr": scanned,
                    "rect": [rect.x0 / page.rect.width, rect.y0 / page.rect.height,
                             rect.x1 / page.rect.width, rect.y1 / page.rect.height],
                    **extra,
                })

            for rect, source, inline in paragraph_blocks(page, blocks, regions):
                if not rect.is_empty:
                    append_row(rect, source, **({"inline": inline} if inline else {}))
            for kind, box in regions:
                scale = min(3, 1500 / max(box.width, box.height))
                pix = page.get_pixmap(clip=box, matrix=pymupdf.Matrix(scale, scale), annots=False)
                cells = table_cells(page, box) if kind == "table" and not scanned and not page.rotation else None
                append_row(box, kind, kind=kind, png=base64.b64encode(pix.tobytes("png")).decode("ascii"),
                           **({"cells": cells} if cells else {}))
    if not paragraphs:
        raise ValueError("No readable text found after text extraction and OCR.")
    join_title_lines(paragraphs)
    return paragraphs


def translate_paragraphs(upload_path, pending, source_lang, target_lang, engine, model_config, api_key):
    paragraphs = extract_paragraphs(upload_path, source_lang)

    def translate(row):
        if row.get("kind"):
            return row["source"]
        prompt = resolve_system_prompt(target_lang, model_config)
        if row.get("inline"):
            prompt += " Copy every math placeholder such as [[FR0]] verbatim exactly once."
        result = []
        for chunk in chunk_text(row["source"]):
            text = call_deepseek_translate(
                endpoint=resolve_endpoint(model_config), api_key=api_key,
                model=resolve_model(engine, model_config), source_lang=source_lang, target_lang=target_lang,
                system_prompt=prompt, text=chunk,
            ).strip()
            if not text:
                raise ValueError("Empty paragraph translation")
            result.append(text)
        translated = "\n".join(result)
        for i in range(len(row.get("inline", []))):
            if translated.count(f"[[FR{i}]]") != 1:
                row["mathWarning"] = True
                break
        return translated

    with ThreadPoolExecutor(max_workers=3) as pool:
        for index, translated in enumerate(pool.map(translate, paragraphs), 1):
            paragraphs[index - 1]["translation"] = translated
            (upload_path.parent / "progress").write_text(str(index * 99 // len(paragraphs)))
    (pending / "paragraphs.json").write_text(json.dumps(paragraphs, ensure_ascii=False), encoding="utf-8")


def translation_worker(connection) -> None:
    """Wait for the parent to contain the process before starting any translation."""
    if os.name != "nt":
        os.setsid()
    with connection:
        upload_dir, source_lang, target_lang, engine, model_config, api_key, task_type = connection.recv()
        upload_path = upload_dir / "input.pdf"
        output_dir = upload_dir / "work"
        output_dir.mkdir()
        pending = upload_dir / "publish"
        pending.mkdir()
        endpoint = resolve_endpoint(model_config)
        protocol = resolve_endpoint_protocol(endpoint)
        allow_plain = _is_true_env("FASTREAD_ALLOW_PLAIN_FALLBACK", False)
        result = None
        try:
            if task_type == "paragraph":
                translate_paragraphs(upload_path, pending, source_lang, target_lang, engine, model_config, api_key)
                connection.send(None)
                return
            if _is_true_env("FASTREAD_ENABLE_BABELDOC", True) and protocol == "openai":
                try:
                    result = run_babeldoc_translation(
                        input_pdf=upload_path, output_dir=output_dir,
                        source_lang=source_lang, target_lang=target_lang,
                        api_key=api_key, model=resolve_model(engine, model_config), endpoint=endpoint,
                    )
                except (Exception, SystemExit) as exc:
                    if not allow_plain:
                        raise RuntimeError(f"BabelDOC translation failed: {exc}") from exc
            if result is None:
                if protocol == "openai" and not allow_plain:
                    raise RuntimeError("Plain-text fallback translation is disabled by configuration.")
                result = asyncio.run(run_legacy_text_translation_async(
                    upload_path=upload_path, output_dir=output_dir, source_lang=source_lang,
                    target_lang=target_lang, engine=engine, model_config=model_config, api_key=api_key,
                ))
            for kind in ("mono", "dual"):
                # Preserve the original PDF streams and the distinct BabelDOC outputs.
                result[kind].replace(pending / f"{kind}_output.pdf")
        except Exception as exc:
            connection.send(str(exc).replace(api_key, "[redacted]")[:1500] or type(exc).__name__)
        else:
            connection.send(None)


def create_windows_job(pid: int):
    import win32api
    import win32con
    import win32job

    job = win32job.CreateJobObject(None, "")
    try:
        limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
        limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
        handle = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, pid)
        try:
            win32job.AssignProcessToJobObject(job, handle)
        finally:
            handle.Close()
        return job
    except BaseException:
        job.Close()
        raise


async def run_worker(parameters) -> None:
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=translation_worker, args=(child,))
    job = None
    try:
        worker.start()
        child.close()
        if os.name == "nt":
            job = create_windows_job(worker.pid)
        parent.send(parameters)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 7200
        while worker.is_alive():
            if loop.time() >= deadline:
                raise TimeoutError
            await asyncio.sleep(0.1)
        if worker.exitcode != 0:
            raise RuntimeError(f"Translation worker exited with code {worker.exitcode}.")
        if not parent.poll():
            raise RuntimeError("Translation worker did not return a result.")
        error = parent.recv()
        if error:
            raise RuntimeError(error)
    finally:
        child.close()
        parent.close()
        if worker.pid is not None:
            if job is not None:
                import win32job

                try:
                    win32job.TerminateJobObject(job, 1)
                    while win32job.QueryInformationJobObject(job, win32job.JobObjectBasicAccountingInformation)["ActiveProcesses"]:
                        await asyncio.sleep(0.05)
                finally:
                    job.Close()
            elif worker.is_alive():
                try:
                    if os.name != "nt" and os.getpgid(worker.pid) == worker.pid:
                        os.killpg(worker.pid, signal.SIGKILL)
                    else:
                        worker.kill()
                except ProcessLookupError:
                    pass
            while worker.is_alive():
                await asyncio.sleep(0.05)
            worker.join()
        worker.close()


def _is_true_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    value = str(raw).strip().lower()
    return value in {"1", "true", "yes", "on"}


def run_legacy_text_translation(
    *,
    upload_path: Path,
    output_dir: Path,
    source_lang: str,
    target_lang: str,
    engine: str,
    model_config: Dict[str, Any],
    api_key: str,
) -> Dict[str, Path]:
    endpoint = resolve_endpoint(model_config)
    model = resolve_model(engine, model_config)
    system_prompt = resolve_system_prompt(target_lang, model_config)

    pages_text = extract_pages_text(upload_path)
    translated_pages: List[str] = []

    for index, page_text in enumerate(pages_text, start=1):
        cleaned = (page_text or "").strip()
        if not cleaned:
            translated_pages.append("[No extractable text on this page]")
            continue

        chunks = chunk_text(cleaned)
        translated_chunks: List[str] = []
        for chunk in chunks:
            translated = call_deepseek_translate(
                endpoint=endpoint,
                api_key=api_key,
                model=model,
                source_lang=source_lang,
                target_lang=target_lang,
                system_prompt=system_prompt,
                text=chunk,
            )
            translated_chunks.append(translated)

        translated_page = "\n\n".join(part.strip() for part in translated_chunks if part.strip())
        translated_pages.append(translated_page or f"[Translation empty on page {index}]")

    if not translated_pages:
        raise RuntimeError("No pages found in PDF")

    dual_path = output_dir / "dual_output.pdf"
    mono_path = output_dir / "mono_output.pdf"
    write_text_pdf(translated_pages, dual_path, "fastRead Translated Output")
    write_text_pdf(translated_pages, mono_path, "fastRead Translated Output")
    return {
        "dual": dual_path,
        "mono": mono_path,
    }


async def run_legacy_text_translation_async(
    *,
    upload_path: Path,
    output_dir: Path,
    source_lang: str,
    target_lang: str,
    engine: str,
    model_config: Dict[str, Any],
    api_key: str,
) -> Dict[str, Path]:
    endpoint = resolve_endpoint(model_config)
    model = resolve_model(engine, model_config)
    system_prompt = resolve_system_prompt(target_lang, model_config)

    pages_text = extract_pages_text(upload_path)
    if not pages_text:
        raise RuntimeError("No pages found in PDF")

    loop = asyncio.get_running_loop()
    semaphore = asyncio.Semaphore(5)
    chunk_tasks: List[tuple[int, int, str]] = []

    for page_index, page_text in enumerate(pages_text):
        cleaned = (page_text or "").strip()
        if not cleaned:
            continue
        chunks = chunk_text(cleaned)
        for chunk_index, chunk in enumerate(chunks):
            if chunk.strip():
                chunk_tasks.append((page_index, chunk_index, chunk))

    async def _translate_one(task_item: tuple[int, int, str]) -> tuple[int, int, str]:
        page_index, chunk_index, chunk = task_item
        async with semaphore:
            translated = await loop.run_in_executor(
                _translate_pool,
                lambda: call_deepseek_translate(
                    endpoint=endpoint,
                    api_key=api_key,
                    model=model,
                    source_lang=source_lang,
                    target_lang=target_lang,
                    system_prompt=system_prompt,
                    text=chunk,
                ),
            )
        return page_index, chunk_index, translated

    translated_results = await asyncio.gather(*[_translate_one(item) for item in chunk_tasks])

    translated_by_page: Dict[int, Dict[int, str]] = {}
    for page_index, chunk_index, translated in translated_results:
        if page_index not in translated_by_page:
            translated_by_page[page_index] = {}
        translated_by_page[page_index][chunk_index] = translated

    translated_pages: List[str] = []
    for page_index, page_text in enumerate(pages_text):
        cleaned = (page_text or "").strip()
        if not cleaned:
            translated_pages.append("[No extractable text on this page]")
            continue

        chunks = chunk_text(cleaned)
        ordered_chunks: List[str] = []
        for chunk_index in range(len(chunks)):
            translated = str(translated_by_page.get(page_index, {}).get(chunk_index, "")).strip()
            if translated:
                ordered_chunks.append(translated)
        translated_page = "\n\n".join(ordered_chunks)
        translated_pages.append(translated_page or f"[Translation empty on page {page_index + 1}]")

    dual_path = output_dir / "dual_output.pdf"
    mono_path = output_dir / "mono_output.pdf"
    write_text_pdf(translated_pages, dual_path, "fastRead Translated Output")
    write_text_pdf(translated_pages, mono_path, "fastRead Translated Output")
    return {
        "dual": dual_path,
        "mono": mono_path,
    }


def resolve_model(engine: str, model_config: Dict[str, Any]) -> str:
    maybe = str(model_config.get("model") or model_config.get("modelName") or "").strip()
    if maybe:
        return maybe
    if engine and engine.strip() and engine.strip().lower() not in {"openai", "default"}:
        return engine.strip()
    return DEFAULT_MODEL


def resolve_system_prompt(target_lang: str, model_config: Dict[str, Any]) -> str:
    custom = str(model_config.get("systemPrompt") or model_config.get("system_prompt") or "").strip()
    if custom:
        return custom
    return f"{DEFAULT_SYSTEM_PROMPT} Target language: {target_lang}."


def chunk_text(text: str, max_chars: int = MAX_PAGE_CHARS) -> List[str]:
    normalized = re.sub(r"\s+", " ", text or "").strip()
    if not normalized:
        return []
    if len(normalized) <= max_chars:
        return [normalized]

    chunks: List[str] = []
    start = 0
    while start < len(normalized):
        end = min(len(normalized), start + max_chars)
        if end < len(normalized):
            split_at = normalized.rfind(" ", start, end)
            if split_at > start + 200:
                end = split_at
        chunks.append(normalized[start:end].strip())
        start = end
    return [part for part in chunks if part]


def call_deepseek_translate(
    *,
    endpoint: str,
    api_key: str,
    model: str,
    source_lang: str,
    target_lang: str,
    system_prompt: str,
    text: str,
) -> str:
    endpoint_protocol = resolve_endpoint_protocol(endpoint)
    if endpoint_protocol == "anthropic":
        return call_anthropic_translate(
            endpoint=endpoint,
            api_key=api_key,
            model=model,
            source_lang=source_lang,
            target_lang=target_lang,
            system_prompt=system_prompt,
            text=text,
        )

    return call_openai_chat_translate(
        endpoint=endpoint,
        api_key=api_key,
        model=model,
        source_lang=source_lang,
        target_lang=target_lang,
        system_prompt=system_prompt,
        text=text,
    )


def call_openai_chat_translate(
    *,
    endpoint: str,
    api_key: str,
    model: str,
    source_lang: str,
    target_lang: str,
    system_prompt: str,
    text: str,
) -> str:
    user_prompt = (
        f"Translate from {source_lang} to {target_lang}. "
        "Return only the translated text, without explanations.\n\n"
        f"{text}"
    )

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.2,
    }

    last_error = "DeepSeek request failed"
    for _attempt in range(3):
        try:
            response = requests.post(
                endpoint,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=120,
            )
        except requests.RequestException as exc:
            last_error = str(exc)
            continue

        if response.status_code in {429, 500, 502, 503, 504}:
            last_error = f"HTTP {response.status_code} {response.text[:200]}"
            continue

        if response.status_code >= 400:
            raise RuntimeError(f"DeepSeek request failed: HTTP {response.status_code} {response.text[:300]}")

        data = response.json()
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            last_error = "DeepSeek response missing choices"
            continue

        message = choices[0].get("message") or {}
        content = str(message.get("content") or "").strip()
        if content:
            return content

        last_error = "DeepSeek response content is empty"

    raise RuntimeError(f"DeepSeek request failed after retries: {last_error}")


def call_anthropic_translate(
    *,
    endpoint: str,
    api_key: str,
    model: str,
    source_lang: str,
    target_lang: str,
    system_prompt: str,
    text: str,
) -> str:
    user_prompt = (
        f"Translate from {source_lang} to {target_lang}. "
        "Return only the translated text, without explanations.\n\n"
        f"{text}"
    )
    payload = {
        "model": model,
        "max_tokens": 1024,
        "system": system_prompt,
        "messages": [
            {"role": "user", "content": user_prompt},
        ],
    }

    last_error = "Anthropic-compatible request failed"
    for _attempt in range(3):
        try:
            response = requests.post(
                endpoint,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=120,
            )
        except requests.RequestException as exc:
            last_error = str(exc)
            continue

        if response.status_code in {429, 500, 502, 503, 504}:
            last_error = f"HTTP {response.status_code} {response.text[:200]}"
            continue

        if response.status_code >= 400:
            raise RuntimeError(f"Anthropic-compatible request failed: HTTP {response.status_code} {response.text[:300]}")

        data = response.json()
        content_items = data.get("content")
        if isinstance(content_items, list):
            text_parts: List[str] = []
            for item in content_items:
                if not isinstance(item, dict):
                    continue
                if str(item.get("type") or "").strip().lower() != "text":
                    continue
                value = str(item.get("text") or "").strip()
                if value:
                    text_parts.append(value)
            if text_parts:
                return "\n".join(text_parts)

        maybe_completion = str(data.get("completion") or "").strip()
        if maybe_completion:
            return maybe_completion

        last_error = "Anthropic-compatible response content is empty"

    raise RuntimeError(f"Anthropic-compatible request failed after retries: {last_error}")


def extract_pages_text(pdf_path: Path) -> List[str]:
    reader = PdfReader(str(pdf_path))
    pages: List[str] = []
    for page in reader.pages:
        raw = page.extract_text() or ""
        pages.append(raw.strip())
    return pages


def write_text_pdf(text_pages: List[str], output_path: Path, title: str) -> None:
    c = canvas.Canvas(str(output_path), pagesize=A4)
    _, height = A4

    try:
        font_name = "STSong-Light"
        c.setFont(font_name, 10)
    except Exception:
        font_name = "Helvetica"
        c.setFont(font_name, 10)

    margin_x = 40
    margin_top = 42
    line_height = 14
    max_chars_per_line = 70

    for page_index, page_text in enumerate(text_pages, start=1):
        y = height - margin_top
        c.setFont(font_name, 10)
        c.drawString(margin_x, y, f"{title} - Page {page_index}")
        y -= line_height * 1.4

        content = (page_text or "").strip() or "[No extractable text on this page]"
        lines: List[str] = []
        for paragraph in content.split("\n"):
            paragraph = paragraph.strip()
            if not paragraph:
                lines.append("")
                continue
            wrapped = textwrap.wrap(paragraph, width=max_chars_per_line, break_long_words=True)
            lines.extend(wrapped if wrapped else [paragraph])

        for line in lines:
            if y < 30:
                c.showPage()
                c.setFont(font_name, 10)
                y = height - margin_top
            c.drawString(margin_x, y, line)
            y -= line_height

        c.showPage()

    c.save()


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok", "service": "fastread-server", "instance": getattr(app.state, "instance_id", "")}


@app.get("/api/meta")
async def backend_meta() -> Dict[str, Any]:
    return {
        "service": "fastread-server",
        "apiVersion": BACKEND_API_VERSION,
        "source": "frozen" if is_frozen_runtime() else "python",
        "capabilities": [
            "tasks",
            "provider_test",
            "anthropic_messages",
            "task_subscription_cancellation",
            "paragraph_translation",
        ],
        "supportsProviderTest": True,
    }


@app.post("/shutdown")
async def shutdown(request: Request) -> Dict[str, str]:
    local_server = getattr(request.app.state, "local_server", None)
    idle = request.headers.get("X-FastRead-Idle")
    if idle is not None:
        if not idle or idle != getattr(request.app.state, "instance_id", "") or local_server is None:
            raise HTTPException(status_code=409, detail="Different backend instance")
        if TASK_RUNNERS:
            raise HTTPException(status_code=409, detail="Translation still active")
    if local_server is not None:
        local_server.should_exit = True
    else:
        os.kill(os.getpid(), signal.SIGTERM)
    return {"status": "shutting_down"}


@app.post("/api/providers/test")
async def test_provider_connection(request: Request, payload: ProviderTestRequest) -> Dict[str, Any]:
    model_config = payload.modelConfig if isinstance(payload.modelConfig, dict) else {}
    api_key = read_api_key(request, model_config)
    if not api_key:
        raise HTTPException(status_code=400, detail="Missing API key. Provide Authorization Bearer or X-API-Key.")

    engine = str(payload.engine or "openai").strip() or "openai"
    source_lang = str(payload.sourceLang or "en").strip() or "en"
    target_lang = str(payload.targetLang or "zh").strip() or "zh"
    endpoint = resolve_endpoint(model_config)
    model = resolve_model(engine, model_config)
    system_prompt = resolve_system_prompt(target_lang, model_config)
    sample_text = str(payload.text or "").strip() or "This is a fastRead provider connectivity test."

    try:
        translated = await run_blocking_in_thread(
            call_deepseek_translate,
            endpoint=endpoint,
            api_key=api_key,
            model=model,
            source_lang=source_lang,
            target_lang=target_lang,
            system_prompt=system_prompt,
            text=sample_text,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Provider connection test failed: {exc}")

    return {
        "ok": True,
        "providerConfigId": payload.providerConfigId,
        "engine": engine,
        "model": model,
        "endpoint": endpoint,
        "preview": str(translated or "").strip()[:200],
    }


@app.get("/api/tasks")
async def list_tasks(page: int = 1, pageSize: int = 20) -> Dict[str, Any]:
    items = list(TASKS.values())
    start = max(0, (page - 1) * pageSize)
    end = start + max(1, pageSize)
    return {
        "items": [task_response(item) for item in items[start:end]],
        "page": page,
        "pageSize": pageSize,
        "total": len(items),
    }


def task_response(task: TaskInfo, subscribe: bool = False) -> dict[str, Any]:
    response = task.model_dump()
    if task.taskType == "paragraph" and task.status == "processing":
        try:
            response["progress"] = int((UPLOAD_DIR / task.id / "progress").read_text())
        except (OSError, ValueError):
            pass
    if subscribe:
        token = uuid.uuid4().hex
        TASK_SUBSCRIBERS[task.id].add(token)
        response["cancelToken"] = token
    return response


def forget_active_task(task: TaskInfo) -> None:
    TASK_SUBSCRIBERS.pop(task.id, None)
    if task.status != "completed" and TASK_KEY_CACHE.get(task.cacheKey) == task.id:
        TASK_KEY_CACHE.pop(task.cacheKey, None)


def remove_upload(task_id: str) -> None:
    upload_dir = UPLOAD_DIR / task_id
    try:
        if upload_dir.exists():
            shutil.rmtree(upload_dir)
    except OSError:
        logger.exception("Could not remove the upload directory for task %s", task_id)


@app.post("/api/tasks")
async def create_task(
    request: Request,
    file: UploadFile = File(...),
    document_name: str = Form("", alias="documentName"),
    task_type: str = Form("translation", alias="taskType"),
    source_lang: str = Form("en", alias="sourceLang"),
    target_lang: str = Form("zh", alias="targetLang"),
    engine: str = Form("openai", alias="engine"),
    provider_config_id: Optional[str] = Form(None, alias="providerConfigId"),
    model_config_input: Optional[str] = Form(None, alias="modelConfig"),
) -> Dict[str, Any]:
    if task_type not in {"translation", "paragraph"}:
        raise HTTPException(status_code=400, detail="Unsupported taskType")

    model_config = parse_model_config(model_config_input)
    api_key = read_api_key(request, model_config)
    if not api_key:
        raise HTTPException(status_code=400, detail="Missing API key. Provide Authorization Bearer or X-API-Key.")

    ensure_dirs()
    digest = hashlib.sha256()
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=UPLOAD_DIR, prefix="upload-", suffix=".tmp", delete=False) as incoming:
            temporary_path = Path(incoming.name)
            while chunk := await file.read(1024 * 1024):
                digest.update(chunk)
                incoming.write(chunk)

        cache_key = build_task_cache_key(
            digest.hexdigest(), source_lang, target_lang, engine, provider_config_id, model_config, api_key, task_type,
        )
        # No await between this lookup and registering a new task. Concurrent uploads
        # can hash independently, but only the first request starts a translation.
        if getattr(getattr(request.app.state, "local_server", None), "should_exit", False):
            raise HTTPException(status_code=503, detail="Backend is shutting down")
        cached = TASKS.get(TASK_KEY_CACHE.get(cache_key))
        if cached is not None:
            if cached.status in {"queued", "processing"}:
                return task_response(cached, subscribe=True)
            files = ["paragraphs.json"] if task_type == "paragraph" else ["mono_output.pdf", "dual_output.pdf"]
            if cached.status == "completed" and all((OUTPUT_DIR / cached.id / name).is_file() for name in files):
                return task_response(cached)

        task_id = str(uuid.uuid4())
        upload_dir = UPLOAD_DIR / task_id
        upload_dir.mkdir()
        try:
            temporary_path.replace(upload_dir / "input.pdf")
            now = utc_now_iso()
            task = TaskInfo(
                id=task_id, taskType=task_type, status="queued", created_at=now, updated_at=now,
                document_name=document_name.strip() or file.filename or "document.pdf", cacheKey=cache_key,
            )
            TASKS[task_id] = task
            TASK_KEY_CACHE[cache_key] = task_id
            TASK_SUBSCRIBERS[task_id] = set()
            parameters = (upload_dir, source_lang, target_lang, engine, model_config, api_key, task_type)
            runner = asyncio.create_task(run_translation_task(
                task, parameters, resolve_public_base_url(request), request.app.state.translation_slots,
            ))
            TASK_RUNNERS[task_id] = runner
            runner.add_done_callback(lambda _: TASK_RUNNERS.pop(task_id, None))
            return task_response(task, subscribe=True)
        except BaseException:
            remove_upload(task_id)
            raise
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


async def run_translation_task(task: TaskInfo, parameters, base_url: str, slots: asyncio.Semaphore) -> None:
    try:
        async with slots:
            task.status = "processing"
            task.updated_at = utc_now_iso()
            await run_worker(parameters)
            output_dir = OUTPUT_DIR / task.id
            (UPLOAD_DIR / task.id / "publish").replace(output_dir)
            if task.taskType == "paragraph":
                task.paragraphOutputUrl = f"{base_url}/files/{task.id}/paragraphs.json"
            else:
                task.dualOutputUrl = f"{base_url}/files/{task.id}/dual_output.pdf"
                task.monoOutputUrl = f"{base_url}/files/{task.id}/mono_output.pdf"
                task.dualOutputPath = str(output_dir / "dual_output.pdf")
                task.monoOutputPath = str(output_dir / "mono_output.pdf")
            task.status = "completed"
    except asyncio.CancelledError:
        task.status = "cancelled"
        task.error = "Cancelled by client or server shutdown"
    except TimeoutError:
        task.status = "failed"
        task.error = "Translation worker timed out after 7200 seconds."
    except Exception as exc:
        task.status = "failed"
        task.error = str(exc) or type(exc).__name__
    finally:
        forget_active_task(task)
        remove_upload(task.id)
        task.updated_at = utc_now_iso()


def stop_task(task: TaskInfo) -> None:
    if task.status == "queued":
        # The coroutine may not have entered its try/finally yet.
        task.status = "cancelled"
        task.error = "Cancelled before translation started"
        task.updated_at = utc_now_iso()
        TASK_RUNNERS[task.id].cancel()
        forget_active_task(task)
        remove_upload(task.id)
    elif task.status == "processing":
        task.status = "cancelling"
        forget_active_task(task)
        TASK_RUNNERS[task.id].cancel()


@app.get("/api/tasks/{task_id}")
async def get_task(task_id: str) -> Dict[str, Any]:
    task = TASKS.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task_response(task)


@app.delete("/api/tasks/{task_id}")
async def cancel_task(task_id: str, cancel_token: str = Header("", alias="X-FastRead-Cancel-Token")) -> Dict[str, Any]:
    task = TASKS.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.status in {"queued", "processing"}:
        subscribers = TASK_SUBSCRIBERS[task.id]
        if cancel_token not in subscribers:
            raise HTTPException(status_code=409, detail="An active submission cancellation token is required.")
        subscribers.remove(cancel_token)
        if subscribers:
            return {**task_response(task), "cancellation": "detached"}
        stop_task(task)

    runner = TASK_RUNNERS.get(task_id)
    if runner is not None and task.status in {"cancelling", "cancelled"}:
        await asyncio.gather(asyncio.shield(runner), return_exceptions=True)
    outcome = "stopped" if task.status == "cancelled" else "finished"
    return {**task_response(task), "cancellation": outcome}


@app.api_route("/files/{task_id}/{filename}", methods=["GET", "HEAD"])
async def get_output_file(task_id: str, filename: str) -> FileResponse:
    if filename not in {"dual_output.pdf", "mono_output.pdf", "paragraphs.json"}:
        raise HTTPException(status_code=404, detail="Unsupported filename")

    file_path = OUTPUT_DIR / task_id / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    headers = {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "GET,HEAD,OPTIONS",
        "Access-Control-Allow-Headers": "Range,Content-Type,Authorization,X-API-Key",
        "Access-Control-Expose-Headers": "Accept-Ranges,Content-Length,Content-Range,Content-Type",
        "Accept-Ranges": "bytes",
        "Cache-Control": "no-store",
        "Content-Disposition": f"inline; filename=\"{filename}\""
    }
    media_type = "application/json" if filename == "paragraphs.json" else "application/pdf"
    return FileResponse(str(file_path), media_type=media_type, headers=headers)


if __name__ == "__main__":
    mp.freeze_support()

    # Keep the upstream CLI accessible inside the frozen executable for verification
    # and its asset warmup / offline asset commands. The windowed build can log to a file.
    if len(sys.argv) > 1 and sys.argv[1] == "--fastread-babeldoc":
        if target := os.environ.get("FASTREAD_BABELDOC_LOG"):
            sys.stdout = sys.stderr = open(target, "w", encoding="utf-8", buffering=1)
        try:
            from babeldoc.main import cli

            sys.argv = ["babeldoc", *sys.argv[2:]]
            cli()
        except Exception:
            traceback.print_exc()
            raise SystemExit(1)
        raise SystemExit(0)

    import uvicorn
    _startup_log("uvicorn import complete")

    def pick_bind_port() -> int:
        env_port = os.environ.get("FASTREAD_PORT", "").strip()
        if env_port.isdigit():
            _startup_log(f"using env port {env_port}")
            return int(env_port)

        for candidate in (8000, 18000, 28000, 38000):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                sock.bind(("127.0.0.1", candidate))
                _startup_log(f"selected port {candidate}")
                return candidate
            except OSError:
                _startup_log(f"port unavailable {candidate}")
                continue
            finally:
                sock.close()

        _startup_log("falling back to port 18000")
        return 18000

    selected_port = pick_bind_port()
    _startup_log(f"starting uvicorn port={selected_port}")
    local_server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=selected_port))
    app.state.local_server = local_server
    if sys.argv[-2:-1] == ["--instance-id"]:
        app.state.instance_id = sys.argv[-1]
    if os.name == "nt" and sys.argv[1:2] == ["--zotero-pid"]:
        # Zotero can close its network stack before the add-on's shutdown POST.
        import threading
        import win32api
        import win32con
        import win32event

        owner = win32api.OpenProcess(win32con.SYNCHRONIZE, False, int(sys.argv[2]))

        def wait_for_zotero():
            win32event.WaitForSingleObject(owner, win32event.INFINITE)
            local_server.should_exit = True

        threading.Thread(target=wait_for_zotero, daemon=True).start()
    local_server.run()
