# Known limitations

- Alpha software; geometry and GUI coverage is incomplete. FreeCAD 26.3 macOS is the tested development environment, not a minimum-version claim.
- Topological naming changes can break or redirect references. Cached shapes may be stale. Save original source documents.
- Planar frame filling currently selects one target opening. Separate inserts are nominal fit.
- Cylindrical mesh requires an untrimmed uniform hollow cylindrical surface. Curved window filling and screw-hole exclusions are not implemented there.
- Multi-surface mesh requires compatible convex prismatic side strips with matched axial extents. Existing holes on selected walls, concave folds, compound curvature and horizontal chamfers/fillets into end caps are unsupported.
- Optional end caps need a complete side loop. Ends are individually centred, not phase-matched to every side edge. End-cap screw-hole exclusion is not implemented.
- Wrapped circular and slot outlines use fine polygonal approximations; planar curves remain native.
- Seam compensation can adjust nominal circumferential dimensions; large adjustments may be rejected.
- Local inner-corner web widths can differ from exterior nominal widths.
- Interlock styles have geometry-specific restrictions; snap hooks and cylindrical joints are experimental. Clearance and sampled path checks do not guarantee real assembly or strength.
- Large meshes and interlocks may still be slow or hit candidate/cutter limits. The first calculation remains synchronous. Native task-panel appearance and lifecycle have limited in-app coverage.
- Corner screw locks recognise supported full-length columns with axial through-bores. Blind bores, arbitrary bridging supports and some nonstandard geometry are unsupported; inspect bore ownership and assembly before printing. Geometry checks do not certify screw strength or thread engagement.
- Native feature-pattern workflows depend on the FreeCAD Part Design PointPattern API and supported feature history. Cross-version compatibility has not been established.
- New mesh features default to manual updates; paused geometry must be explicitly rebuilt and checked before export. Existing features keep their saved update setting.
- The Part Design toolbar is an intentional integration. This project has not been submitted to or approved by the official Addon Manager index.
