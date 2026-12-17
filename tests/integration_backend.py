"""Exercise the source server or an extracted Windows backend with a local mock."""
import argparse
import concurrent.futures
import json
import os
import select
import socket
import subprocess
import sys
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pymupdf
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


ROOT = Path(__file__).resolve().parents[1]
KEY = "fastread-test-token"
ORIGINAL = "The baseline circuit has three adjustable stages and two control inputs."
TRANSLATED = "Die Schaltung hat drei einstellbare Stufen und zwei Steuereingänge."
FORMULA = "E = mc² + ∑(xᵢ²)"


def make_sample(output, font):
    pdfmetrics.registerFont(TTFont("Fixture", font))
    chart = Image.new("RGB", (140, 90), "white")
    draw = ImageDraw.Draw(chart)
    draw.line([(4, 7), (4, 83), (134, 83)], fill="black", width=2)
    draw.line([(4, 78), (29, 40), (58, 51), (92, 16), (132, 21)], fill="blue", width=3)
    doc = canvas.Canvas(str(output), pagesize=(600, 780))
    for page in range(1, 4):
        doc.setFont("Fixture", 16)
        doc.drawString(52, 725, f"Sample measurements {page}")
        doc.setFont("Fixture", 12)
        doc.drawString(52, 694, ORIGINAL)
        doc.drawString(52, 672, "A second observation confirms the response curve.")
        doc.drawImage(ImageReader(chart), 60, 514, 210, 135)
        doc.rect(56, 401, 220, 60)
        doc.line(56, 432, 276, 432)
        doc.line(162, 401, 162, 461)
        doc.drawString(62, 443, "Input")
        doc.drawString(170, 443, "Output")
        doc.drawString(62, 414, "1.0")
        doc.drawString(170, 414, "3.5")
        doc.drawString(78, 352, FORMULA)
        doc.showPage()
    doc.save()


class MockProvider(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), MockHandler)
        self.calls = Counter()
        self.disconnected = set()
        self.gates = {name: threading.Event() for name in ("hold-a", "hold-b")}


class MockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass

    def log_message(self, *_):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers.get("Authorization") == f"Bearer {KEY}"
        name = data["model"]
        self.server.calls[name] += 1
        if name == "provider-error":
            payload = b'{"error":{"message":"synthetic provider rejection"}}'
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if name in self.server.gates:
            while not self.server.gates[name].wait(0.1):
                readable, _, _ = select.select([self.connection], [], [], 0)
                if readable:
                    try:
                        if self.connection.recv(1, socket.MSG_PEEK):
                            continue
                    except (ConnectionResetError, ConnectionAbortedError):
                        pass
                    self.server.disconnected.add(name)
                    return

        prompt = data["messages"][-1]["content"]
        if not isinstance(prompt, str):
            prompt = json.dumps(prompt, ensure_ascii=False)
        translations = {
            ORIGINAL: TRANSLATED,
            "A second observation confirms the response curve.": "Die zweite Messung bestätigt die Kurve.",
            "Input": "Eingang",
            "Output": "Ausgang",
        }
        if "## Here is the input:" in prompt:
            items, _ = json.JSONDecoder().raw_decode(prompt.split("## Here is the input:", 1)[1].lstrip())
            text = json.dumps([
                {"id": item["id"], "output": translations.get(item["input"], item["input"])}
                for item in items
            ])
        elif "expert multilingual terminologist" in prompt:
            text = "[]"
        else:
            # BabelDOC can fall back to translating one paragraph in a prompt
            # that includes instructions. Return only the paragraph payload.
            paragraph = prompt.rsplit("Now translate the following text:", 1)[-1].strip()
            text = translations.get(paragraph, paragraph)
        result = {
            "id": "mock", "object": "chat.completion", "created": 1, "model": name,
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10},
        }
        payload = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def wait_until(predicate, message, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if value := predicate():
            return value
        time.sleep(0.15)
    raise AssertionError(message)


def inspect_outputs(original, mono, dual, work):
    with pymupdf.open(original) as src, pymupdf.open(mono) as translated, pymupdf.open(dual) as combined:
        assert len(src) == len(translated) == 3
        assert len(combined) in (3, 6)
        assert any(ORIGINAL in page.get_text() for page in combined)
        assert any("Schaltung" in page.get_text() for page in combined)
        assert any(src.extract_font(font[0])[3] for font in src[0].get_fonts()), "embedded fixture fonts missing"
        assert ORIGINAL in src[0].get_text()
        assert "Schaltung" in translated[0].get_text(), translated[0].get_text()
        assert ORIGINAL not in translated[0].get_text()
        math_offsets = []
        for source, output in zip(src, translated):
            assert source.rect == output.rect
            assert source.get_images() and output.get_images()
            chart = source.get_image_rects(source.get_images()[0][0])[0]
            result_chart = output.get_image_rects(output.get_images()[0][0])[0]
            assert max(abs(a - b) for a, b in zip(chart, result_chart)) < 0.1
            assert source.get_pixmap(clip=chart).samples == output.get_pixmap(clip=chart).samples
            assert any(abs(path["rect"].y0 - 319) < 0.2 for path in output.get_drawings()), "table outline missing"
            source_formulas = source.search_for(FORMULA)
            output_formulas = output.search_for(FORMULA)
            assert len(source_formulas) == len(output_formulas) == 1, output.get_text()
            source_formula, = source_formulas
            output_formula, = output_formulas
            assert max(abs(a - b) for a, b in zip(source_formula, output_formula)) < 1
            math_offsets.append((round(output_formula.x0 - source_formula.x0, 1),
                                 round(output_formula.y0 - source_formula.y0, 1)))
            source_line = source.search_for("The baseline circuit")[0]
            output_line = output.search_for("Die Schaltung")[0]
            assert abs(source_line.x0 - output_line.x0) < 6
            assert abs(source_line.y0 - output_line.y0) < 8
        print(f"BabelDOC source-to-mono formula position deltas in pt (x, y): {math_offsets}", flush=True)
        translated.save(work / "old-clean.pdf", garbage=4, deflate=True, clean=True)
        with pymupdf.open(work / "old-clean.pdf") as cleaned:
            assert len(cleaned) == len(translated)
            changed_renders = 0
            changed_text_or_position = 0
            for before, after in zip(translated, cleaned):
                assert before.rect == after.rect
                changed_renders += before.get_pixmap().samples != after.get_pixmap().samples
                changed_text_or_position += before.get_text("words") != after.get_text("words")
            print(f"Former clean=True step: {changed_renders} changed renders, "
                  f"{changed_text_or_position} changed text/position pages", flush=True)
    print("PDF: three same-size mono pages; aligned body text, unchanged chart raster, table and formula present; distinct bilingual dual output", flush=True)


def integration(args):
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    source = work / "sample.pdf"
    make_sample(source, args.font)
    pdf = source.read_bytes()
    invalid_pdf = b"This is a synthetic invalid document."
    provider = MockProvider()
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    endpoint = f"http://127.0.0.1:{provider.server_port}/v1"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    env = {
        **os.environ, "FASTREAD_PORT": str(port), "FASTREAD_DATA_DIR": str(work / "data"),
        "FASTREAD_ALLOW_PLAIN_FALLBACK": "0", "FASTREAD_ENABLE_BABELDOC": "1",
        "USERPROFILE" if os.name == "nt" else "HOME": str(args.home.resolve()),
    }
    env.pop("FASTREAD_DEEPSEEK_API_KEY", None)
    command = [str(args.backend.resolve())] if args.backend else [sys.executable, "-u", str(ROOT / "server.py")]
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=45, trust_env=False) as client, (work / "backend.log").open("wb") as log:
        backend = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            def ready():
                try:
                    return client.get("/health").is_success
                except httpx.TransportError:
                    return False

            wait_until(ready, f"Backend startup failed: {work / 'backend.log'}")
            assert "task_subscription_cancellation" in client.get("/api/meta").json()["capabilities"]
            uploads = work / "data" / "uploads"
            outputs = work / "data" / "outputs"

            def submit(model, language="de", data=pdf, config=None):
                return client.post("/api/tasks", headers={"X-API-Key": KEY},
                                   files={"file": ("fixture.pdf", data, "application/pdf")},
                                   data={"targetLang": language, "modelConfig": json.dumps(
                                       {"endpoint": endpoint, "model": model, **(config or {})})}).raise_for_status().json()

            def status(task):
                return client.get(f"/api/tasks/{task['id']}").raise_for_status().json()

            def cancel(task):
                return client.delete(f"/api/tasks/{task['id']}", headers={"X-FastRead-Cancel-Token": task["cancelToken"]}).raise_for_status().json()

            def finished(task):
                report = status(task)
                return report if report["status"] in ("completed", "failed", "cancelled") else None

            assert client.get("/api/tasks/missing").status_code == 404
            assert client.post("/api/tasks", files={"file": ("fixture.pdf", pdf)}).status_code == 400
            rejected = client.post("/api/providers/test", headers={"X-API-Key": KEY}, json={
                "modelConfig": {"endpoint": endpoint, "model": "provider-error"}
            })
            assert rejected.status_code == 502 and "synthetic provider rejection" in rejected.json()["detail"]

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                first, shared = list(pool.map(submit, ["hold-a", "hold-a"]))
            assert first["id"] == shared["id"] and first["cancelToken"] != shared["cancelToken"]
            second = submit("hold-b")
            assert second["id"] != first["id"]
            def both_workers_called():
                for task in (first, second):
                    report = status(task)
                    assert report["status"] not in ("failed", "cancelled"), report
                return provider.calls["hold-a"] and provider.calls["hold-b"]

            wait_until(both_workers_called,
                       "Workers did not reach local model. Inspect backend.log.", timeout=130)
            queued = submit("must-not-run")
            assert status(queued)["status"] == "queued"
            assert len(list(uploads.glob("*/input.pdf"))) == 3
            assert not list(uploads.glob("*.tmp"))
            assert cancel(queued)["cancellation"] == "stopped"
            assert not (uploads / queued["id"]).exists()
            assert cancel(first)["cancellation"] == "detached"
            assert status(shared)["status"] == "processing"
            assert client.delete(f"/api/tasks/{first['id']}").status_code == 409
            assert cancel(shared)["cancellation"] == "stopped"
            wait_until(lambda: "hold-a" in provider.disconnected, "Cancelled process did not close its provider socket.")
            assert status(second)["status"] == "processing"
            assert not (uploads / first["id"]).exists() and not (outputs / first["id"]).exists()
            assert client.get(f"/files/{first['id']}/mono_output.pdf").status_code == 404
            print("Tasks: concurrent dedup, independent subscribers, queued cancel, processing stop and worker isolation", flush=True)

            provider.gates["hold-b"].set()
            result = wait_until(lambda: finished(second), "Expected the uncancelled task to finish.", timeout=160)
            assert result["status"] == "completed", result
            repeat = submit("hold-b")
            assert repeat["id"] == second["id"] and "cancelToken" not in repeat
            assert not list(uploads.iterdir())
            mono = Path(result["monoOutputPath"])
            dual = Path(result["dualOutputPath"])
            assert mono.read_bytes() != dual.read_bytes()
            response = client.get(result["monoOutputUrl"], headers={"Range": "bytes=0-4"})
            assert response.status_code == 206 and response.content == b"%PDF-"
            assert client.head(result["monoOutputUrl"]).status_code == 200
            inspect_outputs(source, mono, dual, work)

            retry = submit("hold-a")
            different_language = submit("hold-b", "fr")
            different_config = submit("hold-b", config={"systemPrompt": "Another prompt"})
            assert len({second["id"], retry["id"], first["id"], different_language["id"], different_config["id"]}) == 5
            for task in (retry, different_language, different_config):
                assert cancel(task)["status"] == "cancelled"
            failed = submit("invalid", data=invalid_pdf)
            report = wait_until(lambda: finished(failed), "Invalid PDF did not reach terminal state.")
            assert report["status"] == "failed" and KEY not in report["error"], report
            assert not list(uploads.iterdir()) and set(outputs.iterdir()) == {mono.parent}
            assert client.get("/api/tasks").json()["total"] == 7
            assert not provider.calls["must-not-run"]
            assert client.get("/health").is_success
            print("API: repeat cache hit, model/config/language separation, error cleanup, Range and healthy backend", flush=True)
        finally:
            for gate in provider.gates.values():
                gate.set()
            if backend.poll() is None:
                try:
                    client.post("/shutdown", timeout=2)
                    backend.wait(timeout=10)
                except (httpx.HTTPError, subprocess.TimeoutExpired):
                    backend.terminate()
                    backend.wait(timeout=10)
            provider.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True, help="Test home with public BabelDOC 0.8.2 runtime assets.")
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--backend", type=Path)
    parser.add_argument("--font", default=str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "arial.ttf"))
    integration(parser.parse_args())
