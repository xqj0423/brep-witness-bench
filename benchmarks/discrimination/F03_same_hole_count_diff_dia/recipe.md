# F03_same_hole_count_diff_dia — Same-Count Different-Diameter Pair (Ref)

- **Category**: `discrimination`
- **Test Purpose**: Reference 3-hole plate (3x D10) paired against a 3-hole decoy with one enlarged D12 bore.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 100.0,
  "width_mm": 60.0,
  "thickness_mm": 10.0,
  "holes": [
    {
      "x": 25.0,
      "y": 30.0,
      "d": 10.0
    },
    {
      "x": 50.0,
      "y": 30.0,
      "d": 10.0
    },
    {
      "x": 75.0,
      "y": 30.0,
      "d": 10.0
    }
  ]
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part F03_same_hole_count_diff_dia
brep-witness-bench validate benchmarks/discrimination/F03_same_hole_count_diff_dia/F03_same_hole_count_diff_dia.step --spec benchmarks/discrimination/F03_same_hole_count_diff_dia/specification.json
```
