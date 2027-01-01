"""End-to-end narrow-range tests for recover_round64_from_q.py."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "lab"),):
    if path not in sys.path:
        sys.path.insert(0, path)

from rfc6979lab import corpus
from rfc6979lab.circuit import as_int
from rfc6979lab.crypto import compressed


def run_cli(script, signatures, Q, d_start, output, max_candidates=None):
    command = [
        sys.executable, "-B", str(script),
        "--Q", Q, "--signatures", str(signatures),
        "--d-start", hex(d_start), "--d-stop", hex(d_start + 1),
        "--output", str(output),
    ]
    if max_candidates is not None:
        command += ["--max-candidates", str(max_candidates)]
    return subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=120)


def main():
    started = time.perf_counter()
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=64,
    )
    Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))
    row = {key: hex(as_int(public[0][key])) for key in ("z", "r", "s")}
    planted = as_int(meta["d"])
    negative_d = 2 if planted == 1 else 1
    script = HERE / "recover_round64_from_q.py"

    with tempfile.TemporaryDirectory(prefix="round64_cli_test_", dir=HERE) as temp:
        temp = Path(temp)
        signatures = temp / "signatures.jsonl"
        signatures.write_text(json.dumps(row) + "\n", encoding="utf-8")
        positive_output = temp / "positive.json"
        negative_output = temp / "negative.json"

        # Truth selects only the test's one-key range.  The CLI itself receives
        # exclusively Q and z,r,s and performs all public arithmetic/EC gates.
        positive = run_cli(script, signatures, compressed(Q).hex(), planted, positive_output)
        assert positive.returncode == 0, positive.stderr + positive.stdout
        positive_result = json.loads(positive_output.read_text(encoding="utf-8"))
        positive_row = positive_result["results"][0]
        assert positive_result["status"] == "RECOVERED_AND_VERIFIED"
        assert positive_row["d"] is not None
        assert positive_row["stats"]["candidates_tried"] == 1
        assert positive_row["stats"]["arithmetic_screen_matches"] == 1
        assert positive_row["stats"]["affine_divisions"] == 1
        assert positive_row["stats"]["derived_d_equals_candidate"] == 1
        assert positive_row["match"]["Q_match"] is True
        assert positive_row["match"]["signature_r_match"] is True
        assert positive_row["match"]["identity_projection_match"] is True
        assert positive_result["input"]["planted_or_truth_input_used"] is False
        assert positive_row["range"]["full_valid_private_key_range_selected"] is False

        negative = run_cli(script, signatures, compressed(Q).hex(), negative_d, negative_output)
        assert negative.returncode == 1, negative.stderr + negative.stdout
        negative_result = json.loads(negative_output.read_text(encoding="utf-8"))
        negative_row = negative_result["results"][0]
        assert negative_result["status"] == "NOT_FOUND_IN_RANGE"
        assert negative_row["d"] is None
        assert negative_row["stats"]["candidates_tried"] == 1
        assert negative_row["stats"]["arithmetic_screen_matches"] == 0
        assert negative_row["stats"]["affine_divisions"] == 0
        assert negative_row["range"]["completed_range"] is True
        assert negative_row["range"]["full_valid_private_key_range_exhausted"] is False

    planted_match = int(positive_row["d"], 16) == planted
    assert planted_match
    output = {
        "status": "PASS",
        "positive_cli": {
            "status": positive_row["status"],
            "candidates_tried": positive_row["stats"]["candidates_tried"],
            "arithmetic_screen_matches": positive_row["stats"]["arithmetic_screen_matches"],
            "affine_divisions": positive_row["stats"]["affine_divisions"],
            "Q_match": positive_row["match"]["Q_match"],
            "signature_r_match": positive_row["match"]["signature_r_match"],
            "identity_projection_match": positive_row["match"]["identity_projection_match"],
        },
        "negative_partial_cli": {
            "status": negative_row["status"],
            "candidates_tried": negative_row["stats"]["candidates_tried"],
            "arithmetic_screen_matches": negative_row["stats"]["arithmetic_screen_matches"],
            "affine_divisions": negative_row["stats"]["affine_divisions"],
            "d_is_null": negative_row["d"] is None,
            "partial_range_not_misreported_as_full": True,
        },
        "planted_d_match_scored_last": planted_match,
        "full_valid_private_key_sweep_run_in_test": False,
        "elapsed_seconds": time.perf_counter() - started,
    }
    destination = HERE / "round64_cli_test_results.json"
    destination.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
