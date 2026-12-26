# D02_linear_pattern_2d — 2D Linear 3x2 Hole Plate

- **Category**: `patterns`
- **Test Purpose**: Verifies 2D orthogonal grid hole pattern (3x2, pitch 35x30 mm, D=8 mm).
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 110.0,
  "width_mm": 60.0,
  "thickness_mm": 10.0,
  "holes": [
    {
      "x": 20.0,
      "y": 15.0,
      "d": 8.0
    },
    {
      "x": 20.0,
      "y": 45.0,
      "d": 8.0
    },
    {
      "x": 55.0,
      "y": 15.0,
      "d": 8.0
    },
    {
      "x": 55.0,
      "y": 45.0,
      "d": 8.0
    },
    {
      "x": 90.0,
      "y": 15.0,
      "d": 8.0
    },
    {
      "x": 90.0,
      "y": 45.0,
      "d": 8.0
    }
  ]
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part D02_linear_pattern_2d
brep-witness-bench validate benchmarks/patterns/D02_linear_pattern_2d/D02_linear_pattern_2d.step --spec benchmarks/patterns/D02_linear_pattern_2d/specification.json
```
