"""Windowed entry point for the offline edition."""
import sys

from pinproof.desktop import main

if __name__ == "__main__":
    if sys.argv[1:] == ["--self-check"]:
        from pinproof.self_check import smoke
        try:
            smoke()
        except Exception:
            sys.exit(2)
    else:
        main()
