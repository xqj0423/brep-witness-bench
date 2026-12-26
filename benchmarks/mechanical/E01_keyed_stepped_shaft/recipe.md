# E01_keyed_stepped_shaft — Stepped Drive Shaft with Keyway

- **Category**: `mechanical`
- **Test Purpose**: Multi-diameter stepped shaft with milled rectangular keyway testing curved-intersection analytical accuracy.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "d1_mm": 24.0,
  "l1_mm": 30.0,
  "d2_mm": 36.0,
  "l2_mm": 40.0,
  "d3_mm": 20.0,
  "l3_mm": 25.0,
  "key_width_mm": 6.0,
  "key_depth_mm": 3.5,
  "key_z1_mm": 5.0,
  "key_z2_mm": 25.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part E01_keyed_stepped_shaft
brep-witness-bench validate benchmarks/mechanical/E01_keyed_stepped_shaft/E01_keyed_stepped_shaft.step --spec benchmarks/mechanical/E01_keyed_stepped_shaft/specification.json
```
