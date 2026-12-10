"""Deterministic incident builder: scenario specs + background noise -> JSONL and Loghub-style logs."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import SEED, Settings, load_settings
from .load import load_incidents
from .loghub import load_noise

BASE = datetime(2025, 3, 14, 10, 0, 0, tzinfo=timezone.utc)

TEMPLATES = [
    ("api", "INFO", "request completed method=GET path=/v1/items status=200 latency_ms={n}"),
    ("api", "INFO", "request completed method=POST path=/v1/orders status=201 latency_ms={n}"),
    ("gateway", "INFO", "proxied request id={h} upstream=api status=200 bytes={n}"),
    ("worker", "INFO", "job {h} finished in {n}ms queue=default"),
    ("worker", "INFO", "heartbeat ok pid={n} jobs_in_flight=2"),
    ("db", "INFO", "checkpoint complete: wrote {n} buffers"),
    ("db", "INFO", "connection authorized: user=app database=orders"),
    ("cache", "INFO", "removed {n} stale keys from shard 2"),
    ("scheduler", "INFO", "tick: 3 jobs scheduled, next run in 30s"),
    ("scheduler", "INFO", "config reload requested by operator id={h}"),
    ("api", "WARN", "slow request path=/v1/search latency_ms={m}"),
    ("gateway", "WARN", "client {ip} sent malformed header, ignoring"),
]


def expand(lines: list, difficulty: str) -> list[tuple[str, str, str]]:
    out = []
    for item in lines:
        svc, lvl, msg, *rest = item
        for k in range(rest[0] if rest else 1):
            m = msg.replace("{i}", str(k + 1))
            if difficulty == "noisy_truncated" and len(m) > 70:
                m = m[:70] + "..."
            out.append((svc, lvl, m))
    return out


def special_messages(spec: dict) -> set[str]:
    d = spec["difficulty"]
    return {m for _, _, m in expand(spec["fault"], d) + expand(spec.get("herring", []), d)}


def _template_row(rng: random.Random) -> tuple[str, str, str]:
    svc, lvl, tpl = rng.choice(TEMPLATES)
    msg = tpl.format(n=rng.randint(5, 900), m=rng.randint(600, 1500), h=f"{rng.getrandbits(32):08x}",
                     ip=f"10.{rng.randint(0, 9)}.{rng.randint(0, 9)}.{rng.randint(1, 250)}")
    return svc, lvl, msg


def render_incident(spec: dict, noise_rows: list[dict] | None, seed: int) -> list[dict]:
    diff = spec["difficulty"]
    faults, herrings = expand(spec["fault"], diff), expand(spec.get("herring", []), diff)
    n_noise = 150 if diff == "noisy_truncated" else 60
    m = len(faults) + len(herrings)
    total = n_noise + m
    prng = random.Random(f"{seed}:{spec['id']}:pos")
    positions = sorted(prng.sample(range(total // 3, total), m))
    herr_pos = set(prng.sample(positions, len(herrings)))
    nrng = random.Random(f"{seed}:{spec['id']}:noise")
    fi, hi, pos_set = iter(faults), iter(herrings), set(positions)
    rows = []
    for i in range(total):
        if i in pos_set:
            svc, lvl, msg = next(hi) if i in herr_pos else next(fi)
        elif noise_rows:
            r = nrng.choice(noise_rows)
            svc, lvl, msg = r["service"], r["level"], r["message"]
        else:
            svc, lvl, msg = _template_row(nrng)
        ts = (BASE + timedelta(seconds=2 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append({"ts": ts, "service": svc, "level": lvl, "message": msg})
    return rows


def _plain(rows: list[dict]) -> str:
    out = []
    for i, r in enumerate(rows):
        t = datetime.strptime(r["ts"], "%Y-%m-%dT%H:%M:%SZ")
        out.append(f"{t:%y%m%d} {t:%H%M%S} {100 + i % 50} {r['level']} {r['service']}: {r['message']}")
    return "\n".join(out) + "\n"


def build_dataset(settings: Settings, out_dir: Path | None = None, noise_path: Path | None = None,
                  seed: int = SEED) -> dict:
    out = Path(out_dir) if out_dir else settings.generated_dir
    noise = load_noise(noise_path if noise_path is not None else settings.noise_path)
    (out / "logs").mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}
    for spec in load_incidents(settings):
        rows = render_incident(spec, noise, seed)
        jsonl = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows).encode("utf-8")
        plain = _plain(rows).encode("utf-8")
        for name, data in ((f"logs/{spec['id']}.jsonl", jsonl), (f"logs/{spec['id']}.log", plain)):
            (out / name).write_bytes(data)
            files[name] = hashlib.sha256(data).hexdigest()
    dataset_hash = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    manifest = {"seed": seed, "noise_mode": "loghub" if noise else "template", "files": files,
                "dataset_hash": dataset_hash}
    (out / "MANIFEST.json").write_bytes((json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description="Regenerate the synthetic incident logs deterministically.")
    ap.parse_args()
    m = build_dataset(load_settings())
    print(f"built {len(m['files']) // 2} incidents, noise mode: {m['noise_mode']}, dataset hash {m['dataset_hash'][:16]}")


if __name__ == "__main__":
    main()
