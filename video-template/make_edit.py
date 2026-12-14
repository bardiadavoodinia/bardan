#!/usr/bin/env python3
"""
make_edit.py - beat-synced "car meet hype edit" generator.

Recreates the editing STYLE of the reference clip (not its footage):
  * cuts locked to the music beat (~1 cut per 1-2 beats)
  * speed ramps  (fast -> slow-mo -> fast) with real motion blur
  * whip-pan / zoom-blur / flash / glitch / light-wipe / color-leak transitions
  * zoom punch + camera shake on every cut
  * camera-viewfinder HUD overlay on some shots
  * optional "spec callout" tracking lines (e.g. on a wheel)
  * teal/orange grade, bloom, vignette, film grain
  * black end card with a glowing @handle

Usage (auto mode):
  python3 make_edit.py --clips my_clips/ --music song.mp3 --handle "your.name" --out edit.mp4

Usage (hand-picked shots):
  python3 make_edit.py --plan plan.json --music song.mp3 --handle "your.name" --out edit.mp4
  (see plan.example.json)
"""
import argparse, json, math, os, random, subprocess, sys, glob

import cv2
import numpy as np

FPS = 24
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm")


# --------------------------------------------------------------------------- audio / beats
def load_audio_mono(path, start, dur, sr=22050):
    cmd = ["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(dur), "-i", path,
           "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32), sr


def beat_analysis(path, start, dur, bpm=None):
    """Return (beat_period_seconds, list_of_beat_times, list_of_onset_times)."""
    a, sr = load_audio_mono(path, start, dur)
    hop = 512
    n = len(a) // hop
    if n < 8:
        p = 60.0 / (bpm or 128)
        return p, list(np.arange(0, dur, p)), []
    frames = a[: n * hop].reshape(n, hop)
    # emphasise kick/bass: crude low-pass by moving average before energy
    e = np.log((frames ** 2).sum(1) + 1e-9)
    env = np.maximum(np.diff(e, prepend=e[0]), 0)
    env = np.convolve(env, np.ones(3) / 3, mode="same")
    t_of = lambda i: i * hop / sr

    thr = env.mean() + 1.5 * env.std()
    onsets, last = [], -1
    for i in range(1, n - 1):
        if env[i] > thr and env[i] >= env[i - 1] and env[i] >= env[i + 1]:
            if t_of(i) - last > 0.22:
                onsets.append(t_of(i)); last = t_of(i)

    if bpm:
        period = 60.0 / bpm
    else:  # autocorrelation tempo estimate in 90-180 bpm
        ac = np.correlate(env - env.mean(), env - env.mean(), mode="full")[n - 1:]
        lo, hi = int(0.333 * sr / hop), int(0.667 * sr / hop)
        lag = lo + int(np.argmax(ac[lo:hi]))
        period = lag * hop / sr
    # phase: align grid to onsets
    best, best_ph = -1, 0.0
    for ph in np.linspace(0, period, 24, endpoint=False):
        grid = np.arange(ph, dur, period)
        idx = np.clip((grid * sr / hop).astype(int), 0, n - 1)
        s = env[idx].sum()
        if s > best:
            best, best_ph = s, ph
    beats = list(np.arange(best_ph, dur, period))
    return period, beats, onsets


def plan_cut_times(dur_video, beats, onsets, period, rng):
    """Cut points on beats, mostly 2-beat shots with 1-beat bursts, snapped to onsets."""
    pattern = [2, 2, 1, 1, 2, 2, 2, 1, 1, 1, 2, 2]
    cuts, b, k = [0.0], 0, rng.randrange(len(pattern))
    # first cut: first beat after ~0.8s
    while b < len(beats) and beats[b] < 0.8:
        b += 1
    while b < len(beats) and beats[b] < dur_video - 0.35:
        t = beats[b]
        near = [o for o in onsets if abs(o - t) < 0.09]
        if near:
            t = min(near, key=lambda o: abs(o - t))
        if t - cuts[-1] > 0.3:
            cuts.append(t)
        b += pattern[k % len(pattern)]; k += 1
    cuts.append(dur_video)
    # frame-align
    cuts = sorted(set(round(c * FPS) / FPS for c in cuts))
    return cuts


# --------------------------------------------------------------------------- source frames
def probe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout
    try:
        return float(out.strip())
    except ValueError:
        return 0.0


def cover_resize(img, W, H, extra=1.0):
    h, w = img.shape[:2]
    s = max(W / w, H / h) * extra
    nw, nh = max(W, int(round(w * s))), max(H, int(round(h * s)))
    img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    x0, y0 = (nw - W) // 2, (nh - H) // 2
    return img[y0:y0 + H, x0:x0 + W]


def read_source(path, start, src_dur, W, H):
    cap = cv2.VideoCapture(path)
    sfps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    if sfps > 240 or sfps < 1:
        sfps = 30.0
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, start) * 1000.0)
    need = int(math.ceil(src_dur * sfps)) + 8
    frames = []
    for _ in range(need):
        ok, f = cap.read()
        if not ok:
            break
        frames.append(cover_resize(f, W, H))
    cap.release()
    if not frames:
        frames = [np.zeros((H, W, 3), np.uint8)]
    return frames, sfps


# --------------------------------------------------------------------------- shot rendering
def ramp_speed(u, fast, slow):
    a = max(0.0, 1 - u / 0.22) ** 2
    b = max(0.0, (u - 0.78) / 0.22) ** 2
    return slow + (fast - slow) * (a + b)


def render_shot(shot, n_out, W, H, rng):
    """Return list of uint8 frames (len n_out) with speed ramp + motion blur."""
    ramp = shot.get("ramp", True)
    if ramp:
        fast, slow = shot.get("fast", 3.0), shot.get("slow", 0.55)
        speeds = [ramp_speed((i + 0.5) / n_out, fast, slow) for i in range(n_out)]
    else:
        sp = shot.get("speed", 1.0)
        speeds = [sp] * n_out
    src_times = np.concatenate([[0], np.cumsum(speeds) / FPS])[:-1]
    src_dur = src_times[-1] + speeds[-1] / FPS + 0.1
    frames, sfps = read_source(shot["clip"], shot["start"], src_dur, W, H)
    last = len(frames) - 1
    out = []
    for t, v in zip(src_times, speeds):
        c = t * sfps
        span = v * sfps / FPS  # source frames covered by one output frame
        if span > 1.6:  # motion blur by averaging the covered frames
            k = int(min(9, round(span)))
            idxs = np.clip(np.round(np.linspace(c - span / 2, c + span / 2, k)).astype(int), 0, last)
            acc = np.zeros((H, W, 3), np.float32)
            for i in idxs:
                acc += frames[i]
            out.append((acc / len(idxs)).astype(np.uint8))
        else:
            out.append(frames[int(np.clip(round(c), 0, last))].copy())
    return out


def punch_and_shake(frames, rng, strength=1.0):
    """Zoom punch (1.12 -> 1.0) + decaying shake on the first frames of a shot."""
    H, W = frames[0].shape[:2]
    n = min(8, len(frames))
    for i in range(n):
        p = i / n
        ease = (1 - p) ** 3
        scale = 1.0 + 0.12 * ease * strength + 0.02
        amp = 18 * ease * strength
        dx, dy = rng.uniform(-amp, amp), rng.uniform(-amp, amp)
        M = cv2.getRotationMatrix2D((W / 2, H / 2), rng.uniform(-0.6, 0.6) * ease, scale)
        M[0, 2] += dx; M[1, 2] += dy
        frames[i] = cv2.warpAffine(frames[i], M, (W, H), borderMode=cv2.BORDER_REFLECT)
    # tiny constant push-in for the rest of the shot (keeps it alive)
    for i in range(n, len(frames)):
        s = 1.02 + 0.03 * (i - n) / max(1, len(frames) - n)
        M = cv2.getRotationMatrix2D((W / 2, H / 2), 0, s)
        frames[i] = cv2.warpAffine(frames[i], M, (W, H), borderMode=cv2.BORDER_REFLECT)


# --------------------------------------------------------------------------- transitions
def dir_blur(img, length, horizontal=True):
    if length < 3:
        return img
    h, w = img.shape[:2]
    small = cv2.resize(img, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
    L = max(3, int(length / 2) | 1)
    k = np.zeros((L, L), np.float32)
    if horizontal:
        k[L // 2, :] = 1.0 / L
    else:
        k[:, L // 2] = 1.0 / L
    small = cv2.filter2D(small, -1, k, borderType=cv2.BORDER_REFLECT)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)


def zoom_blur(img, amount):
    h, w = img.shape[:2]
    small = cv2.resize(img, (w // 2, h // 2), interpolation=cv2.INTER_AREA).astype(np.float32)
    acc = np.zeros_like(small)
    steps = 7
    for s in np.linspace(1.0, 1.0 + amount, steps):
        M = cv2.getRotationMatrix2D((w / 4, h / 4), 0, s)
        acc += cv2.warpAffine(small, M, (w // 2, h // 2), borderMode=cv2.BORDER_REFLECT)
    return cv2.resize((acc / steps).astype(np.uint8), (w, h))


def shift(img, dx):
    M = np.float32([[1, 0, dx], [0, 1, 0]])
    return cv2.warpAffine(img, M, (img.shape[1], img.shape[0]), borderMode=cv2.BORDER_REFLECT)


def expose(img, amt):
    return cv2.convertScaleAbs(img, alpha=1 + 0.45 * amt, beta=30 * amt)


def glitch(img, other, amt, rng):
    h, w = img.shape[:2]
    out = img.copy()
    y = 0
    while y < h:
        bh = rng.randint(8, 70)
        if rng.random() < 0.55 * amt + 0.1:
            src = other if (other is not None and rng.random() < 0.4) else img
            dx = int(rng.uniform(-1, 1) * 260 * amt)
            out[y:y + bh] = np.roll(src[y:y + bh], dx, axis=1)
        y += bh
    # RGB split
    o = int(14 * amt)
    if o:
        out[:, :, 2] = np.roll(out[:, :, 2], o, axis=1)
        out[:, :, 0] = np.roll(out[:, :, 0], -o, axis=1)
    if amt > 0.6:  # crush to high-contrast like the reference
        out = cv2.convertScaleAbs(out, alpha=1.6, beta=-60)
    return out


def light_wipe(a, b, pos, W):
    """Bright soft bar at x=pos; left of it shows b, right shows a."""
    h, w = a.shape[:2]
    xs = np.arange(w, dtype=np.float32)
    edge = 0.035 * w
    m = np.clip((pos - xs) / edge + 0.5, 0, 1)[None, :, None]
    out = a.astype(np.float32) * (1 - m) + b.astype(np.float32) * m
    bar = np.exp(-((xs - pos) / (0.05 * w)) ** 2)[None, :, None]
    out = out + bar * 420
    return np.clip(out, 0, 255).astype(np.uint8)


def color_leak(img, amt, color, rng):
    h, w = img.shape[:2]
    out = dir_blur(img, 200 * amt, True).astype(np.float32)
    leak = np.zeros((h // 4, w // 4, 3), np.float32)
    for _ in range(6):
        y = rng.randint(0, h // 4)
        cv2.line(leak, (0, y), (w // 4, y + rng.randint(-40, 40)), color, rng.randint(2, 10))
    leak = cv2.GaussianBlur(leak, (0, 0), 6)
    leak = cv2.resize(leak, (w, h))
    out = out * (1 - 0.35 * amt) + leak * amt * 1.6 + 40 * amt
    return np.clip(out, 0, 255).astype(np.uint8)


TRANSITIONS = ["whip", "whip", "zoom", "flash", "glitch", "wipe", "leak", "whip_v"]


def apply_transition(A, B, kind, rng):
    """Modify last 3 frames of A and first 3 frames of B in place."""
    n = min(3, len(A), len(B))
    if n == 0:
        return
    W = A[0].shape[1]
    inten_out = [0.35, 0.7, 1.0][-n:]
    inten_in = [1.0, 0.7, 0.35][:n]
    sign = rng.choice([-1, 1])
    leak_col = rng.choice([(40, 255, 60), (255, 190, 60), (60, 120, 255), (200, 220, 255)])  # BGR
    for j in range(n):
        ia, ib = len(A) - n + j, j
        ta, tb = inten_out[j], inten_in[j]
        if kind in ("whip", "whip_v"):
            hor = kind == "whip"
            A[ia] = expose(dir_blur(A[ia], 260 * ta, hor), 0.5 * ta)
            B[ib] = expose(dir_blur(B[ib], 260 * tb, hor), 0.5 * tb)
            if hor:
                A[ia] = shift(A[ia], -sign * ta * W * 0.18)
                B[ib] = shift(B[ib], sign * tb * W * 0.18)
        elif kind == "zoom":
            A[ia] = expose(zoom_blur(A[ia], 0.35 * ta), 0.4 * ta)
            B[ib] = expose(zoom_blur(B[ib], 0.35 * tb), 0.4 * tb)
        elif kind == "flash":
            A[ia] = expose(A[ia], 0.5 * ta)
            w = np.full_like(B[ib], 255)
            B[ib] = cv2.addWeighted(B[ib], 1 - 0.85 * tb, w, 0.85 * tb, 0)
        elif kind == "glitch":
            A[ia] = glitch(A[ia], B[0], ta, rng)
            B[ib] = glitch(B[ib], A[-1], tb, rng)
        elif kind == "leak":
            A[ia] = color_leak(A[ia], ta, leak_col, rng)
            B[ib] = color_leak(B[ib], tb, leak_col, rng)
    if kind == "wipe":
        total = 2 * n
        for j in range(n):
            pa = (j + 1) / (total + 1) * W * 1.2 - 0.1 * W
            pb = (n + j + 1) / (total + 1) * W * 1.2 - 0.1 * W
            A[len(A) - n + j] = light_wipe(A[len(A) - n + j], B[0], pa, W)
            B[j] = light_wipe(A[-1], B[j], pb, W)


# --------------------------------------------------------------------------- overlays
def draw_hud(img, frame_no, rng_seed=0):
    h, w = img.shape[:2]
    ov = img.copy()
    col, th, aa = (245, 245, 245), max(2, w // 700), cv2.LINE_AA
    x0, x1, y0, y1 = int(0.17 * w), int(0.83 * w), int(0.16 * h), int(0.92 * h)
    L, r = int(0.06 * w), int(0.018 * w)
    for (cx, cy, sx, sy) in [(x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)]:
        cv2.line(ov, (cx + sx * r, cy), (cx + sx * L, cy), col, th, aa)
        cv2.line(ov, (cx, cy + sy * r), (cx, cy + sy * L), col, th, aa)
        cv2.ellipse(ov, (cx + sx * r, cy + sy * r), (r, r), 0,
                    {(1, 1): 180, (-1, 1): 270, (1, -1): 90, (-1, -1): 0}[(sx, sy)], 90, col, th, aa)
    # side edge ticks
    cv2.line(ov, (x0, (y0 + y1) // 2 - L // 2), (x0, (y0 + y1) // 2 + L // 2), col, th, aa)
    cv2.line(ov, (x1, (y0 + y1) // 2 - L // 2), (x1, (y0 + y1) // 2 + L // 2), col, th, aa)
    cx, cy = w // 2, (y0 + y1) // 2
    s = int(0.006 * w)
    cv2.rectangle(ov, (cx - s, cy - s), (cx + s, cy + s), col, th, aa)
    cv2.line(ov, (x0 + int(0.04 * w), cy), (x0 + int(0.1 * w), cy), col, th, aa)
    cv2.line(ov, (x1 - int(0.1 * w), cy), (x1 - int(0.04 * w), cy), col, th, aa)
    fs = 0.0004 * w
    tc = "00:00:%02d:%02d" % ((frame_no // FPS) % 60, frame_no % FPS)
    (tw, _), _ = cv2.getTextSize(tc, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)
    cv2.putText(ov, tc, (cx - tw // 2, y0 + int(0.04 * h)), cv2.FONT_HERSHEY_SIMPLEX, fs, col, 1, aa)
    by = y1 - int(0.035 * h)
    cv2.putText(ov, "M", (cx - int(0.06 * w), by), cv2.FONT_HERSHEY_SIMPLEX, fs, col, 1, aa)
    cv2.putText(ov, "ISO 100", (cx - int(0.035 * w), by), cv2.FONT_HERSHEY_SIMPLEX, fs, col, 1, aa)
    cv2.putText(ov, "1/50", (cx + int(0.025 * w), by), cv2.FONT_HERSHEY_SIMPLEX, fs, col, 1, aa)
    if (frame_no // 6) % 2 == 0:  # blinking REC dot
        cv2.circle(ov, (cx + int(0.065 * w), by - int(0.006 * h)), max(3, w // 300), (40, 40, 235), -1, aa)
    return cv2.addWeighted(ov, 0.85, img, 0.15, 0)


def draw_callout(img, pt, k, labels):
    """Tracking/spec lines radiating from a point (normalised x,y), grows with k (0..1)."""
    h, w = img.shape[:2]
    cx, cy = int(pt[0] * w), int(pt[1] * h)
    ov = img.copy()
    col, aa = (60, 230, 255), cv2.LINE_AA  # yellow-gold BGR
    n = len(labels)
    R = int(0.33 * h * min(1.0, k * 1.5))
    for i, lab in enumerate(labels):
        ang = -math.pi / 2 + 2 * math.pi * i / n + 0.3
        ex, ey = int(cx + R * math.cos(ang)), int(cy + R * math.sin(ang))
        cv2.line(ov, (cx, cy), (ex, ey), col, 1, aa)
        cv2.circle(ov, (ex, ey), 4, col, -1, aa)
        if k > 0.3:
            cv2.putText(ov, lab, (ex + 6, ey - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.00028 * w, (255, 255, 255), 1, aa)
    cv2.circle(ov, (cx, cy), 6, col, 2, aa)
    return cv2.addWeighted(ov, 0.9, img, 0.1, 0)


# --------------------------------------------------------------------------- grade
class Grader:
    def __init__(self, W, H, rng):
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
        self.vig = np.clip(1.0 - 0.38 * np.clip(d - 0.55, 0, None) ** 1.6, 0.45, 1)[..., None]
        # S-curve LUT
        x = np.arange(256) / 255.0
        s = 1 / (1 + np.exp(-(x - 0.5) * 6.0))
        s = (s - s.min()) / (s.max() - s.min())
        s = 0.55 * s + 0.45 * x
        s = 0.03 + 0.95 * s  # lifted blacks / soft highlights (filmic)
        self.lut = np.clip(s * 255, 0, 255).astype(np.uint8)
        self.grain = [rng_np.normal(0, 2.5, (H, W, 1)).astype(np.float32) for rng_np in
                      [np.random.default_rng(i) for i in range(6)]]
        self.i = 0

    def __call__(self, img):
        img = cv2.LUT(img, self.lut)
        f = img.astype(np.float32) / 255.0
        lum = f.mean(axis=2, keepdims=True)
        sh = (1 - lum) ** 2
        hi = lum ** 2
        f += sh * np.array([0.05, 0.025, -0.03], np.float32)   # teal shadows  (BGR)
        f += hi * np.array([-0.04, 0.0, 0.04], np.float32)     # warm highlights
        g = f.mean(axis=2, keepdims=True)
        f = g + (f - g) * 1.18                                  # saturation
        # bloom
        small = cv2.resize(f, (f.shape[1] // 4, f.shape[0] // 4), interpolation=cv2.INTER_AREA)
        bright = np.clip(small - 0.8, 0, None)
        bright = cv2.GaussianBlur(bright, (0, 0), 9)
        f += cv2.resize(bright, (f.shape[1], f.shape[0])) * 0.7
        f *= self.vig
        f = f * 255.0 + self.grain[self.i % len(self.grain)]
        self.i += 1
        return np.clip(f, 0, 255).astype(np.uint8)


# --------------------------------------------------------------------------- end card
def end_card(W, H, text, font_path, n_frames):
    from PIL import Image, ImageDraw, ImageFont
    size = int(H * 0.05)
    try:
        font = ImageFont.truetype(font_path, size)
    except Exception:
        font = ImageFont.load_default()
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    bb = d.textbbox((0, 0), text, font=font)
    d.text(((W - (bb[2] - bb[0])) / 2 - bb[0], (H - (bb[3] - bb[1])) / 2 - bb[1]), text, fill=255, font=font)
    t = np.asarray(im, np.float32) / 255.0
    glow = cv2.GaussianBlur(t, (0, 0), H * 0.05) * 3.5 + cv2.GaussianBlur(t, (0, 0), H * 0.01) * 1.2
    base = np.clip(t + glow * 0.6, 0, 1)
    frames = []
    for i in range(n_frames):
        a = min(1.0, (i + 1) / 4)  # quick fade in
        flick = 1.0 if i > 4 else (0.6 + 0.4 * ((i * 7) % 3) / 2)
        v = np.clip(base * a * flick * 245, 0, 255).astype(np.uint8)
        frames.append(cv2.merge([v, v, v]))
    return frames


# --------------------------------------------------------------------------- main
def find_font():
    for p in ["/usr/share/fonts/opentype/inter/Inter-SemiBold.otf",
              "/usr/share/fonts/opentype/inter/Inter-Medium.otf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/System/Library/Fonts/Helvetica.ttc", "C:/Windows/Fonts/arialbd.ttf"]:
        if os.path.exists(p):
            return p
    return ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clips", help="folder with source video clips")
    ap.add_argument("--plan", help="JSON shot list (optional, overrides auto picking)")
    ap.add_argument("--music", required=True)
    ap.add_argument("--music-start", type=float, default=0.0, help="seconds into the song to start")
    ap.add_argument("--duration", type=float, default=10.0, help="total length incl. end card")
    ap.add_argument("--endcard", type=float, default=1.6, help="end card length (0 = none)")
    ap.add_argument("--handle", default="your.name", help="text on the end card")
    ap.add_argument("--size", default="1720x1080", help="WxH, e.g. 1920x1080 or 1080x1920")
    ap.add_argument("--bpm", type=float, help="force tempo instead of auto-detect")
    ap.add_argument("--hud-every", type=int, default=5, help="put viewfinder HUD on every Nth shot (0=off)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--font", default=find_font())
    ap.add_argument("--crf", type=int, default=21)
    ap.add_argument("--out", default="edit.mp4")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    W, H = [int(v) for v in args.size.lower().split("x")]
    total = args.duration
    vid_dur = total - args.endcard

    period, beats, onsets = beat_analysis(args.music, args.music_start, total, args.bpm)
    print(f"tempo ~ {60 / period:.1f} bpm, {len(onsets)} onsets")

    # ---- shot list
    if args.plan:
        plan = json.load(open(args.plan))
        base = os.path.dirname(os.path.abspath(args.plan))
        shots = []
        t = 0.0
        bi = 0
        for s in plan:
            s = dict(s)
            if not os.path.isabs(s["clip"]):
                s["clip"] = os.path.join(base, s["clip"])
            shots.append(s)
        # cut times from beats per shot
        cuts = [0.0]
        for s in shots:
            nb = s.get("beats", 2)
            target = cuts[-1] + nb * period
            near = [o for o in onsets if abs(o - target) < 0.09]
            cuts.append(min(near, key=lambda o: abs(o - target)) if near else target)
        cuts = [round(c * FPS) / FPS for c in cuts]
        vid_dur = cuts[-1]
        total = vid_dur + args.endcard
    else:
        if not args.clips:
            sys.exit("give --clips or --plan")
        files = sorted(f for f in glob.glob(os.path.join(args.clips, "*")) if f.lower().endswith(VIDEO_EXT))
        if not files:
            sys.exit("no video clips found in " + args.clips)
        durs = {f: probe_duration(f) for f in files}
        cuts = plan_cut_times(vid_dur, beats, onsets, period, rng)
        order = files[:]
        rng.shuffle(order)
        shots = []
        for i in range(len(cuts) - 1):
            f = order[i % len(order)]
            if i % len(order) == len(order) - 1:
                rng.shuffle(order)
            ramp = rng.random() < 0.65
            need = (cuts[i + 1] - cuts[i]) * (1.6 if ramp else 1.0) + 0.3
            st = rng.uniform(0, max(0.0, durs[f] - need))
            shots.append({"clip": f, "start": st, "ramp": ramp,
                          "speed": rng.choice([1.0, 0.7, 1.0]),
                          "hud": bool(args.hud_every) and i % args.hud_every == args.hud_every - 2})
    kinds = []
    for i in range(len(shots)):
        k = shots[i].get("transition") or rng.choice(TRANSITIONS)
        if kinds and k == kinds[-1]:
            k = rng.choice(TRANSITIONS)
        kinds.append(k)

    print(f"{len(shots)} shots, cuts: " + ", ".join(f"{c:.2f}" for c in cuts))

    # ---- encoder
    tmp_video = args.out + ".noaudio.mp4"
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
                            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-c:v", "libx264", "-preset", "slow", "-tune", "grain", "-maxrate", "12M", "-bufsize", "24M", "-crf", str(args.crf),
                            "-pix_fmt", "yuv420p", tmp_video], stdin=subprocess.PIPE)
    grade = Grader(W, H, rng)
    frame_no = 0

    def emit(frames, graded=False):
        nonlocal frame_no
        for f in frames:
            enc.stdin.write((f if graded else grade(f)).tobytes())
            frame_no += 1

    prev = None
    for i, s in enumerate(shots):
        n_out = int(round((cuts[i + 1] - cuts[i]) * FPS))
        fr = render_shot(s, n_out, W, H, rng)
        punch_and_shake(fr, rng, 1.0 if i else 0.4)
        if s.get("callout"):
            labels = s.get("labels") or ["ATR", "R22", "FORGED", "5x120", "ET35", "CONCAVE", "GOLD", "SPEC"]
            for j in range(len(fr)):
                fr[j] = draw_callout(fr[j], s["callout"], j / max(1, len(fr) - 1), labels)
        if s.get("hud"):
            for j in range(len(fr)):
                fr[j] = draw_hud(fr[j], frame_no + j)
        if prev is not None:
            apply_transition(prev, fr, kinds[i], rng)
            emit(prev)
        prev = fr
        print(f"  shot {i + 1}/{len(shots)}  {os.path.basename(s['clip'])} @ {s['start']:.2f}s"
              f"  ramp={s.get('ramp', True)} hud={bool(s.get('hud'))} in={kinds[i] if i else '-'}")
    # exit of last shot into end card: zoom-blur flash
    if prev is not None:
        n = min(4, len(prev))
        for j in range(n):
            t = (j + 1) / n
            prev[-n + j] = expose(zoom_blur(dir_blur(prev[-n + j], 200 * t), 0.3 * t), 0.4 * t)
        emit(prev)
    if args.endcard > 0:
        emit(end_card(W, H, args.handle, args.font, int(round(args.endcard * FPS))), graded=True)
    enc.stdin.close()
    enc.wait()

    # ---- mux music
    dur = frame_no / FPS
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp_video, "-ss", str(args.music_start),
                    "-t", f"{dur:.3f}", "-i", args.music, "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-af", f"afade=t=out:st={max(0, dur - 0.5):.3f}:d=0.5",
                    "-shortest", "-movflags", "+faststart", args.out], check=True)
    os.remove(tmp_video)
    print(f"done -> {args.out}  ({dur:.2f}s, {W}x{H}@{FPS})")


if __name__ == "__main__":
    main()
