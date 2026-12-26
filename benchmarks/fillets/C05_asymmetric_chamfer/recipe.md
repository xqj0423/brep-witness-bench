# C05_asymmetric_chamfer — Asymmetric 8x4 mm Chamfered Block

- **Category**: `fillets`
- **Test Purpose**: Verifies directional asymmetric chamfer (8 mm top x 4 mm front) to catch flipped chamfer directions.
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
  "chamfer_y_mm": 8.0,
  "chamfer_z_mm": 4.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part C05_asymmetric_chamfer
brep-witness-bench validate benchmarks/fillets/C05_asymmetric_chamfer/C05_asymmetric_chamfer.step --spec benchmarks/fillets/C05_asymmetric_chamfer/specification.json
```
