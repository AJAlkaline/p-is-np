"""unlimited_sword -- hybrid Coppersmith / Hensel / PB / F_2 solver for
ARX-style Boolean circuits."""
from .circuit import Circuit
from .coppersmith import ShiftResult, resolve, shift_family
from .engine import UnlimitedSword
from .gf2 import GF2System
from .pb import PBStore
from .poly import Poly

# Consolidated Store A + Store B engine (from sword_opt/carry_lift)
from .carry_lift import (
    CarryLift,
    Gf2Engine as GF2Engine,
    Gf2Engine,
    GF2Conflict,
    PBRow,
    PBStore as _PBStore,
    PBConflict,
    bits_of,
    affine_relations,
    build_adder_rows,
    pair_full_adders,
    LiftedAdderChain,
)

__all__ = [
    "Circuit",
    "UnlimitedSword",
    "Poly",
    "GF2System",
    "PBStore",
    "resolve",
    "shift_family",
    "ShiftResult",
    # Consolidated engine
    "CarryLift",
    "Gf2Engine",
    "GF2Engine",
    "PBRow",
    "PBConflict",
    "GF2Conflict",
    "bits_of",
    "affine_relations",
    "build_adder_rows",
    "pair_full_adders",
    "LiftedAdderChain",
]
