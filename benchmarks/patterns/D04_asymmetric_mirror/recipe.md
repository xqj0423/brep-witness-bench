# D04_asymmetric_mirror — YZ-Mirrored Asymmetric Boss & Hole Plate

- **Category**: `patterns`
- **Test Purpose**: Verifies true planar reflection across X=0 (catching wrong mirror plane or pure translation).
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 100.0,
  "width_mm": 60.0,
  "thickness_mm": 12.0,
  "boss_x1_mm": 15.0,
  "boss_x2_mm": 35.0,
  "boss_y1_mm": 10.0,
  "boss_y2_mm": 26.0,
  "boss_height_mm": 10.0,
  "holes": [
    {
      "x": 25.0,
      "y": 18.0,
      "d": 8.0,
      "depth": 22.0
    },
    {
      "x": -25.0,
      "y": 18.0,
      "d": 8.0,
      "depth": 22.0
    },
    {
      "x": 38.0,
      "y": 45.0,
      "d": 10.0,
      "depth": 12.0
    },
    {
      "x": -38.0,
      "y": 45.0,
      "d": 10.0,
      "depth": 12.0
    }
  ]
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part D04_asymmetric_mirror
brep-witness-bench validate benchmarks/patterns/D04_asymmetric_mirror/D04_asymmetric_mirror.step --spec benchmarks/patterns/D04_asymmetric_mirror/specification.json
```
