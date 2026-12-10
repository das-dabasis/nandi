"""Helper script to prepare a local Ollama model for genie_assistant."""

from __future__ import annotations

import argparse
import os
import threading
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from genie_assistant.local_models.ollama import OllamaProvider
from genie_assistant.local_models.storage import DEFAULT_ROOT


DEFAULT_MODEL = os.getenv("GENIE_LOCAL_LLM_MODEL", "gemma3:1b")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare Ollama for genie_assistant local reasoning.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Ollama model to pull.")
    args = parser.parse_args(argv)

    provider = OllamaProvider(DEFAULT_ROOT / "Models")
    print(f"Model destination: {provider.storage}")
    print(f"Requested model: {args.model}")
    try:
        provider.pull(args.model, print, threading.Event())
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Model download blocked: {exc}")
        return 1

    print("")
    print("Local LLM setup complete.")
    print("Next steps:")
    print(f"- Start genie_assistant")
    print(f"- The app should show Local LLM = Online once Ollama serves model {args.model}")
    print(f"- If needed, set GENIE_LOCAL_LLM_MODEL={args.model}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
