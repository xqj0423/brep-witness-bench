# A02_cylinder — Solid Right Cylinder

- **Category**: `primitives`
- **Test Purpose**: Verifies convex cylindrical boss classification is NEVER confused with a cylindrical hole.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "diameter_mm": 40.0,
  "height_mm": 60.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part A02_cylinder
brep-witness-bench validate benchmarks/primitives/A02_cylinder/A02_cylinder.step --spec benchmarks/primitives/A02_cylinder/specification.json
```
