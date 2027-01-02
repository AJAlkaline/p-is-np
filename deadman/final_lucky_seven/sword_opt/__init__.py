from .sword_of_origin import (
    SwordOfOrigin,
    SwordResult,
    SwordStats,
    normalize_residual,
    restrict_residual,
    solve_sword_of_origin,
)

try:
    from . import lucky_seven as _core
except ImportError:
    import lucky_seven as _core

parse_dimacs = _core.parse_dimacs
read_dimacs = _core.read_dimacs
format_dimacs = _core.format_dimacs

__all__ = [
    "SwordOfOrigin",
    "SwordResult",
    "SwordStats",
    "format_dimacs",
    "normalize_residual",
    "parse_dimacs",
    "read_dimacs",
    "restrict_residual",
    "solve_sword_of_origin",
]
