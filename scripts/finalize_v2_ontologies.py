#!/usr/bin/env python3
"""Finalize service ontologies as V2 artifacts and create a merged ontology."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


DEFAULT_SERVICES = [
    {
        "name": "delivery-meta",
        "id": "service:delivery-meta",
        "role": "provider",
        "root": "D:/DEV/D3/D3_SRC/delivery-meta",
        "file": "delivery-meta.full-implementation-ontology.json",
    },
    {
        "name": "delivery-order-commit-api-service",
        "id": "service:delivery-order-commit-api-service",
        "role": "consumer",
        "root": "D:/DEV/D3/D3_SRC/delivery-rebuild-order-service/delivery-order-commit-api-service",
        "file": "delivery-order-commit-api-service.full-implementation-ontology.json",
    },
]

DEFAULT_SERVICE_BY_FILE = {item["file"]: item for item in DEFAULT_SERVICES}

CROSS_SERVICE_LINKS = [
    {
        "sourceService": "delivery-order-commit-api-service",
        "source": "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateBrand",
        "targetService": "delivery-meta",
        "target": "api:GET /meta/data/brand/info/brand/all-conf",
        "protocol": "HTTP",
        "client": "MasterDataManager#queryAllBrandInfo",
        "confidence": "documented",
        "description": "Validate brand by reading all brand configs through common master-data client. Public component cache/Redis/HTTP internals should be expanded when shared component source is included.",
        "evidence": {
            "file": "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java",
            "line": 105,
        },
    },
    {
        "sourceService": "delivery-order-commit-api-service",
        "source": "com.yumc.d3.order.commit.core.modules.ocs.handler.OcsCommitOrderHandler#validateBusiness",
        "targetService": "delivery-meta",
        "target": "api:GET /meta/data/shop/info/by-store-code",
        "protocol": "HTTP",
        "client": "MasterDataManager#queryShopInfoByStoreCode",
        "confidence": "source",
        "description": "Query shop base data by store code during order business validation.",
        "evidence": {
            "file": "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java",
            "line": 136,
        },
    },
    {
        "sourceService": "delivery-order-commit-api-service",
        "source": "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateStoreBrand",
        "targetService": "delivery-meta",
        "target": "api:POST /meta/system-config/switch/query",
        "protocol": "HTTP",
        "client": "LocSwitchCacheHelper#queryMetaSwitchState",
        "confidence": "source",
        "description": "Query business switch for store-brand consistency validation.",
        "evidence": {
            "file": "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java",
            "line": 189,
        },
    },
    {
        "sourceService": "delivery-order-commit-api-service",
        "source": "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateStoreBrand",
        "targetService": "delivery-meta",
        "target": "api:GET /meta/data/brand/info/by-brand-id",
        "protocol": "HTTP",
        "client": "MasterDataManager#queryBrandInfoById",
        "confidence": "source",
        "description": "Query brand by shop brandId when the request brand differs from shop brand.",
        "evidence": {
            "file": "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java",
            "line": 194,
        },
    },
]


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def module_from_path(path: str) -> str | None:
    if not path:
        return None
    parts = path.replace("\\", "/").split("/")
    return parts[0] if parts else None


def incomplete_frontier_findings(data: dict) -> list[dict]:
    findings = []
    for flow in data.get("flows", []):
        for frontier in flow.get("incompleteFlowFrontiers", []):
            findings.append(
                {
                    "severity": "medium",
                    "type": "incomplete_flow_frontier",
                    "message": "Flow reaches a callable node without parsed body or implementation bridge.",
                    "api": flow.get("api"),
                    **frontier,
                }
            )
    return findings


def unresolved_external_findings(data: dict) -> list[dict]:
    findings = []
    for node in data.get("nodes", []):
        meta = node.get("meta", {})
        if meta.get("resolution") != "pending_merge":
            continue
        findings.append(
            {
                "severity": "medium",
                "type": "pending_external_component_merge",
                "message": "Imported component method is outside this generation root and should be resolved by merging the component ontology.",
                "node": node.get("id"),
                "label": node.get("label"),
                "classFqn": meta.get("classFqn") or meta.get("fqn"),
            }
        )
    return findings


def service_validation(service: dict, data: dict) -> dict:
    summary = data.get("summary", {})
    api_count = max(1, summary.get("apiCount", 0))
    method_count = max(1, len([n for n in data.get("nodes", []) if n.get("type", "").endswith("Method") or n.get("type") == "Method"]))
    metrics = {
        "nodeCoverage": 1.0 if summary.get("nodeCount", 0) else 0.0,
        "edgeCoverage": 1.0 if summary.get("edgeCount", 0) else 0.0,
        "flowCoverage": min(1.0, summary.get("flowCount", 0) / api_count),
        "contractCoverage": min(1.0, summary.get("methodContractsEnriched", 0) / method_count),
        "docCoverage": min(1.0, summary.get("apiBusinessDescriptionsMatched", 0) / api_count),
    }
    score = (
        metrics["nodeCoverage"] * 0.30
        + metrics["edgeCoverage"] * 0.30
        + metrics["flowCoverage"] * 0.20
        + metrics["contractCoverage"] * 0.10
        + metrics["docCoverage"] * 0.10
    )
    findings = incomplete_frontier_findings(data)
    findings.extend(unresolved_external_findings(data))
    if metrics["docCoverage"] < 0.95:
        findings.append(
            {
                "severity": "medium",
                "type": "doc_coverage_below_threshold",
                "message": "Some APIs do not have matched docs business descriptions.",
                "metric": metrics["docCoverage"],
            }
        )
    status = "approved" if score >= 0.95 and not any(f["severity"] == "high" for f in findings) else "warning"
    if score < 0.90:
        status = "rejected"
    return {
        "id": f"validation:{service['name']}",
        "service": service["name"],
        "status": status,
        "score": round(score, 4),
        "threshold": 0.95,
        "metrics": {key: round(value, 4) for key, value in metrics.items()},
        "findings": findings,
    }


def annotate_service(data: dict, service: dict) -> dict:
    data["schemaVersion"] = "2.0"
    data["services"] = [{k: service[k] for k in ("id", "name", "root", "role")}]
    service_node = {
        "id": service["id"],
        "type": "Service",
        "label": service["name"],
        "service": service["name"],
        "meta": {"service": service["name"], "sourceRoot": service["root"], "role": service["role"]},
    }
    validation = service_validation(service, data)
    validation_node = {
        "id": validation["id"],
        "type": "OntologyValidation",
        "label": f"{service['name']} validation",
        "service": service["name"],
        "meta": validation,
    }
    node_ids = {n["id"] for n in data.get("nodes", [])}
    if service_node["id"] not in node_ids:
        data.setdefault("nodes", []).append(service_node)
    if validation_node["id"] not in node_ids:
        data.setdefault("nodes", []).append(validation_node)
    for node in data.get("nodes", []):
        node.setdefault("service", service["name"])
        meta = node.setdefault("meta", {})
        meta.setdefault("service", service["name"])
        meta.setdefault("sourceRoot", service["root"])
        if "path" in meta:
            meta.setdefault("module", module_from_path(meta.get("path")))
    existing = {(e.get("source"), e.get("type"), e.get("target")) for e in data.get("edges", [])}
    for node in list(data.get("nodes", [])):
        if node["id"] in {service["id"], validation["id"]}:
            continue
        key = (service["id"], "contains", node["id"])
        if key not in existing:
            data.setdefault("edges", []).append({"source": service["id"], "target": node["id"], "type": "contains", "meta": {"serviceBoundary": True}})
            existing.add(key)
    if (validation["id"], "validates", service["id"]) not in existing:
        data.setdefault("edges", []).append({"source": validation["id"], "target": service["id"], "type": "validates", "meta": {}})
    data["validation"] = [validation]
    summary = data.setdefault("summary", {})
    summary["nodeCount"] = len(data.get("nodes", []))
    summary["edgeCount"] = len(data.get("edges", []))
    summary["validationStatus"] = validation["status"]
    summary["validationScore"] = validation["score"]
    return data


def edge_key(edge: dict) -> tuple:
    return (edge.get("source"), edge.get("type"), edge.get("target"), json.dumps(edge.get("meta", {}), ensure_ascii=False, sort_keys=True))


def merge(service_data: list[tuple[dict, dict]]) -> dict:
    merged = {
        "schemaVersion": "2.0",
        "projectRoot": "D:/DEV/D3/D3_SRC",
        "services": [],
        "nodes": [],
        "edges": [],
        "apiChains": [],
        "flows": [],
        "crossServiceLinks": CROSS_SERVICE_LINKS,
        "validation": [],
    }
    node_ids = set()
    node_index = {}
    edge_keys = set()
    for service, data in service_data:
        merged["services"].extend(data.get("services", []))
        merged["validation"].extend(data.get("validation", []))
        for node in data.get("nodes", []):
            if node["id"] not in node_ids:
                merged["nodes"].append(node)
                node_ids.add(node["id"])
                node_index[node["id"]] = len(merged["nodes"]) - 1
            else:
                existing = merged["nodes"][node_index[node["id"]]]
                if existing.get("meta", {}).get("resolution") == "pending_merge" and node.get("meta", {}).get("resolution") != "pending_merge":
                    merged["nodes"][node_index[node["id"]]] = node
        for edge in data.get("edges", []):
            key = edge_key(edge)
            if key not in edge_keys:
                merged["edges"].append(edge)
                edge_keys.add(key)
        merged["apiChains"].extend(data.get("apiChains", []))
        merged["flows"].extend(data.get("flows", []))
    for link in CROSS_SERVICE_LINKS:
        edge = {
            "source": link["source"],
            "target": link["target"],
            "type": "calls_external_api",
            "meta": {
                "sourceService": link["sourceService"],
                "targetService": link["targetService"],
                "protocol": link["protocol"],
                "client": link["client"],
                "confidence": link["confidence"],
                "description": link["description"],
                "evidence": link["evidence"],
            },
        }
        key = edge_key(edge)
        if key not in edge_keys:
            merged["edges"].append(edge)
            edge_keys.add(key)
    status = "approved"
    if any(v["status"] == "rejected" for v in merged["validation"]):
        status = "rejected"
    elif any(v["status"] == "warning" for v in merged["validation"]):
        status = "warning"
    scores = [v["score"] for v in merged["validation"]]
    merged["summary"] = {
        "nodeCount": len(merged["nodes"]),
        "edgeCount": len(merged["edges"]),
        "apiCount": sum(1 for n in merged["nodes"] if n.get("type") == "API"),
        "serviceCount": len(merged["services"]),
        "flowCount": len(merged["flows"]),
        "flowStepCount": sum(flow.get("stepCount", len(flow.get("steps", []))) for flow in merged["flows"]),
        "crossServiceLinkCount": len(CROSS_SERVICE_LINKS),
        "validationStatus": status,
        "validationScore": round(sum(scores) / len(scores), 4) if scores else 0,
    }
    return merged


def infer_service_from_file(path: Path) -> dict:
    known = DEFAULT_SERVICE_BY_FILE.get(path.name)
    if known:
        return dict(known)
    name = path.name.removesuffix(".full-implementation-ontology.json")
    role = "component" if "component" in name or "common" in name else "service"
    root = ""
    try:
        root = load(path).get("projectRoot", "")
    except Exception:
        root = ""
    return {
        "name": name,
        "id": f"{role}:{name}" if role == "component" else f"service:{name}",
        "role": role,
        "root": root,
        "file": path.name,
    }


def discover_services(output_dir: Path) -> list[dict]:
    paths = sorted(
        path
        for path in output_dir.glob("*.full-implementation-ontology.json")
        if not path.name.startswith("merged.")
    )
    services = [infer_service_from_file(path) for path in paths]
    order = {item["file"]: idx for idx, item in enumerate(DEFAULT_SERVICES)}
    return sorted(services, key=lambda item: (order.get(item["file"], len(order)), item["file"]))


def finalize(output_dir: Path, services: list[dict] | None = None) -> dict:
    service_data = []
    for service in services or discover_services(output_dir):
        service = {**service, "file": output_dir / service["file"]}
        if not service["file"].exists():
            continue
        data = annotate_service(load(service["file"]), service)
        dump(service["file"], data)
        service_data.append((service, data))
    merged = merge(service_data)
    dump(output_dir / "merged.full-implementation-ontology.json", merged)
    return merged["summary"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default="D:/DEV/D3/D3_SRC/ontology/V2")
    parser.add_argument(
        "--service",
        action="append",
        help="Optional service spec: name=file[,role=component][,root=path]. Defaults to discovering *.full-implementation-ontology.json.",
    )
    args = parser.parse_args()
    services = parse_service_specs(args.service) if args.service else None
    print(json.dumps(finalize(Path(args.output_dir).resolve(), services), ensure_ascii=False, indent=2))
    return 0


def parse_service_specs(specs: list[str]) -> list[dict]:
    services = []
    for spec in specs:
        head, *tail = spec.split(",")
        if "=" not in head:
            raise ValueError(f"Invalid service spec: {spec}")
        name, file_name = head.split("=", 1)
        options = {"role": "service", "root": ""}
        for item in tail:
            if "=" not in item:
                continue
            key, value = item.split("=", 1)
            options[key] = value
        role = options.get("role", "service")
        services.append(
            {
                "name": name,
                "id": f"component:{name}" if role == "component" else f"service:{name}",
                "role": role,
                "root": options.get("root", ""),
                "file": file_name,
            }
        )
    return services


if __name__ == "__main__":
    raise SystemExit(main())
