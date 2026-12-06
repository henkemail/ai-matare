#!/usr/bin/env python3
"""Compatibility shim. The installed launchd job runs `python3 matare.py samla`."""

from meter import main

if __name__ == "__main__":
    raise SystemExit(main())
