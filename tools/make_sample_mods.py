#!/usr/bin/env python3
"""Write the sample songs that come with Pocket Tracker.

    python3 tools/make_sample_mods.py [OUTDIR]      # default: pockettracker/samples

Three original tunes, composed for this repo and released under CC0, so they can
ship with the app without any licence questions. Every instrument is synthesized
here (pulse and saw waves, a plucked string, a bell, a detuned pad and a small
drum kit), so the files depend on nothing else:

    pocket_overture.mod   4 channels, ProTracker MOD, A minor, arpeggio chords
    cartridge_funk.mod    4 channels, ProTracker MOD, swing made by alternating
                          speed 7 and 5 on every row (watch the Speed box)
    stardust_drift.s3m    8 channels, Scream Tracker 3, slow pads and a bell
                          with an echo channel

The output is deterministic: running the script again gives identical files.
Only the standard library is used.
"""
import math
import os
import random
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(ROOT, "pockettracker", "samples")

DRUM_RATE = 16574          # Amiga rate of ProTracker C-3, so drums play at C-3
PAL_CLOCK = 3546895
TONE_RATE = 261.6256 * 32  # a 32-sample cycle at this rate sounds C4

# ProTracker periods (finetune 0), C-1 .. B-3
PT_PERIODS = [856, 808, 762, 720, 678, 640, 604, 570, 538, 508, 480, 453,
              428, 404, 381, 360, 339, 320, 302, 285, 269, 254, 240, 226,
              214, 202, 190, 180, 170, 160, 151, 143, 135, 127, 120, 113]


# ------------------------------------------------------------------ synth ---
def harmonics_wave(length, partials, cycles=1):
    """One loop of `length` samples holding `cycles` periods of a wave made of
    (harmonic number, amplitude) partials. Periodic, so it loops without clicks."""
    out = []
    for i in range(length):
        t = 2 * math.pi * cycles * i / length
        out.append(sum(a * math.sin(k * t) for k, a in partials))
    return out


def saw_partials(n):
    return [(k, (1 if k % 2 else -1) / k) for k in range(1, n + 1)]


def pulse_partials(n, duty):
    # a pulse wave: cos terms become sin with a phase shift; amplitude 2/(k pi) sin(k pi d)
    return [(k, 2 / (k * math.pi) * math.sin(k * math.pi * duty)) for k in range(1, n + 1)]


def mix(*waves):
    n = max(len(w) for w in waves)
    return [sum(w[i] for w in waves if i < len(w)) for i in range(n)]


def normalize(data, peak=0.95):
    m = max(abs(x) for x in data) or 1.0
    return [x * peak / m for x in data]


def lead_pulse():
    return normalize(harmonics_wave(32, pulse_partials(12, 0.25)))


def lead_saw():
    w = harmonics_wave(32, saw_partials(9))
    w2 = harmonics_wave(32, [(1, 0.35)])
    return normalize(mix(w, w2))


def bass_saw():
    w = harmonics_wave(64, saw_partials(12))
    sub = harmonics_wave(64, [(1, 0.6)])
    return normalize([math.tanh(1.6 * x) for x in mix(w, sub)])


def pluck(seconds=0.75, rate=TONE_RATE):
    """A plucked tone at C4: bright attack, upper partials die first."""
    f = rate / 32
    out = []
    for i in range(int(seconds * rate)):
        t = i / rate
        v = 0.0
        for k in range(1, 9):
            v += math.sin(2 * math.pi * f * k * t) / k * math.exp(-t * (4 + 3.5 * k))
        out.append(v)
    return normalize(out)


def bell(seconds=1.6, rate=TONE_RATE):
    f = rate / 32
    parts = [(1.0, 1.0, 2.2), (2.0, 0.45, 3.5), (2.76, 0.35, 5.0), (5.4, 0.2, 8.0)]
    out = []
    for i in range(int(seconds * rate)):
        t = i / rate
        a = min(1.0, t * 400)            # 2.5 ms attack, no click
        out.append(a * sum(amp * math.sin(2 * math.pi * f * r * t) * math.exp(-t * d)
                           for r, amp, d in parts))
    return normalize(out)


def pad():
    """Two detuned saws (64 and 65 cycles per loop) for a slow chorus, with the
    attack baked in before the loop: returns (data, loop_start, loop_length)."""
    loop = 4096
    a = harmonics_wave(loop, saw_partials(6), cycles=64)
    b = harmonics_wave(loop, saw_partials(6), cycles=65)
    body = normalize(mix(a, b), 0.9)
    attack = [body[i % loop] * (i / (2 * loop)) for i in range(2 * loop)]
    return attack + body, 2 * loop, loop


def kick():
    out, phase = [], 0.0
    rnd = random.Random(1)
    for i in range(int(0.32 * DRUM_RATE)):
        t = i / DRUM_RATE
        f = 46 + 120 * math.exp(-t * 30)
        phase += 2 * math.pi * f / DRUM_RATE
        v = math.sin(phase) * math.exp(-t * 9)
        if t < 0.003:
            v += rnd.uniform(-0.5, 0.5)
        out.append(math.tanh(1.8 * v))
    return normalize(out)


def noise(seconds, decay, rnd, hp=0.0, lp=1.0):
    out, low, prev = [], 0.0, 0.0
    for i in range(int(seconds * DRUM_RATE)):
        t = i / DRUM_RATE
        x = rnd.uniform(-1, 1)
        low += lp * (x - low)                      # one-pole low-pass
        y = low - hp * prev                         # crude high-pass
        prev = low
        out.append(y * math.exp(-t * decay))
    return out


def snare():
    rnd = random.Random(2)
    n = noise(0.24, 15, rnd, hp=0.6, lp=0.8)
    tone = [0.6 * math.sin(2 * math.pi * 185 * i / DRUM_RATE) * math.exp(-i / DRUM_RATE * 28)
            for i in range(len(n))]
    return normalize(mix(n, tone))


def hat(seconds, decay, seed):
    return normalize(noise(seconds, decay, random.Random(seed), hp=1.0, lp=1.0))


def shaker():
    rnd = random.Random(7)
    out = noise(0.09, 30, rnd, hp=0.9, lp=0.5)
    return normalize([x * min(1.0, i / 120) for i, x in enumerate(out)])


def crash():
    return normalize(noise(1.4, 3.2, random.Random(9), hp=1.0, lp=0.9))


class Sample:
    def __init__(self, name, data, volume=64, loop=None, rate=TONE_RATE, root=60):
        self.name = name
        self.data = data
        self.volume = volume
        self.loop = loop                 # (start, length) in samples, or None
        self.rate = rate                 # playing at `rate` sounds MIDI note `root`
        self.root = root

    @staticmethod
    def looped(name, wave, volume=64, rate=TONE_RATE, root=60):
        return Sample(name, wave, volume, (0, len(wave)), rate, root)


# ------------------------------------------------------------------ notes ---
NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def midi(name):
    """'A4' -> 69, 'C#5' -> 73, 'Bb3' -> 58."""
    n = NAMES[name[0]]
    rest = name[1:]
    if rest[0] == "#":
        n, rest = n + 1, rest[1:]
    elif rest[0] == "b":
        n, rest = n - 1, rest[1:]
    return 12 * (int(rest) + 1) + n


class Pattern:
    def __init__(self, channels, rows=64):
        self.cells = [[{} for _ in range(channels)] for _ in range(rows)]

    def put(self, row, ch, note=None, ins=None, vol=None, fx=None):
        c = self.cells[row][ch]
        if note is not None:
            c["note"] = note
        if ins is not None:
            c["ins"] = ins
        if vol is not None:
            c["vol"] = vol
        if fx is not None and "fx" not in c:
            c["fx"] = fx

    def seq(self, ch, start, text, ins, step=2, vib=None, vol=None):
        """Lay out a melody: a note name starts a note, '-' holds it (with
        vibrato `vib` on the held rows), '.' stops it. '|' is just a bar line."""
        row = start
        held = False
        for tok in text.split():
            if tok == "|":
                continue
            if tok == "-":
                if held and vib:
                    for r in range(row, row + step):
                        self.put(r, ch, fx=("4", vib))
            elif tok == ".":
                self.put(row, ch, note="off")
                held = False
            else:
                self.put(row, ch, note=midi(tok), ins=ins, vol=vol)
                held = True
            row += step
        return row

    def drums(self, ch, start, text, kit):
        for i, c in enumerate(text.replace(" ", "")):
            if c in kit:
                self.put(start + i, ch, note=60, ins=kit[c])


class Song:
    def __init__(self, title, channels, samples, speed=6, bpm=125):
        self.title = title
        self.channels = channels
        self.samples = samples
        self.speed = speed
        self.bpm = bpm
        self.patterns = []
        self.orders = []
        self.pans = None

    def new(self):
        p = Pattern(self.channels)
        self.patterns.append(p)
        return p


# ------------------------------------------------------------------ MOD -----
def mod_note(sample, note):
    """ProTracker note index (0 = C-1) and the sample's finetune for MIDI `note`."""
    exact = 12 * math.log2(sample.rate / (PAL_CLOCK / 428))
    shift = round(exact)
    index = 12 + (note - sample.root) + shift
    if not 0 <= index < 36:
        raise ValueError(f"{sample.name}: note {note} is outside ProTracker's range")
    return index


def mod_finetune(sample):
    exact = 12 * math.log2(sample.rate / (PAL_CLOCK / 428))
    return max(-8, min(7, round(8 * (exact - round(exact)))))


def to_s8(data):
    return bytes((round(x * 127) & 0xFF) for x in data)


def write_mod(song, path):
    if song.channels != 4 or len(song.samples) > 31:
        raise ValueError("this writer makes 4-channel, 31-sample MODs")
    out = bytearray(song.title.encode("ascii")[:20].ljust(20, b"\0"))
    blobs = []
    for s in song.samples:
        raw = to_s8(s.data)
        if len(raw) % 2:
            raw += b"\0"
        if s.loop:
            start, length = s.loop
            rep, replen = start // 2, length // 2
        else:
            raw = b"\0\0" + raw[2:] if len(raw) > 2 else raw   # PT plays the first word on loop
            rep, replen = 0, 1
        blobs.append(raw)
        out += s.name.encode("ascii")[:22].ljust(22, b"\0")
        out += struct.pack(">HBBHH", len(raw) // 2, mod_finetune(s) & 0x0F, s.volume, rep, replen)
    for _ in range(31 - len(song.samples)):
        out += bytes(22) + struct.pack(">HBBHH", 0, 0, 0, 0, 1)
    out += bytes([len(song.orders), 127])
    out += bytes(song.orders).ljust(128, b"\0")
    out += b"M.K."
    # a MOD has no tempo field: set speed and BPM with Fxx on the first row
    first = song.patterns[song.orders[0]].cells[0]
    wanted = [v for v, default in ((song.speed, 6), (song.bpm, 125)) if v != default]
    for c in first:
        if wanted and "fx" not in c:
            c["fx"] = ("F", wanted.pop(0))
    if wanted:
        raise ValueError("no free effect column on the first row for the tempo")
    for p in song.patterns:
        for row in p.cells:
            for c in row:
                ins = c.get("ins", 0)
                period = 0
                if isinstance(c.get("note"), int):
                    period = PT_PERIODS[mod_note(song.samples[ins - 1], c["note"])]
                fx, param = c.get("fx", (None, 0))
                if c.get("note") == "off" and fx is None:
                    fx, param = "C", 0
                if fx is None and "vol" in c:
                    fx, param = "C", c["vol"]
                code = int(fx, 16) if fx else 0
                out += bytes([(ins & 0xF0) | (period >> 8), period & 0xFF,
                              ((ins & 0x0F) << 4) | code, param if fx else 0])
    for raw in blobs:
        out += raw
    with open(path, "wb") as f:
        f.write(out)


# ------------------------------------------------------------------ S3M -----
S3M_FX = {"0": "J", "1": "F", "2": "E", "3": "G", "4": "H", "A": "D", "B": "B", "F": "A"}


def s3m_effect(fx, param):
    if fx == "F" and param >= 0x20:
        return ord("T") - 64, param
    if fx == "E":                                  # Exy -> Sxy for the ones used here
        return ord("S") - 64, param
    if fx == "D":
        return ord("C") - 64, param
    return ord(S3M_FX[fx]) - 64, param


def write_s3m(song, path):
    nch = song.channels
    orders = list(song.orders) + [255]
    if len(orders) % 2:
        orders.append(255)
    head = 0x60 + len(orders) + 2 * len(song.samples) + 2 * len(song.patterns) + 32

    def para(n):
        return (n + 15) // 16 * 16

    # lay out: header, instrument headers, patterns, sample data
    pos = para(head)
    ins_pos = []
    for _ in song.samples:
        ins_pos.append(pos)
        pos += 0x50
    pats = [pack_s3m_pattern(p, song) for p in song.patterns]
    pat_pos = []
    for blob in pats:
        pos = para(pos)
        pat_pos.append(pos)
        pos += len(blob)
    smp_pos = []
    smp_raw = []
    for s in song.samples:
        pos = para(pos)
        smp_pos.append(pos)
        raw = bytes((round(x * 127) + 128) & 0xFF for x in s.data)
        smp_raw.append(raw)
        pos += len(raw)

    buf = bytearray(para(pos))
    hdr = bytearray(0x60)
    hdr[0:28] = song.title.encode("ascii")[:27].ljust(28, b"\0")
    hdr[0x1C] = 0x1A
    hdr[0x1D] = 16
    struct.pack_into("<HHHHHH", hdr, 0x20, len(orders), len(song.samples), len(song.patterns),
                     0, 0x1320, 2)
    hdr[0x2C:0x30] = b"SCRM"
    hdr[0x30] = 64                                  # global volume
    hdr[0x31] = song.speed
    hdr[0x32] = song.bpm
    hdr[0x33] = 0x80 | 0x30                         # stereo, master volume 48
    hdr[0x34] = 16
    hdr[0x35] = 252                                 # read the panning table below
    chan = [255] * 32
    for c in range(nch):
        chan[c] = (c // 2) + (8 if c % 2 else 0)    # L1, R1, L2, R2, ...
    hdr[0x40:0x60] = bytes(chan)
    buf[0:0x60] = hdr
    p = 0x60
    buf[p:p + len(orders)] = bytes(orders)
    p += len(orders)
    for x in ins_pos:
        struct.pack_into("<H", buf, p, x // 16)
        p += 2
    for x in pat_pos:
        struct.pack_into("<H", buf, p, x // 16)
        p += 2
    pans = song.pans or [3 if c % 2 == 0 else 12 for c in range(nch)]
    buf[p:p + 32] = bytes([(0x20 | pans[c]) if c < nch else 0 for c in range(32)])

    for s, ip, sp, raw in zip(song.samples, ins_pos, smp_pos, smp_raw):
        ins = bytearray(0x50)
        ins[0] = 1
        ins[1:13] = s.name.encode("ascii")[:12].ljust(12, b"\0")
        seg = sp // 16
        ins[0x0D] = (seg >> 16) & 0xFF
        struct.pack_into("<H", ins, 0x0E, seg & 0xFFFF)
        start, length = s.loop or (0, 0)
        struct.pack_into("<III", ins, 0x10, len(raw), start, start + length)
        ins[0x1C] = s.volume
        ins[0x1F] = 1 if s.loop else 0
        c2spd = round(s.rate * 2 ** ((60 - s.root) / 12))
        struct.pack_into("<I", ins, 0x20, c2spd)
        ins[0x30:0x4C] = s.name.encode("ascii")[:27].ljust(28, b"\0")
        ins[0x4C:0x50] = b"SCRS"
        buf[ip:ip + 0x50] = ins
        buf[sp:sp + len(raw)] = raw
    for blob, pp in zip(pats, pat_pos):
        buf[pp:pp + len(blob)] = blob
    with open(path, "wb") as f:
        f.write(buf)


def pack_s3m_pattern(p, song):
    data = bytearray()
    for row in p.cells:
        for ch, c in enumerate(row):
            if not c:
                continue
            what = ch
            body = bytearray()
            note = c.get("note")
            if note is not None or "ins" in c:
                what |= 0x20
                if note == "off":
                    body += bytes([254, 0])
                elif isinstance(note, int):
                    octave, semi = divmod(note - 12, 12)    # MIDI 60 (C4) -> ST3 C-4
                    body += bytes([(octave << 4) | semi, c.get("ins", 0)])
                else:
                    body += bytes([255, c.get("ins", 0)])
            if "vol" in c:
                what |= 0x40
                body.append(c["vol"])
            if "fx" in c:
                what |= 0x80
                body += bytes(s3m_effect(*c["fx"]))
            data.append(what)
            data += body
        data.append(0)
    return struct.pack("<H", len(data) + 2) + data


# ------------------------------------------------------------------ songs ---
ARP_MINOR, ARP_MAJOR = 0x37, 0x47


def song_overture():
    samples = [
        Sample.looped("lead (pulse 25%)", lead_pulse(), 40),
        Sample("pluck", pluck(), 30),
        Sample.looped("bass (saw)", bass_saw(), 48, root=48),
        Sample("kick", kick(), 64, rate=DRUM_RATE),
        Sample("snare", snare(), 50, rate=DRUM_RATE),
        Sample("hat", hat(0.06, 60, 3), 28, rate=DRUM_RATE),
        Sample("crash", crash(), 40, rate=DRUM_RATE),
        Sample("", [0.0] * 2, 0),
        Sample("Pocket Overture", [0.0] * 2, 0),
        Sample("CC0 - made for", [0.0] * 2, 0),
        Sample("Pocket Tracker", [0.0] * 2, 0),
    ]
    LEAD, ARP, BASS, KICK, SNARE, HAT, CRASH = 1, 2, 3, 4, 5, 6, 7
    kit = {"K": KICK, "S": SNARE, "h": HAT, "c": CRASH}
    s = Song("Pocket Overture", 4, samples, 6, 125)
    C_LEAD, C_BASS, C_ARP, C_DRUM = 0, 1, 2, 3

    A = [("A4", ARP_MINOR, "A2"), ("F4", ARP_MAJOR, "F2"), ("C4", ARP_MAJOR, "C3"), ("G4", ARP_MAJOR, "G2")]
    B = [("D4", ARP_MINOR, "D3"), ("A4", ARP_MINOR, "A2"), ("F4", ARP_MAJOR, "F2"), ("E4", ARP_MAJOR, "E2")]
    BASS8 = [0, None, 0, None, 12, None, 0, None, 7, None, 0, None, 12, None, 7, None]
    BEAT = "K.h.S.h.K.h.S.h."
    BEAT2 = "K.h.S.h.K.K.S.hh"
    FILL = "K.h.S.h.S.SSK.SS"

    def backing(p, chords, bars=(0, 1, 2, 3), drums=(BEAT, BEAT2, BEAT, FILL)):
        for bar, (root, arp, bass) in enumerate(chords):
            for r in range(16):
                row = bar * 16 + r
                if r % 2 == 0:
                    p.put(row, C_ARP, note=midi(root), ins=ARP)
                p.put(row, C_ARP, fx=("0", arp))
                off = BASS8[r]
                if off is not None:
                    p.put(row, C_BASS, note=midi(bass) + off, ins=BASS)
            if bar in bars and drums[bar]:
                p.drums(C_DRUM, bar * 16, drums[bar], kit)

    p0 = s.new()                                    # intro: drums come in on bar 3
    backing(p0, A, bars=(2, 3))
    p1 = s.new()
    backing(p1, A)
    p1.put(0, C_DRUM, note=60, ins=CRASH)
    p1.seq(C_LEAD, 0, "A4 - C5 - E5 - D5 C5 | C5 - A4 - F4 - G4 A4 | "
                      "G4 - C5 - E5 - G5 - | F5 E5 D5 - B4 - G4 -", LEAD, vib=0x44)
    p2 = s.new()
    backing(p2, A)
    p2.seq(C_LEAD, 0, "A4 - C5 - E5 - A5 - | G5 F5 E5 - C5 - A4 - | "
                      "G4 - E5 - D5 - C5 - | B4 - D5 - G5 - - .", LEAD, vib=0x44)
    p3 = s.new()
    backing(p3, B)
    p3.put(0, C_DRUM, note=60, ins=CRASH)
    p3.seq(C_LEAD, 0, "F5 - - E5 D5 - A4 - | C5 - - B4 A4 - E4 - | "
                      "F4 - A4 - C5 - F5 - | E5 - D5 - B4 - G#4 -", LEAD, vib=0x44)
    p4 = s.new()
    backing(p4, B)
    p4.seq(C_LEAD, 0, "A5 - - G5 F5 - D5 - | E5 - - D5 C5 - A4 - | "
                      "C5 - F5 - A5 - G5 - | B5 - G#5 - E5 - D5 -", LEAD, vib=0x44)
    p5 = s.new()                                    # outro: two bars of A minor, then stop
    for r in range(32):
        if r % 2 == 0 and r < 24:
            p5.put(r, C_ARP, note=midi("A4"), ins=ARP)
        p5.put(r, C_ARP, fx=("0", ARP_MINOR))
    p5.put(0, C_BASS, note=midi("A2"), ins=BASS)
    p5.put(28, C_BASS, fx=("A", 0x04))
    p5.put(30, C_BASS, note="off")
    p5.put(0, C_DRUM, note=60, ins=CRASH)
    p5.put(0, C_LEAD, note=midi("A5"), ins=LEAD)
    for r in range(1, 30):
        p5.put(r, C_LEAD, fx=("6", 0x01) if r >= 12 else ("4", 0x44))
    p5.put(30, C_LEAD, note="off")
    p5.put(31, C_DRUM, fx=("D", 0))
    s.orders = [0, 1, 2, 3, 4, 1, 2, 5]
    return s


def song_funk():
    samples = [
        Sample.looped("lead (saw)", lead_saw(), 38),
        Sample("stab (pluck)", pluck(0.5), 34),
        Sample.looped("bass (saw)", bass_saw(), 52, root=48),
        Sample("kick", kick(), 64, rate=DRUM_RATE),
        Sample("snare", snare(), 54, rate=DRUM_RATE),
        Sample("hat", hat(0.05, 70, 4), 30, rate=DRUM_RATE),
        Sample("hat (ghost)", hat(0.04, 80, 5), 14, rate=DRUM_RATE),
        Sample("open hat", hat(0.3, 10, 6), 24, rate=DRUM_RATE),
        Sample("", [0.0] * 2, 0),
        Sample("Cartridge Funk", [0.0] * 2, 0),
        Sample("swing: speed 7/5", [0.0] * 2, 0),
        Sample("CC0 - Pocket Tracker", [0.0] * 2, 0),
    ]
    LEAD, STAB, BASS, KICK, SNARE, HAT, GHOST, OHAT = 1, 2, 3, 4, 5, 6, 7, 8
    kit = {"K": KICK, "S": SNARE, "h": HAT, "g": GHOST, "o": OHAT}
    s = Song("Cartridge Funk", 4, samples, 6, 118)
    C_LEAD, C_BASS, C_STAB, C_DRUM = 0, 1, 2, 3

    A = [("D4", ARP_MINOR, "D2"), ("G4", ARP_MAJOR, "G2"), ("D4", ARP_MINOR, "D2"), ("G4", ARP_MAJOR, "G2")]
    B = [("Bb4", ARP_MAJOR, "Bb2"), ("A4", ARP_MAJOR, "A2"), ("D4", ARP_MINOR, "D2"), ("A4", ARP_MAJOR, "A2")]
    FUNK = [0, None, None, 12, None, None, 0, None, None, 10, 12, None, 7, None, 5, 7]
    STABS = (0, 3, 6, 10, 12)
    BEATS = ("K.g.S.gKg.K.S.go", "K.ghS.g.gKK.S.gh", "K.g.S.gKg.K.S.go", "K.ghS.g.KgS.SSgo")

    def backing(p, chords, stabs=True, drums=True, bass=True):
        for bar, (root, arp, b) in enumerate(chords):
            for r in range(16):
                row = bar * 16 + r
                if stabs and r in STABS:
                    p.put(row, C_STAB, note=midi(root), ins=STAB)
                if stabs and (r in STABS or r - 1 in STABS):
                    p.put(row, C_STAB, fx=("0", arp))
                if bass and FUNK[r] is not None:
                    p.put(row, C_BASS, note=midi(b) + FUNK[r], ins=BASS)
            if drums:
                p.drums(C_DRUM, bar * 16, BEATS[bar], kit)
        for row in range(64):                       # the swing: long row, short row
            p.put(row, C_DRUM, fx=("F", 7 if row % 2 == 0 else 5))

    p0 = s.new()
    backing(p0, A, stabs=False)
    p1 = s.new()
    backing(p1, A)
    p1.seq(C_LEAD, 0, "D5 . F5 . A5 - G5 . F5 - D5 . . . . . | "
                      ". . . . B4 . D5 . F5 - - . E5 . D5 . | "
                      "A5 - - . G5 . F5 . E5 . F5 . D5 - - . | "
                      "C5 . D5 . . . B4 - - - - - . . . .", LEAD, step=1, vib=0x34)
    p2 = s.new()
    backing(p2, B)
    p2.seq(C_LEAD, 0, "D5 - F5 - A5 - - . G5 . F5 . D5 . . . | "
                      "C#5 - - - E5 - - . G5 - - . E5 . . . | "
                      "F5 . E5 . D5 . C5 . A4 - - - . . . . | "
                      "E5 - - - - - - . C#5 - - - A4 . . .", LEAD, step=1, vib=0x34)
    p3 = s.new()                                    # outro: one bar of D minor, then stop
    for r in range(16):
        if r in STABS:
            p3.put(r, C_STAB, note=midi("D4"), ins=STAB)
        p3.put(r, C_STAB, fx=("0", ARP_MINOR))
        p3.put(r, C_DRUM, fx=("F", 7 if r % 2 == 0 else 5))
    p3.put(0, C_BASS, note=midi("D2"), ins=BASS)
    p3.put(3, C_BASS, note=midi("D3"), ins=BASS)
    p3.put(6, C_BASS, note=midi("D2"), ins=BASS)
    p3.put(12, C_BASS, note="off")
    p3.drums(C_DRUM, 0, "K.g.S.g.K..", kit)
    p3.put(0, C_LEAD, note=midi("D5"), ins=LEAD)
    for r in range(1, 12):
        p3.put(r, C_LEAD, fx=("4", 0x46))
    p3.put(12, C_LEAD, note="off")
    p3.cells[15][C_DRUM]["fx"] = ("D", 0)
    s.orders = [0, 1, 2, 0, 1, 2, 3]
    return s


def song_stardust():
    pad_data, pad_start, pad_len = pad()
    samples = [
        Sample("pad", pad_data, 34, loop=(pad_start, pad_len), root=48),
        Sample("bell", bell(), 44),
        Sample.looped("bass", bass_saw(), 40, root=48),
        Sample("kick", kick(), 56, rate=DRUM_RATE),
        Sample("snare", snare(), 34, rate=DRUM_RATE),
        Sample("hat", hat(0.05, 70, 8), 22, rate=DRUM_RATE),
        Sample("shaker", shaker(), 18, rate=DRUM_RATE),
    ]
    PAD, BELL, BASS, KICK, SNARE, HAT, SHAKE = 1, 2, 3, 4, 5, 6, 7
    s = Song("Stardust Drift", 8, samples, 6, 96)
    s.pans = [4, 8, 11, 7, 5, 11, 7, 10]
    C_PAD, C_BASS, C_BELL, C_ECHO, C_KICK, C_HAT = 0, 3, 4, 5, 6, 7

    chords = [  # three pad notes, bass note; two bars each
        (("E4", "G4", "B4"), "C2"), (("E4", "G4", "C5"), "A2"),
        (("E4", "A4", "C5"), "F2"), (("D4", "G4", "B4"), "G2"),
        (("E4", "G4", "B4"), "E2"), (("C4", "E4", "G4"), "A2"),
        (("C4", "F4", "A4"), "D2"), (("C4", "D4", "G4"), "G2"),
    ]
    melody = [
        "E5 - G5 - B5 - - - A5 - G5 - E5 - - -",
        "C5 - E5 - G5 - - - - - E5 - D5 - C5 -",
        "A4 - C5 - E5 - - - F5 - E5 - C5 - - -",
        "D5 - - - B4 - - - G4 - - - - - - -",
        "B4 - D5 - E5 - G5 - - - F#5 - E5 - - -",
        "E5 - - - C5 - D5 - E5 - - - - - - -",
        "F5 - E5 - D5 - C5 - A4 - - - C5 - D5 -",
        "D5 - - - - - - - G4 - B4 - D5 - - -",
    ]
    KICKS = "K.........K.....K.........K....."
    SNARES = "........S...............S......S"
    HATS = "h.s.h.s.h.s.h.ssh.s.h.s.h.s.h.ss"

    def section(p, first, drums=True, bell=True):
        for half in range(2):
            notes, bass = chords[first + half]
            base = half * 32
            for i, n in enumerate(notes):
                p.put(base, C_PAD + i, note=midi(n), ins=PAD, vol=40)
                p.put(base + 30, C_PAD + i, fx=("A", 0x03))
                p.put(base + 31, C_PAD + i, fx=("A", 0x03))
            p.put(base, C_BASS, note=midi(bass), ins=BASS)
            p.put(base + 16, C_BASS, note=midi(bass), ins=BASS, vol=32)
            p.put(base + 28, C_BASS, note=midi(bass) + 7, ins=BASS, vol=28)
            if bell:
                p.seq(C_BELL, base, melody[first + half], BELL)
                p.seq(C_ECHO, base + 3, melody[first + half], BELL, vol=16)
            if drums:
                for i, (k, sn) in enumerate(zip(KICKS, SNARES)):
                    if k == "K":
                        p.put(base + i, C_KICK, note=60, ins=KICK)
                    elif sn == "S":
                        p.put(base + i, C_KICK, note=60, ins=SNARE)
                p.drums(C_HAT, base, HATS, {"h": HAT, "s": SHAKE})
            else:
                p.drums(C_HAT, base, HATS.replace("h", "s"), {"s": SHAKE})

    p0 = s.new()
    section(p0, 0, drums=False, bell=False)
    for i, sec in enumerate((0, 2, 4, 6)):
        section(s.new(), sec)
    p5 = s.new()                                    # outro: C major 7 rings out
    for i, n in enumerate(("E4", "G4", "B4")):
        p5.put(0, C_PAD + i, note=midi(n), ins=PAD, vol=40)
        for r in range(16, 40):
            p5.put(r, C_PAD + i, fx=("A", 0x01))
    p5.put(0, C_BASS, note=midi("C2"), ins=BASS)
    p5.put(24, C_BASS, fx=("A", 0x02))
    p5.seq(C_BELL, 0, "C5 - E5 - G5 - B5 - - - - - C6", BELL)
    p5.seq(C_ECHO, 3, "C5 - E5 - G5 - B5 - - - - - C6", BELL, vol=16)
    p5.put(0, C_KICK, note=60, ins=KICK)
    p5.put(47, C_HAT, fx=("D", 0))
    s.orders = [0, 1, 2, 3, 4, 1, 2, 5]
    return s


SONGS = [
    ("pocket_overture.mod", song_overture, write_mod),
    ("cartridge_funk.mod", song_funk, write_mod),
    ("stardust_drift.s3m", song_stardust, write_s3m),
]


def main(argv):
    out = argv[1] if len(argv) > 1 else DEFAULT_OUT
    os.makedirs(out, exist_ok=True)
    for name, make, write in SONGS:
        path = os.path.join(out, name)
        write(make(), path)
        print(f"wrote {path} ({os.path.getsize(path)} bytes)")


if __name__ == "__main__":
    main(sys.argv)
