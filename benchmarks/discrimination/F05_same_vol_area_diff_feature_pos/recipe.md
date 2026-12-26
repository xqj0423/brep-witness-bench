# F05_same_vol_area_diff_feature_pos — Same-Volume & Same-Area Swapped Features (Ref)

- **Category**: `discrimination`
- **Test Purpose**: Reference boss+hole plate paired against a decoy with IDENTICAL volume, area, and outer bbox but Y-flipped feature locations.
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
  "boss_x1_mm": 15.0,
  "boss_x2_mm": 35.0,
  "boss_y1_mm": 12.0,
  "boss_y2_mm": 27.0,
  "boss_height_mm": 8.0,
  "hole_x_mm": 75.0,
  "hole_y_mm": 42.0,
  "hole_diameter_mm": 10.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part F05_same_vol_area_diff_feature_pos
brep-witness-bench validate benchmarks/discrimination/F05_same_vol_area_diff_feature_pos/F05_same_vol_area_diff_feature_pos.step --spec benchmarks/discrimination/F05_same_vol_area_diff_feature_pos/specification.json
```
