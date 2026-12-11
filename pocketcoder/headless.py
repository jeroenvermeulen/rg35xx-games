#!/usr/bin/env python3
"""Run a .pygame game without a screen, for testing from Pocket Coder's bash.

The display, events, keyboard, mouse, joystick and clock are faked. Time is
virtual: Clock.tick(fps) advances it by one frame, so runs are fast and repeatable.

usage: python3 headless.py GAME.pygame [-s SECONDS] [-i INPUTS] [--shot T,T..] [-o DIR]
       [--game-args ARGS]

INPUTS is a comma list of TIME:NAME[:HOLD], times in seconds, HOLD default 0.1.
NAME is a button (A B X Y L1 R1 L2 R2 SELECT START MENU), a D-pad direction
(UP DOWN LEFT RIGHT) or a key (K_RETURN, K_SPACE, ...).  Example:
    -i 1:START,2:DOWN,2.5:A,4:RIGHT:1.5
Screenshots are PNGs in DIR (default /userdata/system/headless); one is always taken at the end.
"""
import argparse, ast, os, shlex, signal, sys, traceback

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
import pygame

BUTTONS = {"A": 3, "B": 4, "Y": 5, "X": 6, "L1": 7, "R1": 8, "SELECT": 9,
           "START": 10, "MENU": 11, "L2": 13, "R2": 14}
HATS = {"UP": (0, 1), "DOWN": (0, -1), "LEFT": (-1, 0), "RIGHT": (1, 0)}
W, H = 640, 480


class Stop(BaseException):
    """Ends the run; BaseException so a game's `except Exception` can't eat it."""


class Harness:
    def __init__(self, seconds, inputs, shots, outdir):
        self.now = 0.0                      # virtual ms
        self.end = seconds * 1000
        self.queue = []                     # events ready for the game
        self.timeline = sorted(inputs)      # (ms, kind, args)
        self.shots = sorted(t * 1000 for t in shots)
        self.outdir = outdir
        self.screen = None
        self.frames = 0
        self.buttons = set()
        self.hat = [0, 0]
        self.keys = set()
        self.saved = []

    def say(self, msg):
        print(f"[headless t={self.now / 1000:.2f}s] {msg}", flush=True)

    # time ---------------------------------------------------------------
    def advance(self, ms):
        self.now += max(ms, 0)
        if self.now >= self.end:
            raise Stop("time limit reached")

    def deliver(self):
        while self.timeline and self.timeline[0][0] <= self.now:
            _, kind, arg = self.timeline.pop(0)
            if kind == "btn":
                n, down = arg
                (self.buttons.add if down else self.buttons.discard)(n)
                t = pygame.JOYBUTTONDOWN if down else pygame.JOYBUTTONUP
                self.queue.append(pygame.event.Event(t, joy=0, instance_id=0, button=n))
            elif kind == "hat":
                self.hat = list(arg)
                self.queue.append(pygame.event.Event(
                    pygame.JOYHATMOTION, joy=0, instance_id=0, hat=0, value=tuple(arg)))
            elif kind == "key":
                k, down = arg
                (self.keys.add if down else self.keys.discard)(k)
                t = pygame.KEYDOWN if down else pygame.KEYUP
                self.queue.append(pygame.event.Event(
                    t, key=k, mod=0, unicode="", scancode=0))
            self.say(f"input {kind} {arg}")

    # display ------------------------------------------------------------
    def flip(self, *a):
        self.frames += 1
        while self.shots and self.shots[0] <= self.now:
            self.shots.pop(0)
            self.shot()

    def shot(self, tag=None):
        if self.screen is None:
            return
        os.makedirs(self.outdir, exist_ok=True)
        name = os.path.join(self.outdir, f"shot_{tag or f'{self.now / 1000:06.2f}s'}.png")
        pygame.image.save(self.screen, name)
        self.saved.append(name)

    def set_mode(self, size=(0, 0), flags=0, *a, **k):
        w, h = size if size and size[0] else (W, H)
        self.screen = pygame.Surface((w, h), pygame.SRCALPHA if flags & pygame.SRCALPHA else 0, 32)
        self.say(f"set_mode {w}x{h}")
        return self.screen

    # events -------------------------------------------------------------
    def get(self, eventtype=None, pump=True, exclude=None):
        self.deliver()
        types = self._types(eventtype)
        excl = self._types(exclude) or set()
        out, keep = [], []
        for e in self.queue:
            ok = (types is None or e.type in types) and e.type not in excl
            (out if ok else keep).append(e)
        self.queue = keep
        return out

    @staticmethod
    def _types(t):
        if t is None:
            return None
        return set(t) if isinstance(t, (list, tuple, set)) else {t}

    def poll(self):
        self.deliver()
        return self.queue.pop(0) if self.queue else pygame.event.Event(pygame.NOEVENT)

    def wait(self, timeout=0):
        while True:
            self.deliver()
            if self.queue:
                return self.queue.pop(0)
            if timeout:
                self.advance(timeout)
                return pygame.event.Event(pygame.NOEVENT)
            self.advance(16)

    def install(self):
        h = self
        d = pygame.display
        state = {"init": True}
        d.init = lambda: state.update(init=True)
        d.quit = lambda: state.update(init=False)
        d.get_init = lambda: state["init"]
        d.set_mode = self.set_mode
        d.get_surface = lambda: h.screen
        d.flip = self.flip
        d.update = self.flip
        d.Info = lambda: type("Info", (), {"current_w": W, "current_h": H,
                                           "bitsize": 32, "bytesize": 4})()
        for name in ("set_caption", "set_icon", "set_allow_screensaver", "iconify"):
            setattr(d, name, lambda *a, **k: None)
        d.toggle_fullscreen = lambda: 1
        d.get_active = lambda: True
        d.get_window_size = lambda: h.screen.get_size() if h.screen else (W, H)
        d.get_desktop_sizes = lambda: [(W, H)]
        d.list_modes = lambda *a, **k: [(W, H)]
        d.mode_ok = lambda *a, **k: 32
        d.get_driver = lambda: "headless"

        ev = pygame.event
        ev.get, ev.poll, ev.wait = self.get, self.poll, self.wait
        ev.pump = lambda: self.deliver()
        ev.post = lambda e: self.queue.append(e) or True
        ev.clear = lambda *a, **k: self.get(*a, **k) and None
        ev.peek = lambda t=None, pump=True: (
            [e for e in self.queue if t is None or e.type in self._types(t)]
            if t is not None else bool(self.queue))
        for name in ("set_allowed", "set_blocked", "set_grab", "set_keyboard_grab"):
            setattr(ev, name, lambda *a, **k: None)
        ev.get_blocked = lambda *a: False
        ev.get_grab = lambda: False

        class Keys:
            def __getitem__(self, k):
                return k in h.keys
        pygame.key.get_pressed = lambda: Keys()
        pygame.key.get_mods = lambda: 0
        pygame.key.set_repeat = lambda *a: None
        pygame.key.get_focused = lambda: True
        pygame.mouse.set_visible = lambda v: True
        pygame.mouse.get_visible = lambda: False
        pygame.mouse.get_pos = lambda: (0, 0)
        pygame.mouse.get_rel = lambda: (0, 0)
        pygame.mouse.get_pressed = lambda num_buttons=3: (False,) * num_buttons
        pygame.mouse.set_pos = lambda *a: None

        class Joystick:
            def __init__(self, i=0): pass
            def init(self): pass
            def quit(self): pass
            def get_init(self): return True
            def get_id(self): return 0
            def get_instance_id(self): return 0
            def get_guid(self): return "headless"
            def get_name(self): return "Headless pad"
            def get_power_level(self): return "unknown"
            def get_numbuttons(self): return 16
            def get_numhats(self): return 1
            def get_numaxes(self): return 0
            def get_numballs(self): return 0
            def get_button(self, n): return int(n in h.buttons)
            def get_hat(self, n): return tuple(h.hat) if n == 0 else (0, 0)
            def get_axis(self, n): return 0.0
            def rumble(self, *a): return False
            def stop_rumble(self): pass
        j = pygame.joystick
        j.Joystick = Joystick
        j.init = j.quit = lambda: None
        j.get_init = lambda: True
        j.get_count = lambda: 1
        self.queue.append(pygame.event.Event(pygame.JOYDEVICEADDED, device_index=0, guid="headless"))

        class Clock:
            def __init__(self):
                self.last, self.fps = h.now, 0.0
            def tick(self, fps=0):
                step = 1000.0 / fps if fps else 16.0
                h.advance(step)
                dt = h.now - self.last
                self.last = h.now
                self.fps = 1000.0 / dt if dt else 0.0
                return int(round(dt))
            tick_busy_loop = tick
            def get_time(self): return 16
            def get_rawtime(self): return 1
            def get_fps(self): return self.fps
        t = pygame.time
        t.Clock = Clock
        t.get_ticks = lambda: int(h.now)
        t.wait = t.delay = lambda ms: (h.advance(ms), int(ms))[1]


def convert(surf, alpha):
    """Stand-in for Surface.convert / convert_alpha, which need a real display."""
    if not alpha:
        return surf.copy()
    if surf.get_flags() & pygame.SRCALPHA:
        return surf.copy()
    out = pygame.Surface(surf.get_size(), pygame.SRCALPHA, 32)
    out.blit(surf, (0, 0))
    return out


class ConvertRewriter(ast.NodeTransformer):
    def visit_Call(self, node):
        self.generic_visit(node)
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr in ("convert", "convert_alpha") \
                and not node.keywords and len(node.args) <= 1:
            return ast.copy_location(ast.Call(
                func=ast.Name("headless_convert_", ast.Load()),
                args=[f.value, ast.Constant(f.attr == "convert_alpha")],
                keywords=[]), node)
        return node


def parse_inputs(text):
    out = []
    for item in filter(None, (s.strip() for s in (text or "").split(","))):
        parts = item.split(":")
        t = float(parts[0]) * 1000
        name = parts[1].upper()
        hold = float(parts[2]) * 1000 if len(parts) > 2 else 100
        if name in BUTTONS:
            out += [(t, "btn", (BUTTONS[name], True)), (t + hold, "btn", (BUTTONS[name], False))]
        elif name in HATS:
            out += [(t, "hat", HATS[name]), (t + hold, "hat", (0, 0))]
        elif name.startswith("K_") and hasattr(pygame, "K_" + name[2:].lower()):
            k = getattr(pygame, "K_" + name[2:].lower())
            out += [(t, "key", (k, True)), (t + hold, "key", (k, False))]
        elif name.startswith("K_") and hasattr(pygame, name):
            k = getattr(pygame, name)
            out += [(t, "key", (k, True)), (t + hold, "key", (k, False))]
        else:
            sys.exit(f"unknown input name: {parts[1]}")
    return out


def main():
    ap = argparse.ArgumentParser(description="Run a pygame game without a screen.")
    ap.add_argument("game")
    ap.add_argument("-s", "--seconds", type=float, default=10, help="virtual seconds to run")
    ap.add_argument("-i", "--inputs", default="", help="e.g. 1:START,2:DOWN,2.5:A:0.2")
    ap.add_argument("--shot", default="", help="screenshot times in seconds, e.g. 1,3.5")
    ap.add_argument("-o", "--out", default="/userdata/system/headless")
    ap.add_argument("--wall", type=int, default=50, help="real-time limit in seconds")
    ap.add_argument("--game-args", default="", help="arguments for the game itself")
    a = ap.parse_args()

    game = os.path.abspath(a.game)
    shots = [float(s) for s in a.shot.split(",") if s.strip()]
    h = Harness(a.seconds, parse_inputs(a.inputs), shots, a.out)
    h.install()

    def alarm(*_):
        raise Stop(f"real-time limit {a.wall}s hit (game stuck or very slow?)")
    signal.signal(signal.SIGALRM, alarm)
    signal.alarm(a.wall)

    src = open(game, encoding="utf-8").read()
    tree = ast.fix_missing_locations(ConvertRewriter().visit(ast.parse(src, game)))
    code = compile(tree, game, "exec")
    os.chdir(os.path.dirname(game))
    sys.path.insert(0, os.path.dirname(game))
    sys.argv = [game] + shlex.split(a.game_args)
    g = {"__name__": "__main__", "__file__": game, "__builtins__": __builtins__,
         "headless_convert_": convert}
    status = 0
    try:
        exec(code, g)
        reason = "game returned"
    except Stop as e:
        reason = str(e)
    except SystemExit as e:
        reason = f"game exited (code {e.code})"
    except BaseException:
        traceback.print_exc()
        reason = "game CRASHED (traceback above)"
        status = 1
    signal.alarm(0)
    h.shot("end")
    h.say(f"{reason}; {h.frames} frames drawn")
    for p in h.saved:
        print(f"[headless] screenshot {p}")
    sys.exit(status)


if __name__ == "__main__":
    main()
