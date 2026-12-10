"""Download the public Loghub HDFS 2k sample (untrusted text) and convert it to data/noise/hdfs.jsonl.

Source: https://github.com/logpai/loghub (HDFS_2k.log). Used only as background noise.
"""
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from rca.data.loghub import convert_file  # noqa: E402

URL = "https://raw.githubusercontent.com/logpai/loghub/master/HDFS/HDFS_2k.log"
MAX_BYTES = 5_000_000


def main() -> int:
    raw_dir = ROOT / "data" / "raw" / "loghub"
    if raw_dir.exists() and any(raw_dir.iterdir()):
        print(f"{raw_dir} is not empty; remove it first so the download lands in a fresh directory.")
        return 1
    raw_dir.mkdir(parents=True)
    target = raw_dir / "HDFS_2k.log"
    with urllib.request.urlopen(URL, timeout=30) as resp:  # noqa: S310 (fixed https URL)
        data = resp.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        print("download larger than expected; refusing")
        return 1
    target.write_bytes(data)
    n = convert_file(target, ROOT / "data" / "noise" / "hdfs.jsonl")
    print(f"converted {n} lines into data/noise/hdfs.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
