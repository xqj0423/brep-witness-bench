# B04_countersunk_hole — 90-Degree Countersunk Plate

- **Category**: `holes`
- **Test Purpose**: Verifies concave conical countersink + through cylindrical bore combined extraction.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 80.0,
  "width_mm": 60.0,
  "thickness_mm": 16.0,
  "through_diameter_mm": 10.0,
  "countersink_diameter_mm": 20.0,
  "countersink_angle_deg": 90.0,
  "hole_x_mm": 40.0,
  "hole_y_mm": 30.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part B04_countersunk_hole
brep-witness-bench validate benchmarks/holes/B04_countersunk_hole/B04_countersunk_hole.step --spec benchmarks/holes/B04_countersunk_hole/specification.json
```
