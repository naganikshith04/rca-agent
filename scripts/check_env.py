"""Print the environment status: python, vector backend, Ollama and pinned models."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from rca.envcheck import check_env, format_report  # noqa: E402

if __name__ == "__main__":
    result = check_env()
    print(format_report(result))
    sys.exit(0 if result["python"]["ok"] else 1)
