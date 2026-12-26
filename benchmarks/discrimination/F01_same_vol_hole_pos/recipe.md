# F01_same_vol_hole_pos — Equal-Volume Hole-Position Pair (Ref)

- **Category**: `discrimination`
- **Test Purpose**: Reference plate whose paired decoy has IDENTICAL volume, area, bbox, and hole count/diameter but shifted hole centers.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 100.0,
  "width_mm": 60.0,
  "thickness_mm": 10.0,
  "holes": [
    {
      "x": 25.0,
      "y": 30.0,
      "d": 12.0
    },
    {
      "x": 75.0,
      "y": 30.0,
      "d": 12.0
    }
  ]
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part F01_same_vol_hole_pos
brep-witness-bench validate benchmarks/discrimination/F01_same_vol_hole_pos/F01_same_vol_hole_pos.step --spec benchmarks/discrimination/F01_same_vol_hole_pos/specification.json
```
