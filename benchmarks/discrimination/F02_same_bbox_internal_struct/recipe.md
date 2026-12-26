# F02_same_bbox_internal_struct — Same-BBox Internal Pocket Pair (Ref)

- **Category**: `discrimination`
- **Test Purpose**: Reference pocketed housing whose paired decoy shares an identical 80x60x24 outer BBox with a different internal feature.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 80.0,
  "width_mm": 60.0,
  "height_mm": 24.0,
  "pocket_length_mm": 50.0,
  "pocket_width_mm": 30.0,
  "pocket_depth_mm": 12.0,
  "boss_diameter_mm": 16.0,
  "boss_height_mm": 10.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part F02_same_bbox_internal_struct
brep-witness-bench validate benchmarks/discrimination/F02_same_bbox_internal_struct/F02_same_bbox_internal_struct.step --spec benchmarks/discrimination/F02_same_bbox_internal_struct/specification.json
```
