# A01_rect_block — Rectangular Block

- **Category**: `primitives`
- **Test Purpose**: Baseline orthogonal solid verifying volume, surface area, centroid, exact BBox, and STEP unit fidelity.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 80.0,
  "width_mm": 50.0,
  "height_mm": 20.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part A01_rect_block
brep-witness-bench validate benchmarks/primitives/A01_rect_block/A01_rect_block.step --spec benchmarks/primitives/A01_rect_block/specification.json
```
