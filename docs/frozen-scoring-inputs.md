# Public chamfer scoring input

The original public manifest, protocol, case labels and its 159 raw file hashes
are unchanged. The independent release-owned table in
`brep_witness_bench.scoring_inputs` binds the C05 reference directory to its
`step_witness_chamfer.json`; changing a copy of the manifest cannot re-pin it.
Public verification reports this extra witness as `checked_scoring_inputs: 1`.
Do not combine that count with `checked_hashes` or the 30 three-source checks.

For the released C05 JSON, the canonical input is 197 bytes (11 LF, final LF,
no BOM). Uniform CRLF is converted to LF; nothing else is normalized. A mixed
checkout, byte edits, missing final LF, extra or missing sidecars, and linked
or unreadable trees are not valid full datasets. Verification never writes a
file or updates the frozen hash. The adapter must consume the returned bytes,
not reopen a verified name. Like the other file checks, inventory a stationary
checkout; this is not a filesystem transaction.

Formal public scoring must explicitly require the frozen inventory. A caller
that knows it is processing a generic subset can request the sidecar-free
mode; it rejects a root with a manifest and never enables nominal evidence.
A sidecar in
an arbitrary synthetic reference directory is not a public release input.
To review a future release, inspect the drawing and its owner, compute the
canonical file SHA-256 on a clean checkout, and review the changed contract in
source control separately from the dataset. Do not regenerate expected hashes
during validation.
