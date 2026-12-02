"""Render the narrator's voice offline from web/narration/script.md.

Not part of the site or the Python package. Runs in a throwaway environment, never in the project's dependencies:

    uv run --no-project --python 3.12 --with kokoro-onnx==0.6.1 --with soundfile==0.13.1 \
        python web/narration/render.py --voice bm_george --treatment candle

Model (downloaded by hand, see web/narration/VOICE.md for source, licence and checksums):
    data/cache/tts/kokoro-v1.0.onnx, data/cache/tts/voices-v1.0.bin

Writes, per section of the script: web/public/narration/<id>.mp3 and the caption cues web/public/narration/<id>.json,
plus web/public/narration/index.json. With --sample-dir, renders only the given sections into that folder (used for
the voice samples in docs/narration-samples/). The browser only plays these files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "web/narration/script.md"
MODEL = ROOT / "data/cache/tts/kokoro-v1.0.onnx"
VOICES = ROOT / "data/cache/tts/voices-v1.0.bin"
OUT = ROOT / "web/public/narration"
SR = 24_000
GAP_S = 0.55  # silence between sentences
LEAD_S = 0.35  # silence before the first sentence

# "Enchanted" treatments: (pitch factor, ffmpeg filter chain after the pitch change).
# The pitch factor lowers the voice by resampling, which also slows it by the same factor; cue times are scaled.
TREATMENTS: dict[str, tuple[float, str]] = {
    # a low voice in a stone room: slight pitch-down, two soft early echoes, warm low-pass
    "candle": (0.94, "aecho=0.85:0.6:45|95:0.22|0.12,highpass=f=70,lowpass=f=7200"),
    # a deeper, more distant voice: lower pitch, longer echo tail
    "crypt": (0.90, "aecho=0.8:0.55:70|160|260:0.25|0.15|0.08,highpass=f=60,lowpass=f=6000"),
    # nearly dry: the plain voice, slowed only by the speech rate
    "plain": (1.0, "highpass=f=70"),
}


def parse_script(path: Path) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        elif current and line and not line.startswith("<!--"):
            sections[current].append(line)
    if not sections:
        sys.exit(f"no '## <id>' sections in {path}")
    return sections


def render_section(tts: Kokoro, sentences: list[str], voice: str, speed: float, lang: str) -> tuple[np.ndarray, list[dict]]:
    parts = [np.zeros(int(LEAD_S * SR), dtype=np.float32)]
    cues = []
    t = LEAD_S
    for i, text in enumerate(sentences):
        audio, sr = tts.create(text, voice=voice, speed=speed, lang=lang)
        assert sr == SR, sr
        audio = np.asarray(audio, dtype=np.float32)
        dur = len(audio) / SR
        cues.append({"start": t, "end": t + dur, "text": text})
        parts.append(audio)
        t += dur
        if i < len(sentences) - 1:
            parts.append(np.zeros(int(GAP_S * SR), dtype=np.float32))
            t += GAP_S
    parts.append(np.zeros(int(1.2 * SR), dtype=np.float32))  # room for the echo tail
    return np.concatenate(parts), cues


def treat_and_encode(wav: Path, out_mp3: Path, treatment: str) -> float:
    factor, chain = TREATMENTS[treatment]
    filters = []
    if factor != 1.0:
        filters.append(f"asetrate={int(SR * factor)},aresample={SR}")
    filters.append(chain)
    filters.append("loudnorm=I=-20:TP=-3:LRA=11")
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(wav), "-af", ",".join(filters),
         "-ac", "1", "-ar", str(SR), "-c:a", "libmp3lame", "-b:a", "40k", "-map_metadata", "-1", str(out_mp3)],
        check=True,
    )
    return factor


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", default="bm_george")
    ap.add_argument("--treatment", default="candle", choices=sorted(TREATMENTS))
    ap.add_argument("--speed", type=float, default=0.86)
    ap.add_argument("--lang", default="en-gb")
    ap.add_argument("--only", nargs="*", help="section ids to render (default: all)")
    ap.add_argument("--script", default=str(SCRIPT), help="script file (default: web/narration/script.md)")
    ap.add_argument("--sample-dir", help="write <id>-<voice>-<treatment>.mp3 here instead of web/public/narration")
    a = ap.parse_args()

    script = Path(a.script)
    sections = parse_script(script)
    ids = a.only or list(sections)
    tts = Kokoro(str(MODEL), str(VOICES))
    index = {"voice": a.voice, "treatment": a.treatment, "speed": a.speed, "lang": a.lang,
             "model": "Kokoro-82M v1.0 (ONNX, kokoro-onnx model-files-v1.0)", "licence": "Apache-2.0",
             "script_sha256": hashlib.sha256(script.read_bytes()).hexdigest(), "sections": {}}
    for sid in ids:
        audio, cues = render_section(tts, sections[sid], a.voice, a.speed, a.lang)
        with tempfile.TemporaryDirectory() as td:
            wav = Path(td) / "raw.wav"
            sf.write(wav, audio, SR)
            if a.sample_dir:
                out = Path(a.sample_dir) / f"{sid}-{a.voice}-{a.treatment}.mp3"
            else:
                out = OUT / f"{sid}.mp3"
            factor = treat_and_encode(wav, out, a.treatment)
        scale = 1.0 / factor
        cues = [{"start": round(c["start"] * scale, 2), "end": round(c["end"] * scale, 2), "text": c["text"]} for c in cues]
        duration = round(len(audio) / SR * scale, 2)
        size = out.stat().st_size
        print(f"{sid}: {duration:.1f} s, {size / 1024:.0f} KB -> {out}")
        if not a.sample_dir:
            (OUT / f"{sid}.json").write_text(json.dumps({"id": sid, "duration": duration, "cues": cues}, indent=1) + "\n")
            index["sections"][sid] = {"src": f"{sid}.mp3", "captions": f"{sid}.json", "duration": duration, "bytes": size}
    if not a.sample_dir:
        if a.only and (OUT / "index.json").exists():
            # keep the sections that were not re-rendered; their files are unchanged
            old = json.loads((OUT / "index.json").read_text())
            if (old.get("voice"), old.get("treatment"), old.get("speed")) == (a.voice, a.treatment, a.speed):
                merged = {**old.get("sections", {}), **index["sections"]}
                order = list(sections)
                index["sections"] = {k: merged[k] for k in order if k in merged}
        (OUT / "index.json").write_text(json.dumps(index, indent=1) + "\n")


if __name__ == "__main__":
    main()
