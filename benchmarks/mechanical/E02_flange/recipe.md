# E02_flange — Hubbed Pipe Flange

- **Category**: `mechanical`
- **Test Purpose**: Classic flanged hub with concentric through bore and 6-bolt pattern (also reference for unmerged-body error).
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "flange_od_mm": 100.0,
  "flange_thickness_mm": 14.0,
  "hub_od_mm": 52.0,
  "total_height_mm": 32.0,
  "bore_id_mm": 30.0,
  "pcd_mm": 76.0,
  "bolt_count": 6,
  "bolt_diameter_mm": 10.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part E02_flange
brep-witness-bench validate benchmarks/mechanical/E02_flange/E02_flange.step --spec benchmarks/mechanical/E02_flange/specification.json
```
