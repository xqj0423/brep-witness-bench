# A03_cone_frustum — Truncated Cone Frustum

- **Category**: `primitives`
- **Test Purpose**: Verifies revolved conical B-Rep surface detection, frustum volume/area, and non-midpoint Z centroid.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "bottom_radius_mm": 25.0,
  "top_radius_mm": 12.0,
  "height_mm": 45.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part A03_cone_frustum
brep-witness-bench validate benchmarks/primitives/A03_cone_frustum/A03_cone_frustum.step --spec benchmarks/primitives/A03_cone_frustum/specification.json
```
