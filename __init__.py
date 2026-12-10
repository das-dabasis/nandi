"""Standalone Nandi personal assistant."""

def main() -> int:
    """Lazy package-level launcher."""
    from .app import main as app_main

    return app_main()


__all__ = ["main"]
