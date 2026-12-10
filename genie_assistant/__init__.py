"""Compatibility package for the former application import name."""

from pathlib import Path

__path__ = [str(Path(__file__).resolve().parent.parent)]


def main() -> int:
    """Launch Nandi through the established package entry point."""
    from .app import main as app_main

    return app_main()


__all__ = ["main"]
