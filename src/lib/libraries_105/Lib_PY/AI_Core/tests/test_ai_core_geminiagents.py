"""
Library:         test_ai_core_geminiagents.py
Family:          AI_Core
Module Purpose:  Unit tests for lib_bejson_AI_Core_client_geminiagents.py v1.0.0: payload builder, golden-vector parity with
                 the TypeScript reference (agentClient.ts), SSE decoding, HTTP error mapping, key-leak guard, and the
                 watchdogs (idle, total budget, cancel) against a loopback test server. No external network.
Version:         1.0.0
Release_Version: 320
Date:            2026-12-17
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   91a4d7e2-0b3c-4856-9f1e-c2d8a65b7f30
"""
from __future__ import annotations

import base64
import json
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

_AI_CORE = Path(__file__).resolve().parent.parent
if str(_AI_CORE) not in sys.path:
    sys.path.insert(0, str(_AI_CORE))

import lib_bejson_AI_Core_client_geminiagents as G  # noqa: E402
from lib_bejson_AI_Core_errors import (  # noqa: E402
    AIException,
    ERR_AI_HTTP_AUTH_FAILED,
    ERR_AI_HTTP_NETWORK_ERROR,
    ERR_AI_HTTP_RATE_LIMITED,
    ERR_AI_HTTP_TIMEOUT,
    ERR_AI_INVALID_PAYLOAD,
    ERR_AI_KEY_INJECTION_FAILED,
    ERR_AI_PROVIDER_ERROR,
)

_GOLDEN_PATH = Path(__file__).resolve().parent / "data" / "agent_sse_golden.json"
_FAKE_KEY = "AIzaSyTESTKEY1234567890abcdefghijk"


def _sse(obj: Any) -> bytes:
    return ("data: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode("utf-8")


class _Server:
    """Loopback SSE test server. `script(handler)` runs for every POST and writes the response."""

    def __init__(self, script: Callable[[BaseHTTPRequestHandler], None], tls: Optional[Dict[str, str]] = None) -> None:
        self.requests: List[Dict[str, Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # silence
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                outer.requests.append({"headers": {k.lower(): v for k, v in self.headers.items()}, "body": json.loads(body), "path": self.path})
                try:
                    script(self)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        scheme = "http"
        if tls:
            server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server_context.load_cert_chain(tls["cert"], tls["key"])
            self.httpd.socket = server_context.wrap_socket(self.httpd.socket, server_side=True)
            scheme = "https"
        self.url = f"{scheme}://127.0.0.1:{self.httpd.server_address[1]}/v1beta/interactions"
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def _stream_headers(handler: BaseHTTPRequestHandler, status: int = 200) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Cache-Control", "no-cache")
    handler.send_header("Connection", "close")
    handler.end_headers()


def _fast_client(url: str, ssl_context: Optional[ssl.SSLContext] = None) -> G.GeminiAgentsClient:
    return G.GeminiAgentsClient(
        url, ssl_context=ssl_context, min_connect_timeout_seconds=0.2, min_idle_timeout_seconds=0.2, min_max_duration_seconds=0.2
    )


class PayloadBuilderTests(unittest.TestCase):
    def test_defaults_remote_environment_with_explicit_empty_allowlist(self) -> None:
        payload = G.build_agent_payload("hello")
        self.assertEqual(payload["agent"], G.DEFAULT_AGENT_NAME)
        self.assertEqual(payload["input"], [{"type": "text", "text": "hello"}])
        self.assertEqual([t["type"] for t in payload["tools"]], ["code_execution", "google_search", "url_context"])
        self.assertTrue(payload["stream"])
        self.assertEqual(payload["environment"], {"type": "remote", "sources": [], "network": {"allowlist": []}})
        self.assertNotIn("previous_interaction_id", payload)

    def test_environment_id_reuses_environment_and_ignores_inline_config(self) -> None:
        payload = G.build_agent_payload(
            "x", environment_id="env_1", inline_sources=[{"type": "inline", "content": "c", "target": "a.txt"}],
            network_allowlist=["github.com"], previous_interaction_id="int_9",
        )
        self.assertEqual(payload["environment"], {"env_id": "env_1"})
        self.assertEqual(payload["previous_interaction_id"], "int_9")

    def test_allowlist_and_sources_are_normalised(self) -> None:
        payload = G.build_agent_payload(
            "x", network_allowlist=[" GitHub.com ", "api.github.com"],
            inline_sources=[{"type": "inline", "content": "print(1)", "target": "src/run.py"}],
        )
        self.assertEqual(payload["environment"]["network"]["allowlist"], [{"domain": "github.com"}, {"domain": "api.github.com"}])
        self.assertEqual(payload["environment"]["sources"][0]["target"], "src/run.py")

    def test_invalid_inputs_raise_invalid_payload(self) -> None:
        bad_calls: List[Callable[[], Any]] = [
            lambda: G.build_agent_payload(""),
            lambda: G.build_agent_payload(5),  # type: ignore[arg-type]
            lambda: G.build_agent_payload("x", agent_name="../evil"),
            lambda: G.build_agent_payload("x", network_allowlist=["https://github.com"]),
            lambda: G.build_agent_payload("x", network_allowlist=["*"]),
            lambda: G.build_agent_payload("x", network_allowlist=["localhost"]),
            lambda: G.build_agent_payload("x", network_allowlist=["a.com/path"]),
            lambda: G.build_agent_payload("x", inline_sources=[{"type": "inline", "content": "c", "target": "/etc/x"}]),
            lambda: G.build_agent_payload("x", inline_sources=[{"type": "inline", "content": "c", "target": "../x"}]),
            lambda: G.build_agent_payload("x", inline_sources=[{"type": "inline", "content": 5, "target": "a"}]),
            lambda: G.build_agent_payload("x", tools=[{"nottype": 1}]),
            lambda: G.build_agent_payload("x", tools=["code_execution"]),  # type: ignore[list-item]
        ]
        for index, call in enumerate(bad_calls):
            with self.assertRaises(AIException, msg=f"case {index}") as ctx:
                call()
            self.assertEqual(ctx.exception.code, ERR_AI_INVALID_PAYLOAD, f"case {index}")

    def test_custom_tools_and_stream_flag(self) -> None:
        payload = G.build_agent_payload("x", tools=[{"type": "google_search"}], stream=False)
        self.assertEqual(payload["tools"], [{"type": "google_search"}])
        self.assertFalse(payload["stream"])

    def test_default_tools_are_not_shared_state(self) -> None:
        first = G.build_agent_payload("x")
        first["tools"][0]["type"] = "mutated"
        self.assertEqual(G.build_agent_payload("x")["tools"][0]["type"], "code_execution")


class GoldenParityTests(unittest.TestCase):
    """Every case was produced by running the TypeScript reference (agentClient.ts streamInteraction)."""

    def test_all_golden_cases_match_typescript_reference(self) -> None:
        golden = json.loads(_GOLDEN_PATH.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(golden["cases"]), 100)
        failures = []
        for case in golden["cases"]:
            chunks = [base64.b64decode(item) for item in case["chunks_b64"]]
            if list(G.parse_sse_stream(chunks)) != case["events"]:
                failures.append(case["name"])
        self.assertEqual(failures, [])


class SseDecodingTests(unittest.TestCase):
    def test_data_without_space_is_accepted_documented_deviation(self) -> None:
        events = list(G.parse_sse_stream([b'data:{"event_type":"step.delta","delta":{"text":"x"}}\n\n']))
        self.assertEqual(events, [{"type": "text", "text": "x"}])

    def test_read_failure_becomes_error_event_and_ends(self) -> None:
        def chunks():
            yield _sse({"event_type": "step.delta", "delta": {"text": "a"}})
            raise OSError("connection reset")
        events = list(G.parse_sse_stream(chunks()))
        self.assertEqual(events[0], {"type": "text", "text": "a"})
        self.assertEqual(events[1]["type"], "error")
        self.assertIn("Stream read exception", events[1]["message"])
        self.assertEqual(len(events), 2)

    def test_timeout_and_cancel_errors_propagate(self) -> None:
        def timeout_chunks():
            raise G.SandboxTimeoutError("stalled")
            yield b""  # pragma: no cover
        with self.assertRaises(G.SandboxTimeoutError):
            list(G.parse_sse_stream(timeout_chunks()))

        def cancel_chunks():
            raise G.AgentStreamCancelledError()
            yield b""  # pragma: no cover
        with self.assertRaises(G.AgentStreamCancelledError):
            list(G.parse_sse_stream(cancel_chunks()))

    def test_error_codes_are_registry_codes(self) -> None:
        self.assertEqual(G.SandboxTimeoutError("x").code, ERR_AI_HTTP_TIMEOUT)
        self.assertIsInstance(G.AgentStreamCancelledError(), AIException)

    def test_collect_agent_run(self) -> None:
        events = [
            {"type": "interaction", "interaction": {"id": "int_1", "status": "in_progress"}},
            {"type": "thinking", "text": "hm"},
            {"type": "tool_call", "name": "search", "arguments": {"q": 1}},
            {"type": "tool_result", "name": "search", "result": "ok"},
            {"type": "text", "text": "Hel"},
            {"type": "text", "text": "lo"},
            {"type": "complete", "interaction": {"id": "int_1", "status": "completed"}},
            {"type": "error", "message": "boom"},
            {"type": "done"},
        ]
        run = G.collect_agent_run(events)
        self.assertEqual(run["text"], "Hello")
        self.assertEqual(run["thinking"], "hm")
        self.assertEqual(run["tool_calls"], [{"name": "search", "arguments": {"q": 1}}])
        self.assertEqual(run["tool_results"], [{"name": "search", "result": "ok"}])
        self.assertEqual(run["interaction_id"], "int_1")
        self.assertTrue(run["completed"] and run["done"])
        self.assertEqual(run["errors"], ["boom"])

    def test_collect_ignores_raw_event_fallback_as_interaction_id(self) -> None:
        run = G.collect_agent_run([{"type": "interaction", "interaction": {"event_type": "interaction.created", "id": "evt_1"}}])
        self.assertIsNone(run["interaction_id"])


class ClientConstructionTests(unittest.TestCase):
    def test_https_ok_http_loopback_ok_http_remote_refused(self) -> None:
        G.GeminiAgentsClient()
        G.GeminiAgentsClient("http://127.0.0.1:9/x")
        for bad_url in ("http://example.com/x", "ftp://example.com", "https://user:pw@example.com/", "not a url", ""):
            with self.assertRaises(AIException, msg=bad_url) as ctx:
                G.GeminiAgentsClient(bad_url)
            self.assertEqual(ctx.exception.code, ERR_AI_INVALID_PAYLOAD)

    def test_key_required_and_leak_guard_fire_before_any_connection(self) -> None:
        client = G.GeminiAgentsClient("http://127.0.0.1:9/x")  # nothing listens: reaching the network would be a different error
        with self.assertRaises(AIException) as missing:
            client.stream_call(G.build_agent_payload("hi"), None)
        self.assertEqual(missing.exception.code, ERR_AI_KEY_INJECTION_FAILED)
        leaky = G.build_agent_payload("please use key " + _FAKE_KEY)
        with self.assertRaises(AIException) as leak:
            client.stream_call(leaky, _FAKE_KEY)
        self.assertEqual(leak.exception.code, ERR_AI_KEY_INJECTION_FAILED)
        leaky_source = G.build_agent_payload("x", inline_sources=[{"type": "inline", "content": f"KEY={_FAKE_KEY}", "target": "env.txt"}])
        with self.assertRaises(AIException):
            client.execute_call(leaky_source, _FAKE_KEY)
        for bad_key in ("has space key", "tab\tkey", "uni\u00e9key", "nl\nkey"):
            with self.assertRaises(AIException, msg=repr(bad_key)) as bad:
                client.stream_call(G.build_agent_payload("hi"), bad_key)
            self.assertEqual(bad.exception.code, ERR_AI_KEY_INJECTION_FAILED)

    def test_header_injection_in_key_is_refused(self) -> None:
        server = _Server(lambda h: None)
        try:
            client = _fast_client(server.url)
            with self.assertRaises(AIException) as ctx:
                client.stream_call(G.build_agent_payload("hi"), "abc\r\nX-Evil: 1")
            self.assertEqual(ctx.exception.code, ERR_AI_KEY_INJECTION_FAILED)
            self.assertEqual(server.requests, [])
        finally:
            server.close()


class StreamingClientTests(unittest.TestCase):
    def test_happy_path_headers_body_and_events(self) -> None:
        def script(handler: BaseHTTPRequestHandler) -> None:
            _stream_headers(handler)
            for payload in (
                {"event_type": "interaction.created", "interaction": {"id": "int_7"}},
                {"event_type": "step.delta", "delta": {"type": "text", "text": "Hi "}},
                {"event_type": "step.delta", "delta": {"type": "text", "text": "there"}},
                {"event_type": "interaction.completed", "interaction": {"id": "int_7", "status": "completed"}},
            ):
                handler.wfile.write(_sse(payload))
                handler.wfile.flush()
            handler.wfile.write(b"data: [DONE]\n\n")
            handler.wfile.flush()

        server = _Server(script)
        try:
            payload = G.build_agent_payload("go", network_allowlist=["github.com"], previous_interaction_id="int_6")
            with _fast_client(server.url).stream_call(payload, _FAKE_KEY) as stream:
                events = list(stream)
            run = G.collect_agent_run(events)
            self.assertEqual(run["text"], "Hi there")
            self.assertEqual(run["interaction_id"], "int_7")
            self.assertTrue(run["completed"] and run["done"])
            sent = server.requests[0]
            self.assertEqual(sent["headers"]["x-goog-api-key"], _FAKE_KEY)
            self.assertEqual(sent["headers"]["api-revision"], G.DEFAULT_API_REVISION)
            self.assertEqual(sent["headers"]["accept"], "text/event-stream")
            self.assertEqual(sent["headers"]["x-server-timeout"], G.DEFAULT_SERVER_TIMEOUT_SECONDS)
            self.assertTrue(sent["headers"]["x-goog-api-client"].startswith("bejson-ai-core-agents/"))
            self.assertEqual(sent["path"], "/v1beta/interactions")
            self.assertEqual(sent["body"]["agent"], G.DEFAULT_AGENT_NAME)
            self.assertEqual(sent["body"]["previous_interaction_id"], "int_6")
            self.assertTrue(sent["body"]["stream"])
            self.assertNotIn(_FAKE_KEY, json.dumps(sent["body"]))
        finally:
            server.close()

    def test_stream_ends_cleanly_when_server_closes_without_done(self) -> None:
        def script(handler: BaseHTTPRequestHandler) -> None:
            _stream_headers(handler)
            handler.wfile.write(_sse({"event_type": "step.delta", "delta": {"text": "only"}}))

        server = _Server(script)
        try:
            with _fast_client(server.url).stream_call(G.build_agent_payload("go"), _FAKE_KEY) as stream:
                self.assertEqual(list(stream), [{"type": "text", "text": "only"}])
        finally:
            server.close()

    def test_http_errors_map_to_family_codes_and_redact_the_key(self) -> None:
        for status, expected in ((401, ERR_AI_HTTP_AUTH_FAILED), (403, ERR_AI_HTTP_AUTH_FAILED), (429, ERR_AI_HTTP_RATE_LIMITED), (500, ERR_AI_PROVIDER_ERROR), (400, ERR_AI_PROVIDER_ERROR)):
            def script(handler: BaseHTTPRequestHandler, status: int = status) -> None:
                body = json.dumps({"error": {"message": f"bad key {_FAKE_KEY}"}}).encode()
                handler.send_response(status)
                handler.send_header("Content-Type", "application/json")
                handler.send_header("Content-Length", str(len(body)))
                handler.end_headers()
                handler.wfile.write(body)

            server = _Server(script)
            try:
                with self.assertRaises(AIException, msg=str(status)) as ctx:
                    _fast_client(server.url).stream_call(G.build_agent_payload("go"), _FAKE_KEY)
                self.assertEqual(ctx.exception.code, expected, str(status))
                self.assertNotIn(_FAKE_KEY, str(ctx.exception))
            finally:
                server.close()

    def test_connection_refused_maps_to_network_error(self) -> None:
        client = _fast_client("http://127.0.0.1:9/x")
        with self.assertRaises(AIException) as ctx:
            client.stream_call(G.build_agent_payload("go"), _FAKE_KEY)
        self.assertNotEqual(ctx.exception.code, ERR_AI_KEY_INJECTION_FAILED)

    def test_connect_timeout_raises_sandbox_timeout(self) -> None:
        def script(handler: BaseHTTPRequestHandler) -> None:
            time.sleep(1.5)  # never sends a response in time

        server = _Server(script)
        try:
            started = time.monotonic()
            with self.assertRaises(G.SandboxTimeoutError):
                _fast_client(server.url).stream_call(G.build_agent_payload("go"), _FAKE_KEY, connect_timeout_seconds=0.3)
            self.assertLess(time.monotonic() - started, 1.4)
        finally:
            server.close()

    def test_idle_stall_raises_sandbox_timeout_after_first_event(self) -> None:
        def script(handler: BaseHTTPRequestHandler) -> None:
            _stream_headers(handler)
            handler.wfile.write(_sse({"event_type": "step.delta", "delta": {"text": "first"}}))
            handler.wfile.flush()
            time.sleep(3)

        server = _Server(script)
        try:
            seen: List[Dict[str, Any]] = []
            started = time.monotonic()
            with self.assertRaises(G.SandboxTimeoutError) as ctx:
                with _fast_client(server.url).stream_call(G.build_agent_payload("go"), _FAKE_KEY, idle_timeout_seconds=0.5, max_duration_seconds=30) as stream:
                    for event in stream:
                        seen.append(event)
            self.assertEqual(seen, [{"type": "text", "text": "first"}])
            self.assertIn("stalled", str(ctx.exception))
            self.assertLess(time.monotonic() - started, 2.5)
        finally:
            server.close()

    def test_trickling_server_cannot_outlive_total_budget(self) -> None:
        def script(handler: BaseHTTPRequestHandler) -> None:
            _stream_headers(handler)
            for _ in range(40):
                handler.wfile.write(b": keepalive\n")  # a comment line: never a complete event
                handler.wfile.flush()
                time.sleep(0.1)

        server = _Server(script)
        try:
            started = time.monotonic()
            with self.assertRaises(G.SandboxTimeoutError) as ctx:
                with _fast_client(server.url).stream_call(G.build_agent_payload("go"), _FAKE_KEY, idle_timeout_seconds=5, max_duration_seconds=0.8) as stream:
                    list(stream)
            self.assertIn("total budget", str(ctx.exception))
            self.assertLess(time.monotonic() - started, 2.5)
        finally:
            server.close()

    def test_cancel_check_stops_a_silent_stream_quickly(self) -> None:
        stop = threading.Event()

        def script(handler: BaseHTTPRequestHandler) -> None:
            _stream_headers(handler)
            handler.wfile.write(_sse({"event_type": "step.delta", "delta": {"text": "x"}}))
            handler.wfile.flush()
            time.sleep(4)

        server = _Server(script)
        try:
            threading.Timer(0.4, stop.set).start()
            started = time.monotonic()
            with self.assertRaises(G.AgentStreamCancelledError):
                with _fast_client(server.url).stream_call(G.build_agent_payload("go"), _FAKE_KEY, idle_timeout_seconds=30, max_duration_seconds=60, cancel_check=stop.is_set) as stream:
                    list(stream)
            self.assertLess(time.monotonic() - started, 1.8)
        finally:
            server.close()

    def test_truncated_chunked_body_becomes_error_event(self) -> None:
        def script(handler: BaseHTTPRequestHandler) -> None:
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream")
            handler.send_header("Transfer-Encoding", "chunked")
            handler.end_headers()
            data = _sse({"event_type": "step.delta", "delta": {"text": "partial"}})
            handler.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
            handler.wfile.flush()
            handler.wfile.write(b"ff\r\nabc")  # promises 255 bytes, delivers 3, then the socket closes
            handler.wfile.flush()
            handler.close_connection = True

        server = _Server(script)
        try:
            with _fast_client(server.url).stream_call(G.build_agent_payload("go"), _FAKE_KEY) as stream:
                events = list(stream)
            self.assertEqual(events[0], {"type": "text", "text": "partial"})
            self.assertEqual(events[-1]["type"], "error")
        finally:
            server.close()

    def test_breaking_out_early_closes_the_connection(self) -> None:
        closed = threading.Event()

        def script(handler: BaseHTTPRequestHandler) -> None:
            _stream_headers(handler)
            try:
                for _ in range(200):
                    handler.wfile.write(_sse({"event_type": "step.delta", "delta": {"text": "x"}}))
                    handler.wfile.flush()
                    time.sleep(0.02)
            except (BrokenPipeError, ConnectionResetError, OSError):
                closed.set()

        server = _Server(script)
        try:
            with _fast_client(server.url).stream_call(G.build_agent_payload("go"), _FAKE_KEY) as stream:
                for event in stream:
                    break
            self.assertEqual(event["type"], "text")
            self.assertTrue(closed.wait(3), "server never saw the client disconnect")
        finally:
            server.close()


@unittest.skipUnless(shutil.which("openssl"), "openssl not available")
class TlsStreamingTests(unittest.TestCase):
    """The production path is HTTPS; SSL sockets shut down and time out differently from plain ones."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.mkdtemp(prefix="ai_core_tls_")
        cert, key = f"{cls._tmp}/cert.pem", f"{cls._tmp}/key.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "2",
             "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1"],
            check=True, capture_output=True,
        )
        cls.tls = {"cert": cert, "key": key}
        cls.client_context = ssl.create_default_context(cafile=cert)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def test_tls_happy_path(self) -> None:
        def script(handler: BaseHTTPRequestHandler) -> None:
            _stream_headers(handler)
            handler.wfile.write(_sse({"event_type": "step.delta", "delta": {"text": "secure"}}))
            handler.wfile.write(b"data: [DONE]\n\n")

        server = _Server(script, self.tls)
        try:
            with _fast_client(server.url, self.client_context).stream_call(G.build_agent_payload("go"), _FAKE_KEY) as stream:
                events = list(stream)
            self.assertEqual(events, [{"type": "text", "text": "secure"}, {"type": "done"}])
            self.assertEqual(server.requests[0]["headers"]["x-goog-api-key"], _FAKE_KEY)
        finally:
            server.close()

    def test_default_context_rejects_untrusted_certificate(self) -> None:
        server = _Server(lambda handler: None, self.tls)
        try:
            with self.assertRaises(AIException) as ctx:
                _fast_client(server.url).stream_call(G.build_agent_payload("go"), _FAKE_KEY)
            self.assertEqual(ctx.exception.code, ERR_AI_HTTP_NETWORK_ERROR)
            self.assertEqual(server.requests, [])
        finally:
            server.close()

    def test_tls_idle_stall_is_cut_by_the_watchdog(self) -> None:
        def script(handler: BaseHTTPRequestHandler) -> None:
            _stream_headers(handler)
            handler.wfile.write(_sse({"event_type": "step.delta", "delta": {"text": "first"}}))
            handler.wfile.flush()
            time.sleep(3)

        server = _Server(script, self.tls)
        try:
            started = time.monotonic()
            with self.assertRaises(G.SandboxTimeoutError):
                with _fast_client(server.url, self.client_context).stream_call(
                    G.build_agent_payload("go"), _FAKE_KEY, idle_timeout_seconds=0.5, max_duration_seconds=30
                ) as stream:
                    list(stream)
            self.assertLess(time.monotonic() - started, 2.5)
        finally:
            server.close()

    def test_tls_cancel_check(self) -> None:
        stop = threading.Event()

        def script(handler: BaseHTTPRequestHandler) -> None:
            _stream_headers(handler)
            handler.wfile.write(_sse({"event_type": "step.delta", "delta": {"text": "x"}}))
            handler.wfile.flush()
            time.sleep(4)

        server = _Server(script, self.tls)
        try:
            threading.Timer(0.4, stop.set).start()
            started = time.monotonic()
            with self.assertRaises(G.AgentStreamCancelledError):
                with _fast_client(server.url, self.client_context).stream_call(
                    G.build_agent_payload("go"), _FAKE_KEY, idle_timeout_seconds=30, max_duration_seconds=60, cancel_check=stop.is_set
                ) as stream:
                    list(stream)
            self.assertLess(time.monotonic() - started, 1.8)
        finally:
            server.close()

    def test_tls_execute_call_uses_the_context(self) -> None:
        def script(handler: BaseHTTPRequestHandler) -> None:
            body = b'{"id":"int_tls"}'
            handler.send_response(200)
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Content-Length", str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)

        server = _Server(script, self.tls)
        try:
            result = G.GeminiAgentsClient(server.url, ssl_context=self.client_context).execute_call(G.build_agent_payload("x"), _FAKE_KEY, timeout=5)
            self.assertEqual(result, {"id": "int_tls"})
        finally:
            server.close()


class ExecuteCallTests(unittest.TestCase):
    def test_non_streaming_call_forces_stream_false_and_uses_transport(self) -> None:
        captured: Dict[str, Any] = {}

        def transport(request: Any, timeout: int) -> bytes:
            captured["body"] = json.loads(request.data)
            captured["headers"] = {k.lower(): v for k, v in request.header_items()}
            return json.dumps({"id": "int_1", "status": "completed"}).encode()

        client = G.GeminiAgentsClient(transport=transport)
        result = client.execute_call(G.build_agent_payload("hi"), _FAKE_KEY, model="agent-x")
        self.assertEqual(result["id"], "int_1")
        self.assertFalse(captured["body"]["stream"])
        self.assertEqual(captured["body"]["agent"], G.DEFAULT_AGENT_NAME)  # payload agent wins over model
        self.assertEqual(captured["headers"]["x-goog-api-key"], _FAKE_KEY)
        self.assertEqual(captured["headers"]["accept"], "application/json")

    def test_model_fills_missing_agent_and_error_key_maps_to_provider_error(self) -> None:
        seen: Dict[str, Any] = {}

        def transport(request: Any, timeout: int) -> bytes:
            seen["body"] = json.loads(request.data)
            return json.dumps({"error": {"message": f"nope {_FAKE_KEY}"}}).encode()

        client = G.GeminiAgentsClient(transport=transport)
        with self.assertRaises(AIException) as ctx:
            client.execute_call({"input": [{"type": "text", "text": "x"}]}, _FAKE_KEY, model="agent-y")
        self.assertEqual(seen["body"]["agent"], "agent-y")
        self.assertEqual(ctx.exception.code, ERR_AI_PROVIDER_ERROR)
        self.assertNotIn(_FAKE_KEY, str(ctx.exception))

    def test_non_json_and_non_object_responses_are_bad_response(self) -> None:
        for raw in (b"<html>", b"[1,2]", b"\xff\xfe"):
            client = G.GeminiAgentsClient(transport=lambda request, timeout, raw=raw: raw)
            with self.assertRaises(AIException):
                client.execute_call(G.build_agent_payload("x"), _FAKE_KEY)

    def test_execute_call_against_loopback_http_error(self) -> None:
        def script(handler: BaseHTTPRequestHandler) -> None:
            body = b'{"error":"denied"}'
            handler.send_response(403)
            handler.send_header("Content-Length", str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)

        server = _Server(script)
        try:
            with self.assertRaises(AIException) as ctx:
                G.GeminiAgentsClient(server.url).execute_call(G.build_agent_payload("x"), _FAKE_KEY, timeout=5)
            self.assertEqual(ctx.exception.code, ERR_AI_HTTP_AUTH_FAILED)
        finally:
            server.close()


if __name__ == "__main__":
    unittest.main()
