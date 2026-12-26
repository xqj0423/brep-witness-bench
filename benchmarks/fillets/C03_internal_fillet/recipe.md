# C03_internal_fillet — Stepped Block with Internal Concave Fillet

- **Category**: `fillets`
- **Test Purpose**: Verifies concave 90-deg internal fillet (R=6 mm) is separated from 360-deg holes.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "length_mm": 80.0,
  "width_mm": 50.0,
  "base_height_mm": 20.0,
  "upright_length_mm": 30.0,
  "total_height_mm": 45.0,
  "fillet_radius_mm": 6.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part C03_internal_fillet
brep-witness-bench validate benchmarks/fillets/C03_internal_fillet/C03_internal_fillet.step --spec benchmarks/fillets/C03_internal_fillet/specification.json
```
