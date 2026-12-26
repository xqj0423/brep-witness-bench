"""Compatibility re-export shim; canonical adapter lives inside brep_witness_bench.adapters."""

from brep_witness_bench.adapters.step_witness_adapter import (
    resolve_cadparts_bin,
    run_step_witness_adapter,
    translate_spec_for_step_witness,
)

__all__ = [
    "resolve_cadparts_bin",
    "run_step_witness_adapter",
    "translate_spec_for_step_witness",
]
