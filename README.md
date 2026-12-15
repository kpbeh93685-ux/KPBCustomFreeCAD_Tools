# KPB Custom FreeCAD Tools

**v0.1.1-alpha — experimental, AI-assisted software**

A collection of graphical tools for repetitive CAD operations, interlocking joints, adaptive mesh generation and geometric placement arrays and native Part Design feature patterns. Designed around practical 3D-printing and fabrication workflows, with native FreeCAD solids and interactive previews.

The underlying concepts (honeycomb, grilles, interlocking joints and placement arrays) are established engineering and CAD techniques. This project makes no claim to invent them. Its focus is the integration, automation and graphical workflow.

## Development philosophy

Reduce repetitive modelling, integrate convenient graphical workflows, retain source geometry where supported, and improve usability through practical testing.

## Features

- **Adaptive Mesh:** six patterns; planar perforation, independent panels, existing-frame filling, and selection of a target opening while leaving other holes untouched. Native Tasks panel, validated preview reuse and optional on-demand rebuilding.
- **Cylindrical Mesh:** full and partial uniform hollow cylinders, with circumferential pitch adjustment.
- **Multi-surface Mesh:** continuous patterns on convex prismatic side walls, including vertical chamfers and fillets; optional independently centred planar end caps.
- **Interlock:** paired joints, body splits, spatial joints, orthogonal enclosure tools, surface-driven joints, inspection and experimental annular finger joints; independently inferred wall thicknesses, internal feature retention and alternating enclosed corner screw bores (including offset axes).
- **Adaptive Placement Array:** place linked instances using geometric references and adjust instances in the graphical editor. Native feature patterns support reference-driven locations, grouped exclusions and per-location rotations within supported Part Design workflows.

## Installation

Both folders under `Mod/` must be installed together. See [Installation](docs/INSTALLATION.md) and the [User guide](docs/USER_GUIDE.md).

Current development environment: FreeCAD 26.3.0 on macOS (Apple Silicon). Windows and Linux compatibility of this combined snapshot has not been verified. Use a separate test document first.

Activate **Part Design** and locate the **KPB Interlock** toolbar. The standalone **KPB Adaptive Mesh** workbench also provides mesh generation and mesh maintenance commands. The tools intentionally add a toolbar to Part Design; this is a manual-install distribution, not an approved FreeCAD Addon Manager listing.

## Examples and testing

[Example macro](examples/DemoShapes.FCMacro) creates synthetic test inputs, not private research models. [Smoke tests](tests/smoke_geometry.py) and [regression tests](tests/regression_tools.py) exercise selected native solid geometry operations; they are not comprehensive certification.

See [Known limitations](docs/KNOWN_LIMITATIONS.md), [Changelog](CHANGELOG.md) and [Third-party dependencies](docs/THIRD_PARTY.md).

## Disclaimer

This is an independent, experimental project developed through AI-assisted programming and iterative practical testing. It is not affiliated with or endorsed by FreeCAD.

The software may contain bugs, geometric inaccuracies, compatibility issues and unexpected behaviour. Back up original documents. Independently inspect all generated geometry, dimensions, clearances, material strength and printability before fabrication. Never export stale or paused linked geometry without rebuilding and checking it.

The software is not certified for safety-critical, medical, load-bearing or other regulated applications. It provides no assurance of fitness for a particular purpose, and no commitment to ongoing maintenance or support. See the accompanying MIT License and applicable law.

## Acknowledgements

Thanks to the FreeCAD, Open CASCADE, Qt/PySide and Coin3D/Pivy communities. Other macros and workbenches also implement related design concepts; this project does not claim exclusivity over those ideas.

## Licence

MIT License; see [LICENSE](LICENSE). Dependencies retain their own licences.
