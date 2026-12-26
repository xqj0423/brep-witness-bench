"""Generate JSON Schemas from Pydantic models and build bilingual AI CAD Agent tasks."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from brep_witness_bench.agent_eval import DEFAULT_STEP_UNVERIFIABLE, DEFAULT_STEP_VERIFIABLE
from brep_witness_bench.math_truth import compute_analytical_truth
from brep_witness_bench.models import (
    AgentTaskSpec,
    GroundTruthDocument,
    PartSpecification,
    ToleranceSpec,
)
from builders.solidworks.catalog import STANDARD_BY_ID


def generate_schemas() -> None:
    sdir = ROOT / "schemas"
    sdir.mkdir(parents=True, exist_ok=True)
    for fname, model_cls in (
        ("specification.schema.json", PartSpecification),
        ("ground_truth.schema.json", GroundTruthDocument),
        ("agent_task.schema.json", AgentTaskSpec),
    ):
        schema = model_cls.model_json_schema()
        (sdir / fname).write_text(json.dumps(schema, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Wrote schema: {sdir / fname}")


def generate_agent_tasks() -> None:
    tdir = ROOT / "benchmarks" / "agent_tasks"
    tdir.mkdir(parents=True, exist_ok=True)

    task_defs = [
        {
            "task_id": "TASK01_mounting_plate_r3_4holes",
            "part_id": "C02_multi_edge_fillet",
            "difficulty": "easy",
            "title_zh": "四孔圆角矩形安装板",
            "title_en": "Four-Hole Filleted Mounting Plate",
            "prompt_zh": "创建一个长100 mm、宽60 mm、厚10 mm的矩形安装板（位于X∈[0,100]、Y∈[0,60]、Z∈[0,10]），在距离四条边各10 mm的位置布置四个直径8 mm的贯穿孔，四条竖直外边线加工R3 mm圆角。",
            "prompt_en": "Create a rectangular mounting plate 100 mm long, 60 mm wide, and 10 mm thick (X in [0,100], Y in [0,60], Z in [0,10]), with four 8 mm diameter through-holes located 10 mm from each adjacent edge, and R3 mm fillets on all four vertical outer edges.",
            "constraints": [
                "Single closed solid body in mm units",
                "Exact outer bounding box [0,100] x [0,60] x [0,10] mm",
                "4 vertical outer edges filleted with R = 3.0 mm",
                "4 through-holes of diameter 8.0 mm at (10,10), (90,10), (90,50), (10,50) along Z axis",
            ],
        },
        {
            "task_id": "TASK02_blind_hole_block",
            "part_id": "B02_blind_hole",
            "difficulty": "easy",
            "title_zh": "平底盲孔定位块",
            "title_en": "Flat-Bottom Blind-Hole Block",
            "prompt_zh": "创建一个长70 mm、宽50 mm、厚25 mm的矩形块（X∈[0,70], Y∈[0,50], Z∈[0,25]），在顶面Z=25 mm中心(35, 25)处加工一个直径14 mm、深度15 mm的平底盲孔（严禁贯穿）。",
            "prompt_en": "Create a rectangular block 70 mm x 50 mm x 25 mm spanning [0,70] x [0,50] x [0,25], with a flat-bottom blind hole of diameter 14 mm and depth 15 mm centered at (35, 25) entering from Z=25 mm (must not be a through-hole).",
            "constraints": [
                "Single closed solid body",
                "Hole must be classified as blind (closed at Z=10 mm, open at Z=25 mm)",
                "Diameter = 14.0 mm, Depth = 15.0 mm, Center = (35.0, 25.0, 17.5) mm",
            ],
        },
        {
            "task_id": "TASK03_hubbed_pipe_flange",
            "part_id": "E02_flange",
            "difficulty": "medium",
            "title_zh": "带凸台六孔管法兰",
            "title_en": "Six-Bolt Hubbed Pipe Flange",
            "prompt_zh": "创建一个以Z轴为中心的单实体管法兰：法兰底盘外径100 mm、厚14 mm（Z∈[0,14]），同轴凸台外径52 mm、总高32 mm（Z∈[0,32]），中心贯穿内孔直径30 mm；在分度圆直径PCD=76 mm上均布6个直径10 mm贯穿螺栓孔（起始角0°）。法兰盘与凸台必须合并为单个实体。",
            "prompt_en": "Create a single-body hubbed pipe flange centered on the Z axis: flange OD 100 mm, thickness 14 mm (Z in [0,14]); concentric hub OD 52 mm extending to total height 32 mm; through central bore ID 30 mm; 6 equally spaced 10 mm through bolt holes on PCD 76 mm starting at 0 deg. Flange and hub must be merged into 1 solid.",
            "constraints": [
                "Merged single solid body (solid_count == 1)",
                "Central bore D = 30.0 mm through Z in [0,32]",
                "6 bolt holes D = 10.0 mm on R = 38.0 mm circle at 0, 60, 120, 180, 240, 300 deg",
            ],
        },
        {
            "task_id": "TASK04_l_mounting_bracket",
            "part_id": "E04_l_bracket",
            "difficulty": "hard",
            "title_zh": "带内圆角L型安装支架",
            "title_en": "Filleted L-Shaped Mounting Bracket",
            "prompt_zh": "创建一个L型安装支架：水平底板80×50×10 mm（X∈[0,80], Y∈[0,50], Z∈[0,10]），竖直侧板10×50×60 mm（X∈[0,10], Y∈[0,50], Z∈[0,60]），内直角棱(X=10, Z=10)加工R5 mm内圆角；底板在(55,15)与(55,35)处加工两个直径8 mm竖直通孔（沿Z轴），侧板在(Y=15, Z=42)与(Y=35, Z=42)处加工两个直径8 mm水平通孔（沿X轴）。",
            "prompt_en": "Create an L-shaped mounting bracket: horizontal leg 80x50x10 mm (X in [0,80], Y in [0,50], Z in [0,10]), vertical leg 10x50x60 mm (X in [0,10], Y in [0,50], Z in [0,60]), internal R5 mm fillet along inner edge (X=10, Z=10), two D8 mm vertical through-holes at (55,15) and (55,35) along Z, and two D8 mm horizontal through-holes at (Y=15, Z=42) and (Y=35, Z=42) along X.",
            "constraints": [
                "Single closed solid body",
                "Internal concave fillet R = 5.0 mm along (X=10, Z=10)",
                "4 orthogonal D8 mm through-holes (2 along Z axis, 2 along X axis)",
            ],
        },
        {
            "task_id": "TASK05_bearing_housing",
            "part_id": "E03_bearing_housing",
            "difficulty": "hard",
            "title_zh": "立式轴承座",
            "title_en": "Pillow-Block Bearing Housing",
            "prompt_zh": "创建一个立式轴承座：底座110×44×14 mm（X∈[0,110], Y∈[0,44], Z∈[0,14]），中央轴承塔居中于X=55 mm、宽52 mm（圆顶半径26 mm、圆心在(55, Z=40)）、沿Y贯穿全宽[0,44]；在(X=55, Z=40)处加工沿Y轴贯穿的直径30 mm轴承孔；底座在(14, 22)与(96, 22)处各加工1个沿Z轴贯穿的直径10 mm安装孔。",
            "prompt_en": "Create a pillow-block bearing housing: base 110x44x14 mm (X in [0,110], Y in [0,44], Z in [0,14]); central bearing tower centered at X=55 mm with semicircular crown radius 26 mm centered at Z=40 mm spanning full width Y in [0,44]; horizontal D30 mm through bearing bore along Y at (X=55, Z=40); two vertical D10 mm mounting through-holes along Z at (14,22) and (96,22).",
            "constraints": [
                "Single closed solid body spanning [0,110] x [0,44] x [0,66] mm",
                "Horizontal bearing bore D = 30.0 mm along Y axis at (55, 22, 40)",
                "Two vertical base mounting holes D = 10.0 mm along Z axis at (14,22) and (96,22)",
            ],
        },
    ]

    for td in task_defs:
        item = STANDARD_BY_ID[td["part_id"]]
        math_res = compute_analytical_truth(item["part_id"], item["params"])
        sf = math_res["spec_fields"]
        spec = PartSpecification(
            part_id=item["part_id"],
            name=item["name"],
            category=item["category"],
            test_purpose=item["test_purpose"],
            units="mm",
            design_parameters=item["params"],
            expected_solid_count=1,
            expected_volume_mm3=sf.get("expected_volume_mm3"),
            expected_surface_area_mm2=sf.get("expected_surface_area_mm2"),
            expected_centroid_mm=sf.get("expected_centroid_mm"),
            expected_bbox_mm=sf.get("expected_bbox_mm"),
            expected_holes=sf.get("expected_holes"),
            expected_fillet_radii_mm=sf.get("expected_fillet_radii_mm"),
            expected_chamfer_sizes_mm=sf.get("expected_chamfer_sizes_mm"),
            tolerances=ToleranceSpec(),
        )
        task = AgentTaskSpec(
            task_id=td["task_id"],
            title_zh=td["title_zh"],
            title_en=td["title_en"],
            prompt_zh=td["prompt_zh"],
            prompt_en=td["prompt_en"],
            category=item["category"],
            difficulty=td["difficulty"],
            parameters=item["params"],
            geometric_constraints=td["constraints"],
            tolerances=ToleranceSpec(),
            specification=spec,
            reference_step_relpath=f"{item['category']}/{item['part_id']}/{item['part_id']}.step",
            step_verifiable_scope=DEFAULT_STEP_VERIFIABLE,
            step_unverifiable_scope=DEFAULT_STEP_UNVERIFIABLE,
        )
        out = tdir / f"{td['task_id']}.json"
        out.write_text(task.model_dump_json(indent=2), encoding="utf-8")
        print(f"Wrote agent task: {out}")


if __name__ == "__main__":
    generate_schemas()
    generate_agent_tasks()
