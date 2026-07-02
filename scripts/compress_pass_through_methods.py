#!/usr/bin/env python3
"""Compress pass-through interface/service methods in ontology JSON."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


PASS_TYPES = {"implemented_by", "calls_service", "calls_handler", "calls_helper", "calls"}
STRUCTURAL_TYPES = {"declares"}


def is_method_node(node: dict) -> bool:
    return node.get("type") == "ServiceMethod"


def compress(path: Path, out: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in data.get("nodes", [])}
    edges = data.get("edges", [])
    remove = set()
    working_edges = list(edges)

    changed = True
    while changed:
        changed = False
        for node_id, node in list(nodes.items()):
            if node_id in remove or not is_method_node(node):
                continue
            non_struct_in = [e for e in working_edges if e["target"] == node_id and e["source"] not in remove and e["type"] not in STRUCTURAL_TYPES]
            non_struct_out = [e for e in working_edges if e["source"] == node_id and e["target"] not in remove and e["type"] not in STRUCTURAL_TYPES]
            if len(non_struct_in) != 1 or len(non_struct_out) != 1:
                continue
            in_edge = non_struct_in[0]
            out_edge = non_struct_out[0]
            if out_edge["type"] not in PASS_TYPES:
                continue
            if in_edge["source"] == out_edge["target"]:
                continue
            compressed_chain = []
            compressed_chain.extend(in_edge.get("meta", {}).get("compressedViaChain", []))
            if in_edge.get("meta", {}).get("compressedVia"):
                compressed_chain.append(
                    {
                        "id": in_edge["meta"]["compressedVia"],
                        "label": in_edge["meta"].get("compressedViaLabel"),
                    }
                )
            compressed_chain.append({"id": node_id, "label": node.get("label")})
            compressed_chain.extend(out_edge.get("meta", {}).get("compressedViaChain", []))
            if out_edge.get("meta", {}).get("compressedVia"):
                compressed_chain.append(
                    {
                        "id": out_edge["meta"]["compressedVia"],
                        "label": out_edge["meta"].get("compressedViaLabel"),
                    }
                )
            working_edges.append(
                {
                    "source": in_edge["source"],
                    "target": out_edge["target"],
                    "type": out_edge["type"] if out_edge["type"] != "implemented_by" else "calls",
                    "meta": {
                        "compressedVia": node_id,
                        "compressedViaLabel": node.get("label"),
                        "compressedViaChain": dedupe_chain(compressed_chain),
                        "incomingType": in_edge["type"],
                        "outgoingType": out_edge["type"],
                    },
                }
            )
            remove.add(node_id)
            changed = True

    new_edges = []
    for edge in working_edges:
        if edge["source"] in remove or edge["target"] in remove:
            continue
        new_edges.append(edge)

    data["nodes"] = [node for node in data.get("nodes", []) if node["id"] not in remove]
    data["edges"] = dedupe_edges(new_edges)

    for chain in data.get("apiChains", []):
        chain["nodeIds"] = sorted(node_id for node_id in chain.get("nodeIds", []) if node_id not in remove)
        chain["edgeCount"] = len([
            e for e in data["edges"]
            if e["source"] in chain["nodeIds"] and e["target"] in chain["nodeIds"]
        ])

    summary = data.setdefault("summary", {})
    summary["nodeCount"] = len(data["nodes"])
    summary["edgeCount"] = len(data["edges"])
    summary["compressedPassThroughMethodCount"] = len(remove)

    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"removed": len(remove), "summary": summary}


def dedupe_edges(edges: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for edge in edges:
        key = (
            edge.get("source"),
            edge.get("type"),
            edge.get("target"),
            json.dumps(edge.get("meta", {}), ensure_ascii=False, sort_keys=True),
        )
        if key not in seen:
            seen.add(key)
            out.append(edge)
    return out


def dedupe_chain(chain: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for item in chain:
        item_id = item.get("id")
        if item_id in seen:
            continue
        seen.add(item_id)
        out.append(item)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ontology", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    result = compress(Path(args.ontology), Path(args.out))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
