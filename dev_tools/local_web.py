# SPDX-License-Identifier: Apache-2.0
"""Run the host Next.js production build with the private local-stack config."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess

from dotenv import dotenv_values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--migrate",
        action="store_true",
        help="Run the existing guarded Prisma migration first",
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    path = root / ".env.ollama.local"
    if not path.is_file():
        parser.error("Generate .env.ollama.local first")
    env = os.environ.copy()
    env.update(
        {key: value for key, value in dotenv_values(path).items() if value is not None}
    )
    env.update(POSTGRES_HOST="127.0.0.1", PYTHON_API_URL="http://127.0.0.1:3001")
    frontend = root / "frontend"
    if args.migrate:
        result = subprocess.run(
            ["rtk", "proxy", "sh", "prisma/migrate.sh"], cwd=frontend, env=env
        )
        if result.returncode:
            return result.returncode
    return subprocess.call(
        [
            "rtk",
            "pnpm",
            "exec",
            "next",
            "start",
            "--hostname",
            "127.0.0.1",
            "--port",
            "3000",
        ],
        cwd=frontend,
        env=env,
    )


if __name__ == "__main__":
    raise SystemExit(main())
