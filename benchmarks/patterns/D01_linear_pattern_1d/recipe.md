# D01_linear_pattern_1d — 1D Linear 5-Hole Rail

- **Category**: `patterns`
- **Test Purpose**: Verifies 1D linear hole array count (5) and exact pitch (25 mm).
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 140.0,
  "width_mm": 40.0,
  "thickness_mm": 10.0,
  "holes": [
    {
      "x": 20.0,
      "y": 20.0,
      "d": 8.0
    },
    {
      "x": 45.0,
      "y": 20.0,
      "d": 8.0
    },
    {
      "x": 70.0,
      "y": 20.0,
      "d": 8.0
    },
    {
      "x": 95.0,
      "y": 20.0,
      "d": 8.0
    },
    {
      "x": 120.0,
      "y": 20.0,
      "d": 8.0
    }
  ]
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part D01_linear_pattern_1d
brep-witness-bench validate benchmarks/patterns/D01_linear_pattern_1d/D01_linear_pattern_1d.step --spec benchmarks/patterns/D01_linear_pattern_1d/specification.json
```
