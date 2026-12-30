"""RFC6979 inverter lab: corpus, HNP lattice, CNF circuits, real-corpus audit.

Modules inside this package import each other *flatly* (``from crypto import
N``, ``from hnp import _cvp``, ...) because they are also meant to be run as
scripts from this directory:

    python bench.py invert --core libsecp --rounds 9
    python real_corpus.py stats

A flat import only resolves if this directory is on ``sys.path``, which is not
the case for ``python -m rfc6979lab.bench`` from the parent.  Appending it here
(once, on package import) makes both entry points work with no changes to the
module bodies.  ``append`` rather than ``insert`` so the enclosing project's
own top-level modules keep priority in case of a name clash.
"""
import os as _os
import sys as _sys

_HERE = _os.path.dirname(_os.path.abspath(__file__))
if _HERE not in _sys.path:
    _sys.path.append(_HERE)
