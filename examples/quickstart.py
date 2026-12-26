"""Quickstart example demonstrating the BRep Witness Benchmark Python API."""

from pathlib import Path

from brep_witness_bench.ocp_analyzer import inspect_step_file
from brep_witness_bench.validator import compare_step_files, validate_step_against_spec


def main() -> None:
    root = Path(__file__).resolve().parents[1] / "benchmarks"

    # 1. Inspect a STEP model directly with Open CASCADE (no SOLIDWORKS required)
    plate_step = root / "holes/B01_single_through_hole/B01_single_through_hole.step"
    insp = inspect_step_file(plate_step)
    print(f"Inspect {plate_step.name}: volume={insp.volume_mm3:.2f} mm^3, holes={len(insp.holes)}")

    # 2. Validate against independent analytical specification.json
    spec_path = plate_step.parent / "specification.json"
    val = validate_step_against_spec(plate_step, spec_path)
    print(f"Validation verdict: {val.verdict.value} ({len(val.checks)} checks, {val.elapsed_ms:.1f} ms)")

    # 3. Compare equal-volume discrimination pair (strict coordinate mode!)
    ref_f01 = root / "discrimination/F01_same_vol_hole_pos/F01_same_vol_hole_pos.step"
    bad_f01 = root / "discrimination/F01_wrong_hole_pos/F01_wrong_hole_pos.step"
    cmp_res = compare_step_files(ref_f01, bad_f01)
    print(
        f"Equal-volume pair compare: verdict={cmp_res.verdict.value} | "
        f"|dVol|={cmp_res.volume_diff_mm3:.4f} mm^3 | "
        f"SymDiff={cmp_res.symmetric_diff_volume_mm3:.2f} mm^3 | "
        f"reasons={cmp_res.reasons}"
    )


if __name__ == "__main__":
    main()
