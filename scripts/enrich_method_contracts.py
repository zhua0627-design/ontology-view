#!/usr/bin/env python3
"""Enrich ontology nodes with method input/output contracts from Java source."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import generate_full_ontology as base


PARAM_ANNOTATION_RE = re.compile(r"@([A-Za-z_]\w*)(?:\s*\((.*?)\))?")
ANNOTATION_VALUE_RE = re.compile(r'"([^"]+)"')
GENERIC_TYPES = {"List", "Map", "Set", "Collection", "ResultDTO", "OcsResultDTO", "ResponseEntity", "Optional"}


def split_top_level(value: str, delimiter: str = ",") -> list[str]:
    parts = []
    current = []
    angle = paren = brace = bracket = 0
    in_string = False
    escape = False
    for ch in value:
        if in_string:
            current.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            current.append(ch)
            continue
        if ch == "<":
            angle += 1
        elif ch == ">":
            angle = max(0, angle - 1)
        elif ch == "(":
            paren += 1
        elif ch == ")":
            paren = max(0, paren - 1)
        elif ch == "{":
            brace += 1
        elif ch == "}":
            brace = max(0, brace - 1)
        elif ch == "[":
            bracket += 1
        elif ch == "]":
            bracket = max(0, bracket - 1)
        if ch == delimiter and not any([angle, paren, brace, bracket]):
            item = "".join(current).strip()
            if item:
                parts.append(item)
            current = []
        else:
            current.append(ch)
    item = "".join(current).strip()
    if item:
        parts.append(item)
    return parts


def clean_type(value: str) -> str:
    value = re.sub(r"\b(final|volatile|transient)\b", "", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def parse_param(raw: str) -> dict | None:
    raw = raw.strip()
    if not raw:
        return None
    annotations = []
    while raw.startswith("@"):
        match = PARAM_ANNOTATION_RE.match(raw)
        if not match:
            break
        ann_name, ann_args = match.groups()
        values = ANNOTATION_VALUE_RE.findall(ann_args or "")
        annotations.append({"name": ann_name, "value": values[0] if values else None, "raw": match.group(0)})
        raw = raw[match.end():].strip()
    tokens = raw.rsplit(" ", 1)
    if len(tokens) != 2:
        return None
    typ, name = tokens
    name = name.replace("...", "").strip()
    typ = clean_type(typ.replace("...", "[]"))
    return {
        "name": name,
        "type": typ,
        "simpleType": simple_type(typ),
        "annotations": annotations,
        "source": classify_param_source(annotations),
    }


def classify_param_source(annotations: list[dict]) -> str:
    names = {item["name"] for item in annotations}
    if "RequestBody" in names:
        return "body"
    if "PathVariable" in names:
        return "path"
    if "RequestHeader" in names:
        return "header"
    if "CookieValue" in names:
        return "cookie"
    if "RequestParam" in names:
        return "query"
    if "Valid" in names or "Validated" in names:
        return "validated"
    return "java"


def simple_type(typ: str) -> str:
    tokens = re.findall(r"[A-Za-z_]\w*", typ)
    for token in reversed(tokens):
        if token not in GENERIC_TYPES and token not in {"String", "Integer", "Long", "Boolean", "Object", "Void"}:
            return token
    return tokens[-1] if tokens else typ


def type_refs(typ: str) -> list[str]:
    refs = []
    for token in re.findall(r"[A-Z][A-Za-z0-9_]*", typ):
        if token not in GENERIC_TYPES and token not in {"String", "Integer", "Long", "Boolean", "Double", "Float", "Object", "Void"}:
            if token not in refs:
                refs.append(token)
    return refs


def parse_methods(root: Path) -> dict[str, dict]:
    contracts: dict[str, dict] = {}
    for path in root.rglob("*.java"):
        parsed = base.parse_java(path, root)
        if not parsed:
            continue
        text = base.read_text(path)
        for method_m in base.METHOD_RE.finditer(text):
            method_id = f"{parsed['fqn']}#{method_m.group('name')}"
            params = [item for item in (parse_param(raw) for raw in split_top_level(method_m.group("params"))) if item]
            contracts[method_id] = build_contract(method_id, method_m.group("ret").strip(), params, path, root, text, method_m.start())
        if parsed.get("kind") == "interface":
            existing = set(contracts)
            for method_m in base.INTERFACE_METHOD_RE.finditer(text):
                method_id = f"{parsed['fqn']}#{method_m.group('name')}"
                if method_id in existing:
                    continue
                params = [item for item in (parse_param(raw) for raw in split_top_level(method_m.group("params"))) if item]
                contracts[method_id] = build_contract(method_id, method_m.group("ret").strip(), params, path, root, text, method_m.start())
    return contracts


def build_contract(method_id: str, return_type: str, params: list[dict], path: Path, root: Path, text: str, start: int) -> dict:
    return {
        "id": method_id,
        "parameters": params,
        "input": params,
        "returnType": return_type,
        "output": {
            "type": return_type,
            "simpleType": simple_type(return_type),
            "typeRefs": type_refs(return_type),
        },
        "signature": f"{return_type} {method_id.rsplit('#', 1)[-1]}({', '.join(p['type'] + ' ' + p['name'] for p in params)})",
        "contractEvidence": {
            "file": str(path.relative_to(root)),
            "line": text[:start].count("\n") + 1,
        },
    }


def enrich(ontology_path: Path, roots: list[Path], out_path: Path) -> dict:
    data = json.loads(ontology_path.read_text(encoding="utf-8"))
    contracts = {}
    for root in roots:
        contracts.update(parse_methods(root))

    nodes_by_id = {node["id"]: node for node in data.get("nodes", [])}
    method_updates = 0
    for node in data.get("nodes", []):
        contract = contracts.get(node["id"])
        if not contract:
            continue
        meta = node.setdefault("meta", {})
        meta["parameters"] = contract["parameters"]
        meta["input"] = contract["input"]
        meta["returnType"] = contract["returnType"]
        meta["output"] = contract["output"]
        meta["signature"] = contract["signature"]
        meta["contractEvidence"] = contract["contractEvidence"]
        method_updates += 1

    api_updates = 0
    for edge in data.get("edges", []):
        if edge.get("type") != "implemented_by":
            continue
        api = nodes_by_id.get(edge.get("source"))
        method = nodes_by_id.get(edge.get("target"))
        if not api or api.get("type") != "API" or not method:
            continue
        method_meta = method.get("meta", {})
        api_meta = api.setdefault("meta", {})
        api_meta["request"] = {
            "parameters": method_meta.get("parameters", []),
            "body": [p for p in method_meta.get("parameters", []) if p.get("source") == "body"],
            "query": [p for p in method_meta.get("parameters", []) if p.get("source") == "query"],
            "path": [p for p in method_meta.get("parameters", []) if p.get("source") == "path"],
            "header": [p for p in method_meta.get("parameters", []) if p.get("source") == "header"],
        }
        api_meta["response"] = method_meta.get("output", {})
        api_meta["signature"] = method_meta.get("signature")
        api_updates += 1

    edge_updates = add_contract_edges(data, nodes_by_id)
    summary = data.setdefault("summary", {})
    summary["methodContractsEnriched"] = method_updates
    summary["apiContractsEnriched"] = api_updates
    summary["contractDataEdgesAdded"] = edge_updates
    summary["edgeCount"] = len(data.get("edges", []))

    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def add_contract_edges(data: dict, nodes_by_id: dict[str, dict]) -> int:
    by_simple = {}
    for node in data.get("nodes", []):
        simple = node["id"].split("#", 1)[0].rsplit(".", 1)[-1]
        by_simple.setdefault(simple, node["id"])
    seen = {
        (
            edge.get("source"),
            edge.get("type"),
            edge.get("target"),
            json.dumps(edge.get("meta", {}), ensure_ascii=False, sort_keys=True),
        )
        for edge in data.get("edges", [])
    }
    added = 0
    for node in data.get("nodes", []):
        meta = node.get("meta", {})
        if not (node.get("type", "").endswith("Method") or node.get("type") == "Method"):
            continue
        for param in meta.get("parameters", []):
            target = by_simple.get(param.get("simpleType"))
            if target:
                edge = {"source": node["id"], "target": target, "type": "accepts", "meta": {"param": param["name"]}}
                key = (edge["source"], edge["type"], edge["target"], json.dumps(edge["meta"], ensure_ascii=False, sort_keys=True))
                if key not in seen:
                    seen.add(key)
                    data.setdefault("edges", []).append(edge)
                    added += 1
        for ref in meta.get("output", {}).get("typeRefs", []):
            target = by_simple.get(ref)
            if target:
                edge = {"source": node["id"], "target": target, "type": "returns", "meta": {"fromContract": True}}
                key = (edge["source"], edge["type"], edge["target"], json.dumps(edge["meta"], ensure_ascii=False, sort_keys=True))
                if key not in seen:
                    seen.add(key)
                    data.setdefault("edges", []).append(edge)
                    added += 1
    return added


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ontology", required=True)
    parser.add_argument("--root", action="append", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    summary = enrich(Path(args.ontology), [Path(root).resolve() for root in args.root], Path(args.out))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
