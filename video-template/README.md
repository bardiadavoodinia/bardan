# Car-meet hype edit: style breakdown + generator

## 1. What the reference video does

**Specs:** 10 s · 1720×1080 (≈16:10) · 24 fps · stereo AAC, mastered very loud (avg −7 dB).
**Music:** hard, bass-heavy track (phonk/trap style), about 130–140 BPM, one hit every ~0.45 s.

### Structure (timeline)
| Time | Shot | Effect |
|---|---|---|
| 0.0–0.6 | Gold wheel close-up, low angle | Speed ramp: fast → slow → fast, motion blur |
| 0.6–1.0 | Blue M2 rolling past | Whip-pan blur in and out |
| 1.0–1.4 | Dark car, headlights | Exposure dip into darkness, then the headlights flare |
| 1.5–2.0 | Trunk badge close-up | Slow push-in |
| 2.0–2.2 | Same badge | **Posterize / white burn-out glitch** |
| 2.3–2.8 | Green wagon from behind | **Exhaust flames + sparks** (added VFX) |
| 2.9–3.9 | White M4 → green wagon → lime M4 | 2–3 quick cuts, one per beat |
| 3.9–5.2 | Lime M4, green wagon | **Camera viewfinder HUD** over the motion blur |
| 5.2–5.4 | Wheel | **Glitch slices**, high contrast |
| 5.6–6.4 | Yellow truck wheel | **Spec-callout tracking lines** radiating from the hub |
| 6.4–6.9 | Blue car | Whip into **pixel-stretch** smear |
| 6.9–7.0 | Blue → green car | **Light-bar wipe** (bright vertical bar) |
| 7.5 | Transition | **Green light leak / streaks** |
| 7.7–8.2 | Old 7-series front | Zoom in, the headlights bloom |
| 8.3–8.9 | White M4 | Final hero shot, whip out |
| 8.9–10.0 | Black end card | `@handle` in white with a soft **glow** |

### The recipe (the rules that make it look like this)
1. **Every cut is on a beat.** Mostly 2 beats per shot (~1 s), with bursts of 1-beat cuts.
2. **Never a plain cut.** Every cut hides behind 2–3 frames of blur: whip, zoom blur, flash, glitch or a light wipe.
3. **Speed ramps:** each shot enters fast, goes slow-motion in the middle, and leaves fast.
4. **Impact on the hit:** a small zoom punch (≈110% → 100%) and camera shake on the first frames of each shot.
5. **Overlays for variety:** a viewfinder HUD on 1–2 shots, a tracking/spec callout on one detail shot.
6. **Grade:** teal shadows, warm/orange highlights, lifted blacks, extra saturation, bloom on lights, vignette, grain.
7. **Shot list:** wheels, badges, headlights, exhaust, low angles, cars rolling past the lens. Mix close details with wide hero shots.
8. **Outro:** about 1–1.5 s of black with a glowing handle, while the music keeps playing.

### How to film for this style
- Shoot at **60 fps** (or 120) so the slow-motion parts stay smooth. Hold each move 3–5 s.
- Go low to the ground and close to wheels and badges, and walk or orbit slowly with a gimbal or a stable hand.
- Golden hour (sunset) gives the warm highlights you see in the reference.
- Get some shots of cars **driving past** the camera; these make the best whip transitions.

## 2. Make your own edit automatically

Requirements: Python 3 with `numpy`, `opencv-python-headless` and `pillow`, plus `ffmpeg`.

```bash
pip install numpy opencv-python-headless pillow
```

**Auto mode:** put your clips in a folder and pick a song.

```bash
python3 make_edit.py --clips ./my_clips --music song.mp3 --music-start 32 \
    --handle "your.name" --out edit.mp4
```

- `--music-start` is where in the song to begin. Pick the drop.
- `--duration 15` makes it longer (default 10 s, including the 1.6 s end card).
- `--size 1080x1920` gives vertical TikTok/Reels, and `1920x1080` gives YouTube.
- `--seed 5` re-rolls the shot order and transitions to get a different version.
- `--bpm 140` forces the tempo if the auto-detect is off.
- `--hud-every 0` turns the viewfinder HUD off.

**Hand-picked mode:** you choose each shot, as in `plan.example.json`:

```json
{"clip": "wheel.mp4", "start": 2.0, "beats": 2, "ramp": true,
 "transition": "zoom", "hud": false, "callout": [0.5, 0.6], "labels": ["FORGED", "22\""]}
```

```bash
python3 make_edit.py --plan plan.json --music song.mp3 --handle "your.name" --out edit.mp4
```

The transition types are `whip`, `whip_v`, `zoom`, `flash`, `glitch`, `wipe` and `leak`.
`callout` is the x/y position (0–1) of the point that the tracking lines start from, such as a wheel hub.

## 3. What the script cannot copy automatically
These need real compositing (After Effects or CapCut) on top of the generated edit:
- **Exhaust flames / sparks:** use a fire-and-sparks overlay clip in Screen blend mode.
- **Spec lines that stick to a moving wheel:** the script draws them at a fixed point. Use motion tracking in AE/CapCut to make them follow.
- **Pixel-stretch / datamosh smear:** use a "pixel sort" or "datamosh" plugin or preset.
