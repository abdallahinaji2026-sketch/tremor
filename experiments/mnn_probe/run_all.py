"""One-command entry point for the isolated MNN-LLM extraction probe.

Builds the input manifest, loads the local model, runs the probe, and scores it.
Anything after `run_all.py` is forwarded to run_probe.py (for example --runs 3).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    build = subprocess.run([sys.executable, str(HERE / "build_inputs.py")], check=False)
    if build.returncode != 0:
        return build.returncode

    probe = subprocess.run(
        [sys.executable, str(HERE / "run_probe.py"), *sys.argv[1:]],
        check=False,
    )
    score = subprocess.run([sys.executable, str(HERE / "score.py")], check=False)
    if score.returncode != 0:
        return score.returncode
    return probe.returncode


if __name__ == "__main__":
    raise SystemExit(main())
