# E05_ribbed_bracket — Gusset-Ribbed Support Bracket

- **Category**: `mechanical`
- **Test Purpose**: Verifies triangular reinforcing gusset rib, oblique planar top face, and base mounting holes.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 90.0,
  "width_mm": 60.0,
  "base_thickness_mm": 10.0,
  "wall_thickness_mm": 12.0,
  "height_mm": 55.0,
  "rib_length_mm": 58.0,
  "rib_height_mm": 38.0,
  "rib_thickness_mm": 8.0,
  "hole_diameter_mm": 9.0,
  "base_holes_xy": [
    [
      65.0,
      14.0
    ],
    [
      65.0,
      46.0
    ]
  ]
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part E05_ribbed_bracket
brep-witness-bench validate benchmarks/mechanical/E05_ribbed_bracket/E05_ribbed_bracket.step --spec benchmarks/mechanical/E05_ribbed_bracket/specification.json
```
