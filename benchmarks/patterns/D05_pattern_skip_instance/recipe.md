# D05_pattern_skip_instance — 4x2 Hole Grid with 2 Skipped Instances

- **Category**: `patterns`
- **Test Purpose**: Verifies selective instance skipping in a 4x2 grid (6 active holes; skips (50,42) and (80,18)).
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 130.0,
  "width_mm": 60.0,
  "thickness_mm": 10.0,
  "holes": [
    {
      "x": 20.0,
      "y": 18.0,
      "d": 8.0
    },
    {
      "x": 20.0,
      "y": 42.0,
      "d": 8.0
    },
    {
      "x": 50.0,
      "y": 18.0,
      "d": 8.0
    },
    {
      "x": 80.0,
      "y": 42.0,
      "d": 8.0
    },
    {
      "x": 110.0,
      "y": 18.0,
      "d": 8.0
    },
    {
      "x": 110.0,
      "y": 42.0,
      "d": 8.0
    }
  ]
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part D05_pattern_skip_instance
brep-witness-bench validate benchmarks/patterns/D05_pattern_skip_instance/D05_pattern_skip_instance.step --spec benchmarks/patterns/D05_pattern_skip_instance/specification.json
```
