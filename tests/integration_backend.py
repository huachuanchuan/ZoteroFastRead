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


def make_title_sample(path):
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=800)
        def text(x, y, line, size=10, font="helv"):
            if x is None:
                x = (600 - pymupdf.get_text_length(line, fontsize=size, fontname=font)) / 2
            page.insert_text((x, y), line, fontsize=size, fontname=font)
        text(None, 84, "A Study of Adaptive Review Schedules for Long-Term", 18, "hebo")
        text(None, 107, "Memory Retention", 18, "hebo")
        text(104, 131, "Alex Reed")
        text(87, 145, "Example University")
        text(81, 159, "alex@example.org")
        text(411, 131, "Robin Chen")
        text(398, 145, "Research Institute")
        text(395, 159, "robin@example.org")
        text(44, 201, "ABSTRACT", 11, "hebo")
        text(44, 222, "Repeated study can improve memory. We measured\nreview intervals and compared three schedules.\nThis experiment tracked recall over six weeks.")
        text(44, 300, "KEYWORDS", 11, "hebo")
        text(44, 319, "memory, recall, review")
        text(44, 360, "ACM Reference Format:", 10, "hebo")
        text(44, 378, "A. Reed and R. Chen. 2026. A Study of Adaptive\nReview Schedules. https://doi.org/10.0000/sample")
        text(44, 453, "1   INTRODUCTION", 11, "hebo")
        text(44, 476, "We first counted the number of reviews and\nmeasured the interval between")
        text(44, 562, "*Also with the Example Research Center.", 8)
        text(44, 616, "Permission to make digital or hard copies of this\narticle is provided for classroom use only.", 8)
        text(318, 200, "successive sessions. The results were consistent\nacross all three groups.")
        text(318, 278, "The next experiment used shorter intervals. We\nasked students to record their observations and\ncompared the results with their initial scores.")
        text(318, 370, "2   METHODS", 11, "hebo")
        text(318, 391, "We collected scores before and after the experiment.\nStudents had time to review their answers.")
        text(318, 468, "The first group repeated each test twice. The\nsecond group used an adaptive schedule.")
        text(318, 537, "We checked that each group had the same number\nof participants and the same learning materials.")
        text(None, 760, "4381", 9)
        doc.save(path)


def make_layout_sample(output):
    """Two columns, vector charts with live labels, a three-rule table and real raised/lowered glyphs."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=800)

        def text(x, y, value, size=10, font="helv"):
            page.insert_text((x, y), value, fontsize=size, fontname=font)

        text(54, 55, "Review schedules and memory retention", 20, "hebo")
        text(44, 103, "We compared the results of three review schedules.\nAll groups used the same set of words. The score\nfor each participant is defined below.")
        text(92, 168, "E", 13, "tiit")
        text(101, 171, "i", 8, "tiit")
        text(108, 168, "= (x", 13, "tiit")
        text(128, 171, "i", 8, "tiit")
        text(133, 168, "+ 1)", 13, "tiit")
        text(156, 162, "2", 8)
        text(264, 168, "(3)")
        text(44, 205, "We use")
        text(82, 205, "x", 10, "tiit")
        text(87, 208, "i", 7, "tiit")
        text(92, 205, "to denote the number of reviews.")
        text(44, 220, "The squared score is")
        text(142, 220, "y", 10, "tiit")
        text(147, 216, "2", 7)
        text(152, 220, "in our example.")
        text(73, 251, "Table 1: Samples of the dataset", 11, "hebo")
        for y in (267, 286, 341):
            page.draw_line((47, y), (282, y), width=.65)
        for n, cells in enumerate([("Word", "Interval", "Score", "Count"), ("solemn", "1,3,6", "0.8379", "7501"),
                                   ("dominate", "1,2,3", "0.6350", "7495"), ("nursery", "2,4,8", "0.4925", "7493")]):
            for x, cell in zip((51, 126, 184, 239), cells):
                text(x, 280 + n * 18, cell, 10, "hebo" if n == 0 else "helv")
        text(44, 377, "The table lists the scores for each word. The last\ncolumn reports the number of reviews.")
        text(44, 438, "2.1   Changes over time", 12, "hebo")
        text(44, 465, "We then examined changes over time. The first\nchart shows the distribution of review intervals.\nThe second chart summarizes retention.")
        for n, y in enumerate((104, 300)):
            page.draw_rect((364, y, 551, y + 123), color=None, fill=(.91, .94, .99))
            for j in range(5):
                text(336, y + 4 + 30 * j, str(2000 - 500 * j), 8)
                page.draw_line((364, y + 30*j), (551, y + 30*j), color=(1, 1, 1))
            for j in range(9):
                x = 370 + 20 * j
                text(x, y + 137, str(j + 1), 8)
                if not n:
                    page.draw_rect((x, y + 10 + (j - 4)**2 * 6, x + 16, y + 122), color=None, fill=(.25, .36, .89))
                else:
                    for k, color in enumerate(((.1, .6, .4), (.25, .36, .89))):
                        page.draw_line((x, y + 9 + 11*j + k*18), (x+20, y + 20 + 11*j + k*18), color=color, width=2)
            text(418, y + 151, "Review interval", 9)
            text(446, y + 168, "(a)" if not n else "(b)", 9)
        text(323, 500, "Figure 1: Distribution of intervals and recall.", 10, "hebo")
        text(323, 540, "Shorter intervals were more common. The model\npredicted a decline in the number of words recalled.")
        doc.save(output)


def check_layout(rows, example):
    import base64
    visuals = [r for r in rows if r.get("kind")]
    assert {r["kind"] for r in visuals} == {"figure", "formula", "table"}, rows[0].keys()
    table, = [r for r in visuals if r["kind"] == "table"]
    assert table["cells"][1] == ["solemn", "1,3,6", "0.8379", "7501"] and len(table["cells"]) == 4
    with pymupdf.open(example) as doc:
        for row in visuals:
            x, y, x1, y1 = row["rect"]
            box = pymupdf.Rect(x*600, y*800, x1*600, y1*800)
            if row["kind"] == "formula":
                assert "(3)" in doc[0].get_text(clip=box)
            if row["kind"] == "figure":
                assert "2000" in doc[0].get_text(clip=box)
            original = doc[0].get_pixmap(clip=box, matrix=pymupdf.Matrix(3, 3))
            assert pymupdf.Pixmap(base64.b64decode(row["png"])).samples == original.samples
    prose = " ".join(r["translation"] for r in rows if not r.get("kind"))
    assert "Figure 1:" in prose and "Table 1:" in prose
    assert not any(s in prose for s in ("2000", "1500", "Review interval", "solemn", "(3)")), prose
    inline = [r for r in rows if r.get("inline")]
    scripts = [m for r in inline for m in r["inline"]]
    assert scripts == [{"base": "x", "sub": "i"}, {"base": "y", "sup": "2"}], scripts
    assert all("[[FR0]]" in r["translation"] for r in inline)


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
        if prompt.startswith("Translate from "):
            text = "DE: " + prompt.split("\n\n", 1)[1]
        elif "## Here is the input:" in prompt:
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
    owner = None
    if os.name == "nt":
        owner = subprocess.Popen([sys.executable, "-I", "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
        command.extend(["--zotero-pid", str(owner.pid)])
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

            def submit(model, language="de", data=pdf, config=None, mode="translation"):
                return client.post("/api/tasks", headers={"X-API-Key": KEY},
                                   files={"file": ("fixture.pdf", data, "application/pdf")},
                                   data={"taskType": mode, "targetLang": language, "modelConfig": json.dumps(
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
            assert "paragraph_translation" in client.get("/api/meta").json()["capabilities"]
            with pymupdf.open(source) as mixed:
                scan = mixed[0].get_pixmap(dpi=160)
                page = mixed.new_page(width=600, height=780)
                page.insert_image(page.rect, pixmap=scan)
                page = mixed.new_page(width=600, height=800)
                for k in range(4):
                    for side, x, offset in [("L", 50, 0), ("R", 315, 7)]:
                        page.insert_text((x, 125 + k * 135 + offset),
                                         f"{side}2{k + 1} The first sentence introduces a\n"
                                         "measured observation in our test study.\n"
                                         "We compare different sets of data and\n"
                                         "record each change in the summary.", fontsize=12)
                scan = page.get_pixmap(dpi=180)
                page = mixed.new_page(width=600, height=800)
                page.insert_image(page.rect, pixmap=scan)
                content = mixed.tobytes()
            para = submit("paragraphs", data=content, mode="paragraph")
            assert submit("paragraphs", data=content, mode="paragraph")["id"] == para["id"]
            result = wait_until(lambda: finished(para), "OCR timed out")
            assert result["status"] == "completed" and not result["monoOutputUrl"], result
            rows = client.get(result["paragraphOutputUrl"]).raise_for_status().json()
            assert {row["page"] for row in rows} == {1, 2, 3, 4, 5, 6}
            assert all(row["ocr"] == (row["page"] in {4, 6}) for row in rows)
            assert all(row["translation"].startswith("DE: ") for row in rows if not row.get("kind"))
            assert any(row.get("kind") == "figure" and row["page"] == 1 for row in rows)
            for number in (5, 6):
                boxes = [row["rect"] for row in rows if row["page"] == number]
                assert sum(box[2] < 0.5 for box in boxes) == 4, boxes
                assert sum(box[0] > 0.5 for box in boxes) == 4, boxes
            assert all(0 <= a < c <= 1 and 0 <= b < d <= 1 for a, b, c, d in (r["rect"] for r in rows))
            assert any("baseline circuit" in row["source"] and row["ocr"] for row in rows)
            assert submit("paragraphs", data=content, mode="paragraph")["id"] == para["id"]
            other = submit("paragraphs", data=content)
            assert other["id"] != para["id"]
            assert cancel(other)["status"] == "cancelled"
            example = source.parent / "layout.pdf"
            make_layout_sample(example)
            structured = submit("layout-check", data=example.read_bytes(), mode="paragraph")
            result = wait_until(lambda: finished(structured), "Layout extraction timed out")
            assert result["status"] == "completed", result
            layout = client.get(result["paragraphOutputUrl"]).raise_for_status().json()
            check_layout(layout, example)
            title_file = work / "title.pdf"
            make_title_sample(title_file)
            title_task = submit("title-check", data=title_file.read_bytes(), mode="paragraph")
            result = wait_until(lambda: finished(title_task), "Title extraction timed out")
            title_rows = client.get(result["paragraphOutputUrl"]).raise_for_status().json()
            assert title_rows[0]["translation"] == "DE: A Study of Adaptive Review Schedules for Long-Term Memory Retention"
            assert title_rows[0]["rect"][3] > .14 and "Alex Reed" in title_rows[1]["source"]
            print("Title: two centered lines translated together, original bounds include both lines")
            print("Layout: table grid, inline scripts, original numbered equation and vector plots passed")
            assert not list(uploads.iterdir())
            print("Paragraph translation: native text, real scan OCR, coordinates, duplicate and mode separation passed")
            assert not provider.calls["must-not-run"]
            assert client.get("/health").is_success
            print("API: repeat cache hit, model/config/language separation, error cleanup, Range and healthy backend", flush=True)
            if owner:
                assert backend.poll() is None
                owner.communicate(timeout=10)
                assert backend.wait(timeout=20) == 0
                print("Windows: backend exited when its host closed without a shutdown request", flush=True)
        finally:
            if owner and owner.poll() is None:
                owner.communicate(timeout=10)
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
