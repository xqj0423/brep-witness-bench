# B03_stepped_hole — Coaxial Stepped Counterbore Block

- **Category**: `holes`
- **Test Purpose**: Verifies coaxial stepped bore segmentation (D22 x 12 mm + D12 x 18 mm) without merging different diameters.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 80.0,
  "width_mm": 60.0,
  "thickness_mm": 30.0,
  "upper_diameter_mm": 22.0,
  "upper_depth_mm": 12.0,
  "lower_diameter_mm": 12.0,
  "hole_x_mm": 40.0,
  "hole_y_mm": 30.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part B03_stepped_hole
brep-witness-bench validate benchmarks/holes/B03_stepped_hole/B03_stepped_hole.step --spec benchmarks/holes/B03_stepped_hole/specification.json
```
