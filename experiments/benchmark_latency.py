import argparse
import csv
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import requests
import soundfile as sf
from PIL import Image

API_BASE = "https://honeychain-ai-engine.onrender.com"
VERCEL_ORIGIN = "https://honeychain-ae.vercel.app"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

EXP_DIR = Path(__file__).parent
ROOT_DIR = EXP_DIR.parent
OUT_CSV = EXP_DIR / "experiment2_paced_latency.csv"
DEFAULT_IMG = EXP_DIR / "sample_bee_512.jpg"
DEFAULT_AUDIO = EXP_DIR / "sample_hive_10s.wav"

FIELDNAMES = [
    "probe_id",
    "endpoint",
    "regime",
    "payload_file",
    "payload_bytes",
    "http_status",
    "latency_ms",
    "timestamp_utc",
]


def prepare_payloads(img_path: Path, audio_path: Path):
    EXP_DIR.mkdir(parents=True, exist_ok=True)
    if not img_path.exists():
        img_dir = ROOT_DIR / "backend" / "datasets" / "bee_imgs" / "bee_imgs"
        candidates = sorted(img_dir.glob("*.png")) + sorted(img_dir.glob("*.jpg"))
        if candidates:
            im = Image.open(candidates[0]).convert("RGB").resize((512, 512))
            im.save(img_path, format="JPEG", quality=90)
        else:
            im = Image.fromarray(np.random.randint(0, 255, (512, 512, 3), dtype=np.uint8))
            im.save(img_path, format="JPEG", quality=90)

    if not audio_path.exists():
        sr = 22050
        t = np.linspace(0, 10.0, sr * 10, endpoint=False)
        rng = np.random.default_rng(42)
        y = (
            0.35 * np.sin(2 * np.pi * 230.0 * t)
            + 0.15 * np.sin(2 * np.pi * 460.0 * t)
            + 0.05 * rng.normal(0.0, 1.0, size=t.shape)
        ).astype(np.float32)
        sf.write(audio_path, y, sr, subtype="PCM_16")


def ensure_header():
    if not OUT_CSV.exists():
        with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=FIELDNAMES).writeheader()


def next_probe_id(endpoint: str, regime: str) -> int:
    if not OUT_CSV.exists():
        return 1
    count = 0
    with OUT_CSV.open("r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["endpoint"] == endpoint and row["regime"] == regime:
                count += 1
    return count + 1


def log_row(row: dict):
    with OUT_CSV.open("a", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, fieldnames=FIELDNAMES).writerow(row)


def run_options(endpoint_target: str, regime: str, record: bool = True):
    url = f"{API_BASE}{endpoint_target}"
    headers = {
        "Origin": VERCEL_ORIGIN,
        "User-Agent": BROWSER_UA,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    }
    t0 = time.perf_counter()
    resp = requests.options(url, headers=headers, timeout=180)
    ms = (time.perf_counter() - t0) * 1000.0
    pid = next_probe_id("OPTIONS_preflight", regime)
    if record:
        log_row({
            "probe_id": pid,
            "endpoint": "OPTIONS_preflight",
            "regime": regime,
            "payload_file": "none",
            "payload_bytes": 0,
            "http_status": resp.status_code,
            "latency_ms": round(ms, 2),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        })
    print(f"[OPTIONS ({regime}) #{pid}] HTTP {resp.status_code} | {ms:.1f} ms")
    return resp


def run_post(endpoint: str, file_path: Path, mime: str, regime: str, record: bool = True):
    url = f"{API_BASE}{endpoint}"
    payload = file_path.read_bytes()
    headers = {
        "Origin": VERCEL_ORIGIN,
        "User-Agent": BROWSER_UA,
    }
    files = {"file": (file_path.name, payload, mime)}
    t0 = time.perf_counter()
    resp = requests.post(url, headers=headers, files=files, timeout=180)
    ms = (time.perf_counter() - t0) * 1000.0
    pid = next_probe_id(endpoint, regime)
    if record:
        log_row({
            "probe_id": pid,
            "endpoint": endpoint,
            "regime": regime,
            "payload_file": file_path.name,
            "payload_bytes": len(payload),
            "http_status": resp.status_code,
            "latency_ms": round(ms, 2),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        })
    snippet = resp.text.replace("\n", " ")[:80]
    print(f"[{endpoint} ({regime}) #{pid}] HTTP {resp.status_code} | {ms:.1f} ms | {snippet}")
    return resp


def print_summary():
    if not OUT_CSV.exists():
        print("No experiment2_paced_latency.csv found yet.")
        return
    groups = {}
    with OUT_CSV.open("r", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key = (r["endpoint"], r["regime"])
            groups.setdefault(key, []).append((int(r["http_status"]), float(r["latency_ms"])))

    print("\n--- Experiment 2 Paced Log Summary ---")
    for (ep, reg), vals in sorted(groups.items()):
        times = np.array([v[1] for v in vals])
        ok_times = np.array([v[1] for v in vals if v[0] == 200])
        ok_pct = 100.0 * len(ok_times) / len(vals)
        q25, med, q75, p95 = np.percentile(times, [25, 50, 75, 95])
        print(
            f"{ep:20s} ({reg:4s}) | n={len(vals):2d} | "
            f"Median={med:7.1f} ms | IQR={q25:7.1f}-{q75:7.1f} ms | "
            f"P95={p95:7.1f} ms | HTTP 200={ok_pct:5.1f}%"
        )
        if 0 < len(ok_times) < len(vals):
            oq25, omed, oq75, op95 = np.percentile(ok_times, [25, 50, 75, 95])
            print(
                f"   -> HTTP-200 only (n={len(ok_times)}): "
                f"Median={omed:7.1f} ms | IQR={oq25:7.1f}-{oq75:7.1f} ms | P95={op95:7.1f} ms"
            )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode",
        choices=["test", "warm", "cold-image", "cold-audio", "summary"],
        required=True,
    )
    parser.add_argument(
        "--endpoint",
        choices=["all", "options", "image", "audio"],
        default="all",
    )
    parser.add_argument("--probes", type=int, default=50)
    parser.add_argument("--delay", type=float, default=4.0, help="Seconds to pause between probes")
    parser.add_argument("--image", type=Path, default=DEFAULT_IMG)
    parser.add_argument("--audio", type=Path, default=DEFAULT_AUDIO)
    args = parser.parse_args()

    if args.mode == "summary":
        print_summary()
        return

    prepare_payloads(args.image, args.audio)
    audio_mime = "audio/webm" if args.audio.suffix.lower() == ".webm" else "audio/wav"

    if args.mode == "test":
        print("Running unlogged smoke test...")
        run_options("/api/analyze-image", "test", record=False)
        time.sleep(args.delay)
        run_post("/api/analyze-image", args.image, "image/jpeg", "test", record=False)
        time.sleep(args.delay)
        run_post("/api/analyze-audio", args.audio, audio_mime, "test", record=False)
        return

    ensure_header()

    if args.mode == "cold-image":
        run_post("/api/analyze-image", args.image, "image/jpeg", "cold", record=True)
    elif args.mode == "cold-audio":
        run_post("/api/analyze-audio", args.audio, audio_mime, "cold", record=True)
    elif args.mode == "warm":
        print(f"Warming up ({args.endpoint}), then running {args.probes} probes (delay={args.delay}s)...")
        if args.endpoint in ("all", "options"):
            run_options("/api/analyze-image", "warmup", record=False)
            time.sleep(args.delay)
        if args.endpoint in ("all", "image"):
            run_post("/api/analyze-image", args.image, "image/jpeg", "warmup", record=False)
            time.sleep(args.delay)
        if args.endpoint in ("all", "audio"):
            run_post("/api/analyze-audio", args.audio, audio_mime, "warmup", record=False)
            time.sleep(args.delay)

        if args.endpoint in ("all", "options"):
            for _ in range(args.probes):
                run_options("/api/analyze-image", "warm", record=True)
                time.sleep(args.delay)
        if args.endpoint in ("all", "image"):
            for _ in range(args.probes):
                run_post("/api/analyze-image", args.image, "image/jpeg", "warm", record=True)
                time.sleep(args.delay)
        if args.endpoint in ("all", "audio"):
            for _ in range(args.probes):
                run_post("/api/analyze-audio", args.audio, audio_mime, "warm", record=True)
                time.sleep(args.delay)
        print_summary()


if __name__ == "__main__":
    main()
