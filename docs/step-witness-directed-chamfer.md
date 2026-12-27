# Drawing-side opt-in for the STEP Witness chamfer adapter

The sidecar `step_witness_chamfer.json` is an optional reference drawing
contract adjacent to a reference `specification.json`. It contains exactly
`chamfer` and `chamfer_tolerance_mm`. It carries no candidate ID, expected
verdict, grouping or tool output. The same reference drawing is used for its
nominal candidate and every faulty candidate, in both the v2 with-volume and
without-volume evaluations. Never look in the candidate directory for a
replacement, infer the ordered legs from a size list, or supply the feature
because a case name looks like a chamfer.

## Provenance of the one supplied sidecar

On the public v0.2.0 benchmark snapshot, `builders/solidworks/catalog.py`
creates C05's chamfer from x=0 to x=length on the top front edge. Its
independent design parameters specify a 70 x 50 x 20 mm blank, Y setback
8 mm, Z setback 4 mm; the adjacent outward normals are -Y and +Z. These are
the nominal assumptions behind
`benchmarks/fillets/C05_asymmetric_chamfer/step_witness_chamfer.json`.
The 0.05 mm per-leg inclusive limit is the pilot drawing requirement, not a
number inferred from observed STEP errors. The sidecar is an added drawing
artifact; it does not alter an existing STEP, label or public manifest.

For references without a complete opt-in the previous no-hole prefilter
remains. The legacy v1 adapter is unchanged. A malformed opt-in must not make
a no-hole case pass. The STEP Witness field results distinguish a measured
pass/fail from unsupported or not-verified geometry. Independently inspect
placement and signed Y/Z measurement; total volume alone misses the swap.

For paired reporting, pin both repositories, disclose each revision, and list
TP/FP/TN/FN, prefiltered, unsupported and tool errors separately. The fixed
cad_parts pre-change score was 18/27 public faults detected on 32 pairs
(21 decided, 8 prefiltered, 3 unsupported); the older packaged v2 snapshot
reported 17/27. Compare against the correct baseline, not against a sum of
those two results. The 30 standard fixtures are a different denominator.
Report blind holdout separately; this public reference opt-in does not
establish any blind gain or general-purpose chamfer coverage.


The optional paired `angle_deg` and `angle_tolerance_deg` fields inside
`chamfer` specify an independent exterior angle to the named Z support.
The adapter preserves both fields in both v2 payloads. The sidecar
integrity and reference-ownership checks apply to the whole document.
The historical stage-one STEP Witness accepted the pair and reported the required angle
as unsupported when no independent measurement is available.


STEP Witness 0.3.0 measures the angle of a single certified planar
bevel against the named Z support. The BRep adapter uses the same v2
translation for both v2 scoring paths. Its native BRep heuristic for expected
chamfer leg sizes is separate from this drawing-side contract.
