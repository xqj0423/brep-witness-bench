# C01_single_edge_fillet — Single-Edge Filleted Block

- **Category**: `fillets`
- **Test Purpose**: Verifies 90-deg convex fillet arc (R=8 mm) is classified as fillet_arc and NOT miscounted as a hole.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 70.0,
  "width_mm": 50.0,
  "height_mm": 20.0,
  "fillet_radius_mm": 8.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part C01_single_edge_fillet
brep-witness-bench validate benchmarks/fillets/C01_single_edge_fillet/C01_single_edge_fillet.step --spec benchmarks/fillets/C01_single_edge_fillet/specification.json
```
