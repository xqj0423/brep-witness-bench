# D03_circular_pattern — Circular 6-Bolt Pattern Disc

- **Category**: `patterns`
- **Test Purpose**: Verifies polar circular hole pattern (PCD=64 mm, 6x D8, 0 deg phase) + central D24 bore.
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "outer_diameter_mm": 90.0,
  "center_bore_mm": 24.0,
  "thickness_mm": 12.0,
  "pcd_mm": 64.0,
  "bolt_count": 6,
  "bolt_diameter_mm": 8.0,
  "start_angle_deg": 0.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part D03_circular_pattern
brep-witness-bench validate benchmarks/patterns/D03_circular_pattern/D03_circular_pattern.step --spec benchmarks/patterns/D03_circular_pattern/specification.json
```
