# A04_sphere — Solid Sphere

- **Category**: `primitives`
- **Test Purpose**: Verifies curved spherical surface detection and mathematically optimal exact BBox on non-polyhedral geometry.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "diameter_mm": 50.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part A04_sphere
brep-witness-bench validate benchmarks/primitives/A04_sphere/A04_sphere.step --spec benchmarks/primitives/A04_sphere/specification.json
```
