# B02_blind_hole — Flat-Bottom Blind-Hole Block

- **Category**: `holes`
- **Test Purpose**: Verifies solid-end probing distinguishes a blind hole (depth=15 mm) from a through hole (thickness=25 mm).
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 70.0,
  "width_mm": 50.0,
  "thickness_mm": 25.0,
  "hole_diameter_mm": 14.0,
  "hole_depth_mm": 15.0,
  "hole_x_mm": 35.0,
  "hole_y_mm": 25.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part B02_blind_hole
brep-witness-bench validate benchmarks/holes/B02_blind_hole/B02_blind_hole.step --spec benchmarks/holes/B02_blind_hole/specification.json
```
