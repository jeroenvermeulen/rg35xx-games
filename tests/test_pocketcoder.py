"""Tests for Pocket Coder. Run: python3 -m unittest discover -s tests -v

The app is a .pygame file, so it is loaded by path instead of imported. The
agent loop runs against a local fake of the Messages API that streams
server-sent events, so no API key or network is needed."""
import http.server
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import unittest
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


class FakeApi:
    """A local HTTP server that answers each POST with the next script entry."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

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
        (self.cfg / "api_key").write_text("sk-secret\n")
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
                    "find . -exec rm {} +", "cat ../../system/.pocketcoder/api_key",
                    f"cat {self.cfg}/api_key", f"grep -r sk- {self.d.base}/system",
                    "grep -R key /", "/bin/ls", "curl http://example.com", "ls ~",
                    "cat /userdata/system/.pocket*/api_key", 'grep "$HOME" x',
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
            t.resolve("../../system/.pocketcoder/api_key")
        with self.assertRaises(ValueError):
            t.resolve("/etc/passwd")
        os.symlink(self.cfg, self.d.ws / "sneaky")
        with self.assertRaises(ValueError):
            t.resolve("sneaky/api_key")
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


class ToolsFolderTests(unittest.TestCase):
    """With tools_dir, Claude may also change Knulli's Tools folder, Pocket Coder included."""

    def setUp(self):
        self.d = Dirs()
        self.tools = self.d.base / "roms" / "tools"
        (self.tools / "romshelf").mkdir(parents=True)
        (self.tools / "pocketcoder").mkdir()
        self.shelf = self.tools / "romshelf" / "romshelf.pygame"
        self.shelf.write_text("PAGE = 20\n")
        self.me = self.tools / "pocketcoder" / "pocketcoder.pygame"
        self.me.write_text("FPS = 30\nprint('pocket coder')\n")
        self.asked = []

        def ask(kind, title, lines):
            self.asked.append((kind, title, lines))
            return "yes"

        self.t = pc.Tools(str(self.d.ws), str(self.d.base), str(self.d.cfg), ask,
                          pc.Transcript(), threading.Event(), tools_dir=str(self.tools),
                          self_path=str(self.me))

    def tearDown(self):
        self.d.cleanup()

    def edit(self, **args):
        return self.t.run({"id": "t", "name": "str_replace_based_edit_tool", "input": args})

    def test_edits_in_tools_folder_with_backup(self):
        text, err, _ = self.edit(command="str_replace", path=str(self.shelf),
                                 old_str="PAGE = 20", new_str="PAGE = 30")
        self.assertFalse(err, text)
        self.assertEqual(self.shelf.read_text(), "PAGE = 30\n")
        (backup,) = (self.d.cfg / "backups").rglob("romshelf.pygame")
        self.assertEqual(backup.read_text(), "PAGE = 20\n")
        # relative to the workspace works too, and the workspace still does
        self.assertEqual(self.t.resolve("../tools/romshelf/romshelf.pygame", write=True),
                         str(self.shelf))
        self.assertTrue(self.t.resolve("neonbricks/neonbricks.pygame", write=True))

    def test_other_folders_still_refused(self):
        for path in (str(self.d.base / "roms" / "snes" / "x.txt"),
                     str(self.d.base / "system" / "x")):
            with self.assertRaises(ValueError):
                self.t.resolve(path, write=True)
        os.symlink(self.d.cfg, self.tools / "sneaky")
        with self.assertRaises(ValueError):
            self.t.resolve(str(self.tools / "sneaky" / "api_key"))

    def test_without_tools_dir_the_folder_is_read_only(self):
        t = pc.Tools(str(self.d.ws), str(self.d.base), str(self.d.cfg), None,
                     pc.Transcript(), threading.Event())
        self.assertTrue(t.resolve(str(self.shelf)))
        with self.assertRaises(ValueError):
            t.resolve(str(self.shelf), write=True)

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
        text, err, _ = self.edit(command="str_replace", path=str(self.me),
                                 old_str="FPS = 30", new_str="FPS = 60")
        self.assertFalse(err, text)
        self.assertIn("FPS = 60", self.me.read_text())

    def test_other_files_may_be_broken_on_the_way(self):
        text, err, _ = self.edit(command="str_replace", path=str(self.shelf),
                                 old_str="PAGE = 20", new_str="PAGE = = 20")
        self.assertFalse(err, text)

    def test_recursive_grep_in_tools_runs_without_asking(self):
        ws, cfg = str(self.d.ws), str(self.d.cfg)
        cmd = f"grep -rn PAGE {self.tools}"
        self.assertFalse(pc.is_safe_command(cmd, ws, cfg))
        self.assertTrue(pc.is_safe_command(cmd, ws, cfg, [str(self.tools)]))
        self.assertFalse(pc.is_safe_command(f"grep -rn key {self.d.base}", ws, cfg,
                                            [str(self.tools)]))

    def test_agent_prompt_and_context_mention_tools(self):
        agent = pc.Agent(pc.Api("k", "http://127.0.0.1:9"), pc.Transcript(), str(self.d.ws),
                         str(self.d.base), str(self.d.cfg), tools_dir=str(self.tools))
        self.assertIn(f"write only inside the workspace and {self.tools}", agent.system)
        self.assertIn("Knulli's Tools system, and you may change it too", agent.system)
        agent.add_user_text("hi")
        context = agent.messages[0]["content"][0]["text"]
        self.assertIn("neonbricks/neonbricks.pygame", context)
        self.assertIn(f"Apps in {self.tools}: pocketcoder/pocketcoder.pygame (2 lines), "
                      "romshelf/romshelf.pygame (1 lines)", context)
        plain = pc.Agent(pc.Api("k", "http://127.0.0.1:9"), pc.Transcript(), str(self.d.ws),
                         str(self.d.base), str(self.d.cfg))
        self.assertIn("read them but not change them", plain.system)
        self.assertNotIn("{", plain.system.split("Workspace:")[1][:400])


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
        a.state = "menu"
        a.menu_sel = [k for k, *_ in a.menu_items()].index("edits")
        a.input.pressed = {"a"}
        a.handle_menu()                     # saved straight away, no message needed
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
        self.assertEqual(words, ["paddle", "ball", "BALL_SPEED"])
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

    def test_runs_in_the_background_and_stops_on_a_bad_key(self):
        g = self.guesser([guess_reply("speed faster")])
        g.want("make it ", "", "")
        end = time.time() + 5
        while g.get("make it ", "") is None and time.time() < end:
            time.sleep(0.01)
        self.assertEqual(g.get("make it ", ""), ["speed", "faster"])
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

    def test_every_screen_draws(self):
        for screen in ("chat", "compose", "approve", "menu", "setup"):
            app = self.app()
            app.setup_demo(screen)
            app.draw()
            app.run(frames=3)

    def test_setup_without_key(self):
        (self.d.cfg / "api_key").unlink()
        app = self.app()
        self.assertEqual(app.state, "setup")
        app.draw()

    def test_keyboard_moves_to_the_nearest_key(self):
        kb = pc.Keyboard()
        kb.row, kb.col = 3, 5               # "n"
        kb.move(0, 1)
        self.assertEqual(kb.key(), "SPACE")
        kb.move(0, -1)
        self.assertIn(kb.key(), "cvbnm")
        kb.row, kb.col = 1, 0
        kb.shift = True
        self.assertEqual(kb.press(), "Q")
        self.assertEqual(kb.press(), "q")   # shift is for one letter

    def test_draft_edits_at_the_cursor(self):
        app = self.app()
        app.set_draft("helo")
        app.move_cursor(-1)
        app.type_text("l")
        self.assertEqual((app.draft, app.cursor), ("hello", 4))
        app.move_cursor(-10)
        self.assertEqual(app.cursor, 0)
        app.delete_back()                   # nothing before the cursor
        self.assertEqual(app.draft, "hello")
        app.move_cursor(2)
        app.delete_back()
        self.assertEqual((app.draft, app.cursor), ("hllo", 1))
        app.move_cursor(99)
        self.assertEqual(app.cursor, 4)
        app.set_draft("x" * (pc.MAX_DRAFT - 1))
        app.move_cursor(-5)
        app.type_text("abc")                # only one character fits
        self.assertEqual(len(app.draft), pc.MAX_DRAFT)
        self.assertEqual(app.draft[-6:], "axxxxx")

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

    def test_y_takes_the_best_suggestion(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("make it harder on later lev")
        best = app.suggestions()[0]
        self.assertEqual(app.bar_order(app.suggestions())[1], best)
        app.input.pressed = {"y"}
        app.handle_compose()
        self.assertEqual(app.draft, f"make it harder on later {best} ")
        self.assertEqual(app.cursor, len(app.draft))
        self.assertFalse(app.kb.shift)
        app.type_text(",")                  # punctuation takes the added space's place
        self.assertEqual(app.draft, f"make it harder on later {best},")
        app.set_draft("(")                  # nothing to suggest: Y is caps again
        app.handle_compose()
        self.assertTrue(app.kb.shift)

    def test_next_word_is_guessed_between_words(self):
        app = self.app()
        app.set_draft("")                   # a new sentence: capitalized starters
        self.assertEqual(app.suggestions(), ["I", "Can", "Please"])
        app.set_draft("make the")
        self.assertTrue(all(w.startswith("the") for w in app.suggestions()))  # finishing
        app.type_text(" ")
        self.assertEqual(app.suggestions()[0], "game")
        app.set_draft("Done.")              # after a full stop: a space, then the word
        self.assertTrue(app.accept("Can"))
        self.assertEqual(app.draft, "Done. Can ")
        app.set_draft("yes,")
        self.assertTrue(app.accept("go"))
        self.assertEqual(app.draft, "yes, go ")
        app.set_draft("the ball")           # right before a word: no guesses
        app.cursor = 4
        self.assertEqual(app.suggestions(), [])
        app.set_draft("(")
        self.assertEqual(app.suggestions(), [])

    def test_two_previous_words_guide_the_guess(self):
        w = pc.Suggester()
        w.learn("Make the paddle smaller. Make the paddle wider. Hit the ball.")
        self.assertEqual(w.predict("the", "make")[0], "paddle")
        self.assertEqual(w.predict("the", "hit")[0], "ball")
        app = self.app()
        app.words = w
        app.set_draft("Hit the ")
        self.assertEqual(app.next_word(), ("the", "Hit", ""))
        self.assertEqual(app.suggestions()[0], "ball")
        app.set_draft("Done. Make the ")    # only the current sentence counts
        self.assertEqual(app.next_word(), ("the", "Make", ""))

    def test_claude_guesses_come_first_once_the_cursor_rests(self):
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
            self.assertEqual(app.suggestions(), ["speed", "lives", "game"])
            app.settings["claude_guesses"] = False
            self.assertEqual(app.suggestions()[0], "game")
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
        shown = app.bar_words()
        self.assertEqual(shown[0], "game")
        app.guesser.results[("make the ", "")] = ["speed", "lives"]   # a late guess
        self.assertEqual(app.bar_words(), shown)
        app.input.pressed = {"a"}
        app.handle_compose()
        self.assertEqual(app.draft, "make the game ")   # what was on screen
        app.bar_words()                     # the next frame shows this draft's words
        app.set_draft("make the ")          # the draft changed: the guess shows up
        self.assertEqual(app.bar_words()[0], "speed")
        app.kb.row = 0                      # off the bar it follows along too
        app.guesser.results[("make the ", "")] = ["lives"]
        self.assertEqual(app.bar_words()[0], "lives")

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

    def test_the_guesses_switch_is_saved(self):
        app = self.app()
        app.state = "menu"
        app.menu_sel = [k for k, *_ in app.menu_items()].index("guesses")
        app.input.pressed = {"a"}
        app.handle_menu()
        self.assertFalse(app.settings["claude_guesses"])
        self.assertFalse(self.app().settings["claude_guesses"])

    def test_shift_capitalizes_the_guess(self):
        app = self.app()
        app.set_draft("make the ")
        app.kb.shift = True
        self.assertEqual(app.suggestions()[0], "Game")
        app.accept("Game")
        self.assertFalse(app.kb.shift)

    def test_next_words_learn_what_the_user_sends(self):
        path = str(self.d.cfg / "words.json")
        w = pc.Suggester(path)
        w.learn("Make zorblax harder. Make zorblax faster.")
        self.assertEqual(w.predict("make")[0], "zorblax")
        self.assertEqual(w.predict("^")[0], "Make")
        self.assertIn("make", w.learned)    # a sentence's first word is learned plain
        self.assertNotIn("Make", w.learned)
        self.assertEqual(w.suggest("ma")[0], "make")
        w.set_chat([], 1, ["The paddle shrinks. The paddle grows."])
        self.assertEqual(w.predict("the")[0], "paddle")
        self.assertEqual(pc.Suggester(path).predict("make")[0], "zorblax")   # saved

    def test_suggestion_replaces_only_the_word_before_the_cursor(self):
        app = self.app()
        app.set_draft("the lev is hard")
        app.cursor = 7                      # right after "lev"
        self.assertTrue(app.accept("level"))
        self.assertEqual((app.draft, app.cursor), ("the level is hard", 10))
        app.cursor = 6                      # inside "level": no suggestions there
        self.assertEqual(app.suggestions(), [])
        self.assertFalse(app.accept("x"))

    def test_bar_is_a_row_above_the_keys(self):
        app = self.app()
        app.state = "compose"
        app.set_draft("lev")
        kb = app.kb
        kb.row, kb.col = 0, 9               # "0", top right
        kb.move(0, -1)
        self.assertEqual((kb.row, kb.col), (-1, 2))
        kb.move(-1, 0)                      # the middle slot: the best word
        kb.move(0, -1)                      # nothing above the bar
        self.assertEqual(kb.row, -1)
        app.input.pressed = {"a"}
        app.handle_compose()
        self.assertEqual(app.draft, app.words.suggest("lev")[0] + " ")
        app.draw()
        kb.move(0, 1)
        self.assertEqual(kb.row, 0)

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


if __name__ == "__main__":
    unittest.main()
