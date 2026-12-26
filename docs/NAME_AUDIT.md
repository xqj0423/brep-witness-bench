# P0-01 Project & Package Name Conflict Audit

Audit Date: `2026-12-26`

## 1. Candidate Comparison & Evidence

| Candidate Name / Slug | PyPI Check | GitHub Search Check | Academic / Prior Project Check | Decision |
| :--- | :--- | :--- | :--- | :--- |
| `cadbench` *(rejected)* | HTTP 404 (`https://pypi.org/pypi/cadbench/json`) | Occupied by MIT DeCoDE Lab `anniedoris/CADBench` (`https://github.com/anniedoris/CADBench`) | Occupied by MIT 2026 paper *"CADBench: A Multimodal Benchmark for AI-Assisted CAD Program Generation"* (`https://arxiv.org/abs/2605.10873`, `https://cadbench.mit.edu`) | **Rejected** (direct collision with 2026 MIT benchmark) |
| `Geometry Witness` / `geometry-witness` *(rejected)* | HTTP 404 (`https://pypi.org/pypi/geometry-witness/json`) | `total_count = 15` related hits including `rookinc/centroid-witness-geometry` (`https://api.github.com/search/repositories?q=geometry-witness`, `https://github.com/rookinc/centroid-witness-geometry`) | Overlaps with "witness sets" in numerical algebraic geometry (`arXiv` literature) and "geometry witness" mechanisms in CV video generation (*STANCE*) | **Rejected** (moderate lexical & academic overlap) |
| `bwb` *(short CLI alias rejected)* | **EXISTS**: `bwb 3.0.0` (`https://pypi.org/pypi/bwb/json`) | Multiple unrelated tools | — | **Rejected** as CLI/PyPI alias |
| **`BRep Witness Benchmark`** / **`brep-witness-bench`** *(SELECTED)* | **HTTP 404 — Available** (`https://pypi.org/pypi/brep-witness-bench/json`; `https://pypi.org/pypi/brep-witness/json` also HTTP 404) | **`total_count = 0`** for `brep-witness-bench`, `brep-witness`, and `BRep-Witness-Benchmark` (`https://api.github.com/search/repositories?q=brep-witness-bench`, `https://api.github.com/search/repositories?q=brep-witness`, `https://api.github.com/search/repositories?q=BRep-Witness-Benchmark`) | **Zero** matching benchmark, package, or arXiv paper under exact title `BRep Witness Benchmark` or `brep-witness-bench` | **Selected** |

## 2. Final Naming Binding (`v0.1.0`)

- **Project Display Name**: **BRep Witness Benchmark**
- **GitHub Repository Name**: `brep-witness-bench` (`https://github.com/xqj0423/brep-witness-bench`)
- **PyPI Distribution Name**: `brep-witness-bench`
- **Python Import Package**: `brep_witness_bench`
- **CLI Entrypoint**: `brep-witness-bench`
- **Sibling Ecosystem Link**: Companion independent benchmark repository alongside **STEP Witness** (`cadparts-witness`), forming the *Witness* CAD geometry verification ecosystem without merging repositories or dependencies.
