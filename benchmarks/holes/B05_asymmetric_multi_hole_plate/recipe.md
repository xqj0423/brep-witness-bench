# B05_asymmetric_multi_hole_plate — Asymmetric Multi-Diameter Hole Plate

- **Category**: `holes`
- **Test Purpose**: Zero rotational/mirror symmetry plate with 5 mixed-diameter holes testing strict coordinate sensitivity.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 120.0,
  "width_mm": 80.0,
  "thickness_mm": 10.0,
  "holes": [
    {
      "x": 18.0,
      "y": 16.0,
      "d": 8.0
    },
    {
      "x": 48.0,
      "y": 62.0,
      "d": 10.0
    },
    {
      "x": 96.0,
      "y": 22.0,
      "d": 12.0
    },
    {
      "x": 102.0,
      "y": 64.0,
      "d": 8.0
    },
    {
      "x": 62.0,
      "y": 34.0,
      "d": 14.0
    }
  ]
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part B05_asymmetric_multi_hole_plate
brep-witness-bench validate benchmarks/holes/B05_asymmetric_multi_hole_plate/B05_asymmetric_multi_hole_plate.step --spec benchmarks/holes/B05_asymmetric_multi_hole_plate/specification.json
```
