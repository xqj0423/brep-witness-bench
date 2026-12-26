# B01_single_through_hole — Single Through-Hole Plate

- **Category**: `holes`
- **Test Purpose**: Baseline single through-hole extraction (center, diameter, depth, axis, through classification).
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 80.0,
  "width_mm": 60.0,
  "thickness_mm": 12.0,
  "hole_diameter_mm": 16.0,
  "hole_x_mm": 40.0,
  "hole_y_mm": 30.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part B01_single_through_hole
brep-witness-bench validate benchmarks/holes/B01_single_through_hole/B01_single_through_hole.step --spec benchmarks/holes/B01_single_through_hole/specification.json
```
