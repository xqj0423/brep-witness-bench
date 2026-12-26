# E03_bearing_housing — Pillow-Block Bearing Housing

- **Category**: `mechanical`
- **Test Purpose**: Verifies multi-axis orthogonal hole detection (Y-axis D32 bearing bore + Z-axis D10 base mounting holes).
- **Units**: `mm` (SOLIDWORKS MMGS)
- **STEP Protocol**: `AUTOMOTIVE_DESIGN`
- **Rebuild Errors**: `0`
- **Solid Count**: `1`

## Design Parameters

```json
{
  "base_length_mm": 110.0,
  "width_mm": 44.0,
  "base_thickness_mm": 14.0,
  "tower_radius_mm": 26.0,
  "bore_center_z_mm": 40.0,
  "bore_diameter_mm": 30.0,
  "mount_hole_diameter_mm": 10.0,
  "mount_x1_mm": 14.0,
  "mount_x2_mm": 96.0
}
```

## Reproduce

```powershell
python builders/solidworks/build_benchmark.py --part E03_bearing_housing
brep-witness-bench validate benchmarks/mechanical/E03_bearing_housing/E03_bearing_housing.step --spec benchmarks/mechanical/E03_bearing_housing/specification.json
```
