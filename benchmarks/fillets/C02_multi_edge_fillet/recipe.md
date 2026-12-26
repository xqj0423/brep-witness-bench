# C02_multi_edge_fillet — Four-Corner Filleted Mounting Plate

- **Category**: `fillets`
- **Test Purpose**: 100x60x10 mm plate with 4x R3 vertical outer fillets + 4x D8 through holes (10 mm from edges).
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
  "fillet_radius_mm": 3.0,
  "holes": [
    {
      "x": 10.0,
      "y": 10.0,
      "d": 8.0
    },
    {
      "x": 90.0,
      "y": 10.0,
      "d": 8.0
    },
    {
      "x": 90.0,
      "y": 50.0,
      "d": 8.0
    },
    {
      "x": 10.0,
      "y": 50.0,
      "d": 8.0
    }
  ]
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part C02_multi_edge_fillet
brep-witness-bench validate benchmarks/fillets/C02_multi_edge_fillet/C02_multi_edge_fillet.step --spec benchmarks/fillets/C02_multi_edge_fillet/specification.json
```
