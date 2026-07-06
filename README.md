# Ontology View

A lightweight browser-based graph viewer for Java implementation ontology JSON files.

It can visualize:

- API, controller, service, handler, helper, DAO, entity, DTO, middleware, Redis, local cache, and DM nodes
- Directed relationships with arrowheads
- Relationship type labels on edges
- Node labels on the graph
- API-level ordered flows
- Focused relationship tracing from a selected node
- Method/API input and output contracts when present in the ontology JSON

## V2 Direction

The viewer is evolving toward a multi-service ontology explorer. The intended merged ontology model keeps one JSON artifact for display and reasoning, while preserving service boundaries inside that JSON.

Planned viewer capabilities:

- Filter graph by `service` and shared component.
- Show service validation status: `approved`, `warning`, or `rejected`.
- Display validation findings for missing or low-confidence ontology facts.
- Distinguish service-internal calls from cross-service calls.
- Toggle infrastructure layers such as DB tables, SQL, Redis, Redis keys, and local caches.
- Keep flow step numbers scoped to a single service.
- Use `crossServiceLinks` to navigate from one service flow to another service/API.

## Open The Viewer

Open `index.html` in a browser, or serve the directory with any static file server.

```powershell
python -m http.server 8765
```

Then open:

```text
http://127.0.0.1:8765/
```

You can drag an ontology JSON file into the page or use the file picker.

## Scripts

The `scripts/` directory contains optional ontology post-processing tools:

- `generate_full_ontology.py` - generate a full implementation ontology from Java source
- `enrich_ontology_with_docs.py` - enrich API nodes with docs descriptions
- `fix_ontology_constant_types.py` - fix Redis/local-cache/TTL/business constant classification
- `compress_pass_through_methods.py` - remove pure pass-through service methods while preserving evidence
- `add_flows_to_ontology.py` - add source-ordered API flows
- `merge_order_commit_into_meta_ontology.py` - example merger for combining related service ontologies
- `enrich_method_contracts.py` - add method/API input and output contracts

## Example Pipeline

```powershell
python scripts\generate_full_ontology.py D:\path\to\project --out full-implementation-ontology.json
python scripts\enrich_ontology_with_docs.py --ontology full-implementation-ontology.json --docs D:\path\to\project\docs --out full-implementation-ontology.json
python scripts\add_flows_to_ontology.py D:\path\to\project full-implementation-ontology.json
python scripts\enrich_method_contracts.py --ontology full-implementation-ontology.json --root D:\path\to\project --out full-implementation-ontology.json
```

## Notes

The viewer is static and has no backend dependency. Large ontology files may take a few seconds to lay out in the browser.

## License

MIT
