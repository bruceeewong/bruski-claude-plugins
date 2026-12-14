"""Transcribe a meeting recording locally with Whisper and emit review-ready files.

Outputs in --out-dir (basename = --name):
  <name>.json          raw segments from the model
  <name>.segments.txt  one line per segment: [HH:MM:SS] text
  <name>.md            paragraph-grouped transcript body (timestamp per paragraph)
  <name>.report.json   quality report (duration, language, repeats, gaps)
Run through run.sh, which provides the venv and --backend.
"""
import argparse
import collections
import json
import os
import shutil
import subprocess
import sys
import tempfile

AUDIO_EXT = (".m4a", ".mp3", ".wav", ".aac", ".flac", ".ogg", ".opus")
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm")
MLX_MODELS = {
    "turbo": "mlx-community/whisper-large-v3-turbo",
    "large": "mlx-community/whisper-large-v3-mlx",
}
FASTER_MODELS = {"turbo": "large-v3-turbo", "large": "large-v3"}


def die(msg, code=1):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def pick_input(path):
    """Resolve a file or a Zoom-style folder to one media file."""
    if os.path.isfile(path):
        return path
    if not os.path.isdir(path):
        die(f"not found: {path}")
    files = sorted(f for f in os.listdir(path) if not f.startswith("."))
    full = lambda f: os.path.join(path, f)
    # Zoom: audioNNN.m4a is the mixed track; per-speaker tracks live in "Audio Record/".
    audio = [f for f in files if f.lower().endswith(AUDIO_EXT)]
    zoom_mix = [f for f in audio if f.lower().startswith("audio")]
    for group in (zoom_mix, audio, [f for f in files if f.lower().endswith(VIDEO_EXT)]):
        if group:
            return full(max(group, key=lambda f: os.path.getsize(full(f))))
    die(f"no audio or video file in {path}")


def duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
        capture_output=True, text=True,
    )
    try:
        return float(out.stdout.strip())
    except ValueError:
        die(f"ffprobe could not read {path}: {out.stderr.strip()}")


def to_wav(src, tmpdir):
    """Normalize to 16 kHz mono WAV so both backends see the same input."""
    dst = os.path.join(tmpdir, "audio.wav")
    r = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", src, "-vn", "-ac", "1", "-ar", "16000", dst],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        die(f"ffmpeg failed: {r.stderr.strip()}")
    return dst


def run_mlx(wav, model, language, prompt):
    import mlx_whisper
    kw = dict(
        path_or_hf_repo=MLX_MODELS.get(model, model),
        verbose=False,
        condition_on_previous_text=False,  # avoids runaway repetition loops on long audio
    )
    if language:
        kw["language"] = language
    if prompt:
        kw["initial_prompt"] = prompt
    r = mlx_whisper.transcribe(wav, **kw)
    segs = [{"start": s["start"], "end": s["end"], "text": s["text"]} for s in r["segments"]]
    return r.get("language"), segs


def run_faster(wav, model, language, prompt):
    from faster_whisper import WhisperModel
    m = WhisperModel(FASTER_MODELS.get(model, model), device="auto", compute_type="auto")
    it, info = m.transcribe(
        wav, language=language or None, initial_prompt=prompt or None,
        condition_on_previous_text=False, vad_filter=True,
    )
    segs = [{"start": s.start, "end": s.end, "text": s.text} for s in it]
    return info.language, segs


def ts(sec):
    s = int(sec)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def paragraphs(segs, para_seconds, joiner):
    out, cur, start = [], [], None
    for s in segs:
        t = s["text"].strip()
        if not t:
            continue
        if start is None:
            start = s["start"]
        cur.append(t)
        if s["end"] - start >= para_seconds:
            out.append((start, joiner.join(cur)))
            cur, start = [], None
    if cur:
        out.append((start, joiner.join(cur)))
    return out


def quality(segs, total):
    texts = [s["text"].strip() for s in segs if s["text"].strip()]
    counts = collections.Counter(t for t in texts if len(t) > 6)  # ignore "对"/"OK" fillers
    repeats = [{"text": t, "count": c} for t, c in counts.most_common(5) if c >= 4]
    # Longest identical consecutive run: the classic Whisper hallucination loop.
    run, best, prev = 1, 1, None
    for t in texts:
        run = run + 1 if t == prev else 1
        best, prev = max(best, run), t
    gaps, last = [], 0.0
    for s in segs:
        if s["start"] - last >= 30:
            gaps.append({"from": ts(last), "to": ts(s["start"]), "seconds": round(s["start"] - last)})
        last = max(last, s["end"])
    if total - last >= 30:
        gaps.append({"from": ts(last), "to": ts(total), "seconds": round(total - last)})
    warnings = []
    if best >= 3:
        warnings.append(f"{best} identical consecutive segments: likely hallucination loop")
    if repeats:
        warnings.append("lines repeated 4+ times: check they are real")
    if gaps:
        warnings.append(f"{len(gaps)} silent/untranscribed gap(s) of 30s+")
    if total and last < total * 0.9:
        warnings.append(f"transcript ends at {ts(last)} of {ts(total)}")
    return {
        "segments": len(segs), "max_consecutive_repeat": best,
        "repeated_lines": repeats, "gaps": gaps, "warnings": warnings,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", help="recording file, or a folder such as a Zoom meeting folder")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--name", default="transcript", help="output basename")
    ap.add_argument("--backend", choices=["mlx", "faster"], required=True)
    ap.add_argument("--model", default="turbo", help="turbo | large | a repo/model id")
    ap.add_argument("--language", default=None, help="e.g. zh, en; default auto-detect")
    ap.add_argument("--prompt", default=None, help="vocabulary hint: names, products, jargon")
    ap.add_argument("--para-seconds", type=float, default=60)
    a = ap.parse_args()

    src = pick_input(os.path.expanduser(a.input))
    total = duration(src)
    os.makedirs(a.out_dir, exist_ok=True)
    print(f"input: {src}\nduration: {ts(total)}\nbackend: {a.backend} model: {a.model}", file=sys.stderr)

    tmp = tempfile.mkdtemp(prefix="meeting-tx-")
    try:
        wav = to_wav(src, tmp)
        fn = run_mlx if a.backend == "mlx" else run_faster
        lang, segs = fn(wav, a.model, a.language, a.prompt)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if not segs:
        die("model returned no segments (silent audio or wrong file?)")

    base = os.path.join(a.out_dir, a.name)
    with open(base + ".json", "w") as f:
        json.dump({"source": src, "language": lang, "duration": total, "segments": segs}, f, ensure_ascii=False)
    with open(base + ".segments.txt", "w") as f:
        f.writelines(f"[{ts(s['start'])}] {s['text'].strip()}\n" for s in segs if s["text"].strip())
    joiner = "，" if (lang or "").startswith(("zh", "ja")) else " "
    with open(base + ".md", "w") as f:
        f.write("\n\n".join(f"**[{ts(s)}]** {p}" for s, p in paragraphs(segs, a.para_seconds, joiner)) + "\n")
    rep = {"source": src, "duration": ts(total), "language": lang, "model": a.model, **quality(segs, total)}
    with open(base + ".report.json", "w") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
