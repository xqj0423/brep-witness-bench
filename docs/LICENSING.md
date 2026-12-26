# Licensing & Third-Party Asset Boundaries

## 1. Dual License Summary (`v0.1.0`)

| Asset Scope | Paths | License (SPDX) | License File |
| :--- | :--- | :--- | :--- |
| Source code, CLI, adapters, builders, tests, scripts | `src/`, `adapters/`, `builders/`, `tests/`, `examples/`, `scripts/`, `pyproject.toml` | **Apache-2.0** | [LICENSE](../LICENSE) |
| Original benchmark dataset (62 newly designed STEP models, specifications, ground truth, agent tasks, previews) & documentation | `benchmarks/`, `schemas/`, `docs/`, `README.md`, `README.zh-CN.md` | **CC-BY-4.0** | [LICENSE-DATA](../LICENSE-DATA) |
| Previously released Dutchman #2092 table-driven pattern specimens (if reused in future releases) | *(None bundled in v0.1.0; reserved `benchmarks/external_cc0/` if added later)* | **CC0-1.0** | Dedicated manifest if ever added |

### Explicit Statement on Dutchman #1975 / #2092 Assets
- **Zero** models from Dutchman #1975 (35 parts) or Dutchman #2092 (14 CC0 parts) are copied or bundled into `BRep Witness Benchmark v0.1.0`. All 62 models in `benchmarks/` (30 standard A–F parts + 5 Group F decoys + 22 adversarial errors + 5 equivalent models) are independently authored original parametric designs.
- If any of the 14 Dutchman #2092 CC0-1.0 specimens are ever imported into a future release (e.g., `v0.2.0` native table-driven pattern extension), they will remain explicitly labeled **`CC0-1.0`** in a dedicated manifest and never relicensed under CC-BY-4.0.

## 2. Third-Party Software Dependencies & Boundaries

None of the following third-party libraries are vendored into the source repository; they are installed at runtime from official PyPI distributions:

| Dependency | Role | Upstream License | Bundled in Repo / Wheel? |
| :--- | :--- | :--- | :--- |
| `cadquery-ocp` (Open CASCADE Technology 8.0) | Core B-Rep kernel (`STEPControl_Reader`, `BRepAlgoAPI_Cut`, `BRepExtrema`) | LGPL-2.1-only with OCCT exception (Apache-2.0 wrapper) | No (PyPI dependency) |
| `numpy` / `scipy` | Linear algebra, Hungarian assignment, KD-tree | BSD-3-Clause | No (PyPI dependency) |
| `pydantic` | Data schemas & validation | MIT | No (PyPI dependency) |
| `jsonschema` | JSON Schema validation | MIT | No (PyPI dependency) |
| `pillow` | Preview PNG handling & PNG metadata inspection | MIT-CMU | No (PyPI dependency) |
| `matplotlib` | Deterministic headless B-Rep preview rendering | PSF-based Matplotlib License | No (PyPI dependency) |
| `jinja2` | Templating support | BSD-3-Clause | No (PyPI dependency) |
| `pywin32` / `comtypes` *(optional Windows extra)* | SOLIDWORKS COM automation (`builders/solidworks/`) | PSF-2.0 / MIT | No (optional extra) |
| `cadparts-witness` (*STEP Witness*, optional external baseline) | External adapter baseline (`adapters/step_witness_adapter.py`) | MIT | No (invoked externally via CLI) |

## 3. Commercial CAD Authoring Tool & Excluded Files

- **SOLIDWORKS 2026 SP03.2** was used locally as a commercial CAD authoring tool to build the original parametric models and export neutral ISO 10303 STEP files.
- **Zero vendor SDK sample code**, zero SOLIDWORKS template files (`.prtdot` / `.asmdot`), and zero proprietary binaries are distributed inside the public Git repository or Python wheel.
- **Excluded from ALL `v0.1.0` public artifacts (Git repo, Python wheel, and GitHub Release assets)**:
  - `.sldprt` native binary files: withheld from `v0.1.0` because commercial SOLIDWORKS OLE/chunked-deflate streams (`docProps/core.xml`, `_MO_VERSION_19000/Biography`, `Header2`) embed Windows saver identity & user path history even when document summary properties are cleared.
  - Local virtual environments (`.venv/`), caches (`.pytest_cache/`, `.ruff_cache/`, `__pycache__/`), and temporary scratch files.
- **Standalone Release Asset Attribution**:
  - `benchmark_report_v0.1.0.html` embeds an explicit license footer attributing the embedded HTML/JS 3D viewer code under **Apache-2.0** and the embedded rendered CAD previews, meshes, and benchmark data under **CC-BY-4.0**.
