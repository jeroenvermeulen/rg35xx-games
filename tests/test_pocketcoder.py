"""Tests for Pocket Coder. Run: python3 -m unittest discover -s tests -v

The app is a .pygame file, so it is loaded by path instead of imported. The
agent loop runs against a local fake of the Messages API that streams
server-sent events, so no API key or network is needed."""
import ast
import contextlib
import http.server
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from importlib.machinery import SourceFileLoader
from pathlib import Path

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "pocketcoder" / "pocketcoder.pygame")
LOADER = SourceFileLoader("pocketcoder", APP)
SPEC = importlib.util.spec_from_loader("pocketcoder", LOADER)
pc = importlib.util.module_from_spec(SPEC)
sys.modules["pocketcoder"] = pc
LOADER.exec_module(pc)
# The tests use the built-in word lists only, so they don't depend on words.txt.
REAL_WORDS_FILE, pc.WORDS_FILE = pc.WORDS_FILE, None


# ---------------------------------------------------------------- fake API --
def sse(events):
    out = []
    for data in events:
        out.append(f"event: {data['type']}\ndata: {json.dumps(data)}\n\n")
    return "".join(out).encode()


def message(blocks, stop="end_turn", usage=None, model=pc.MODEL):
    """The SSE events of one streamed message made of `blocks`."""
    ev = [{"type": "message_start", "message": {
        "id": "msg_1", "type": "message", "role": "assistant", "model": model,
        "content": [], "stop_reason": None,
        "usage": usage or {"input_tokens": 1000, "output_tokens": 1}}}]
    for i, b in enumerate(blocks):
        kind = b["type"]
        if kind == "text":
            ev.append({"type": "content_block_start", "index": i,
                       "content_block": {"type": "text", "text": ""}})
            text = b["text"]
            for part in (text[:len(text) // 2], text[len(text) // 2:]):
                ev.append({"type": "content_block_delta", "index": i,
                           "delta": {"type": "text_delta", "text": part}})
        elif kind == "thinking":
            ev.append({"type": "content_block_start", "index": i,
                       "content_block": {"type": "thinking", "thinking": "", "signature": ""}})
            ev.append({"type": "content_block_delta", "index": i,
                       "delta": {"type": "thinking_delta", "thinking": b["thinking"]}})
            ev.append({"type": "content_block_delta", "index": i,
                       "delta": {"type": "signature_delta", "signature": b["signature"]}})
        elif kind == "tool_use":
            ev.append({"type": "content_block_start", "index": i, "content_block": {
                "type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}})
            raw = b.get("raw", json.dumps(b.get("input", {})))
            for part in (raw[:5], raw[5:]):
                ev.append({"type": "content_block_delta", "index": i,
                           "delta": {"type": "input_json_delta", "partial_json": part}})
        else:
            ev.append({"type": "content_block_start", "index": i, "content_block": b})
        ev.append({"type": "content_block_stop", "index": i})
    ev.append({"type": "message_delta", "delta": {"stop_reason": stop},
               "usage": {"output_tokens": 50}})
    ev.append({"type": "message_stop"})
    return ev


def openai_sse(chunks):
    """The SSE bytes of an OpenAI chat-completions stream made of `chunks`."""
    out = [f"data: {json.dumps(c)}\n\n" for c in chunks]
    out.append("data: [DONE]\n\n")
    return "".join(out).encode()


def responses_sse(events):
    """The SSE bytes of an OpenAI /responses stream made of `events`."""
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n"
                   for e in events).encode()


def responses_call(n, call_id, name, args):
    """The /responses events of one function call, its arguments in two deltas."""
    half = len(args) // 2
    item = {"type": "function_call", "id": f"fc_{n}", "call_id": call_id, "name": name,
            "arguments": ""}
    return [{"type": "response.output_item.added", "output_index": n, "item": item},
            {"type": "response.function_call_arguments.delta", "output_index": n,
             "delta": args[:half]},
            {"type": "response.function_call_arguments.delta", "output_index": n,
             "delta": args[half:]},
            {"type": "response.output_item.done", "output_index": n,
             "item": dict(item, arguments=args)}]


def responses_text(n, *parts):
    item = {"type": "message", "id": f"msg_{n}", "role": "assistant", "content": []}
    return ([{"type": "response.output_item.added", "output_index": n, "item": item}]
            + [{"type": "response.output_text.delta", "output_index": n,
                "content_index": 0, "delta": p} for p in parts]
            + [{"type": "response.output_item.done", "output_index": n, "item": item}])


def responses_done(status="completed", reason=None):
    resp = {"status": status, "usage": {"input_tokens": 10, "output_tokens": 2}}
    if reason:
        resp["incomplete_details"] = {"reason": reason}
    return {"type": "response." + status, "response": resp}


def openai_chunk(delta=None, finish=None, usage=None):
    """One chunk of an OpenAI chat-completions stream."""
    chunk = {"id": "chatcmpl-1", "object": "chat.completion.chunk", "created": 0,
             "model": "qwen2.5-coder-7b", "choices": []}
    if delta is not None or finish is not None:
        chunk["choices"].append({"index": 0, "delta": delta or {},
                                 "finish_reason": finish})
    if usage is not None:
        chunk["usage"] = usage
    return chunk


class FakeApi:
    """A local HTTP server that answers each POST with the next script entry."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.gets = []
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                fake.gets.append({"headers": dict(self.headers), "path": self.path})
                data = json.dumps({"data": [{"id": "qwen2.5-coder-7b"},
                                            {"id": "llama-3.1-8b"}]}).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                n = int(self.headers.get("content-length", 0))
                body = json.loads(self.rfile.read(n))
                fake.requests.append({"headers": dict(self.headers), "body": body})
                step = fake.script.pop(0) if fake.script else ("events", message(
                    [{"type": "text", "text": "out of script"}]))
                kind, payload = step
                if kind == "json":                    # a plain, non-streamed reply
                    data = json.dumps(payload).encode()
                    self.send_response(200)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if kind == "status":
                    code, err = payload
                    data = json.dumps({"type": "error", "error": err}).encode()
                    self.send_response(code)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if kind in ("openai", "responses"):   # an OpenAI stream
                    data = (openai_sse if kind == "openai" else responses_sse)(payload)
                    self.send_response(200)
                    self.send_header("content-type", "text/event-stream")
                    self.send_header("content-length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                if kind == "stall":
                    self.wfile.write(sse(payload))
                    self.wfile.flush()
                    time.sleep(5)
                    return
                self.wfile.write(sse(payload))

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1/messages"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Dirs:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        self.base = base
        self.ws = base / "roms" / "pygame"
        self.cfg = base / "system" / ".pocketcoder"
        (self.ws / "neonbricks").mkdir(parents=True)
        self.cfg.mkdir(parents=True)
        self.game = self.ws / "neonbricks" / "neonbricks.pygame"
        self.game.write_text("BALL_SPEED = 5.2\nSPEED_UP = 0.04\nprint('hi')\n")
        (base / "system" / "logs").mkdir()
        (base / "system" / "logs" / "es.log").write_text("boom\n")

    def cleanup(self):
        self.tmp.cleanup()


def run_agent(agent, text, answers=("yes",), timeout=10):
    """Send `text` and answer approval cards from `answers` until the turn ends."""
    answers = list(answers)
    asked = []
    assert agent.submit(text)
    end = time.time() + timeout
    while agent.running and time.time() < end:
        if agent.pending:
            asked.append(agent.pending["title"])
            agent.answer(answers.pop(0) if answers else "yes")
        time.sleep(0.01)
    assert not agent.running, "agent did not finish"
    return asked


# ---------------------------------------------------------------- tests -----
class TextFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.font.init()
        cls.font = pygame.font.Font(None, 17)

    def test_ellipsize(self):
        f = self.font
        self.assertEqual(pc.ellipsize(f, "short", 200), "short")
        text = "a fairly long sentence that cannot fit " * 5
        out = pc.ellipsize(f, text, 200)
        self.assertTrue(out.endswith("..."))
        self.assertLessEqual(f.size(out)[0], 200)
        n = len(out) - 3
        self.assertTrue(text.startswith(out[:-3]))
        self.assertGreater(f.size(text[:n + 1] + "...")[0], 200)   # no more would fit

    def test_wrap_splits_long_words(self):
        lines = pc.wrap(self.font, "x" * 300, 100)
        self.assertEqual("".join(lines), "x" * 300)
        self.assertTrue(all(self.font.size(line)[0] <= 100 for line in lines))

    def test_long_text_is_fast(self):
        # A saved chat with long thinking blocks once took minutes to show.
        text = "word " * 20000
        start = time.monotonic()
        pc.ellipsize(self.font, text, 600)
        pc.wrap(self.font, "y" * 20000, 600)
        self.assertLess(time.monotonic() - start, 2)


class CostFormatTests(unittest.TestCase):
    def test_token_counts_get_a_letter_when_they_get_big(self):
        self.assertEqual(pc.human_tokens(999), "999")
        self.assertEqual(pc.human_tokens(1500), "1.5K")
        self.assertEqual(pc.human_tokens(12345), "12.3K")
        self.assertEqual(pc.human_tokens(1000000), "1.0M")
        self.assertEqual(pc.human_tokens(2500000000), "2.5B")

    def test_the_top_bar_shows_dollars_when_there_are_any_and_tokens_otherwise(self):
        self.assertEqual(pc.shown_cost(0.5, 1500), "$0.50")
        self.assertEqual(pc.shown_cost(0.001, 1500), "<$0.01")
        self.assertEqual(pc.shown_cost(0.0, 1500), "1.5K")
        self.assertEqual(pc.shown_cost(0.0, 0), "$0.00")


class StreamTests(unittest.TestCase):
    def build(self, blocks, stop="end_turn"):
        b = pc.MessageBuilder()
        lines = sse(message(blocks, stop)).split(b"\n")
        for event, data in pc.parse_sse(lines):
            b.feed(event, data)
        return b

    def test_rebuilds_blocks_exactly(self):
        b = self.build([
            {"type": "thinking", "thinking": "plan it", "signature": "sig=="},
            {"type": "text", "text": "Looking."},
            {"type": "tool_use", "id": "toolu_1", "name": "bash",
             "input": {"command": "ls -la"}},
        ], stop="tool_use")
        msg = b.result()
        self.assertTrue(b.done)
        self.assertEqual(msg["stop_reason"], "tool_use")
        self.assertEqual(msg["content"][0], {"type": "thinking", "thinking": "plan it",
                                             "signature": "sig=="})
        self.assertEqual(msg["content"][1], {"type": "text", "text": "Looking."})
        self.assertEqual(msg["content"][2]["input"], {"command": "ls -la"})
        self.assertEqual(msg["usage"]["output_tokens"], 50)
        self.assertEqual(msg["usage"]["input_tokens"], 1000)

    def test_invalid_tool_json_is_kept_for_an_error_result(self):
        b = self.build([{"type": "tool_use", "id": "t", "name": "bash",
                         "raw": '{"command": "ls'}], stop="tool_use")
        block = b.result()["content"][0]
        self.assertEqual(block["input"], {})
        self.assertEqual(block["_invalid_json"], '{"command": "ls')
        text, is_error, denied = pc.Tools("/", "/", "/nonexistent", None, pc.Transcript(),
                                          threading.Event()).run(block)
        self.assertTrue(is_error)
        self.assertIn("INVALID_JSON", text)
        self.assertNotIn("_invalid_json", pc.history_content([block])[0])

    def test_stream_error_event_raises(self):
        b = pc.MessageBuilder()
        with self.assertRaises(pc.ApiError) as ctx:
            b.feed("error", {"type": "error", "error": {"type": "overloaded_error",
                                                        "message": "Overloaded"}})
        self.assertTrue(ctx.exception.retry)

    def test_fallback_drops_thinking_and_tools_before_the_switch(self):
        content = [
            {"type": "thinking", "thinking": "a", "signature": "s"},
            {"type": "text", "text": "partial"},
            {"type": "tool_use", "id": "t1", "name": "bash", "input": {}},
            {"type": "fallback", "from": {"model": "x"}, "to": {"model": "y"}},
            {"type": "thinking", "thinking": "b", "signature": "s2"},
            {"type": "text", "text": "rest"},
        ]
        kept = pc.history_content(content)
        self.assertEqual([b["type"] for b in kept],
                         ["text", "fallback", "thinking", "text"])
        self.assertEqual(pc.history_content(content[:2]), content[:2])


class OpenAiApiTests(unittest.TestCase):
    """The coding agent against an OpenAI-compatible server of your own."""

    def setUp(self):
        self.fake = None

    def tearDown(self):
        if self.fake:
            self.fake.close()

    def test_the_request_is_openai_shaped(self):
        body = {
            "model": pc.MODEL, "max_tokens": 100, "stream": True,
            "system": "You are Pocket Coder.",
            "tools": pc.TOOLS,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "high"},
            "cache_control": {"type": "ephemeral"},
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "hi"}]},
                {"role": "assistant", "content": [
                    {"type": "thinking", "thinking": "hmm", "signature": "s"},
                    {"type": "text", "text": "Looking."},
                    {"type": "tool_use", "id": "toolu_1", "name": "bash",
                     "input": {"command": "ls"}}]},
                {"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": "toolu_1",
                     "content": "file"}]},
            ],
        }
        req = pc.openai_request(body, "qwen2.5-coder-7b")
        self.assertEqual(req["model"], "qwen2.5-coder-7b")
        self.assertTrue(req["stream"])
        self.assertEqual(req["stream_options"], {"include_usage": True})
        for gone in ("thinking", "output_config", "cache_control", "fallbacks"):
            self.assertNotIn(gone, req)
        self.assertEqual(req["messages"][0], {"role": "system",
                                              "content": "You are Pocket Coder."})
        self.assertEqual(req["messages"][1], {"role": "user", "content": "hi"})
        assistant = req["messages"][2]
        self.assertEqual(assistant["content"], "Looking.")
        self.assertEqual(assistant["tool_calls"], [
            {"id": "toolu_1", "type": "function",
             "function": {"name": "bash", "arguments": '{"command": "ls"}'}}])
        self.assertEqual(req["messages"][3], {"role": "tool", "tool_call_id": "toolu_1",
                                              "content": "file"})
        self.assertEqual([t["function"]["name"] for t in req["tools"]],
                         ["bash", "str_replace_based_edit_tool"])

    def test_a_streamed_reply_comes_back_as_anthropic_blocks(self):
        chunks = [
            openai_chunk(delta={"content": "Looking"}),
            openai_chunk(delta={"content": "."}),
            openai_chunk(delta={"tool_calls": [{"index": 0, "id": "call_1",
                              "function": {"name": "bash", "arguments": '{"comm'}}]}),
            openai_chunk(delta={"tool_calls": [{"index": 0,
                              "function": {"arguments": 'and": "ls"}'}}]}),
            openai_chunk(finish="tool_calls"),
            openai_chunk(usage={"prompt_tokens": 100, "completion_tokens": 5}),
        ]
        self.fake = FakeApi([("openai", chunks)])
        api = pc.OpenAiApi("sk-own", self.fake.url, "qwen2.5-coder-7b")
        builder = pc.MessageBuilder()
        msg = api.stream({"model": pc.MODEL, "messages": []}, builder)
        self.assertTrue(builder.done)
        self.assertEqual(msg["stop_reason"], "tool_use")
        self.assertEqual(msg["content"][0], {"type": "text", "text": "Looking."})
        self.assertEqual(msg["content"][1], {"type": "tool_use", "id": "call_1",
                                             "name": "bash", "input": {"command": "ls"}})
        self.assertEqual(msg["usage"]["input_tokens"], 100)
        self.assertEqual(msg["usage"]["output_tokens"], 5)
        req = self.fake.requests[0]
        h = {k.lower(): v for k, v in req["headers"].items()}
        self.assertEqual(h["authorization"], "Bearer sk-own")
        self.assertNotIn("x-api-key", h)
        self.assertTrue(req["body"]["stream"])

    def test_a_server_that_reports_what_a_request_cost_is_tracked(self):
        chunks = [
            openai_chunk(delta={"content": "hi"}),
            openai_chunk(finish="stop"),
            openai_chunk(usage={"prompt_tokens": 100, "completion_tokens": 5,
                                "cost": "0.00019392"}),
        ]
        self.fake = FakeApi([("openai", chunks)])
        api = pc.OpenAiApi("sk-own", self.fake.url, "m")
        msg = api.stream({"model": pc.MODEL, "messages": []}, pc.MessageBuilder())
        self.assertEqual(msg["usage"]["cost"], "0.00019392")
        # the server's own number wins over any per-token price
        self.assertEqual(pc.message_cost(msg["usage"], (0.0, 0.0, 0.0, 0.0)), 0.00019392)
        self.assertEqual(pc.message_cost(msg["usage"], pc.PRICE), 0.00019392)

    def test_reasoning_content_becomes_a_thinking_block(self):
        chunks = [
            openai_chunk(delta={"reasoning_content": "plan"}),
            openai_chunk(delta={"content": "hi"}),
            openai_chunk(finish="stop"),
            openai_chunk(usage={"prompt_tokens": 1, "completion_tokens": 2}),
        ]
        self.fake = FakeApi([("openai", chunks)])
        api = pc.OpenAiApi("", self.fake.url, "m")
        msg = api.stream({"model": pc.MODEL, "messages": []}, pc.MessageBuilder())
        self.assertEqual(msg["stop_reason"], "end_turn")
        self.assertEqual(msg["content"][0], {"type": "thinking", "thinking": "plan",
                                             "signature": ""})
        self.assertEqual(msg["content"][1]["text"], "hi")

    def test_a_server_without_a_key_gets_no_authorization_header(self):
        self.fake = FakeApi([("openai", [openai_chunk(delta={"content": "ok"}),
                                         openai_chunk(finish="stop")])])
        api = pc.OpenAiApi("", self.fake.url, "m")
        api.stream({"model": pc.MODEL, "messages": []}, pc.MessageBuilder())
        h = {k.lower(): v for k, v in self.fake.requests[0]["headers"].items()}
        self.assertNotIn("authorization", h)


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.d = Dirs()
        self.ws, self.cfg = str(self.d.ws), str(self.d.cfg)

    def tearDown(self):
        self.d.cleanup()

    def safe(self, cmd):
        return pc.is_safe_command(cmd, self.ws, self.cfg)

    def test_read_only_commands_run_without_asking(self):
        for cmd in ("ls -la", "grep -n SPEED neonbricks/neonbricks.pygame",
                    "grep -rn SPEED .", "tail -n 50 /userdata/system/logs/es.log",
                    "find . -name '*.pygame'", "wc -l neonbricks/neonbricks.pygame"):
            self.assertTrue(self.safe(cmd), cmd)

    def test_everything_else_asks(self):
        for cmd in ("rm -rf neonbricks", "ls; rm x", "cat a | sh", "echo hi > f",
                    "ls $(pwd)", "python3 game.pygame", "find . -delete",
                    "find . -exec rm {} +", "cat ../../system/.pocketcoder/settings.json",
                    f"cat {self.cfg}/settings.json", f"grep -r sk- {self.d.base}/system",
                    "grep -R key /", "/bin/ls", "curl http://example.com", "ls ~",
                    "cat /userdata/system/.pocket*/settings.json", 'grep "$HOME" x',
                    "grep 'unterminated", "find . -name '*' -delete"):
            self.assertFalse(self.safe(cmd), cmd)

    def test_paths_are_confined(self):
        t = pc.Tools(self.ws, str(self.d.base), self.cfg, None, pc.Transcript(),
                     threading.Event())
        self.assertEqual(t.resolve("neonbricks/neonbricks.pygame", write=True),
                         str(self.d.game))
        self.assertTrue(t.resolve(str(self.d.base / "system/logs/es.log")))
        with self.assertRaises(ValueError):
            t.resolve(str(self.d.base / "system/logs/es.log"), write=True)
        with self.assertRaises(ValueError):
            t.resolve("../../system/.pocketcoder/settings.json")
        with self.assertRaises(ValueError):
            t.resolve("/etc/passwd")
        os.symlink(self.cfg, self.d.ws / "sneaky")
        with self.assertRaises(ValueError):
            t.resolve("sneaky/settings.json")
        os.symlink("/tmp", self.d.ws / "out")
        with self.assertRaises(ValueError):
            t.resolve("out/x.txt", write=True)


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.d = Dirs()
        self.asked = []
        self.answer = "yes"

        def ask(kind, title, lines):
            self.asked.append((kind, title, lines))
            if self.answer == "no":
                return "no"
            return "yes"

        self.t = pc.Tools(str(self.d.ws), str(self.d.base), str(self.d.cfg), ask,
                          pc.Transcript(), threading.Event())

    def tearDown(self):
        self.d.cleanup()

    def edit(self, **args):
        return self.t.run({"id": "t", "name": "str_replace_based_edit_tool", "input": args})

    def test_view_file_and_range(self):
        text, err, _ = self.edit(command="view", path="neonbricks/neonbricks.pygame")
        self.assertFalse(err)
        self.assertIn("     1\tBALL_SPEED = 5.2", text)
        text, err, _ = self.edit(command="view", path="neonbricks/neonbricks.pygame",
                                 view_range=[2, -1])
        self.assertNotIn("BALL_SPEED", text)
        self.assertIn("     2\tSPEED_UP", text)
        self.assertEqual(self.asked, [])           # reading never asks

    def test_view_folder(self):
        text, err, _ = self.edit(command="view", path=".")
        self.assertIn("neonbricks/neonbricks.pygame", text)

    def test_str_replace_once_with_backup(self):
        text, err, _ = self.edit(command="str_replace", path="neonbricks/neonbricks.pygame",
                                 old_str="BALL_SPEED = 5.2", new_str="BALL_SPEED = 5.8")
        self.assertFalse(err, text)
        self.assertIn("BALL_SPEED = 5.8", self.d.game.read_text())
        self.assertEqual(self.asked[0][0], "edit")
        self.assertIn("- BALL_SPEED = 5.2", self.asked[0][2])
        backups = list((self.d.cfg / "backups").rglob("neonbricks.pygame"))
        self.assertEqual(len(backups), 1)
        self.assertIn("BALL_SPEED = 5.2", backups[0].read_text())

    def test_str_replace_needs_exactly_one_match(self):
        text, err, _ = self.edit(command="str_replace", path="neonbricks/neonbricks.pygame",
                                 old_str="NOPE", new_str="x")
        self.assertTrue(err)
        self.assertIn("not found", text)
        self.edit(command="insert", path="neonbricks/neonbricks.pygame", insert_line=0,
                  insert_text="SPEED_UP = 1")
        text, err, _ = self.edit(command="str_replace", path="neonbricks/neonbricks.pygame",
                                 old_str="SPEED_UP", new_str="x")
        self.assertTrue(err)
        self.assertIn("2 times", text)

    def test_insert_and_create(self):
        self.edit(command="insert", path="neonbricks/neonbricks.pygame", insert_line=1,
                  insert_text="# tuned")
        self.assertEqual(self.d.game.read_text().split("\n")[1], "# tuned")
        text, err, _ = self.edit(command="create", path="tiny/tiny.pygame",
                                 file_text="print('tiny')\n")
        self.assertFalse(err, text)
        self.assertEqual((self.d.ws / "tiny" / "tiny.pygame").read_text(), "print('tiny')\n")

    def test_denied_edit_changes_nothing(self):
        self.answer = "no"
        text, err, denied = self.edit(command="str_replace",
                                      path="neonbricks/neonbricks.pygame",
                                      old_str="5.2", new_str="9.9")
        self.assertTrue(err and denied)
        self.assertIn("5.2", self.d.game.read_text())

    def test_writes_outside_workspace_refused(self):
        text, err, _ = self.edit(command="create", path=str(self.d.base / "system/x"),
                                 file_text="x")
        self.assertTrue(err)
        self.assertFalse((self.d.base / "system" / "x").exists())
        self.assertEqual(self.asked, [])


class SelfEditTests(unittest.TestCase):
    """ROM Shelf and Pocket Coder itself are games in the workspace like the others."""

    def setUp(self):
        self.d = Dirs()
        (self.d.ws / "romshelf").mkdir()
        (self.d.ws / "pocketcoder").mkdir()
        self.shelf = self.d.ws / "romshelf" / "romshelf.pygame"
        self.shelf.write_text("PAGE = 20\n")
        self.me = self.d.ws / "pocketcoder" / "pocketcoder.pygame"
        self.me.write_text("FPS = 30\nprint('pocket coder')\n")
        self.asked = []

        def ask(kind, title, lines):
            self.asked.append((kind, title, lines))
            return "yes"

        self.t = pc.Tools(str(self.d.ws), str(self.d.base), str(self.d.cfg), ask,
                          pc.Transcript(), threading.Event(), self_path=str(self.me))

    def tearDown(self):
        self.d.cleanup()

    def edit(self, **args):
        return self.t.run({"id": "t", "name": "str_replace_based_edit_tool", "input": args})

    def test_own_code_must_still_compile(self):
        before = self.me.read_text()
        for args in ({"command": "str_replace", "old_str": "FPS = 30", "new_str": "FPS = = 30"},
                     {"command": "insert", "insert_line": 1, "insert_text": "def broken("},
                     {"command": "create", "file_text": "print('x'"}):
            text, err, _ = self.edit(path=str(self.me), **args)
            self.assertTrue(err, args)
            self.assertIn("would not compile", text)
        self.assertEqual(self.me.read_text(), before)
        self.assertEqual(self.asked, [])               # refused before asking
        text, err, _ = self.edit(command="str_replace", path="pocketcoder/pocketcoder.pygame",
                                 old_str="FPS = 30", new_str="FPS = 60")
        self.assertFalse(err, text)
        self.assertIn("FPS = 60", self.me.read_text())

    def test_own_code_must_survive_the_headless_test(self):
        headless = self.d.ws / "pocketcoder" / "headless.py"
        headless.write_text("import sys\nsys.exit(1)\n")   # the edit crashes when it runs
        before = self.me.read_text()
        text, err, _ = self.edit(path=str(self.me), command="str_replace",
                                 old_str="FPS = 30", new_str="FPS = 60")
        self.assertTrue(err, text)
        self.assertIn("headless test", text)
        self.assertEqual(self.me.read_text(), before)
        headless.write_text("import sys\nsys.exit(0)\n")   # the edit runs fine
        text, err, _ = self.edit(path=str(self.me), command="str_replace",
                                 old_str="FPS = 30", new_str="FPS = 60")
        self.assertFalse(err, text)
        self.assertIn("FPS = 60", self.me.read_text())

    def test_smoke_test_runs_a_game_headless(self):
        (self.d.ws / "pocketcoder" / "headless.py").write_text(
            (ROOT / "pocketcoder" / "headless.py").read_text())
        headless = str(self.d.ws / "pocketcoder" / "headless.py")
        game_dir = str(self.d.ws / "pocketcoder")
        self.assertTrue(pc.smoke_test("print('hello')\n", str(self.d.cfg), game_dir, headless))
        self.assertFalse(pc.smoke_test("raise ValueError('boom')\n", str(self.d.cfg),
                                       game_dir, headless))

    def test_other_files_may_be_broken_on_the_way(self):
        text, err, _ = self.edit(command="str_replace", path=str(self.shelf),
                                 old_str="PAGE = 20", new_str="PAGE = = 20")
        self.assertFalse(err, text)
        (backup,) = (self.d.cfg / "backups").rglob("romshelf.pygame")
        self.assertEqual(backup.read_text(), "PAGE = 20\n")

    def test_tools_folder_is_read_only(self):
        tools = self.d.base / "roms" / "tools"
        tools.mkdir(parents=True)
        (tools / "knulli.sh").write_text("echo hi\n")
        self.assertTrue(self.t.resolve(str(tools / "knulli.sh")))
        with self.assertRaises(ValueError):
            self.t.resolve(str(tools / "knulli.sh"), write=True)
        self.assertFalse(pc.is_safe_command(f"grep -rn hi {tools}", str(self.d.ws),
                                            str(self.d.cfg)))

    def test_agent_prompt_and_context(self):
        agent = pc.Agent(pc.Api("k", "http://127.0.0.1:9"), pc.Transcript(), str(self.d.ws),
                         str(self.d.base), str(self.d.cfg))
        self.assertIn("write only inside the workspace.", agent.system)
        self.assertIn(f"Pocket Coder, the program you are running in, is {pc.SELF_PATH}",
                      agent.system)
        headless = os.path.join(os.path.dirname(pc.SELF_PATH), "headless.py")
        self.assertIn(f"python3 {headless} GAME.pygame", agent.system)
        self.assertNotIn("roms/tools", agent.system)
        self.assertNotIn("{", agent.system.split("Workspace:")[1][:600])
        agent.add_user_text("hi")
        context = agent.messages[0]["content"][0]["text"]
        self.assertIn("neonbricks/neonbricks.pygame", context)
        self.assertIn("pocketcoder/pocketcoder.pygame (2 lines)", context)
        self.assertIn("romshelf/romshelf.pygame (1 lines)", context)


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.d = Dirs()
        self.fake = None

    def tearDown(self):
        if self.fake:
            self.fake.close()
        self.d.cleanup()

    def agent(self, script):
        self.fake = FakeApi(script)
        tr = pc.Transcript()
        return pc.Agent(pc.Api("sk-test", self.fake.url), tr, str(self.d.ws),
                        str(self.d.base), str(self.d.cfg)), tr

    def test_tool_loop_round_trip(self):
        thinking = {"type": "thinking", "thinking": "check files", "signature": "SIG"}
        agent, tr = self.agent([
            ("events", message([thinking,
                                {"type": "tool_use", "id": "toolu_1", "name": "bash",
                                 "input": {"command": "ls neonbricks"}}], "tool_use")),
            ("events", message([{"type": "text", "text": "There is one game."}])),
        ])
        asked = run_agent(agent, "What is here?")
        self.assertEqual(asked, [])                 # ls runs without asking
        r1, r2 = self.fake.requests
        h = {k.lower(): v for k, v in r1["headers"].items()}
        self.assertEqual(h["x-api-key"], "sk-test")
        self.assertEqual(h["anthropic-version"], pc.API_VERSION)
        self.assertEqual(h["anthropic-beta"], pc.FALLBACK_BETA)
        b = r1["body"]
        self.assertEqual(b["model"], "claude-opus-5-5")
        self.assertTrue(b["stream"])
        self.assertEqual(b["thinking"], {"type": "adaptive", "display": "summarized"})
        self.assertEqual(b["output_config"], {"effort": "medium"})
        self.assertEqual(b["fallbacks"], "default")
        self.assertNotIn("temperature", b)
        first = b["messages"][0]["content"]
        self.assertIn("neonbricks/neonbricks.pygame", first[0]["text"])
        self.assertEqual(first[1], {"type": "text", "text": "What is here?"})
        # The second request replays the first answer unchanged, then the result.
        msgs = r2["body"]["messages"]
        self.assertEqual(msgs[1]["role"], "assistant")
        self.assertEqual(msgs[1]["content"][0], thinking)
        self.assertEqual(msgs[2]["content"][0]["tool_use_id"], "toolu_1")
        self.assertIn("neonbricks.pygame", msgs[2]["content"][0]["content"])
        self.assertEqual(agent.messages[-1]["content"],
                         [{"type": "text", "text": "There is one game."}])
        items, _ = tr.snapshot()
        self.assertEqual([i["kind"] for i in items],
                         ["user", "think", "tool", "assistant"])
        saved = json.loads((self.d.cfg / "chat.json").read_text())
        self.assertEqual(saved["messages"], agent.messages)
        self.assertGreater(agent.cost, 0)

    def test_the_agent_loop_runs_on_an_openai_server(self):
        tool = [openai_chunk(delta={"tool_calls": [
                    {"index": 0, "id": "call_1",
                     "function": {"name": "bash", "arguments": '{"command": "ls neonbricks"}'}}]}),
                openai_chunk(finish="tool_calls"),
                openai_chunk(usage={"prompt_tokens": 10, "completion_tokens": 2})]
        answer = [openai_chunk(delta={"content": "There is one game."}),
                  openai_chunk(finish="stop")]
        self.fake = FakeApi([("openai", tool), ("openai", answer)])
        tr = pc.Transcript()
        agent = pc.Agent(pc.OpenAiApi("sk-own", self.fake.url, "qwen2.5-coder-7b"),
                         tr, str(self.d.ws), str(self.d.base), str(self.d.cfg))
        agent.price = (0.0, 0.0, 0.0, 0.0)     # your own server is not billed
        asked = run_agent(agent, "What is here?")
        self.assertEqual(asked, [])                 # ls runs without asking
        r1, r2 = self.fake.requests
        h = {k.lower(): v for k, v in r1["headers"].items()}
        self.assertEqual(h["authorization"], "Bearer sk-own")
        self.assertNotIn("x-api-key", h)
        b = r1["body"]
        self.assertEqual(b["model"], "qwen2.5-coder-7b")
        self.assertTrue(b["stream"])
        self.assertEqual(b["messages"][0]["role"], "system")
        # the second request replays the tool call and its result
        msgs = r2["body"]["messages"]
        self.assertEqual(msgs[2]["role"], "assistant")
        self.assertEqual(msgs[2]["tool_calls"][0]["function"]["name"], "bash")
        self.assertEqual(msgs[3]["role"], "tool")
        self.assertIn("neonbricks.pygame", msgs[3]["content"])
        items, _ = tr.snapshot()
        self.assertEqual([i["kind"] for i in items],
                         ["user", "tool", "assistant"])
        self.assertEqual(agent.cost, 0.0)
        # the server reports no price: the tokens it did use are what's left
        self.assertEqual(agent.tokens, 12)

    def openai_agent(self, script, effort="medium"):
        self.fake = FakeApi(script)
        tr = pc.Transcript()
        agent = pc.Agent(pc.ResponsesApi("sk-openai", self.fake.url, "gpt-5.6"),
                         tr, str(self.d.ws), str(self.d.base), str(self.d.cfg),
                         effort=effort)
        agent.price = (0.0, 0.0, 0.0, 0.0)
        return agent, tr

    def test_the_agent_loop_runs_on_openais_responses_api(self):
        agent, tr = self.openai_agent([
            ("responses", responses_call(0, "call_1", "bash", '{"command": "ls neonbricks"}')
             + [responses_done()]),
            ("responses", responses_text(0, "There is ", "one game.") + [responses_done()])])
        asked = run_agent(agent, "What is here?")
        self.assertEqual(asked, [])                 # ls runs without asking
        r1, r2 = self.fake.requests
        h = {k.lower(): v for k, v in r1["headers"].items()}
        self.assertEqual(h["authorization"], "Bearer sk-openai")
        b = r1["body"]
        self.assertEqual(b["model"], "gpt-5.6")
        self.assertTrue(b["stream"])
        self.assertFalse(b["store"])
        self.assertEqual(b["reasoning"], {"effort": "medium"})   # the Effort setting
        self.assertEqual(b["max_output_tokens"], pc.MAX_TOKENS)
        self.assertIn("Pocket Coder", b["instructions"])
        self.assertEqual(len(b["input"]), 1)
        self.assertEqual(b["input"][0]["role"], "user")
        self.assertTrue(b["input"][0]["content"].endswith("What is here?"))
        tool = b["tools"][0]
        self.assertEqual((tool["type"], tool["name"]), ("function", "bash"))
        self.assertIn("parameters", tool)
        for field in ("messages", "system", "thinking", "output_config", "max_tokens"):
            self.assertNotIn(field, b)
        # the second request replays the call and its output, in that order
        call, out = r2["body"]["input"][1:3]
        self.assertEqual(call, {"type": "function_call", "call_id": "call_1",
                                "name": "bash", "arguments": '{"command": "ls neonbricks"}'})
        self.assertEqual(out["type"], "function_call_output")
        self.assertEqual(out["call_id"], "call_1")
        self.assertIn("neonbricks.pygame", out["output"])
        items, _ = tr.snapshot()
        self.assertEqual([i["kind"] for i in items], ["user", "tool", "assistant"])
        self.assertEqual(items[-1]["text"], "There is one game.")

    def test_a_refused_effort_becomes_the_nearest_the_model_offers(self):
        refused = ("status", (400, {"message": "Unsupported value: 'reasoning.effort' does "
                                    "not support 'xhigh' with this model. Supported values "
                                    "are: 'low', 'medium', and 'high'."}))
        answer = ("responses", responses_text(0, "ok") + [responses_done()])
        agent, tr = self.openai_agent([refused, answer, answer], effort="xhigh")
        run_agent(agent, "hi")
        self.assertEqual(self.fake.requests[1]["body"]["reasoning"], {"effort": "high"})
        run_agent(agent, "again")                       # remembered: asked once
        self.assertEqual(len(self.fake.requests), 3)
        self.assertEqual(self.fake.requests[2]["body"]["reasoning"], {"effort": "high"})
        self.assertEqual(tr.snapshot()[0][-1]["text"], "ok")

    def test_a_model_without_reasoning_gets_no_reasoning_field(self):
        refused = ("status", (400, {"message": "Unsupported parameter: 'reasoning.effort' "
                                    "is not supported with this model."}))
        agent, tr = self.openai_agent([refused, ("responses", responses_text(0, "ok")
                                                 + [responses_done()])])
        run_agent(agent, "hi")
        self.assertNotIn("reasoning", self.fake.requests[1]["body"])
        self.assertEqual(tr.snapshot()[0][-1]["text"], "ok")

    def test_a_failed_response_is_reported(self):
        agent, tr = self.openai_agent([("responses", [
            {"type": "response.failed",
             "response": {"error": {"code": "invalid_prompt", "message": "Nope."}}}])])
        run_agent(agent, "hi")
        items, _ = tr.snapshot()
        self.assertEqual(items[-1]["kind"], "error")
        self.assertIn("Nope.", items[-1]["text"])

    def test_an_answer_cut_off_at_the_limit_says_so(self):
        agent, _ = self.openai_agent([("responses", responses_text(0, "long")
                                       + [responses_done("incomplete", "max_output_tokens")])])
        run_agent(agent, "hi")
        self.assertEqual(agent.messages[-1]["role"], "assistant")
        events = list(pc.responses_events(responses_sse(
            responses_text(0, "x") + [responses_done("incomplete", "max_output_tokens")]
        ).splitlines(keepends=True), "m"))
        self.assertEqual(events[-2][1]["delta"]["stop_reason"], "max_tokens")

    def test_command_runs_after_approval_without_screen_or_key(self):
        agent, _ = self.agent([
            ("events", message([{"type": "tool_use", "id": "t1", "name": "bash", "input": {
                "command": "echo $SDL_VIDEODRIVER ${ANTHROPIC_API_KEY:-nokey} > out.txt"}}],
                "tool_use")),
            ("events", message([{"type": "text", "text": "ok"}])),
        ])
        os.environ["ANTHROPIC_API_KEY"] = "sk-leak"
        try:
            asked = run_agent(agent, "go")
        finally:
            del os.environ["ANTHROPIC_API_KEY"]
        self.assertEqual(asked, ["Run this command?"])
        self.assertEqual((self.d.ws / "out.txt").read_text().strip(), "dummy nokey")

    def test_denied_command_stops_the_turn(self):
        agent, tr = self.agent([
            ("events", message([{"type": "tool_use", "id": "t1", "name": "bash",
                                 "input": {"command": "rm -rf neonbricks"}},
                                {"type": "tool_use", "id": "t2", "name": "bash",
                                 "input": {"command": "ls"}}], "tool_use")),
        ])
        run_agent(agent, "clean up", answers=["no"])
        self.assertEqual(len(self.fake.requests), 1)
        self.assertTrue(self.d.game.exists())
        results = agent.messages[-1]["content"]
        self.assertEqual([r["tool_use_id"] for r in results], ["t1", "t2"])
        self.assertTrue(all(r["is_error"] for r in results))
        # The next message joins the unanswered tool results in one user turn.
        self.fake.script.append(("events", message([{"type": "text", "text": "ok"}])))
        run_agent(agent, "just list them")
        sent = self.fake.requests[-1]["body"]["messages"][-1]["content"]
        self.assertEqual([b["type"] for b in sent], ["tool_result", "tool_result", "text"])

    def test_refusal_forgets_the_unanswered_message(self):
        agent, tr = self.agent([("events", message([], "refusal"))])
        run_agent(agent, "something")
        self.assertEqual(agent.messages, [])
        items, _ = tr.snapshot()
        self.assertEqual(items[-1]["kind"], "error")

    def test_retries_when_busy_and_drops_a_refused_extra(self):
        agent, _ = self.agent([
            ("status", (529, {"type": "overloaded_error", "message": "Overloaded"})),
            ("status", (400, {"type": "invalid_request_error",
                              "message": "fallbacks: not supported for this model"})),
            ("events", message([{"type": "text", "text": "hello"}])),
        ])
        agent.retry_scale = 0
        run_agent(agent, "hi", timeout=20)
        self.assertEqual(len(self.fake.requests), 3)
        self.assertIn("fallbacks", self.fake.requests[1]["body"])
        self.assertNotIn("fallbacks", self.fake.requests[2]["body"])
        self.assertEqual(agent.messages[-1]["role"], "assistant")

    def test_bad_key_reports_clearly(self):
        agent, tr = self.agent([("status", (401, {"type": "authentication_error",
                                                  "message": "invalid x-api-key"}))])
        run_agent(agent, "hi")
        items, _ = tr.snapshot()
        self.assertIn("API key was rejected", items[-1]["text"])

    def test_out_of_credits_says_so(self):
        agent, tr = self.agent([("status", (400, {
            "type": "invalid_request_error",
            "message": "Your credit balance is too low to access the Anthropic API. "
                       "Please go to Plans & Billing to upgrade or purchase credits."}))])
        run_agent(agent, "where does the sun go at night")
        self.assertEqual(len(self.fake.requests), 1)          # not retried
        items, _ = tr.snapshot()
        self.assertEqual(items[-1]["kind"], "error")
        self.assertIn("out of credits", items[-1]["text"])
        self.assertIn("platform.claude.com", items[-1]["text"])

    def test_openai_out_of_quota_is_not_a_rate_limit(self):
        # OpenAI answers 429 insufficient_quota when the account has no credits
        agent, tr = self.agent([("status", (429, {
            "type": "insufficient_quota", "code": "insufficient_quota",
            "message": "You exceeded your current quota, please check your plan and "
                       "billing details."}))])
        run_agent(agent, "hi")
        self.assertEqual(len(self.fake.requests), 1)          # not retried
        items, _ = tr.snapshot()
        self.assertEqual(items[-1]["kind"], "error")
        self.assertIn("no credits", items[-1]["text"])
        self.assertIn("platform.openai.com", items[-1]["text"])
        self.assertNotIn("Rate limited", items[-1]["text"])

    def test_stop_while_streaming(self):
        agent, tr = self.agent([
            ("stall", message([{"type": "text", "text": "a long answer"}])[:3]),
        ])
        agent.submit("hi")
        end = time.time() + 5
        while not any(i["kind"] == "assistant" for i in tr.snapshot()[0]):
            self.assertLess(time.time(), end)
            time.sleep(0.01)
        t0 = time.time()
        agent.interrupt()
        agent.thread.join(3)
        self.assertFalse(agent.running)
        self.assertLess(time.time() - t0, 2)
        self.assertEqual([m["role"] for m in agent.messages], ["user"])
        items, _ = tr.snapshot()
        self.assertTrue(any(i.get("cut") for i in items))
        self.assertEqual(items[-1]["text"], "Stopped.")

    def test_chat_survives_a_restart(self):
        agent, _ = self.agent([("events", message([{"type": "text", "text": "hey"}]))])
        run_agent(agent, "hi")
        again = pc.Agent(pc.Api("k", self.fake.url), pc.Transcript(), str(self.d.ws),
                         str(self.d.base), str(self.d.cfg))
        self.assertTrue(again.load())
        self.assertEqual(again.messages, agent.messages)
        self.assertEqual(again.tokens, 1050)        # 1000 in + 50 out, saved and loaded
        self.assertFalse(again.auto_edits)
        self.assertTrue(again.new_chat())
        self.assertFalse((self.d.cfg / "chat.json").exists())


    def test_allow_all_switches_survive_a_restart(self):
        self.agent([])                      # an API key
        def app():
            return pc.App(pygame.Surface((pc.W, pc.H)), headless=True,
                          workspace=str(self.d.ws), read_root=str(self.d.base),
                          config_dir=str(self.d.cfg), api_url=self.fake.url)
        a = app()
        a.state = "settings"
        a.set_sel = [k for k, *_ in a.settings_items()].index("edits")
        a.input.pressed = {"a"}
        a.handle_settings()                # saved straight away, no message needed
        self.assertTrue(a.agent.auto_edits)
        b = app()
        self.assertTrue(b.agent.auto_edits)
        self.assertFalse(b.agent.auto_commands)
        self.assertTrue(b.agent.new_chat()) # a new chat keeps them
        self.assertTrue(b.agent.auto_edits)
        self.assertTrue(app().agent.auto_edits)

    def test_allow_all_from_the_approval_card_is_saved_right_away(self):
        self.agent([])
        def app():
            return pc.App(pygame.Surface((pc.W, pc.H)), headless=True,
                          workspace=str(self.d.ws), read_root=str(self.d.base),
                          config_dir=str(self.d.cfg), api_url=self.fake.url)
        a = app()
        t = threading.Thread(target=a.agent.ask, args=("command", "Run", ["make"]))
        t.start()
        end = time.time() + 5
        while not a.agent.pending and time.time() < end:
            time.sleep(0.01)
        a.agent.answer("always")
        t.join(5)
        a.state = "chat"
        a.input.pressed = set()
        a.update()                          # the next frame saves it
        b = app()                           # e.g. the app was killed mid-turn
        self.assertTrue(b.agent.auto_commands)
        self.assertFalse(b.agent.auto_edits)


def guess_reply(text, stop="end_turn"):
    return ("json", {"type": "message", "role": "assistant", "model": pc.GUESS_MODEL,
                     "content": [{"type": "text", "text": text}] if text else [],
                     "stop_reason": stop,
                     "usage": {"input_tokens": 300, "output_tokens": 6,
                               "cache_read_input_tokens": 1500}})


class GuesserTests(unittest.TestCase):
    def setUp(self):
        self.fake = None
        self.cost = 0.0

    def tearDown(self):
        if self.fake:
            self.fake.close()

    def guesser(self, script):
        self.fake = FakeApi(script)

        def add(d):
            self.cost += d
        self.stops = []
        return pc.Guesser("sk-test", self.fake.url, on_cost=add, on_stop=self.stops.append)

    def test_asks_haiku_with_the_draft_and_the_chat(self):
        g = self.guesser([guess_reply("paddle, ball\nBALL_SPEED extra")])
        words = g.ask("Make the ", "", "User: hi\n\nClaude: The paddle is wide.")
        self.assertEqual(words, ["paddle ball BALL_SPEED", "extra"])
        req = self.fake.requests[0]
        h = {k.lower(): v for k, v in req["headers"].items()}
        self.assertEqual(h["x-api-key"], "sk-test")
        self.assertEqual(h["anthropic-version"], pc.API_VERSION)
        b = req["body"]
        self.assertEqual(b["model"], "claude-haiku-5-5")
        self.assertEqual(b["thinking"], {"type": "disabled"})
        self.assertEqual(b["output_config"], {"effort": "low"})
        for field in ("fallbacks", "temperature", "stream"):
            self.assertNotIn(field, b)
        chat, draft = b["messages"][0]["content"]
        self.assertIn("The paddle is wide.", chat["text"])
        self.assertEqual(chat["cache_control"], {"type": "ephemeral"})
        self.assertEqual(draft["text"], "<before_cursor>Make the </before_cursor>")
        self.assertAlmostEqual(self.cost, (300 * 0.10 + 6 * 0.50 + 1500 * 0.01) / 1e6)

    def test_text_after_the_cursor_is_sent_and_no_chat_no_chat_block(self):
        g = self.guesser([guess_reply("the")])
        g.ask("make ", "paddle smaller", "")
        content = self.fake.requests[0]["body"]["messages"][0]["content"]
        self.assertEqual(len(content), 1)
        self.assertIn("<after_cursor>paddle smaller</after_cursor>", content[0]["text"])

    def test_a_declined_request_gives_no_words(self):
        g = self.guesser([guess_reply("", stop="refusal")])
        self.assertEqual(g.ask("x ", "", ""), [])

    def test_a_custom_server_gets_openai_requests_with_a_bearer_key(self):
        self.fake = FakeApi([("json", {"choices": [{"message": {"content": "paddle, ball"}}]})])
        g = pc.Guesser("sk-own", self.fake.url, custom_model="qwen2.5-coder-7b")
        self.assertEqual(g.ask("Make the ", "", ""), ["paddle ball"])
        req = self.fake.requests[0]
        h = {k.lower(): v for k, v in req["headers"].items()}
        self.assertEqual(h["authorization"], "Bearer sk-own")
        self.assertNotIn("x-api-key", h)
        b = req["body"]
        self.assertEqual(b["model"], "qwen2.5-coder-7b")
        self.assertEqual(b["max_tokens"], 64)
        self.assertIn("three different guesses", b["messages"][0]["content"])
        self.assertEqual(b["messages"][0], {"role": "system", "content": pc.GUESS_PROMPT})
        self.assertIn("<before_cursor>Make the </before_cursor>", b["messages"][1]["content"])
        # Qwen3-style models think by default; the guesses must not
        self.assertEqual(b["chat_template_kwargs"], {"enable_thinking": False})

    def openai_guesser(self, script, model="gpt-5-nano"):
        self.fake = FakeApi(script)
        patch = mock.patch.object(pc, "OPENAI_URL", self.fake.url)
        patch.start()
        self.addCleanup(patch.stop)
        return pc.Guesser("sk-openai", self.fake.url, custom_model=model)

    def test_openai_gets_a_request_its_reasoning_models_accept(self):
        g = self.openai_guesser([("json", {"choices": [{"message": {"content": "ball"}}]})])
        self.assertEqual(g.ask("Make the ", "", ""), ["ball"])
        b = self.fake.requests[0]["body"]
        self.assertEqual(b["max_completion_tokens"], 64)
        self.assertEqual(b["reasoning_effort"], "none")
        for field in ("max_tokens", "temperature", "chat_template_kwargs"):
            self.assertNotIn(field, b)

    def test_a_refused_reasoning_effort_steps_to_what_the_model_offers(self):
        refused = ("status", (400, {"message": "Unsupported value: 'reasoning_effort' does "
                                    "not support 'none' with this model. Supported values "
                                    "are: 'minimal', 'low', 'medium', and 'high'.",
                                    "type": "invalid_request_error"}))
        ok = ("json", {"choices": [{"message": {"content": "paddle"}}]})
        g = self.openai_guesser([refused, ok, ok])
        self.assertEqual(g.ask("Make the ", "", ""), ["paddle"])
        self.assertEqual(self.fake.requests[1]["body"]["reasoning_effort"], "minimal")
        g.ask("Make a ", "", "")              # remembered: no second refusal
        self.assertEqual(len(self.fake.requests), 3)
        self.assertEqual(self.fake.requests[2]["body"]["reasoning_effort"], "minimal")

    def test_a_model_that_only_reasons_low_gets_room_to_answer(self):
        refused = ("status", (400, {"message": "Unsupported value: 'reasoning_effort' does "
                                    "not support 'none' with this model. Supported values "
                                    "are: 'low', 'medium', and 'high'."}))
        g = self.openai_guesser([refused, ("json", {"choices": [{"message": {"content": "a"}}]})])
        g.ask("x ", "", "")
        b = self.fake.requests[1]["body"]
        self.assertEqual(b["reasoning_effort"], "low")
        self.assertEqual(b["max_completion_tokens"], 1024)

    def test_a_model_without_reasoning_gets_no_reasoning_effort(self):
        refused = ("status", (400, {"message": "Unrecognized request argument supplied: "
                                    "reasoning_effort"}))
        g = self.openai_guesser([refused, ("json", {"choices": [{"message": {"content": "a"}}]})],
                                model="gpt-4.1-nano")
        self.assertEqual(g.ask("x ", "", ""), ["a"])
        self.assertNotIn("reasoning_effort", self.fake.requests[1]["body"])

    def test_a_custom_server_that_refuses_fields_gets_them_changed(self):
        self.fake = FakeApi([
            ("status", (400, {"message": "Unsupported parameter: 'max_tokens' is not "
                              "supported with this model. Use 'max_completion_tokens' "
                              "instead."})),
            ("status", (400, {"message": "Unsupported value: 'temperature' does not "
                              "support 0 with this model."})),
            ("status", (400, {"message": "Unrecognized request argument supplied: "
                              "chat_template_kwargs"})),
            ("json", {"choices": [{"message": {"content": "ball"}}]})])
        g = pc.Guesser("", self.fake.url, custom_model="m")
        self.assertEqual(g.ask("x ", "", ""), ["ball"])
        b = self.fake.requests[3]["body"]
        self.assertEqual(b["max_completion_tokens"], 64)
        for field in ("max_tokens", "temperature", "chat_template_kwargs"):
            self.assertNotIn(field, b)

    def test_a_server_that_ignores_the_no_thinking_request_gets_room_to_answer(self):
        # Hetzner's GLM accepts chat_template_kwargs but ignores it: it reasons
        # the whole 64-token budget away and answers with nothing
        reasoned = ("json", {"choices": [{"message": {"content": None,
                                                      "reasoning": "hmm"},
                                          "finish_reason": "length"}]})
        ok = ("json", {"choices": [{"message": {"content": "paddle, ball"},
                                    "finish_reason": "stop"}]})
        self.fake = FakeApi([reasoned, ok, ok])
        g = pc.Guesser("", self.fake.url, custom_model="m")
        self.assertEqual(g.ask("Make the ", "", ""), ["paddle ball"])
        self.assertEqual(self.fake.requests[0]["body"]["max_tokens"], 64)
        self.assertEqual(self.fake.requests[1]["body"]["max_tokens"], 1024)
        g.ask("Make a ", "", "")              # remembered: the next guess starts with room
        self.assertEqual(self.fake.requests[2]["body"]["max_tokens"], 1024)

    def test_a_model_that_answers_nothing_at_all_stops_without_retrying(self):
        # finish_reason "length" with no content at 1024 tokens: no more room to give
        empty = ("json", {"choices": [{"message": {"content": None},
                                       "finish_reason": "length"}]})
        self.fake = FakeApi([empty, empty])
        g = pc.Guesser("", self.fake.url, custom_model="m")
        g.openai_fixes["max_tokens"] = 1024
        self.assertEqual(g.ask("x ", "", ""), [])
        self.assertEqual(len(self.fake.requests), 1)

    def test_a_custom_server_that_reports_what_a_guess_cost_is_tracked(self):
        # OpenRouter puts the price of the request in usage.cost
        self.fake = FakeApi([("json", {"choices": [{"message": {"content": "ball"}}],
                                       "usage": {"prompt_tokens": 10,
                                                 "completion_tokens": 2,
                                                 "cost": "0.00019"}})])
        costs = []
        g = pc.Guesser("sk-own", self.fake.url, custom_model="m", on_cost=costs.append)
        g.ask("Make the ", "", "")
        self.assertEqual(costs, [0.00019])

    def test_a_server_that_reports_no_price_tracks_nothing(self):
        self.fake = FakeApi([("json", {"choices": [{"message": {"content": "ball"}}],
                                       "usage": {"prompt_tokens": 10,
                                                 "completion_tokens": 2}})])
        costs = []
        g = pc.Guesser("sk-own", self.fake.url, custom_model="m", on_cost=costs.append)
        g.ask("Make the ", "", "")
        self.assertEqual(costs, [0.0])

    def test_no_quota_stops_the_guesses_instead_of_waiting(self):
        g = self.openai_guesser([("status", (429, {
            "type": "insufficient_quota",
            "message": "You exceeded your current quota, please check your plan and "
                       "billing details."}))])
        with self.assertRaises(pc.ApiError) as cm:
            g.ask("x ", "", "")
        self.assertFalse(cm.exception.retry)
        self.assertIn("no credits", str(cm.exception))

    def test_an_unrelated_bad_request_still_stops_the_guesses(self):
        self.fake = FakeApi([("status", (400, {"message": "The model 'gpt-x' does not "
                                               "exist"}))])
        g = pc.Guesser("", self.fake.url, custom_model="gpt-x")
        with self.assertRaises(pc.ApiError):
            g.ask("x ", "", "")
        self.assertEqual(len(self.fake.requests), 1)

    def test_junk_from_a_small_model_never_reaches_the_bar(self):
        # a base model answered with Korean; that is dropped, the good words stay
        self.assertEqual(pc.Guesser.words_from("력력력 paddle ball"), ["paddle ball"])
        self.assertEqual(pc.Guesser.words_from("paddle ball speed"), ["paddle ball speed"])

    def test_guesses_are_at_most_three_words_and_three_of_them(self):
        # the model sometimes answers with half a sentence: cut it at three words
        self.assertEqual(
            pc.Guesser.words_from("make the paddle smaller then add power"),
            ["make the paddle", "smaller then add", "power"])
        self.assertEqual(pc.Guesser.words_from("a b c d e f g h i j k"),
                         ["a b c", "d e f", "g h i"])

    def test_fetch_models_reads_the_servers_model_list(self):
        self.fake = FakeApi([])
        self.assertEqual(pc.fetch_models(self.fake.url, "sk-own"),
                         ["qwen2.5-coder-7b", "llama-3.1-8b"])
        self.assertEqual(self.fake.requests, [])       # a GET, not a POST

        self.assertEqual(self.fake.gets[0]["path"], "/v1/messages/models")

    def test_openrouters_models_are_asked_for_by_use(self):
        self.fake = FakeApi([])
        with mock.patch.object(pc, "is_openrouter", return_value=True):
            pc.fetch_models(self.fake.url, "sk-own")
        self.assertEqual(self.fake.gets[0]["path"], "/v1/messages/models?sort=top-weekly")

    def test_openrouters_list_is_the_most_used_models_then_the_rest_by_name(self):
        self.assertTrue(pc.is_openrouter("https://openrouter.ai/api/v1"))
        self.assertFalse(pc.is_openrouter("http://127.0.0.1:8000/v1"))
        self.assertEqual(
            pc.top_then_alphabetical(["z/top", "b/top", "x/one", "~g/latest", "A/two", "h/m"],
                                     top=2),
            ["z/top", "b/top", "A/two", "~g/latest", "h/m", "x/one"])

    def test_fetch_claude_models_reads_the_models_beside_the_messages_endpoint(self):
        self.fake = FakeApi([])
        self.assertEqual(pc.fetch_claude_models(self.fake.url, "sk-claude"),
                         ["qwen2.5-coder-7b", "llama-3.1-8b"])
        self.assertEqual(self.fake.gets[0]["path"], "/v1/models")
        h = {k.lower(): v for k, v in self.fake.gets[0]["headers"].items()}
        self.assertEqual(h["x-api-key"], "sk-claude")
        self.assertEqual(h["anthropic-version"], pc.API_VERSION)
        self.assertNotIn("authorization", h)
        self.assertEqual(self.fake.requests, [])       # a GET, not a POST

    def test_runs_in_the_background_and_stops_on_a_bad_key(self):
        g = self.guesser([guess_reply("speed faster")])
        g.want("make it ", "", "")
        end = time.time() + 5
        while g.get("make it ", "") is None and time.time() < end:
            time.sleep(0.01)
        self.assertEqual(g.get("make it ", ""), ["speed faster"])
        g.want("make it ", "", "")          # known: not asked again
        self.fake.script.append(("status", (401, {"type": "authentication_error",
                                                  "message": "invalid x-api-key"})))
        g.want("other ", "", "")
        while not g.stopped and time.time() < end:
            time.sleep(0.01)
        self.assertIn("API key", g.stopped)
        self.assertEqual(self.stops, [g.stopped])       # reported once, for the log
        g.want("more ", "", "")             # stopped: no more requests
        time.sleep(0.1)
        self.assertEqual(len(self.fake.requests), 2)


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.font.init()               # no display needed (none exists on the device)

    def setUp(self):
        self.d = Dirs()

    def tearDown(self):
        self.d.cleanup()

    def app(self):
        return pc.App(pygame.Surface((pc.W, pc.H)), headless=True, workspace=str(self.d.ws),
                      read_root=str(self.d.base), config_dir=str(self.d.cfg),
                      api_url="http://127.0.0.1:9/v1/messages")

    def test_a_stopped_guesser_says_why_on_screen(self):
        app = self.app()
        app.settings["openai_key"] = "sk-openai"
        app.settings["guess_provider"] = "openai"
        app.configure_guesser()
        app.guesser.on_stop("This API key's account has no credits left (429). For "
                            "OpenAI, add credits at platform.openai.com under Billing.")
        self.assertIn("Word guesses stopped", app.toast[0])
        app.draw()                          # a long reason wraps instead of overflowing

    def test_every_screen_draws(self):
        for screen in ("chat", "compose", "approve", "menu", "settings", "setup",
                       "guessapi", "capi", "gmodes", "gproviders"):
            app = self.app()
            app.setup_demo(screen)
            app.draw()
            app.run(frames=3)

    def test_starts_without_a_key(self):
        app = self.app()
        self.assertEqual(app.state, "chat")       # no key needed to start
        self.assertIsNotNone(app.agent)
        app.draw()

    def test_sending_without_a_provider_opens_the_coding_api(self):
        app = self.app()
        app.set_draft("make neonbricks harder")
        app.send()
        self.assertEqual(app.state, "capi")      # set one up right here
        self.assertIn("needs an API key", app.toast[0])
        self.assertEqual(app.draft, "make neonbricks harder")   # the draft waits
        app.input.pressed = {"b"}
        app.handle_capi()
        self.assertEqual(app.state, "compose")    # back to the message
        self.assertEqual(app.draft, "make neonbricks harder")

    def test_a_coding_key_in_the_field_starts_the_app(self):
        app = self.app()
        self.assertEqual(app.state, "chat")
        app.settings["claude_key"] = "sk-own"      # Claude's key in the field
        self.assertTrue(app.start_agent())
        self.assertEqual(app.agent.api.key, "sk-own")
        self.assertIsNotNone(app.guesser)          # the key is shared: guesses too
        self.assertIsNone(app.guesser.custom_model)

    def test_the_claude_key_field_is_used_for_claude(self):
        app = self.app()
        app.settings["claude_key"] = "sk-claude"
        app.configure_guesser()
        self.assertIsNone(app.guesser.custom_model)     # Claude Haiku
        self.assertEqual(app.guesser.key, "sk-claude")  # the field
        app.settings["claude_key"] = ""
        app.configure_guesser()
        self.assertIsNone(app.guesser)                  # no key: no guesses

    def test_each_screen_keeps_its_own_model_per_provider(self):
        app = self.app()
        app.settings["claude_key"] = "sk-claude"
        app.settings["guess_claude_model"] = "claude-haiku-4-5"
        app.settings["code_claude_model"] = "claude-opus-4-5"
        app.configure_guesser()
        self.assertEqual(app.guesser.model, "claude-haiku-4-5")
        app.retarget_agent()
        self.assertEqual(app.agent.model, "claude-opus-4-5")

    def test_the_openai_provider_needs_its_key(self):
        app = self.app()
        app.settings["code_provider"] = "openai"
        self.assertFalse(app.provider_ready("openai"))
        app.retarget_agent()
        self.assertIs(type(app.agent.api), pc.Api)      # keeps Claude until ready
        app.settings["openai_key"] = "sk-openai"
        self.assertTrue(app.provider_ready("openai"))
        app.retarget_agent()
        self.assertIs(type(app.agent.api), pc.ResponsesApi)     # OpenAI: /responses
        self.assertEqual(app.agent.api.url, pc.OPENAI_URL)
        self.assertEqual(app.agent.price, (0.0, 0.0, 0.0, 0.0))

    def test_the_model_row_offers_the_providers_models(self):
        app = self.app()
        app.settings["claude_key"] = "sk-claude"
        app.open_capi()
        app.gapi_sel = [n for n, (name, _) in enumerate(app.api_fields())
                        if name == "code_claude_model"][0]
        app.input.pressed = {"a"}
        app.handle_capi()
        self.assertEqual(app.state, "gmodes")
        app.input.pressed = {"b"}
        app.handle_gmodes()
        self.assertEqual(app.state, "capi")

    def test_without_a_key_the_model_row_is_typed_by_hand(self):
        app = self.app()
        app.open_capi()
        app.gapi_sel = [n for n, (name, _) in enumerate(app.api_fields())
                        if name == "code_claude_model"][0]
        app.input.pressed = {"a"}
        app.handle_capi()
        self.assertEqual(app.state, "capi")
        self.assertEqual(app.gapi_edit, "code_claude_model")

    def test_the_old_settings_migrate_to_providers(self):
        (self.d.cfg / "settings.json").write_text(json.dumps({
            "guess_use_api": True, "guess_url": "http://127.0.0.1:8000/v1",
            "guess_key": "sk-guess", "guess_model": "qwen2.5-coder-7b",
            "code_key": "sk-claude", "code_model": "claude-opus-4-5"}))
        app = self.app()
        self.assertEqual(app.settings["guess_provider"], "custom1")
        self.assertEqual(app.settings["custom1_url"], "http://127.0.0.1:8000/v1")
        self.assertEqual(app.settings["custom1_key"], "sk-guess")
        self.assertEqual(app.settings["guess_custom1_model"], "qwen2.5-coder-7b")
        self.assertEqual(app.settings["code_provider"], "claude")
        self.assertEqual(app.settings["claude_key"], "sk-claude")
        self.assertEqual(app.settings["code_claude_model"], "claude-opus-4-5")
        self.assertEqual(app.guesser.custom_model, "qwen2.5-coder-7b")
        self.assertIs(type(app.agent.api), pc.Api)
        self.assertEqual(app.agent.api.key, "sk-claude")

    def test_the_old_claude_guesses_switch_migrates(self):
        (self.d.cfg / "settings.json").write_text('{"claude_guesses": false}')
        app = self.app()
        self.assertFalse(app.settings["word_guesses"])

    def test_suggestions_complete_the_word_being_typed(self):
        w = pc.Suggester()
        self.assertIn("level", w.suggest("lev"))
        self.assertEqual(w.suggest("Lev")[0], "Level")         # keeps the capital
        self.assertIn("the", w.suggest("teh"))                 # one typo away
        self.assertEqual(w.suggest(""), [])
        self.assertEqual(w.suggest("3d"), [])
        w.set_chat(["Edit BALL_SPEED in neonbricks/neonbricks.pygame"])
        self.assertEqual(w.suggest("BALL")[0], "BALL_SPEED")
        self.assertEqual(w.suggest("neo")[0], "neonbricks")

    def test_a_word_list_file_adds_words_and_real_words_get_no_typo_fixes(self):
        self.assertIn("fix", pc.Suggester().suggest("fit"))       # "fit" is unknown
        path = self.d.base / "words.txt"
        path.write_text("# comment\nthe\nwith\nfirst\nfit\nfits\nfitness\nfitting\n")
        w = pc.Suggester(words_file=str(path))
        self.assertEqual(w.suggest("fit"), ["fits", "fitness", "fitting"])
        path.write_text("fit\n")                       # a word, nothing to finish it
        self.assertEqual(pc.Suggester(words_file=str(path)).suggest("fit"), [])
        self.assertEqual(pc.Suggester(words_file=str(self.d.base / "none")).suggest("xq"),
                         [])

    @unittest.skipUnless(os.path.exists(REAL_WORDS_FILE), "no words.txt; see make_wordlist")
    def test_the_shipped_word_list(self):
        w = pc.Suggester(words_file=REAL_WORDS_FILE)
        self.assertIn("fits", w.suggest("fit"))
        self.assertIn("the", w.suggest("teh"))
        self.assertNotIn("with", w.suggest("fit"))

    def test_suggestions_learn_what_the_user_sends(self):
        path = str(self.d.cfg / "words.json")
        w = pc.Suggester(path)
        self.assertNotIn("zorblax", w.suggest("zor"))
        w.learn("Give zorblax more lives. zorblax!")
        self.assertEqual(w.suggest("zo")[0], "zorblax")
        self.assertEqual(pc.Suggester(path).suggest("zo")[0], "zorblax")   # saved

    def test_menu_button_opens_the_menu_from_the_keyboard(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("make the ")
        app.input.pressed = {"menu"}
        app.handle_compose()
        self.assertEqual(app.state, "menu")
        self.assertEqual(app.menu_items()[0][1], "Back to the keyboard")
        app.draw()                          # the keyboard shows behind the menu
        app.handle_menu()                   # Menu again closes it
        self.assertEqual(app.state, "compose")
        self.assertEqual(app.draft, "make the ")
        app.input.pressed = {"select"}      # Select still goes back to the chat
        app.handle_compose()
        self.assertEqual(app.state, "chat")
        app.input.pressed = {"menu"}
        app.handle_chat()
        self.assertEqual(app.menu_items()[0][1], "Back to the chat")
        app.handle_menu()
        self.assertEqual(app.state, "chat")

    def test_the_menu_from_the_keyboard_offers_back_to_the_chat(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("make the ")
        app.input.pressed = {"menu"}
        app.handle_compose()
        labels = [label for _, label, _ in app.menu_items()]
        self.assertEqual(labels[0], "Back to the keyboard")
        self.assertEqual(labels[1], "Back to the chat")
        app.menu_sel = 1
        app.input.pressed = {"a"}
        app.handle_menu()
        self.assertEqual(app.state, "chat")
        self.assertEqual(app.draft, "make the ")   # the draft waits for the keyboard

    def test_the_guesses_switch_is_saved(self):
        app = self.app()
        app.state = "settings"
        app.set_sel = [k for k, *_ in app.settings_items()].index("guesses")
        app.input.pressed = {"a"}
        app.handle_settings()
        self.assertFalse(app.settings["word_guesses"])
        self.assertFalse(self.app().settings["word_guesses"])

    def test_the_guess_api_opens_from_the_settings_screen(self):
        app = self.app()
        app.state = "settings"
        app.set_sel = [k for k, *_ in app.settings_items()].index("gapi")
        app.input.pressed = {"a"}
        app.handle_settings()
        self.assertEqual(app.state, "guessapi")
        app.input.pressed = {"b"}
        app.handle_guessapi()
        self.assertEqual(app.state, "settings")   # back on the settings screen
        self.assertEqual(app.settings_items()[app.set_sel][0], "gapi")

    def test_the_menu_opens_the_settings_screen(self):
        app = self.app()
        app.state = "menu"
        app.menu_sel = [k for k, *_ in app.menu_items()].index("settings")
        app.input.pressed = {"a"}
        app.handle_menu()
        self.assertEqual(app.state, "settings")
        app.input.pressed = {"b"}
        app.handle_settings()
        self.assertEqual(app.state, "menu")       # back on the menu, on Settings
        self.assertEqual(app.menu_items()[app.menu_sel][0], "settings")

    def test_effort_cycles_on_the_settings_screen(self):
        app = self.app()
        app.state = "settings"
        app.set_sel = [k for k, *_ in app.settings_items()].index("effort")
        start = app.agent.effort
        app.input.pressed = {"right"}
        app.handle_settings()
        self.assertEqual(app.agent.effort,
                         pc.EFFORTS[pc.EFFORTS.index(start) + 1])
        app.input.pressed = {"left"}
        app.handle_settings()
        self.assertEqual(app.agent.effort, start)

    def test_the_guess_api_settings_survive_a_restart(self):
        app = self.app()
        app.settings["guess_provider"] = "custom1"
        app.settings["custom1_url"] = "http://127.0.0.1:8000/v1"
        app.settings["custom1_key"] = "sk-own"
        app.settings["guess_custom1_model"] = "qwen2.5-coder-7b"
        app.save_settings()
        again = self.app()
        self.assertEqual(again.settings["custom1_url"], "http://127.0.0.1:8000/v1")
        self.assertEqual(again.settings["custom1_key"], "sk-own")
        self.assertEqual(again.settings["guess_custom1_model"], "qwen2.5-coder-7b")
        self.assertEqual(again.guesser.custom_model, "qwen2.5-coder-7b")
        self.assertEqual(again.guesser.url, "http://127.0.0.1:8000/v1")

    def test_settings_are_saved_as_formatted_json(self):
        app = self.app()
        app.save_settings()
        text = (self.d.cfg / "settings.json").read_text()
        self.assertIn('\n  "claude_key"', text)        # indented, one key per line
        self.assertEqual(json.loads(text), app.settings)

    def test_typing_a_url_by_hand_switches_the_guesser_over(self):
        app = self.app()
        app.settings["claude_key"] = "sk-claude"
        app.configure_guesser()
        self.assertIsNone(app.guesser.custom_model)     # Claude Haiku by default
        app.open_guessapi()
        app.gapi_sel = 0                                # the Provider row
        app.input.pressed = {"a"}
        app.handle_guessapi()                           # the provider picker opens
        self.assertEqual(app.state, "gproviders")
        app.input.pressed = {"down"}
        app.handle_gproviders()
        app.input.pressed = {"down"}
        app.handle_gproviders()                         # Custom 1
        app.input.pressed = {"a"}
        app.handle_gproviders()
        self.assertEqual(app.state, "guessapi")
        self.assertIn("custom1_url", [n for n, _ in app.api_fields()])
        app.gapi_edit, app.gapi_buf = "custom1_url", " http://127.0.0.1:8000/v1 "
        app.gapi_done()
        self.assertEqual(app.settings["custom1_url"], "http://127.0.0.1:8000/v1")
        self.assertIsNotNone(app.guesser.custom_model)  # now the own server
        app.save_settings()
        self.assertEqual(self.app().guesser.url, "http://127.0.0.1:8000/v1")

    def test_the_coding_api_opens_from_the_settings_screen(self):
        app = self.app()
        app.state = "settings"
        app.set_sel = [k for k, *_ in app.settings_items()].index("capi")
        app.input.pressed = {"a"}
        app.handle_settings()
        self.assertEqual(app.state, "capi")
        app.input.pressed = {"b"}
        app.handle_capi()
        self.assertEqual(app.state, "settings")   # back on the settings screen
        self.assertEqual(app.settings_items()[app.set_sel][0], "capi")

    def test_the_coding_api_settings_survive_a_restart(self):
        app = self.app()
        app.settings["code_provider"] = "custom1"
        app.settings["custom1_url"] = "http://127.0.0.1:8000/v1"
        app.settings["custom1_key"] = "sk-own"
        app.settings["code_custom1_model"] = "qwen2.5-coder-7b"
        app.save_settings()
        again = self.app()
        self.assertEqual(again.settings["custom1_url"], "http://127.0.0.1:8000/v1")
        api = again.agent.api
        self.assertIs(type(api), pc.OpenAiApi)
        self.assertEqual(api.url, "http://127.0.0.1:8000/v1")
        self.assertEqual(api.key, "sk-own")
        self.assertEqual(api.model, "qwen2.5-coder-7b")
        self.assertEqual(again.agent.price, (0.0, 0.0, 0.0, 0.0))

    def test_typing_a_coding_url_switches_the_agent_over(self):
        app = self.app()
        self.assertIs(type(app.agent.api), pc.Api)      # Claude by default
        app.open_capi()
        app.gapi_sel = 0                                # the Provider row
        app.input.pressed = {"a"}
        app.handle_capi()                               # the provider picker opens
        self.assertEqual(app.state, "gproviders")
        app.input.pressed = {"down"}
        app.handle_gproviders()
        app.input.pressed = {"down"}
        app.handle_gproviders()                         # Custom 1
        app.input.pressed = {"a"}
        app.handle_gproviders()
        self.assertEqual(app.settings["code_provider"], "custom1")
        app.gapi_edit, app.gapi_buf = "custom1_url", " http://127.0.0.1:8000/v1 "
        app.gapi_done()
        self.assertEqual(app.settings["custom1_url"], "http://127.0.0.1:8000/v1")
        self.assertIs(type(app.agent.api), pc.OpenAiApi)
        self.assertEqual(app.agent.price, (0.0, 0.0, 0.0, 0.0))
        app.save_settings()
        self.assertIs(type(self.app().agent.api), pc.OpenAiApi)

    def test_the_coding_api_starts_without_an_anthropic_key(self):
        app = self.app()
        self.assertEqual(app.state, "chat")
        app.settings["code_provider"] = "custom1"
        app.settings["custom1_url"] = "http://127.0.0.1:8000/v1"
        app.settings["code_custom1_model"] = "qwen2.5-coder-7b"
        self.assertTrue(app.start_agent())
        self.assertEqual(app.state, "chat")
        self.assertIs(type(app.agent.api), pc.OpenAiApi)
        self.assertEqual(app.agent.api.model, "qwen2.5-coder-7b")

    def test_a_message_goes_out_once_the_provider_is_set_up(self):
        fake = FakeApi([("openai", [openai_chunk(delta={"content": "ok"}),
                                    openai_chunk(finish="stop")])])
        self.addCleanup(fake.close)
        app = self.app()
        app.settings["code_provider"] = "custom1"
        app.set_draft("hi")
        app.send()
        self.assertEqual(app.state, "capi")       # Custom 1 needs a server URL
        self.assertIn("needs a server URL", app.toast[0])
        app.gapi_edit, app.gapi_buf = "custom1_url", fake.url
        app.gapi_done()
        self.assertIs(type(app.agent.api), pc.OpenAiApi)
        app.input.pressed = {"b"}
        app.handle_capi()
        self.assertEqual(app.state, "compose")    # the draft waited for the URL
        app.send()
        self.assertEqual(app.state, "chat")
        end = time.time() + 10
        while app.agent.running and time.time() < end:
            time.sleep(0.01)
        self.assertFalse(app.agent.running)
        self.assertEqual(len(fake.requests), 1)
        self.assertTrue(fake.requests[0]["body"]["messages"][-1]["content"]
                        .endswith("hi"))

    def test_draft_lines_cover_the_text(self):
        font = pygame.font.Font(None, 15)
        text = "word " * 60 + "\n\n" + "x" * 200 + "\nend"
        spans = pc.wrap_spans(font, text, 200)
        for a, b in spans:
            self.assertLessEqual(font.size(text[a:b])[0], 200)
        joined = "".join(text[a:b] for a, b in spans)
        self.assertEqual(joined.replace(" ", ""), text.replace(" ", "").replace("\n", ""))
        self.assertEqual(spans[-1], (len(text) - 3, len(text)))
        app = self.app()                    # a cursor anywhere draws
        app.state = "compose"
        app.set_draft(text)
        for c in (0, 7, 300, 320, len(text)):
            app.cursor = c
            app.draw()

    def test_quick_prompts_name_the_games(self):
        app = self.app()
        self.assertIn("Make neonbricks a little harder.", app.quick_prompts())

    def test_long_text_wraps_inside_the_chat(self):
        app = self.app()
        app.transcript.add("assistant", "word " * 200 + "\n```\n" + "x" * 300 + "\n```")
        rows = app.all_rows()
        font = app.font(15)
        for text, style, *_ in rows:
            if style == "body":
                self.assertLessEqual(font.size(text)[0], pc.CHAT_W)
        self.assertTrue(any(s == "code" for _, s, *_ in rows))


def texts(slots):
    """A bar's slots as text, None for an empty one."""
    return [s.text if s else None for s in slots]


class KeyboardTests(unittest.TestCase):
    """The on-screen keyboard, the draft's phone-keyboard habits and the bar."""

    @classmethod
    def setUpClass(cls):
        pygame.font.init()

    def setUp(self):
        self.d = Dirs()

    def tearDown(self):
        self.d.cleanup()

    def app(self):
        return pc.App(pygame.Surface((pc.W, pc.H)), headless=True, workspace=str(self.d.ws),
                      read_root=str(self.d.base), config_dir=str(self.d.cfg),
                      api_url="http://127.0.0.1:9/v1/messages")

    def draft(self, text="", path=None):
        d = pc.Draft(pc.Suggester(path))
        d.set(text)
        return d

    # ---------------------------------------------------------- keys
    def test_keyboard_moves_to_the_nearest_key_and_wraps_around_rows(self):
        kb = pc.Keyboard()
        kb.row, kb.col = 3, 5               # "n"
        kb.move(0, 1)
        self.assertEqual(kb.key(), "SPACE")
        kb.move(0, -1)
        self.assertIn(kb.key(), "cvbnm")
        kb.row, kb.col = 1, 0               # "q": left wraps to "p"
        kb.move(-1, 0)
        self.assertEqual(kb.key(), "p")
        kb.move(1, 0)
        self.assertEqual(kb.key(), "q")
        kb.row, kb.col = 0, 10              # top right: up is the word bar's right slot
        kb.move(0, -1)
        self.assertEqual((kb.row, kb.col), (-1, 2))
        kb.move(0, -1)                      # above it: the multi-word bar
        self.assertEqual((kb.row, kb.col), (-2, 1))
        kb.move(0, -1)                      # nothing above that
        self.assertEqual(kb.row, -2)
        kb.move(1, 0)
        self.assertEqual(kb.col, 0)         # the bar wraps too

    def test_press_maps_the_two_bars(self):
        kb = pc.Keyboard()
        kb.row, kb.col = -1, 2              # the word bar
        self.assertEqual(kb.press(), ("pick", 2))
        kb.row, kb.col = -2, 0              # the multi-word bar above it
        self.assertEqual(kb.press(), ("pick2", 0))
        kb.row, kb.col = -2, 5              # clamped to the bar's slots
        self.assertEqual(kb.press(), ("pick2", 1))

    def test_shift_is_for_one_letter_and_twice_locks_capitals(self):
        kb = pc.Keyboard()
        kb.row, kb.col = 1, 0
        kb.shift = True
        self.assertEqual(kb.press(), "Q")
        self.assertEqual(kb.press(), "q")
        kb.row, kb.col = 4, 0               # SHIFT
        kb.press(now=10.0)
        self.assertTrue(kb.shift)
        kb.press(now=10.2)                  # quickly again: caps lock
        self.assertTrue(kb.caps)
        self.assertEqual(kb.label("SHIFT"), "CAPS")
        kb.row, kb.col = 1, 0
        self.assertEqual(kb.press() + kb.press(), "QQ")
        kb.row, kb.col = 4, 0
        kb.press(now=20.0)                  # once more: off
        self.assertFalse(kb.caps or kb.shift)
        kb.press(now=30.0)
        kb.press(now=31.0)                  # slowly: on, then off
        self.assertFalse(kb.caps or kb.shift)

    def test_key_neighbours_are_the_likely_typos(self):
        self.assertEqual(pc.KEY_NEAR["s"], {"a", "d", "w", "x"})
        self.assertIn("p", pc.KEY_NEAR["q"])          # rows wrap

    # ---------------------------------------------------------- editing
    def test_draft_edits_at_the_cursor(self):
        d = self.draft("helo")
        d.move(-1)
        d.type("l")
        self.assertEqual((d.text, d.cursor), ("hello", 4))
        d.move(-10)
        d.backspace()                       # nothing before the cursor
        self.assertEqual(d.text, "hello")
        d.move(2)
        d.backspace()
        self.assertEqual((d.text, d.cursor), ("hllo", 1))
        d.move(99)
        self.assertEqual(d.cursor, 4)
        d.set("x" * (pc.MAX_DRAFT - 1))
        d.move(-5)
        d.type("abc")                       # only one character fits
        self.assertEqual(len(d.text), pc.MAX_DRAFT)
        self.assertEqual(d.text[-6:], "axxxxx")

    def test_delete_word(self):
        d = self.draft("make it faster,  now")
        d.delete_word()
        self.assertEqual(d.text, "make it faster,  ")
        d.delete_word()                     # the spaces, then the comma
        self.assertEqual(d.text, "make it faster")
        d.delete_word()
        self.assertEqual(d.text, "make it ")
        d.set("a\n")
        d.delete_word()
        self.assertEqual(d.text, "a")

    def test_two_spaces_make_a_full_stop(self):
        d = self.draft("It works")
        d.type("  ")
        self.assertEqual(d.text, "It works. ")
        d.type(" ")                         # a third is just a space
        self.assertEqual(d.text, "It works.  ")
        d.set("x = (")
        d.type("  ")
        self.assertEqual(d.text, "x = (  ")

    def test_l2_r2_move_the_cursor(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("abc")
        app.input.pressed = {"l2"}
        app.handle_compose()
        app.handle_compose()
        self.assertEqual(app.cursor, 1)
        app.input.pressed = {"r2"}
        app.handle_compose()
        self.assertEqual(app.cursor, 2)

    def test_holding_b_deletes_whole_words(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("make the paddle")
        app.input.pressed = {"b"}
        app.handle_compose()
        self.assertEqual(app.draft, "make the paddl")
        app.input.held = {"b"}
        app.input.since["b"] = time.time() - 2
        app.handle_compose()
        self.assertEqual(app.draft, "make the ")

    def test_shift_goes_on_at_the_start_of_a_sentence(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("")
        self.assertTrue(app.kb.shift)
        app.kb.row, app.kb.col = 1, 4       # "t"
        app.input.pressed = {"a"}
        app.handle_compose()
        self.assertEqual(app.draft, "T")
        self.assertFalse(app.kb.shift)
        app.set_draft("Done. ")
        self.assertTrue(app.kb.shift)
        app.set_draft("file.py")            # no space after the dot: no sentence end
        self.assertFalse(app.kb.shift)
        app.set_draft("Done.\n")
        self.assertTrue(app.kb.shift)
        app.kb.caps = True                  # locked capitals stay
        app.set_draft("x")
        self.assertTrue(app.kb.caps)

    # ---------------------------------------------------------- finishing words
    def test_suggestions_complete_the_word_and_y_takes_the_middle_one(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("make it harder on later lev")
        slots = app.bar_slots()[0]
        best = slots[1].text
        self.assertTrue(best.startswith("lev"))
        self.assertEqual(slots[1].kind, "word")
        app.input.pressed = {"y"}
        app.handle_compose()
        self.assertEqual(app.draft, f"make it harder on later {best} ")
        self.assertEqual(app.cursor, len(app.draft))
        app.field.type(",")                 # punctuation goes before the added space
        self.assertEqual(app.draft, f"make it harder on later {best}, ")
        app.set_draft("(")                  # nothing to suggest: Y is shift
        app.kb.shift = False
        app.handle_compose()
        self.assertTrue(app.kb.shift)

    def test_suggestion_replaces_only_the_word_before_the_cursor(self):
        d = self.draft("the lev is hard")
        d.cursor = 7                        # right after "lev"
        self.assertTrue(d.pick(pc.Pick("level", "word")))
        self.assertEqual((d.text, d.cursor), ("the level is hard", 10))
        d.cursor = 6                        # inside "level": no suggestions there
        self.assertEqual(texts(d.bar()), [None, None, None])
        self.assertFalse(d.pick(pc.Pick("x", "word")))

    def test_words_before_rank_the_completions(self):
        w = pc.Suggester()
        w.set_chat([], 1, ["Hit the ball. Hit the ball again."])
        self.assertEqual(w.suggest("b", context=["hit", "the"])[0], "ball")
        self.assertNotEqual(w.suggest("b")[0], "ball")

    def test_bar_is_a_row_above_the_keys(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("lev")
        kb = app.kb
        kb.row, kb.col = -1, 1              # the middle slot: the best word
        best = app.bar_slots()[0][1].text
        app.input.pressed = {"a"}
        app.handle_compose()
        self.assertEqual(app.draft, best + " ")
        app.draw()

    # ---------------------------------------------------------- autocorrect
    def test_space_fixes_a_typo_and_b_undoes_it(self):
        path = str(self.d.cfg / "words.json")
        d = self.draft("Make teh", path)
        self.assertEqual([(s.text, s.kind) for s in d.bar()],
                         [("teh", "keep"), ("the", "fix"), (d.bar()[2].text, "word")])
        d.type(" ")
        self.assertEqual(d.text, "Make the ")
        self.assertTrue(d.backspace())      # right after: undo, and keep the word
        self.assertEqual(d.text, "Make teh")
        d.type(" ")
        self.assertEqual(d.text, "Make teh ")
        self.assertIsNone(self.draft("teh", path).fix())      # learned for good
        d = self.draft("fix teh")
        d.type(",")                         # punctuation fixes too
        self.assertEqual(d.text, "fix the,")
        d.type("x")
        d.backspace()                       # not right after: an ordinary delete
        self.assertEqual(d.text, "fix the,")

    def test_picking_the_word_as_typed_keeps_it(self):
        d = self.draft("add teh")
        keep = d.bar()[0]
        self.assertEqual(keep.kind, "keep")
        d.pick(keep)
        self.assertEqual(d.text, "add teh ")
        self.assertIsNone(d.words.correction("teh"))

    def test_what_autocorrect_fixes(self):
        w = pc.Suggester()
        self.assertEqual(w.correction("levrl"), "level")      # a neighbouring key
        self.assertEqual(w.correction("Levrl"), "Level")
        self.assertEqual(w.correction("gamee"), "game")       # a key pressed twice
        self.assertEqual(w.correction("dont"), "don't")
        self.assertEqual(w.correction("im"), "I'm")
        self.assertEqual(w.correction("i"), "I")
        for typed in ("level", "levpl", "BALL", "SPED", "ballSped", "x2", "a", "qq", "zorblax"):
            self.assertIsNone(w.correction(typed), typed)
        w.set_chat(["The sprite_sheet and the paddel."])
        self.assertIsNone(w.correction("paddel"))             # the chat's words are words

    def test_code_is_never_fixed(self):
        d = self.draft("open main.pyy")
        self.assertIsNone(d.fix())
        d.set("cd /userdata/teh")
        self.assertIsNone(d.fix())
        d.set("teh")
        d.autocorrect = False
        self.assertIsNone(d.fix())
        d.type(" ")
        self.assertEqual(d.text, "teh ")

    def test_the_autocorrect_switch_is_saved(self):
        app = self.app()
        app.state = "settings"
        app.set_sel = [k for k, *_ in app.settings_items()].index("autocorrect")
        app.input.pressed = {"a"}
        app.handle_settings()
        self.assertFalse(app.field.autocorrect)
        self.assertFalse(self.app().field.autocorrect)

    # ---------------------------------------------------------- next words
    def test_next_word_is_guessed_between_words(self):
        d = self.draft("")                  # a new sentence: capitalized starters
        self.assertEqual(texts(d.bar()), ["Can", "I", "Please"])
        d.set("make the")
        self.assertTrue(all(w.startswith("the") for w in texts(d.bar()) if w))
        d.type(" ")
        self.assertEqual(d.bar()[1].text, "game")
        d.set("Done.")                      # after a full stop: a space, then the word
        self.assertTrue(d.pick(pc.Pick("Can", "next")))
        self.assertEqual(d.text, "Done. Can ")
        d.set("yes,")
        self.assertTrue(d.pick(pc.Pick("go", "next")))
        self.assertEqual(d.text, "yes, go ")
        d.set("the ball")                   # right before a word: no guesses
        d.cursor = 4
        self.assertEqual(texts(d.bar()), [None, None, None])
        d.set("(")
        self.assertEqual(texts(d.bar()), [None, None, None])

    def test_two_previous_words_guide_the_guess(self):
        w = pc.Suggester()
        w.learn("Make the paddle smaller. Make the paddle wider. Hit the ball.")
        self.assertEqual(w.predict(["make", "the"])[0], "paddle")
        self.assertEqual(w.predict(["hit", "the"])[0], "ball")
        d = pc.Draft(w)
        d.set("Done. Hit the ")             # only the current sentence counts
        self.assertEqual(d.next_word(), (["Hit", "the"], ""))
        self.assertEqual(d.bar()[1].text, "ball")

    def test_next_words_learn_what_the_user_sends(self):
        path = str(self.d.cfg / "words.json")
        w = pc.Suggester(path)
        w.learn("Make zorblax harder. Make zorblax faster.")
        self.assertEqual(w.predict(["make"])[0], "zorblax")
        self.assertEqual(w.predict([])[0], "Make")
        self.assertIn("make", w.learned)    # a sentence's first word is learned plain
        self.assertNotIn("Make", w.learned)
        self.assertEqual(w.suggest("ma")[0], "make")
        w.set_chat([], 1, ["The paddle shrinks. The paddle grows."])
        self.assertEqual(w.predict(["the"])[0], "paddle")
        self.assertEqual(pc.Suggester(path).predict(["make"])[0], "zorblax")   # saved

    def test_shift_capitalizes_the_guess(self):
        app = self.app()
        app.set_draft("make the ")
        app.kb.shift = True
        self.assertEqual(app.bar_slots()[0][1].text, "Game")
        app.pick(app.bar_slots()[0][1])
        self.assertEqual(app.draft, "make the Game ")
        self.assertFalse(app.kb.shift)

    # ---------------------------------------------------------- phrases
    def test_sent_sentences_come_back_as_phrases(self):
        w = pc.Suggester(str(self.d.cfg / "words.json"))
        w.learn("Make the paddle a little bit smaller.")
        d = pc.Draft(w)
        d.set("Please make the ")
        slots, multi = d.bars()
        self.assertEqual([(s.text, s.kind) for s in multi],
                         [("paddle a", "phrase"), ("paddle a little", "phrase")])
        self.assertEqual(slots[1].text, "paddle")      # and the next word fits it
        d.pick(multi[1])
        self.assertEqual(d.text, "Please make the paddle a little ")
        self.assertEqual(d.bar()[1].text, "bit")
        d.set("Now shrink the paddle ")     # two words are enough
        self.assertEqual(d.bars()[1][0].text, "a little")
        d.set("Make the pa")                # the start of the phrase's first word
        self.assertEqual(d.bars()[1][0].text, "paddle a")
        d.pick(d.bars()[1][0])
        self.assertEqual(d.text, "Make the paddle a ")
        d.set("Make the ba")
        self.assertEqual(d.bars()[1], [None, None])
        w.learn("Get rid of the ball now.")
        d.set("I think of the ")            # "of the" is too common to mean anything
        self.assertEqual(d.bars()[1], [None, None])
        loaded = pc.Suggester(str(self.d.cfg / "words.json"))
        self.assertEqual(loaded.phrase(["now", "shrink", "the", "paddle"]),
                         "a little bit smaller.")

    def test_the_multi_word_bar_always_has_two_slots(self):
        d = self.draft("make the ")
        slots, multi = d.bars()
        self.assertEqual(len(slots), pc.BAR_SLOTS)
        self.assertEqual(len(multi), pc.BAR2_SLOTS)
        d.set("zzz qqq")                    # nothing to suggest at all
        self.assertEqual(d.bars()[1], [None, None])

    def test_sent_messages_are_quick_prompts(self):
        app = self.app()
        app.words.learn("Make neonbricks faster.")
        app.words.learn("Add sound.")
        app.words.learn("Make neonbricks faster.")
        prompts = app.quick_prompts()
        self.assertEqual(prompts[:2], ["Make neonbricks faster.", "Add sound."])
        self.assertIn("What can you do here?", prompts)
        app.state = "compose"
        app.input.pressed = {"r1"}
        app.handle_compose()
        self.assertEqual(app.draft, "Make neonbricks faster.")
        app.input.pressed = {"l1"}
        app.handle_compose()
        self.assertEqual(app.draft, "")                 # back to the user's own text
        app.handle_compose()
        self.assertEqual(app.draft, prompts[-1])

    def test_quick_prompts_give_back_the_users_draft(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("Make the ball")
        app.input.pressed = {"r1"}
        app.handle_compose()
        self.assertEqual(app.draft, app.quick_prompts()[0])
        app.input.pressed = {"l1"}
        app.handle_compose()
        self.assertEqual(app.draft, "Make the ball")

    def test_old_words_files_still_load(self):
        path = self.d.cfg / "words.json"
        path.write_text(json.dumps({"version": 1, "words": {"zorblax": 3},
                                    "next": {"make": {"zorblax": 2}}}))
        w = pc.Suggester(str(path))
        self.assertEqual(w.suggest("zo")[0], "zorblax")
        self.assertEqual(w.predict(["make"])[0], "zorblax")
        w.learn("Hello there.")
        data = json.loads(path.read_text())
        self.assertEqual((data["version"], data["history"]), (2, ["Hello there."]))
        path.write_text("{broken")
        self.assertEqual(pc.Suggester(str(path)).history, [])

    # ---------------------------------------------------------- the word guesser's guesses
    def test_api_guesses_come_first_once_the_cursor_rests(self):
        fake = FakeApi([guess_reply("speed lives")])
        try:
            app = self.app()
            app.guesser = pc.Guesser("k", fake.url)
            app.guessing = True
            app.state = "compose"
            app.set_draft("make the ")
            app.input.pressed = set()
            app.handle_compose()            # the cursor just got here
            self.assertEqual(fake.requests, [])
            app.guess_since -= 1            # ...and has rested a while
            app.handle_compose()
            end = time.time() + 5
            while app.guesser.get("make the ", "") is None and time.time() < end:
                time.sleep(0.01)
            self.assertEqual(texts(app.bar_slots()[0]), ["same", "game", "first"])
            self.assertEqual(texts(app.bar_slots()[1]), ["speed lives", None])
            app.field.type("s")             # they still count for the word being typed
            self.assertEqual(app.bar_slots()[1][0].text, "speed lives")
            app.settings["word_guesses"] = False
            app.set_draft("make the ")
            self.assertEqual(app.bar_slots()[0][1].text, "game")
            app.set_draft("make the lev")   # finishing a word: never asks
            app.handle_compose()
            app.guess_since -= 1
            app.handle_compose()
            time.sleep(0.1)
            self.assertEqual(len(fake.requests), 1)
        finally:
            fake.close()

    def test_bar_holds_still_while_highlighted(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("make the ")
        app.guesser = pc.Guesser("k", "http://127.0.0.1:9")
        app.kb.row, app.kb.col = -1, 1      # on the bar's middle slot
        shown = app.bar_slots()
        self.assertEqual(shown[0][1].text, "game")
        app.guesser.results[("make the ", "")] = ["speed", "lives"]   # a late guess
        self.assertEqual(app.bar_slots(), shown)
        app.input.pressed = {"a"}
        app.handle_compose()
        self.assertEqual(app.draft, "make the game ")   # what was on screen
        app.set_draft("make the ")          # the draft changed: the guess shows up
        self.assertEqual(app.bar_slots()[0][1].text, "speed")
        app.kb.row = 0                      # off the bar it follows along too
        app.guesser.results[("make the ", "")] = ["lives"]
        self.assertEqual(app.bar_slots()[0][1].text, "lives")

    def test_compose_draws_every_kind_of_slot(self):
        app = self.app()
        app.setup_demo("compose")
        app.words.learn("Make the paddle a little bit smaller.")
        for text in ("Make teh", "Make the ", "", "make the lev"):
            app.set_draft(text)
            app.draw()
        app.kb.caps = True
        app.kb.row, app.kb.col = -1, 0
        app.draw()

    def test_compose_draws_the_bars_with_api_guesses(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("make the ")
        app.guesser = pc.Guesser("k", "http://127.0.0.1:9")
        app.guesser.results[("make the ", "")] = ["speed lives"]
        app.kb.row, app.kb.col = -2, 0      # on the multi-word bar
        app.draw()
        app.kb.row, app.kb.col = -1, 1      # on the word bar's best slot
        app.draw()

    @unittest.skipUnless(os.path.exists(REAL_WORDS_FILE), "no words.txt; see make_wordlist")
    def test_autocorrect_with_the_shipped_word_list(self):
        w = pc.Suggester(words_file=REAL_WORDS_FILE)
        self.assertEqual(w.correction("teh"), "the")
        self.assertEqual(w.correction("wont"), "won't")
        self.assertEqual(w.correction("realy"), "really")
        for typed in ("fit", "pygame", "its", "well", "id", "ill", "lets", "sprite"):
            self.assertIsNone(w.correction(typed), typed)


REAL_WORDS_NL = os.path.join(os.path.dirname(REAL_WORDS_FILE), "words-nl.txt")


class DutchTests(unittest.TestCase):
    """Chatting in Dutch (Settings: Language)."""

    @classmethod
    def setUpClass(cls):
        pygame.font.init()

    def setUp(self):
        self.d = Dirs()

    def tearDown(self):
        self.d.cleanup()
        pc.use_language("en")                  # the screens' language is app-wide

    def app(self):
        return pc.App(pygame.Surface((pc.W, pc.H)), headless=True, workspace=str(self.d.ws),
                      read_root=str(self.d.base), config_dir=str(self.d.cfg),
                      api_url="http://127.0.0.1:9/v1/messages")

    def test_every_screen_text_has_a_translation(self):
        """The texts given to tr(), the button hints and the status line, read
        from the source: each has a Dutch version with the same {names}."""
        tree = ast.parse(Path(APP).read_text(encoding="utf-8"))
        texts = set(pc.EFFORTS) | set(pc.PROVIDER_NAMES.values()) | set(pc.MONTHS)

        def strings(node):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                return {node.value}
            if isinstance(node, ast.IfExp):
                return strings(node.body) | strings(node.orelse)
            return set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", getattr(node.func, "attr", ""))
                if name == "tr" and node.args:
                    texts |= strings(node.args[0])
                elif name in ("footer", "hints"):
                    for t in ast.walk(node):
                        if isinstance(t, ast.Tuple) and len(t.elts) == 2:
                            texts |= strings(t.elts[1])
            elif isinstance(node, ast.Assign) and getattr(
                    node.targets[0], "attr", "") == "status":
                texts |= strings(node.value) - {""}
        self.assertGreater(len(texts), 100)
        self.assertEqual(sorted(texts - set(pc.UI_NL)), [])
        for en, nl in pc.UI_NL.items():
            names = [sorted(set(re.findall(r"\{(\w+)\}", t))) for t in (en, nl)]
            self.assertEqual(*names, en)

    def test_the_menus_are_dutch_and_switch_back(self):
        app = self.dutch_app()
        self.assertIn("Instellingen", [label for _, label, _ in app.menu_items()])
        self.assertIn("Alle wijzigingen toestaan: uit",
                      [label for _, label, _ in app.settings_items()])
        app.set_language("en")
        self.assertIn("Settings", [label for _, label, _ in app.menu_items()])

    def test_the_approval_card_is_dutch_but_the_model_gets_english(self):
        app = self.dutch_app()
        (self.d.ws / "g").mkdir()
        (self.d.ws / "g" / "g.pygame").write_text("a = 1\n")
        asked = []

        def ask(kind, title, lines):
            asked.append((title, lines[0]))
            return "yes"
        tools = app.agent.tools
        tools.ask = ask
        path = str(self.d.ws / "g" / "g.pygame")
        out = tools.run({"name": "str_replace_based_edit_tool", "input": {
            "command": "str_replace", "path": path, "old_str": "a = 1", "new_str": "a = 2"}})
        self.assertEqual(asked, [("Wijzigen: g/g.pygame?", "regel 1")])
        self.assertTrue(out[0].startswith("Edited "), out[0])
        tools.run({"name": "bash", "input": {"command": "touch x"}})
        self.assertEqual(asked[-1], ("Deze opdracht uitvoeren?", "touch x"))

    def test_every_dutch_screen_draws(self):
        app = self.dutch_app()
        app.setup_demo("chat")
        app.past = [{"path": "x", "title": "Maak een spel", "when": 0, "count": 1}]
        app.past_sel = 0
        for state in ("chat", "compose", "menu", "settings", "past", "guessapi", "capi",
                      "gproviders", "gmodes", "setup", "error"):
            app.state = state
            app.draw()

    def dutch_app(self):
        app = self.app()
        app.set_language("nl")
        return app

    def shipped(self):
        return pc.Suggester(words_file=REAL_WORDS_NL, loan_file=REAL_WORDS_FILE, lang="nl")

    def test_the_settings_screen_switches_the_language_and_it_is_saved(self):
        app = self.app()
        self.assertEqual(app.settings["language"], "en")
        self.assertNotIn("Dutch", app.agent.system)
        app.set_draft("maak de ba")
        app.state = "settings"
        app.set_sel = [k for k, *_ in app.settings_items()].index("language")
        app.input.pressed = {"a"}
        app.handle_settings()
        self.assertEqual(app.settings_items()[app.set_sel][1], "Taal: Nederlands")
        self.assertEqual(app.draft, "maak de ba")            # the draft stays
        self.assertIs(app.field.words, app.words)
        self.assertIn("Dutch", app.agent.system)
        again = self.app()
        self.assertEqual(again.settings["language"], "nl")
        self.assertEqual(again.words.lang.key, "nl")
        self.assertIn("Dutch", again.agent.system)
        again.state = "settings"
        again.set_sel = app.set_sel
        again.input.pressed = {"left"}
        again.handle_settings()
        self.assertEqual(again.settings["language"], "en")
        self.assertNotIn("Dutch", again.agent.system)
        self.assertEqual(again.kb.layout, pc.LETTERS)

    def test_an_unknown_saved_language_is_english(self):
        (self.d.cfg / "settings.json").write_text('{"language": "xx"}')
        self.assertEqual(self.app().settings["language"], "en")

    def test_the_accents_page(self):
        kb = pc.Keyboard()
        self.assertNotIn(pc.ACCENT_KEY, [k for k, _ in kb.layout[4]])      # English
        kb.accent_key = True
        kb.row, kb.col = 4, 2
        self.assertEqual(kb.key(), pc.ACCENT_KEY)
        self.assertIsNone(kb.press())
        self.assertEqual(kb.key(), "abc")                  # the same spot goes back
        kb.row, kb.col = 0, 1
        self.assertEqual(kb.press(), "\u00eb")
        kb.shift = True
        self.assertEqual(kb.label("\u00eb"), "\u00cb")
        self.assertEqual(kb.press(), "\u00cb")
        kb.row, kb.col = 4, 1                              # on to the symbols
        kb.press()
        self.assertIs(kb.layout, pc.SYMBOLS)
        kb.press()
        self.assertIs(kb.layout, pc.LETTERS_ACCENTS)

    def test_every_key_of_the_accents_page_fits_and_draws(self):
        app = self.dutch_app()
        for accents in (False, True):
            app.kb.accents = accents
            for row in app.kb.rects():
                self.assertLessEqual(row[-1].right, pc.W)
            for state in ("compose", "settings"):
                app.state = state
                app.draw()

    def test_dutch_prompts_and_own_history(self):
        app = self.app()
        app.words.learn("Make it faster")
        app.games = ["neonbricks"]
        app.set_language("nl")
        prompts = app.quick_prompts()
        self.assertIn("Maak neonbricks een beetje moeilijker.", prompts)
        self.assertNotIn("Make it faster", prompts)
        app.words.learn("Maak de bal sneller")
        self.assertTrue((self.d.cfg / "words-nl.json").exists())
        app.set_language("en")
        self.assertEqual(app.quick_prompts()[0], "Make it faster")

    def test_the_packs_have_the_same_prompts(self):
        self.assertEqual([("{game}" in q) for q in pc.QUICK],
                         [("{game}" in q) for q in pc.QUICK_NL])

    def test_the_guesser_hears_the_language_and_keeps_accents(self):
        app = self.app()
        app.settings["claude_key"] = "k"
        app.set_language("nl")
        self.assertIn("Dutch", app.guesser.body("Maak ", "", "")["system"])
        app.settings["guess_provider"] = "custom1"
        app.settings["custom1_url"] = "http://127.0.0.1:9"
        app.configure_guesser()
        self.assertIn("Dutch", app.guesser.openai_body("Maak ", "")["messages"][0]["content"])
        self.assertEqual(pc.Guesser.words_from("idee\u00ebn \ub825 \u00e9\u00e9n"),
                         ["idee\u00ebn \u00e9\u00e9n"])

    def test_builtin_words_work_without_the_list_files(self):
        w = pc.Suggester(lang="nl")
        self.assertIn("snelheid", w.suggest("snel"))
        self.assertIn("Ik", w.predict([]))
        self.assertIn("een", w.predict(["voeg"]))
        self.assertIsNone(w.correction("i"))
        self.assertEqual(w.correction("fotos"), "foto's")

    def test_accents_may_be_left_out(self):
        w = pc.Suggester(lang="nl")
        self.assertIn("idee\u00ebn", w.suggest("ideee"))
        self.assertIn("\u00e9\u00e9n", w.suggest("een"))
        self.assertIsNone(w.correction("een"))
        self.assertIsNone(w.correction("ideee"))             # maybe not finished
        self.assertEqual(w.correction("ideeen"), "idee\u00ebn")
        self.assertEqual(w.correction("Ideeen"), "Idee\u00ebn")
        self.assertIsNone(w.correction("h\u00e9\u00e9l"))           # stress
        w.learn("de caf\u00e9bal")                           # learned words too
        self.assertIn("caf\u00e9bal", w.suggest("cafeb"))

    def test_ij_is_one_letter(self):
        self.assertEqual(pc.capital("ijs"), "IJs")
        self.assertEqual(pc.capital("ik"), "Ik")
        self.assertEqual(pc.match_case("I", "ijs"), "IJs")
        self.assertEqual(pc.match_case("IJ", "ijs"), "IJs")
        if os.path.exists(REAL_WORDS_NL):
            self.assertEqual(self.shipped().correction("Ijs"), "IJs")

    @unittest.skipUnless(os.path.exists(REAL_WORDS_NL), "no words-nl.txt; see make_wordlist")
    def test_the_shipped_dutch_list_fixes_typos(self):
        w = self.shipped()
        for typed, fix in (("eigelijk", "eigenlijk"), ("moelijk", "moeilijk"),
                           ("geinstalleerd", "ge\u00efnstalleerd"), ("belgie", "Belgi\u00eb"),
                           ("cafe", "caf\u00e9"), ("snelhied", "snelheid"),
                           ("nieet", "niet"), ("scehrm", "scherm")):
            self.assertEqual(w.correction(typed), fix, typed)

    @unittest.skipUnless(os.path.exists(REAL_WORDS_NL), "no words-nl.txt; see make_wordlist")
    def test_ordinary_dutch_messages_are_not_changed(self):
        w = self.shipped()
        for text in (
                "Kun je de bal wat sneller maken en de vijanden iets trager?",
                "Waarom crasht het spel als ik op start druk?",
                "Voeg een extra level toe met blauwe blokjes en een eindbaas.",
                "Ik wil dat de speler dubbel kan springen, maar niet te hoog.",
                "Zet de highscore bovenaan het scherm en maak de letters groter.",
                "Het geluid doet het niet meer sinds je laatste aanpassing.",
                "Maak de balsnelheid lager en toon de spelersnaam.",
                "Wat vind je zelf het leukste idee? Doe dat dan maar.",
                "Gebruik een powerup, een sprite en een game over scherm.",
                "ok\u00e9 top, dankjewel! Nu nog zo'n muntje erbij, ff snel",
                "Als je hem raakt word je kleiner, of hij wordt groter.",
                *[q.format(game="neonbricks") for q in pc.QUICK_NL]):
            d = pc.Draft(w)
            w.set_chat(["neonbricks"])
            d.type(text + " ")
            self.assertEqual(d.text, text + " ")

    @unittest.skipUnless(os.path.exists(REAL_WORDS_NL), "no words-nl.txt; see make_wordlist")
    def test_dutch_words_rank_above_english_ones(self):
        w = self.shipped()
        for typed in ("ma", "wa", "th", "sc", "ver", "be"):
            got = w.suggest(typed)
            self.assertTrue(got, typed)
            self.assertNotIn("the", got)
            self.assertNotIn("what", got)
        self.assertIsNone(w.correction("enemy"))


class FallbackTests(unittest.TestCase):
    """The fallback version of Pocket Coder's own code, and the error screen."""

    @classmethod
    def setUpClass(cls):
        pygame.font.init()

    def setUp(self):
        self.d = Dirs()

    def tearDown(self):
        self.d.cleanup()

    def app(self):
        return pc.App(pygame.Surface((pc.W, pc.H)), headless=True, workspace=str(self.d.ws),
                      read_root=str(self.d.base), config_dir=str(self.d.cfg),
                      api_url="http://127.0.0.1:9/v1/messages")

    def test_ensure_fallback_saves_a_version_that_passes_the_smoke_test(self):
        app = self.app()
        (self.d.cfg / "headless.py").write_text("import sys\n")
        src = self.d.cfg / "version.pygame"
        src.write_text("FPS = 30\n")
        fb = Path(app.fallback_path())
        with mock.patch.object(pc, "SELF_PATH", str(src)), \
                mock.patch.object(pc, "smoke_test", return_value=True) as smoke:
            app.ensure_fallback()
        self.assertEqual(fb.read_text(), "FPS = 30\n")
        smoke.assert_called_once_with("FPS = 30\n", str(self.d.cfg), str(self.d.cfg),
                                      str(self.d.cfg / "headless.py"))
        src.write_text("FPS = 60\n")
        app.ensure_fallback()                        # fresh: not refreshed again
        self.assertEqual(fb.read_text(), "FPS = 30\n")
        old = time.time() - pc.FALLBACK_AGE - 1
        os.utime(fb, (old, old))
        with mock.patch.object(pc, "smoke_test", return_value=False):
            app.ensure_fallback()                    # a version that fails stays out
        self.assertEqual(fb.read_text(), "FPS = 30\n")

    def test_restore_fallback_copies_it_over_and_restarts(self):
        app = self.app()
        fb = Path(app.fallback_path())
        fb.parent.mkdir()
        fb.write_text("FPS = 15\n")
        src = self.d.cfg / "version.pygame"
        src.write_text("FPS = 30\n")
        with mock.patch.object(pc, "SELF_PATH", str(src)), \
                mock.patch.object(pc.os, "execv") as execv:
            app.restore_fallback()
        self.assertEqual(src.read_text(), "FPS = 15\n")
        execv.assert_called_once()
        (backup,) = (self.d.cfg / "backups").rglob("pocketcoder.pygame")
        self.assertEqual(backup.read_text(), "FPS = 30\n")

    def test_restore_without_a_fallback_says_so(self):
        app = self.app()
        app.restore_fallback()
        self.assertIn("No fallback", app.toast[0])

    def test_repeated_failures_lead_to_the_error_screen(self):
        app = self.app()
        with mock.patch.object(app, "update", side_effect=AttributeError("boom")):
            app.run(frames=pc.ERR_STREAK + 2)     # an error every frame
        self.assertEqual(app.state, "error")
        self.assertIn("AttributeError", app.err_text)
        app.draw()                          # the error screen draws
        app.input.pressed = {"start"}
        app.handle_error()
        self.assertEqual(app.state, "chat")     # the agent is there: continue


class TestHelp(unittest.TestCase):
    def test_help_prints_usage_and_exits(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            pc.main(["--help"])
        out = buf.getvalue()
        self.assertIn("--windowed", out)
        self.assertIn("--screenshot", out)
        self.assertIn("--api-url", out)


if __name__ == "__main__":
    unittest.main()
