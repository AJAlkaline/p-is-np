"""End-to-end public-input tests for recover_round9_from_q.py."""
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
for path in (str(ROOT / "lab"), str(HERE)):
    if path not in sys.path:
        sys.path.insert(0, path)

from recover_round9_from_q import parse_public_key
from rfc6979lab import corpus
from rfc6979lab.circuit import as_int
from rfc6979lab.crypto import compressed


def run_cli(script, signatures, Q, x_start, output):
    return subprocess.run(
        [
            sys.executable, "-B", str(script),
            "--Q", Q, "--signatures", str(signatures),
            "--x-start", hex(x_start), "--x-stop", hex(x_start + 1),
            "--y-start", "0", "--y-stop", "0x100",
            "--output", str(output),
        ],
        cwd=ROOT, text=True, capture_output=True, timeout=120,
    )


def main():
    started = time.perf_counter()
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=9,
    )
    Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))
    compressed_q = compressed(Q).hex()
    uncompressed_q = "04" + f"{Q[0]:064x}{Q[1]:064x}"
    raw_q = f"{Q[0]:064x}{Q[1]:064x}"
    pair_q = f"{Q[0]:#x},{Q[1]:#x}"
    parsed = [parse_public_key(value) for value in (
        compressed_q, uncompressed_q, raw_q, pair_q,
    )]
    assert all(value == Q for value in parsed)

    row = {key: hex(as_int(public[0][key])) for key in ("z", "r", "s")}
    planted = as_int(meta["d"])
    planted_x = (planted >> 232) & 0xFFFFFF
    negative_x = 1 if planted_x == 0 else 0
    script = HERE / "recover_round9_from_q.py"
    with tempfile.TemporaryDirectory(prefix="round9_cli_test_", dir=HERE) as temp:
        temp = Path(temp)
        signatures = temp / "signatures.jsonl"
        signatures.write_text(json.dumps(row) + "\n", encoding="utf-8")
        positive_output = temp / "positive.json"
        negative_output = temp / "negative.json"

        # The planted x selects only this end-to-end test's tiny public range;
        # the CLI receives no d/truth and performs its normal public Q/r gates.
        positive = run_cli(script, signatures, compressed_q, planted_x, positive_output)
        assert positive.returncode == 0, positive.stderr + positive.stdout
        positive_result = json.loads(positive_output.read_text(encoding="utf-8"))
        positive_row = positive_result["results"][0]
        assert positive_result["status"] == "RECOVERED_AND_VERIFIED"
        assert positive_row["status"] == "RECOVERED_AND_VERIFIED"
        assert positive_row["d"] is not None
        assert positive_row["range"]["completed_range"] is False
        assert positive_row["range"]["full_32_bit_space_selected"] is False
        assert positive_row["match"]["Q_match"] is True
        assert positive_row["match"]["signature_r_match"] is True
        assert positive_row["match"]["nonce_recomputation_match"] is True
        assert positive_result["input"]["planted_or_truth_input_used"] is False

        negative = run_cli(script, signatures, compressed_q, negative_x, negative_output)
        assert negative.returncode == 1, negative.stderr + negative.stdout
        negative_result = json.loads(negative_output.read_text(encoding="utf-8"))
        negative_row = negative_result["results"][0]
        assert negative_result["status"] == "NOT_FOUND_IN_RANGE"
        assert negative_row["status"] == "NOT_FOUND_IN_RANGE"
        assert negative_row["d"] is None
        assert negative_row["range"]["completed_range"] is True
        assert negative_row["range"]["full_32_bit_space_exhausted"] is False
        assert negative_row["stats"]["candidates_tried"] == 256
        assert negative_row["stats"]["affine_divisions"] == 512

    # Planted equality is scored only after both public CLI runs have finished.
    planted_match = int(positive_row["d"], 16) == planted
    assert planted_match
    output = {
        "status": "PASS",
        "public_key_encodings_tested": ["compressed", "uncompressed", "raw_X_Y", "Qx_Qy"],
        "public_key_parsing_passed": True,
        "positive_cli": {
            "status": positive_row["status"],
            "candidates_tried": positive_row["stats"]["candidates_tried"],
            "affine_divisions": positive_row["stats"]["affine_divisions"],
            "Q_match": positive_row["match"]["Q_match"],
            "signature_r_match": positive_row["match"]["signature_r_match"],
            "nonce_recomputation_match": positive_row["match"]["nonce_recomputation_match"],
        },
        "negative_partial_cli": {
            "status": negative_row["status"],
            "candidates_tried": negative_row["stats"]["candidates_tried"],
            "affine_divisions": negative_row["stats"]["affine_divisions"],
            "d_is_null": negative_row["d"] is None,
            "partial_range_not_misreported_as_full": True,
        },
        "planted_d_match_scored_last": planted_match,
        "full_2pow32_sweep_run_in_test": False,
        "elapsed_seconds": time.perf_counter() - started,
    }
    destination = HERE / "round9_cli_test_results.json"
    destination.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
