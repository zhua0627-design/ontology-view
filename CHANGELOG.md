# Changelog

## v0.2.2 - DB Traceability Fix

### Fixed

- Synced ontology generation scripts with the skill package so API traces can reach Mapper SQL and database table nodes.
- Added support for MyBatis-Plus inherited DAO calls, package-visible `@Resource` fields, and local-variable handler calls.
- Fixed parser boundaries around abstract methods to keep downstream concrete methods discoverable.

## v0.2.1 - V2 Flow Generation Support

### Added

- Added `scripts/finalize_v2_ontologies.py` for service annotation, validation, and merged V2 ontology generation.
- Added `incompleteFlowFrontiers` support in generated flows.

### Fixed

- Fixed API flow expansion through service interfaces by following `implemented_by` edges into concrete implementation methods.
- Prevented flows like `OcsOrderService#createOrder` from stopping before `OcsOrderServiceImpl#createOrder`.

## v0.2.0 - Multi-Service Ontology Viewer Plan

### Added

- Documented the v2 viewer direction for merged multi-service ontology JSON files.
- Defined planned service-aware graph controls:
  - Service and shared component filters.
  - Cross-service edge visibility.
  - Infrastructure layer toggles for DB, SQL, Redis, Redis keys, and local caches.
- Defined planned validation display:
  - Service-level `approved`, `warning`, and `rejected` status.
  - Validation finding list for missing or low-confidence ontology facts.
- Documented that flow step numbers remain scoped to a single service.
- Documented use of `crossServiceLinks` for navigating across service boundaries.

### Existing Capabilities

- Static browser-based ontology JSON loading.
- Graph nodes and labels.
- Directed edge arrows and relationship labels.
- Node details with business descriptions, method signatures, inputs, and outputs.
- API flow overlay on the graph.
- Right-click relation focus and trace controls.

### Planned

- Add a service filter panel in the left sidebar.
- Add validation badges beside service filters.
- Add visual distinction for cross-service calls.
- Add DB/Redis/SQL layer controls.
- Add validation report rendering.
