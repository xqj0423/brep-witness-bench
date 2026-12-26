# C04_equal_chamfer — Equal 45-Degree Chamfered Block

- **Category**: `fillets`
- **Test Purpose**: Verifies equal 5x5 mm chamfer volume, centroid shift, and oblique planar face detection.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 70.0,
  "width_mm": 50.0,
  "height_mm": 20.0,
  "chamfer_y_mm": 5.0,
  "chamfer_z_mm": 5.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part C04_equal_chamfer
brep-witness-bench validate benchmarks/fillets/C04_equal_chamfer/C04_equal_chamfer.step --spec benchmarks/fillets/C04_equal_chamfer/specification.json
```
