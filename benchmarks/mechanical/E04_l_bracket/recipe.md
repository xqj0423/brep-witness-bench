# E04_l_bracket — Filleted L-Shaped Mounting Bracket

- **Category**: `mechanical`
- **Test Purpose**: Verifies Z+X orthogonal hole pairs combined with internal R5 corner fillet.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 80.0,
  "width_mm": 50.0,
  "height_mm": 60.0,
  "thickness_mm": 10.0,
  "fillet_radius_mm": 5.0,
  "hole_diameter_mm": 8.0,
  "base_holes_xy": [
    [
      55.0,
      15.0
    ],
    [
      55.0,
      35.0
    ]
  ],
  "wall_holes_yz": [
    [
      15.0,
      42.0
    ],
    [
      35.0,
      42.0
    ]
  ]
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part E04_l_bracket
brep-witness-bench validate benchmarks/mechanical/E04_l_bracket/E04_l_bracket.step --spec benchmarks/mechanical/E04_l_bracket/specification.json
```
