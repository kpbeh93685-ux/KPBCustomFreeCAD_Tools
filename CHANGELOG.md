# Changelog

## v0.1.1-alpha — 2026-12-15

- Adaptive placement: expanded reference-driven object arrays, instance controls and native Part Design point/rotated feature patterns.
- Interlock: infer individual wall thicknesses; retain wall-attached internal geometry; decompose longitudinal corner reinforcements.
- Screw-locked corners: preserve alternating full cylindrical bores on both adjoining panels, including offset through-bores within supported corner columns. Validate the retained bore ligament, interference and sampled assembly order.
- Interlock performance: reuse validated geometry and avoid repeated full-solid operations where possible.
- Planar, multi-surface and cylindrical mesh: native Tasks host, preview reuse, targeted recompute, optional automatic updates (off by default for new meshes), and manual rebuild.
- Documentation and synthetic regression tests updated. GUI and platform coverage remains incomplete.

## v0.1.0-alpha — initial combined release candidate

- Planar Adaptive Mesh 0.3.0, including frame target selection and recompute/maintenance controls.
- Multi-surface Mesh 0.4.1, including all six patterns, vertical fillets/chamfers, nonconcentric fillet matching, end caps and automatic selection classification.
- Cylindrical Mesh/Interlock 0.2 experimental, including wrapped pattern library and linked annular joint sections.
- Interlock suite, including planar, spatial, orthogonal enclosure and surface-driven tools, inspection and supported corner compensation.
- Adaptive Placement Array 0.3.1.
- Manual installation instructions, limitations, synthetic examples and geometry smoke tests.

Internal dialog versions differ from the combined distribution version.
