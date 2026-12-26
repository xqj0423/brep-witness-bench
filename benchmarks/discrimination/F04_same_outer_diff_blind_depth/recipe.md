# F04_same_outer_diff_blind_depth — Same-Exterior Different-Blind-Depth Pair (Ref)

- **Category**: `discrimination`
- **Test Purpose**: Reference blind-hole block (depth=12 mm) paired against identical exterior with depth=18 mm.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 70.0,
  "width_mm": 50.0,
  "thickness_mm": 24.0,
  "hole_diameter_mm": 14.0,
  "hole_depth_mm": 12.0,
  "hole_x_mm": 35.0,
  "hole_y_mm": 25.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part F04_same_outer_diff_blind_depth
brep-witness-bench validate benchmarks/discrimination/F04_same_outer_diff_blind_depth/F04_same_outer_diff_blind_depth.step --spec benchmarks/discrimination/F04_same_outer_diff_blind_depth/specification.json
```
