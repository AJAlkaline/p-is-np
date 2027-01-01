"""End-to-end tests for canonical-prefix bitwise recovery CLI."""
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

from recover_bitwise_prefix_from_q import canonical_layout
from rfc6979lab import corpus
from rfc6979lab.circuit import as_int
from rfc6979lab.crypto import compressed


def run_cli(script, signatures, Q, rounds, output, start=None, stop=None,
            max_leaves=None):
    command = [
        sys.executable, "-B", str(script), "--rounds", str(rounds),
        "--Q", Q, "--signatures", str(signatures), "--output", str(output),
        "--sword-time-limit", "30",
    ]
    if start is not None:
        command += ["--projection-start", hex(start), "--projection-stop", hex(stop)]
    if max_leaves is not None:
        command += ["--max-leaves", str(max_leaves)]
    return subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=120)


def public_fixture(rounds):
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=rounds,
    )
    Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))
    row = {key: hex(as_int(public[0][key])) for key in ("z", "r", "s")}
    return meta, row, Q


def check_match(result, canonical_mask, canonical_bits):
    row = result["results"][0]
    assert row["status"] == "RECOVERED_AND_VERIFIED"
    match = row["match"]
    trace = match["bit_prefix_trace"]
    assert match["derived_bits_emitted_once"] == 256
    assert len(trace) == 256
    assert [step["depth"] for step in trace] == list(range(1, 257))
    assert [step["d_bit_index"] for step in trace] == list(range(255, -1, -1))
    assert int(trace[-1]["prefix_mask"], 16) == (1 << 256) - 1
    assert int(trace[-1]["prefix_value"], 16) == int(match["d"], 16)
    assert int(trace[-1]["residual_after"], 16) == 0
    assert sum(step["canonical_bit_checked"] for step in trace) == canonical_bits
    assert not any(step["public_Q_prefix_certificate"] for step in trace)
    assert int(match["canonical_private_mask"], 16) == canonical_mask
    assert match["Q_match"] and match["signature_r_match"]
    sword = match["selected_candidate_sword"]
    assert sword["solver_status"] == "SAT", sword
    assert sword["full_cnf_bad_clauses"] == 0
    assert int(sword["model_d"], 16) == int(match["d"], 16)
    return row


def main():
    started = time.perf_counter()
    assert canonical_layout(9)["bits"] == 32
    assert canonical_layout(9)["private_bytes"] == [0, 1, 2, 31]
    assert canonical_layout(64)["bits"] == 256
    assert canonical_layout(64)["mask"] == (1 << 256) - 1
    script = HERE / "recover_bitwise_prefix_from_q.py"

    meta0, row0, Q0 = public_fixture(0)
    meta2, row2, Q2 = public_fixture(2)
    meta9, row9, Q9 = public_fixture(9)
    _meta64, row64, Q64 = public_fixture(64)
    planted2 = as_int(meta2["d"])
    planted9 = as_int(meta9["d"])
    planted_ordinal2 = planted2 & 0xFF
    planted_ordinal9 = (((planted9 >> 232) & 0xFFFFFF) << 8) | (planted9 & 0xFF)
    negative_ordinal2 = (planted_ordinal2 + 1) & 0xFF

    with tempfile.TemporaryDirectory(prefix="bitwise_prefix_cli_test_", dir=HERE) as temp:
        temp = Path(temp)
        sig0 = temp / "zero.jsonl"
        sig2 = temp / "two.jsonl"
        sig9 = temp / "nine.jsonl"
        sig64 = temp / "sixtyfour.jsonl"
        sig0.write_text(json.dumps(row0) + "\n", encoding="utf-8")
        sig2.write_text(json.dumps(row2) + "\n", encoding="utf-8")
        sig9.write_text(json.dumps(row9) + "\n", encoding="utf-8")
        sig64.write_text(json.dumps(row64) + "\n", encoding="utf-8")
        out0 = temp / "zero_result.json"
        out2 = temp / "two_result.json"
        out9 = temp / "nine_result.json"
        out_negative = temp / "negative.json"
        out64 = temp / "sixtyfour_result.json"

        # Zero rounds have one public canonical leaf: no truth-selected range.
        zero = run_cli(script, sig0, compressed(Q0).hex(), 0, out0)
        assert zero.returncode == 0, zero.stderr + zero.stdout
        result0 = json.loads(out0.read_text(encoding="utf-8"))
        zero_row = check_match(result0, 0, 0)
        assert zero_row["range"]["full_canonical_space_exhausted"] is False
        assert zero_row["range"]["full_canonical_space_selected"] is True
        assert zero_row["stats"]["sound_public_prefix_prunes"] == 0

        # Truth selects only the tiny two-round test partition, never the CLI.
        two = run_cli(
            script, sig2, compressed(Q2).hex(), 2, out2,
            planted_ordinal2, planted_ordinal2 + 1,
        )
        assert two.returncode == 0, two.stderr + two.stdout
        result2 = json.loads(out2.read_text(encoding="utf-8"))
        two_row = check_match(result2, 0xFF, 8)

        # Round 9 checks the discontinuous x||y canonical mask and ordinal.
        nine = run_cli(
            script, sig9, compressed(Q9).hex(), 9, out9,
            planted_ordinal9, planted_ordinal9 + 1,
        )
        assert nine.returncode == 0, nine.stderr + nine.stdout
        result9 = json.loads(out9.read_text(encoding="utf-8"))
        nine_row = check_match(result9, (0xFFFFFF << 232) | 0xFF, 32)
        assert nine_row["match"]["candidate_ordinal"] == planted_ordinal9

        negative = run_cli(
            script, sig2, compressed(Q2).hex(), 2, out_negative,
            negative_ordinal2, negative_ordinal2 + 1,
        )
        assert negative.returncode == 1, negative.stderr + negative.stdout
        negative_result = json.loads(out_negative.read_text(encoding="utf-8"))
        negative_row = negative_result["results"][0]
        assert negative_row["status"] == "NOT_FOUND_IN_RANGE"
        assert negative_row["d"] is None
        assert negative_row["range"]["completed_range"] is True
        assert negative_row["stats"]["sound_public_prefix_prunes"] == 0

        # Full round-64 has a 256-deep canonical tree.  A one-leaf cap verifies
        # that the climb reaches full depth without claiming an internal prune.
        sixtyfour = run_cli(
            script, sig64, compressed(Q64).hex(), 64, out64,
            max_leaves=1,
        )
        assert sixtyfour.returncode == 1, sixtyfour.stderr + sixtyfour.stdout
        result64 = json.loads(out64.read_text(encoding="utf-8"))
        row64 = result64["results"][0]
        assert result64["status"] == "LEAF_LIMIT_REACHED"
        assert row64["d"] is None
        assert row64["stats"]["branch_nodes"] == 256
        assert row64["stats"]["total_branch_edges"] == 256
        assert row64["stats"]["leaves"] == 1
        assert row64["stats"]["sign_attempts"] == 2
        assert row64["stats"]["affine_divisions"] == 2
        assert row64["stats"]["sound_public_prefix_prunes"] == 0
        assert row64["range"]["full_canonical_space_selected"] is True
        assert row64["range"]["full_canonical_space_exhausted"] is False

    planted_match0 = int(zero_row["d"], 16) == as_int(meta0["d"])
    planted_match2 = int(two_row["d"], 16) == planted2
    planted_match9 = int(nine_row["d"], 16) == planted9
    assert planted_match0 and planted_match2 and planted_match9
    output = {
        "status": "PASS",
        "zero_round_unseeded": {
            "status": zero_row["status"], "leaves": zero_row["stats"]["leaves"],
            "derived_bits": zero_row["match"]["derived_bits_emitted_once"],
            "cnf_bad_clauses": zero_row["match"]["selected_candidate_sword"]["full_cnf_bad_clauses"],
            "Q_match": zero_row["match"]["Q_match"],
        },
        "two_round_narrow_partition": {
            "status": two_row["status"], "leaves": two_row["stats"]["leaves"],
            "canonical_bits_checked_per_accepted_trace": 8,
            "Q_match": two_row["match"]["Q_match"],
        },
        "round9_narrow_partition": {
            "status": nine_row["status"], "leaves": nine_row["stats"]["leaves"],
            "canonical_bits_checked_per_accepted_trace": 32,
            "candidate_ordinal_matches_canonical_embedding": True,
            "Q_match": nine_row["match"]["Q_match"],
        },
        "negative_partition": {
            "status": negative_row["status"], "d_is_null": negative_row["d"] is None,
        },
        "round64_capped_climb": {
            "status": row64["status"],
            "branch_nodes": row64["stats"]["branch_nodes"],
            "total_branch_edges": row64["stats"]["total_branch_edges"],
            "leaves": row64["stats"]["leaves"],
            "sign_attempts": row64["stats"]["sign_attempts"],
            "sound_public_prefix_prunes": row64["stats"]["sound_public_prefix_prunes"],
        },
        "public_Q_prefix_certificates_claimed": False,
        "planted_matches_scored_last": [planted_match0, planted_match2, planted_match9],
        "round9_or_round64_full_space_run": False,
        "elapsed_seconds": time.perf_counter() - started,
    }
    destination = HERE / "bitwise_prefix_cli_test_results.json"
    destination.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
