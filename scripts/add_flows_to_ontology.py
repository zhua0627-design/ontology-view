#!/usr/bin/env python3
"""Add source-ordered API flows to a generated Java ontology JSON."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

import generate_full_ontology as base


METHOD_EDGE_TYPES = {
    "implemented_by",
    "calls_service",
    "calls_handler",
    "calls_helper",
    "queries_repository",
    "queries_mapper",
    "calls",
    "converts",
}

STEP_EDGE_TYPES = METHOD_EDGE_TYPES | {
    "uses_middleware",
    "uses_redis_key",
    "reads_redis_key",
    "writes_redis_key",
    "uses_local_cache",
    "uses_component",
    "uses_ttl",
    "uses_constant",
    "returns",
    "accesses_dm",
    "accesses_table",
    "executes_sql",
    "queries_table",
    "updates_table",
    "uses_entity",
    "maps_to",
}

SKIP_RECURSE_TYPES = {
    "returns",
    "accesses_dm",
    "accesses_table",
    "executes_sql",
    "queries_table",
    "updates_table",
    "uses_entity",
    "maps_to",
    "uses_middleware",
    "uses_redis_key",
    "reads_redis_key",
    "writes_redis_key",
    "uses_local_cache",
    "uses_component",
    "uses_ttl",
    "uses_constant",
}

CONTROL_WORDS = {"if", "for", "while", "switch", "return", "new", "catch", "try", "throw", "else"}


def read_text(path: Path) -> str:
    return base.read_text(path)


def line_at(text: str, pos: int, start_line: int) -> int:
    return start_line + text[: max(0, pos)].count("\n")


def normalize_space(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def parse_source_methods(root: Path) -> dict[str, dict]:
    methods = {}
    ignored = {"target", ".git", ".idea", ".vscode", "node_modules", "build", "out", "old"}
    for path in root.rglob("*.java"):
        normalized = str(path).replace("\\", "/")
        if ignored.intersection(path.parts) or "/src/test/" in normalized:
            continue
        parsed = base.parse_java(path, root)
        if not parsed:
            continue
        text = read_text(path)
        for method_m in base.METHOD_RE.finditer(text):
            name = method_m.group("name")
            open_brace = text.find("{", method_m.end() - 1)
            if open_brace < 0:
                continue
            close_brace = base.find_matching_brace(text, open_brace)
            body = text[open_brace + 1 : close_brace]
            method_id = f"{parsed['fqn']}#{name}"
            methods[method_id] = {
                "id": method_id,
                "name": name,
                "classFqn": parsed["fqn"],
                "className": parsed["name"],
                "classType": parsed["type"],
                "path": str(path),
                "relativePath": str(path.relative_to(root)),
                "body": body,
                "line": text[: method_m.start()].count("\n") + 1,
                "bodyLine": text[: open_brace + 1].count("\n") + 1,
                "fields": parsed.get("fields", {}),
            }
    return methods


def method_name(node_id: str) -> str:
    return node_id.rsplit("#", 1)[-1] if "#" in node_id else ""


def simple_class_name(node_id: str) -> str:
    class_id = node_id.split("#", 1)[0]
    return class_id.rsplit(".", 1)[-1]


def receiver_field_for(source: dict, target_id: str) -> str | None:
    target_class = simple_class_name(target_id)
    target_fqn = target_id.split("#", 1)[0]
    for field, meta in source.get("fields", {}).items():
        if meta.get("type") == target_class or meta.get("fqn") == target_fqn:
            return field
    return None


def find_matching_paren(text: str, open_pos: int) -> int:
    depth = 0
    for i in range(open_pos, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return i
    return -1


def active_condition(body: str, pos: int) -> str | None:
    conditions = []
    for match in re.finditer(r"\bif\s*\(", body[: max(0, pos)]):
        open_pos = body.find("(", match.start())
        close_pos = find_matching_paren(body, open_pos)
        if close_pos < 0:
            continue
        brace_pos = body.find("{", close_pos)
        if brace_pos < 0:
            continue
        end_pos = base.find_matching_brace(body, brace_pos)
        if brace_pos < pos < end_pos:
            conditions.append(normalize_space(body[open_pos + 1 : close_pos]))
    return conditions[-1] if conditions else None


def target_position(source: dict, edge: dict) -> tuple[int, int, str | None]:
    body = source.get("body", "")
    target = edge["target"]
    edge_type = edge["type"]
    positions: list[int] = []

    if "#" in target:
        called = re.escape(method_name(target))
        receiver = receiver_field_for(source, target)
        patterns = []
        if receiver:
            patterns.append(rf"\b{re.escape(receiver)}\s*\.\s*{called}\s*\(")
        patterns.append(rf"(?<![\w.]){called}\s*\(")
        patterns.append(rf"\b[A-Za-z_]\w*\s*\.\s*{called}\s*\(")
        for pattern in patterns:
            positions.extend(m.start() for m in re.finditer(pattern, body))

    elif target.startswith("redis:"):
        const = target.split(":", 1)[1]
        simple = const.rsplit(".", 1)[-1]
        positions.extend(m.start() for m in re.finditer(rf"\b{re.escape(simple)}\b", body))
        positions.extend(m.start() for m in re.finditer(r"\b(redis|Redis|redisson|RedisTemplate)\w*\b", body))

    elif target.startswith("cache:"):
        cache_name = target.split(":", 1)[1]
        simple = cache_name.rsplit(".", 1)[-1]
        positions.extend(m.start() for m in re.finditer(rf"\b{re.escape(simple)}\b", body))
        positions.extend(m.start() for m in re.finditer(r"\b(cache|Cache|cacheManager|metaCacheManager)\w*\b", body))

    elif target.startswith("dm:"):
        positions.extend(m.start() for m in re.finditer(r"\b(query|select|insert|update|delete|save|list|get)\w*\s*\(", body))

    elif edge_type == "returns":
        positions.extend(m.start() for m in re.finditer(r"\breturn\b", body))

    else:
        label = target.rsplit(":", 1)[-1].rsplit(".", 1)[-1]
        if label:
            positions.extend(m.start() for m in re.finditer(rf"\b{re.escape(label)}\b", body))

    pos = min(positions) if positions else len(body) + 100
    return pos, line_at(body, pos, source.get("bodyLine", source.get("line", 1))), active_condition(body, pos)


def action_for(edge: dict, target_node: dict | None) -> str:
    edge_type = edge["type"]
    target = edge["target"]
    operation = (edge.get("meta") or {}).get("operation", "")
    name = method_name(target).lower()
    label = (target_node or {}).get("label", target)

    if edge_type == "implemented_by":
        return "进入接口实现方法"
    if edge_type == "uses_local_cache":
        if operation == "put" or name.startswith(("put", "set", "save")):
            return "写入本地缓存"
        if operation == "get" or name.startswith(("get", "query", "read")):
            return "读取本地缓存"
        return "访问本地缓存"
    if edge_type in {"uses_redis_key", "reads_redis_key", "writes_redis_key", "uses_middleware"} or target.startswith("redis:"):
        if edge_type == "writes_redis_key" or name.startswith(("set", "put", "save", "build")) or operation in {"set", "put"}:
            return "写入 Redis"
        if edge_type == "reads_redis_key" or name.startswith(("get", "query", "read")) or operation in {"get"}:
            return "读取 Redis"
        return "访问 Redis"
    if edge_type in {"queries_repository", "queries_mapper", "accesses_dm", "accesses_table"}:
        return "访问数据库/表"
    if edge_type == "executes_sql":
        return "执行 SQL"
    if edge_type in {"queries_table", "updates_table"}:
        return f"{edge_type.replace('_', ' ')}"
    if edge_type == "returns":
        return f"返回 {label}"
    if edge_type == "converts":
        return "数据转换"
    if edge_type in {"uses_ttl", "uses_constant"}:
        return "使用配置/常量"
    if edge_type.startswith("calls_") or edge_type == "calls":
        return "调用下游方法"
    return edge_type


def build_flow(api: dict, edges_by_source: dict[str, list[dict]], nodes_by_id: dict[str, dict], methods: dict[str, dict]) -> dict:
    steps = []
    seen_expand: set[str] = set()
    incomplete_frontiers = []
    step_no = 1

    def add_step(**kwargs) -> None:
        nonlocal step_no
        kwargs["order"] = step_no
        step_no += 1
        steps.append(kwargs)

    def add_compressed_chain(edge: dict) -> None:
        chain = (edge.get("meta") or {}).get("compressedViaChain") or []
        for item in chain:
            add_step(
                type="compressed_pass_through",
                node=item.get("id"),
                label=item.get("label") or item.get("id"),
                action="compressed pass-through method",
                evidence={"sourceEdge": edge["source"], "targetEdge": edge["target"]},
            )

    def has_interface_bridge(method_id: str) -> bool:
        return any(e["type"] == "implemented_by" for e in edges_by_source.get(method_id, []))

    def has_expandable_edges(method_id: str) -> bool:
        return any(e["type"] in STEP_EDGE_TYPES and e["type"] not in SKIP_RECURSE_TYPES for e in edges_by_source.get(method_id, []))

    def can_expand(method_id: str) -> bool:
        return method_id in methods or has_interface_bridge(method_id) or has_expandable_edges(method_id)

    def record_incomplete_frontier(method_id: str, edge: dict, reason: str) -> None:
        if edge["type"] in SKIP_RECURSE_TYPES:
            return
        target = edge["target"]
        if can_expand(target):
            return
        incomplete_frontiers.append(
            {
                "source": method_id,
                "target": target,
                "edgeType": edge["type"],
                "reason": reason,
            }
        )

    def walk(method_id: str, depth: int = 0) -> None:
        if depth > 7 or method_id in seen_expand:
            return
        seen_expand.add(method_id)
        source = methods.get(method_id)
        if source:
            raw_edges = [e for e in edges_by_source.get(method_id, []) if e["type"] in STEP_EDGE_TYPES]
        else:
            raw_edges = [e for e in edges_by_source.get(method_id, []) if e["type"] in STEP_EDGE_TYPES]
        events = []
        for edge in raw_edges:
            if edge["type"] in {"declares", "contains", "injects"}:
                continue
            if edge["target"] == method_id:
                continue
            if source:
                pos, line, condition = target_position(source, edge)
            else:
                pos, line, condition = 0, (edge.get("meta") or {}).get("line", 1), None
            events.append((pos, edge["type"], edge["target"], line, condition, edge))
        events.sort(key=lambda item: (item[0], item[1], item[2]))

        for _, _, target, line, condition, edge in events:
            target_node = nodes_by_id.get(target)
            add_compressed_chain(edge)
            evidence = {
                "source": method_id,
                "target": target,
                "edgeType": edge["type"],
            }
            if source:
                evidence.update({"file": source["relativePath"], "line": line})
            add_step(
                type=edge["type"],
                node=target,
                label=(target_node or {}).get("label", target),
                action=action_for(edge, target_node),
                condition=condition,
                evidence=evidence,
            )
            if edge["type"] not in SKIP_RECURSE_TYPES and can_expand(target):
                walk(target, depth + 1)
            else:
                record_incomplete_frontier(method_id, edge, "target_has_no_parsed_body_or_implementation_bridge")

    add_step(
        type="api_entry",
        node=api["id"],
        label=api.get("label", api["id"]),
        action="鎺ユ敹 HTTP 璇锋眰",
        evidence={"method": api.get("meta", {}).get("method"), "path": api.get("meta", {}).get("path")},
    )

    entry_edges = [e for e in edges_by_source.get(api["id"], []) if e["type"] == "implemented_by"]
    entry_edges.sort(key=lambda e: e["target"])
    for edge in entry_edges:
        target = edge["target"]
        target_node = nodes_by_id.get(target)
        add_step(
            type=edge["type"],
            node=target,
            label=(target_node or {}).get("label", target),
            action=action_for(edge, target_node),
            evidence={"source": edge["source"], "target": target, "edgeType": edge["type"]},
        )
        if can_expand(target):
            walk(target, 1)

    return {
        "api": api["id"],
        "label": api.get("label", api["id"]),
        "stepCount": len(steps),
        "steps": steps,
        "incompleteFlowFrontiers": incomplete_frontiers,
    }


def add_flows(project_roots: list[Path], ontology_path: Path) -> dict:
    data = json.loads(ontology_path.read_text(encoding="utf-8"))
    nodes_by_id = {n["id"]: n for n in data.get("nodes", [])}
    edges_by_source: dict[str, list[dict]] = defaultdict(list)
    for edge in data.get("edges", []):
        edges_by_source[edge["source"]].append(edge)

    methods = {}
    for project_root in project_roots:
        methods.update(parse_source_methods(project_root))
    apis = sorted((n for n in data.get("nodes", []) if n.get("type") == "API"), key=lambda n: n.get("label", n["id"]))
    flows = [build_flow(api, edges_by_source, nodes_by_id, methods) for api in apis]
    data["flows"] = flows
    data.setdefault("summary", {})["flowCount"] = len(flows)
    data["summary"]["flowStepCount"] = sum(flow["stepCount"] for flow in flows)
    ontology_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data["summary"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("project_root")
    parser.add_argument("ontology_json")
    parser.add_argument("--root", action="append", default=[], help="Additional Java source root used to expand merged flows.")
    args = parser.parse_args()
    roots = [Path(args.project_root).resolve(), *[Path(root).resolve() for root in args.root]]
    summary = add_flows(roots, Path(args.ontology_json).resolve())
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
