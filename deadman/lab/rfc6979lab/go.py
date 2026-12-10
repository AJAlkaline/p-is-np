#!/usr/bin/env python3
"""Shim: `python go.py <verb>` also works from inside rfc6979lab/.

The real entry point is ..\\go.py.  This file exists only so the cwd does not
decide whether the command is found.
"""
import pathlib
import runpy

runpy.run_path(str(pathlib.Path(__file__).resolve().parent.parent / "go.py"),
              run_name="__main__")
