# A05_hollow_tube — Concentric Hollow Tube

- **Category**: `primitives`
- **Test Purpose**: Verifies simultaneous separation of an outer convex cylindrical boss and an inner concave through-bore.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "outer_diameter_mm": 50.0,
  "inner_diameter_mm": 30.0,
  "length_mm": 80.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part A05_hollow_tube
brep-witness-bench validate benchmarks/primitives/A05_hollow_tube/A05_hollow_tube.step --spec benchmarks/primitives/A05_hollow_tube/specification.json
```
