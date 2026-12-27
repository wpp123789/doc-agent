"""Offline tests for the public version: settings, shared secret, limits and uploads."""

import asyncio
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from ag_ui.core import RunFinishedEvent, RunStartedEvent
from ag_ui_adk import ADKAgent
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pypdf import PdfWriter

import backend_guard
import usage_limit
import verification
from settings import REQUIRED_IN_PRODUCTION, SettingsError, load_settings

SECRET = "s" * 32
ENV = {name: "x" * 32 for name in REQUIRED_IN_PRODUCTION} | {
    "APP_ENV": "production", "BACKEND_SHARED_SECRET": SECRET,
    "SUPABASE_URL": "https://db.example", "ENABLE_UPLOAD": "", "FRONTEND_ORIGIN": "",
    "DAILY_LIMIT_TOTAL": "", "DAILY_LIMIT_PER_VISITOR": "", "MAX_CONCURRENT_QUESTIONS": "",
    "MAX_QUESTION_CHARS": "",
}
with patch.dict(os.environ, ENV):  # agent.py reads the settings when it is imported
    import agent

AUTH = {"Authorization": f"Bearer {SECRET}"}


def body(*questions, **extra):
    messages = [{"id": str(i), "role": "user", "content": q} for i, q in enumerate(questions)]
    return {"threadId": "t", "runId": "r", "state": {}, "messages": messages, "tools": [],
            "context": [], "forwardedProps": {}} | extra


class SettingsTest(unittest.TestCase):
    def test_production_defaults(self):
        s = load_settings(ENV)
        self.assertFalse(s.enable_upload)
        self.assertEqual(s.allowed_origins, [])  # no localhost
        self.assertEqual(
            (s.daily_limit_total, s.daily_limit_per_visitor, s.max_concurrent,
             s.max_question_chars), (30, 10, 2, 500))
        self.assertNotIn(SECRET, repr(s))

    def test_production_needs_every_secret(self):
        for name in REQUIRED_IN_PRODUCTION:
            with self.subTest(name), self.assertRaisesRegex(SettingsError, name):
                load_settings(ENV | {name: " "})
        with self.assertRaisesRegex(SettingsError, "32 characters"):
            load_settings(ENV | {"BACKEND_SHARED_SECRET": "short"})

    def test_wrong_values(self):
        for name, value in [("APP_ENV", "prod"), ("DAILY_LIMIT_TOTAL", "-1"),
                            ("DAILY_LIMIT_PER_VISITOR", "ten"), ("MAX_CONCURRENT_QUESTIONS", "0")]:
            with self.subTest(name), self.assertRaisesRegex(SettingsError, name):
                load_settings(ENV | {name: value})

    def test_development_needs_nothing(self):
        s = load_settings({})
        self.assertFalse(s.production)
        self.assertEqual(s.allowed_origins, ["http://localhost:3000"])


class AppTest(unittest.TestCase):
    """The real app from agent.py in production mode, with a fake agent run and a fake counter."""

    def setUp(self):
        self.client = TestClient(agent.app)
        self.runs = runs = []

        async def fake_run(self, input, **kwargs):
            runs.append(input)
            yield RunStartedEvent(thread_id=input.thread_id, run_id=input.run_id)
            yield RunFinishedEvent(thread_id=input.thread_id, run_id=input.run_id)

        self.count = AsyncMock(return_value="ok")
        for p in (patch.object(ADKAgent, "run", fake_run),
                  patch.object(usage_limit, "count_question", self.count)):
            p.start()
            self.addCleanup(p.stop)

    def ask(self, *questions, ip="203.0.113.7", **extra):
        response = self.client.post(
            "/ag-ui", json=body(*questions, **extra), headers=AUTH | {"X-Visitor-IP": ip})
        self.assertEqual(response.status_code, 200)
        events = [json.loads(line[6:]) for line in response.text.splitlines()
                  if line.startswith("data: ")]
        self.assertEqual((events[0]["type"], events[-1]["type"]), ("RUN_STARTED", "RUN_FINISHED"))
        return "".join(e.get("delta", "") for e in events)

    def test_secret(self):
        for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer "},
                        {"Authorization": SECRET}):
            response = self.client.post("/ag-ui", json=body("Hi"), headers=headers)
            self.assertEqual(response.status_code, 401)
        for path in ("/ag-ui/capabilities", "/openapi.json", "/docs"):
            self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.post("/agents/state", json={"threadId": "t"}).status_code, 401)
        self.assertEqual(self.runs, [])

    def test_health_is_open(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_upload_is_off(self):
        response = self.client.post("/upload", files={"file": ("a.pdf", b"%PDF")})
        self.assertEqual(response.status_code, 403)

    def test_large_body(self):
        big = b"x" * (backend_guard.MAX_BODY_BYTES + 1)
        for content in (big, iter([big])):  # with a content-length, and chunked without one
            response = self.client.post("/ag-ui", content=content, headers=AUTH)
            self.assertEqual(response.status_code, 413)

    def test_question_runs(self):
        self.assertEqual(self.ask("Hi"), "")
        self.assertEqual(len(self.runs), 1)
        self.count.assert_awaited_once()

    def test_only_the_last_question_is_passed_on(self):
        self.ask("x" * 5000, "Hi", state={"a": 1}, context=[{"description": "d", "value": "v"}],
                 tools=[{"name": "t", "description": "d", "parameters": {}}])
        run = self.runs[0]
        self.assertEqual([m.content for m in run.messages], ["Hi"])
        self.assertEqual((run.state, run.tools, run.context), ({}, [], []))

    def test_question_length(self):
        self.ask("x" * 500)
        self.assertIn("501 characters. The limit is 500", self.ask("x" * 501))
        self.assertEqual(len(self.runs), 1)
        self.assertEqual(self.count.await_count, 1)

    def test_no_plain_question(self):
        image = [{"type": "image", "source": {"type": "url", "value": "https://a.example/i.png"}}]
        self.assertIn("plain text", self.ask(" "))
        self.assertIn("plain text", self.ask(image))
        self.assertIn("plain text", self.ask())
        self.assertEqual(self.runs, [])

    def test_daily_limits(self):
        self.count.return_value = "visitor_limit"
        self.assertIn("limit of 10 questions per day", self.ask("Hi"))
        self.count.return_value = "total_limit"
        self.assertIn("limit of 30 questions for today", self.ask("Hi"))
        self.assertEqual(self.runs, [])

    def test_counter_fails(self):
        for error in (httpx.ConnectError("down"), ValueError("unexpected")):
            self.count.side_effect = error
            with self.assertLogs("usage_limit", "ERROR") as logs:
                self.assertIn("can't check its usage limit", self.ask("Hi"))
            self.assertNotIn("203.0.113.7", str(logs.output))
        self.assertEqual(self.runs, [])
        self.assertEqual(agent.ag_ui_agent._running, 0)

    def test_visitor_comes_from_the_header(self):
        self.ask("Hi", state={"x-visitor-ip": "198.51.100.1"})
        visitor = self.count.await_args.args[0]
        self.assertEqual(visitor, usage_limit.hash_visitor("203.0.113.7", ENV["VISITOR_HASH_SALT"]))
        # Without a header, the value from the browser must not be used either.
        with self.assertLogs("usage_limit", "ERROR"):
            self.assertIn("can't check", self.ask("Hi", ip="", state={"x-visitor-ip": "1.2.3.4"}))

    def test_simultaneous_questions(self):
        async def check():
            release = asyncio.Event()

            async def slow_run(self, input, **kwargs):
                await release.wait()
                yield RunFinishedEvent(thread_id=input.thread_id, run_id=input.run_id)

            transport = httpx.ASGITransport(app=agent.app)
            with patch.object(ADKAgent, "run", slow_run):
                async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                    def ask():
                        headers = AUTH | {"X-Visitor-IP": "203.0.113.7"}
                        return client.post("/ag-ui", json=body("Hi"), headers=headers)

                    first = [asyncio.create_task(ask()) for _ in range(2)]
                    while agent.ag_ui_agent._running < 2:
                        await asyncio.sleep(0.01)
                    self.assertIn("other questions right now", (await ask()).text)
                    self.assertEqual(self.count.await_count, 2)  # "busy" isn't counted
                    release.set()
                    await asyncio.gather(*first)
                    self.assertNotIn("other questions right now", (await ask()).text)

        asyncio.run(check())
        self.assertEqual(agent.ag_ui_agent._running, 0)


class CounterTest(unittest.TestCase):
    def count(self, response):
        requests = []

        def handler(request):
            requests.append(request)
            return response

        real = httpx.AsyncClient
        with patch.dict(os.environ, ENV), patch.object(
            httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
        ):
            result = asyncio.run(usage_limit.count_question("hash", load_settings(ENV)))
        return result, requests[0]

    def test_request(self):
        result, request = self.count(httpx.Response(200, json="total_limit"))
        self.assertEqual(result, "total_limit")
        self.assertEqual(str(request.url), "https://db.example/rest/v1/rpc/count_question")
        self.assertEqual(json.loads(request.content), {
            "p_visitor": "hash", "p_limit_total": 30, "p_limit_per_visitor": 10})

    def test_anything_else_is_an_error(self):
        for response in (httpx.Response(500), httpx.Response(404), httpx.Response(200, json=None),
                         httpx.Response(200, text="<html>")):
            with self.assertRaises(Exception):
                self.count(response)


class HashTest(unittest.TestCase):
    def test_hash(self):
        def h(ip, salt="salt"):
            return usage_limit.hash_visitor(ip, salt)

        self.assertRegex(h("203.0.113.7"), "^[0-9a-f]{64}$")
        self.assertNotEqual(h("203.0.113.7"), h("203.0.113.8"))
        self.assertNotEqual(h("203.0.113.7"), h("203.0.113.7", "other salt"))
        self.assertEqual(h("203.0.113.7"), h("::ffff:203.0.113.7"))
        self.assertEqual(h("2001:db8:1:2::1"), h("2001:db8:1:2:ffff::9"))  # the same /64
        self.assertNotEqual(h("2001:db8:1:2::1"), h("2001:db8:1:3::1"))
        for ip in ("", "unknown", "1.2.3.4, 5.6.7.8"):
            with self.assertRaises(ValueError):
                h(ip)


class UploadTest(unittest.TestCase):
    """The upload endpoint when it is on, as in local development."""

    def setUp(self):
        app = FastAPI()
        app.post("/upload")(agent.upload)
        app.add_middleware(backend_guard.BackendGuard, secret=SECRET)
        self.client = TestClient(app)

    def upload(self, content, name="a.pdf"):
        return self.client.post("/upload", files={"file": (name, content)})

    @staticmethod
    def pdf(pages):
        writer, out = PdfWriter(), io.BytesIO()
        for _ in range(pages):
            writer.add_blank_page(100, 100)
        writer.write(out)
        return out.getvalue()

    def test_works_without_the_secret(self):
        with patch.object(agent.rag, "ingest_pdf", return_value=3):
            self.assertEqual(self.upload(b"%PDF").json(), {"filename": "a.pdf", "chunks": 3})

    def test_size(self):
        limit = backend_guard.MAX_UPLOAD_BYTES
        with patch.object(agent.rag, "ingest_pdf", return_value=1):
            self.assertEqual(self.upload(b"x" * limit).status_code, 200)
            self.assertEqual(self.upload(b"x" * (limit + 1)).status_code, 413)
            self.assertEqual(self.upload(b"x" * (limit + 200_000)).status_code, 413)

    def test_pages(self):
        response = self.upload(self.pdf(51))
        self.assertEqual(response.status_code, 400)
        self.assertIn("51 pages. The limit is 50", response.json()["detail"])
        # 50 pages pass this check, and fail on the next one: these pages are blank.
        self.assertIn("No text found", self.upload(self.pdf(50)).json()["detail"])


class LogTest(unittest.TestCase):
    def test_no_log_in_production(self):
        result = verification.Result("verified", "answer")
        with patch.dict(os.environ, {"APP_ENV": "production"}), patch.object(
            verification, "LOG_FILE"
        ) as log_file:
            verification._log("question", "draft", [], [], result, 1.0)
        log_file.open.assert_not_called()


if __name__ == "__main__":
    unittest.main()
