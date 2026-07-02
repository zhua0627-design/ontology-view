#!/usr/bin/env python3
"""Generate implementation-chain ontology for Java/Spring projects.

This scanner is intentionally regex-based and source-only. It is designed to
produce a useful architecture graph without compiling the project.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict, deque
from pathlib import Path


PACKAGE_RE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.M)
IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([\w.*]+)\s*;", re.M)
CLASS_RE = re.compile(r"\b(class|interface|enum|record)\s+([A-Za-z_]\w*)([^{]*)\{", re.M)
FIELD_RE = re.compile(
    r"(?:@Resource(?:\([^)]*\))?\s*)?(?:@Autowired\s*)?"
    r"(?:private|protected|public)\s+([A-Za-z_][\w<>?,\s.]*)\s+([A-Za-z_]\w*)\s*(?:=|;)",
    re.M,
)
METHOD_RE = re.compile(
    r"^\s*(?:public|protected|private)\s+(?:static\s+)?(?P<ret>[\w<>\[\], ?]+)\s+"
    r"(?P<name>[A-Za-z_]\w*)\s*\((?P<params>.*?)\)\s*(?:throws\s+[^{]+)?\{",
    re.M | re.S,
)
INTERFACE_METHOD_RE = re.compile(
    r"^\s*(?:public\s+)?(?P<ret>[\w<>\[\], ?]+)\s+"
    r"(?P<name>[A-Za-z_]\w*)\s*\((?P<params>.*?)\)\s*;",
    re.M | re.S,
)
MAPPING_RE = re.compile(r"@(RequestMapping|GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping)\b(?:\((.*?)\))?", re.S)
STRING_RE = re.compile(r'"([^"]+)"')
CALL_RE = re.compile(r"\b([A-Za-z_]\w*)\.([A-Za-z_]\w*)\s*\(")
SAME_CLASS_CALL_RE = re.compile(r"(?<![\w.])([A-Za-z_]\w*)\s*\(")
REDIS_KEY_RE = re.compile(r"\b([A-Za-z_]\w*(?:Constant)?\.[A-Z][A-Z0-9_]*(?:\.[A-Z][A-Z0-9_]*)?)\b")
TABLE_RE = re.compile(r"@TableName\s*\(\s*\"([^\"]+)\"")


TYPE_BY_SUFFIX = [
    ("Controller", "Controller"),
    ("ServiceImpl", "Service"),
    ("Service", "Service"),
    ("Handler", "Handler"),
    ("Helper", "Helper"),
    ("Dao", "DAO"),
    ("Mapper", "Mapper"),
    ("Entity", "Entity"),
    ("DTO", "DTO"),
    ("Param", "DTO"),
    ("VO", "DTO"),
    ("Req", "DTO"),
    ("Rsp", "DTO"),
    ("Convert", "Converter"),
    ("Config", "Config"),
    ("Configuration", "Config"),
    ("Properties", "Config"),
    ("Constant", "Constant"),
    ("Enum", "Constant"),
]


HTTP_METHOD = {
    "RequestMapping": "ANY",
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "DeleteMapping": "DELETE",
    "PatchMapping": "PATCH",
}


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="gb18030", errors="replace")


def clean_type(value: str) -> str:
    value = re.sub(r"<.*", "", value).strip()
    return value.rsplit(".", 1)[-1].strip()


def classify(name: str, package: str, annotations: str) -> str:
    if "RestController" in annotations or "Controller" in annotations or name.endswith("Controller"):
        return "Controller"
    for suffix, typ in TYPE_BY_SUFFIX:
        if name.endswith(suffix):
            return typ
    parts = set(package.split("."))
    if "entity" in parts:
        return "Entity"
    if "dao" in parts or "repository" in parts:
        return "DAO"
    if "mapper" in parts:
        return "Mapper"
    if "dto" in parts or "vo" in parts or "param" in parts:
        return "DTO"
    return "Class"


def paths_from_args(args: str | None) -> list[str]:
    if not args:
        return []
    values = STRING_RE.findall(args)
    return values or []


def join_paths(base: str, path: str) -> str:
    if not base:
        return path or "/"
    if not path:
        return base
    return "/" + "/".join([base.strip("/"), path.strip("/")])


def find_matching_brace(text: str, open_pos: int) -> int:
    depth = 0
    for i in range(open_pos, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(text) - 1


def parse_java(path: Path, root: Path) -> dict | None:
    text = read_text(path)
    package_m = PACKAGE_RE.search(text)
    class_m = CLASS_RE.search(text)
    if not package_m or not class_m:
        return None

    package = package_m.group(1)
    kind, name, tail = class_m.groups()
    imports = IMPORT_RE.findall(text)
    annotations_prefix = text[: class_m.start()]
    fqn = f"{package}.{name}"
    import_by_simple = {imp.rsplit(".", 1)[-1]: imp for imp in imports if not imp.endswith(".*")}
    import_by_simple[name] = fqn

    fields = {}
    for typ, field in FIELD_RE.findall(text):
        simple = clean_type(typ)
        fields[field] = {
            "type": simple,
            "fqn": import_by_simple.get(simple),
        }

    class_mappings = MAPPING_RE.findall(annotations_prefix + tail)
    base_paths = []
    for ann, raw in class_mappings:
        base_paths.extend(paths_from_args(raw))
    base = base_paths[0] if base_paths else ""

    table = None
    table_m = TABLE_RE.search(text)
    if table_m:
        table = table_m.group(1)

    methods = []
    for method_m in METHOD_RE.finditer(text):
        open_brace = text.find("{", method_m.end() - 1)
        close_brace = find_matching_brace(text, open_brace)
        body = text[open_brace + 1 : close_brace]
        ann = annotation_window(text, method_m.start())
        ret = method_m.group("ret").strip()
        method_name = method_m.group("name")
        mappings = []
        for map_ann, raw in MAPPING_RE.findall(ann):
            method_paths = paths_from_args(raw) or [""]
            for p in method_paths:
                mappings.append({"method": HTTP_METHOD.get(map_ann, "ANY"), "path": join_paths(base, p)})
        calls = CALL_RE.findall(body)
        same_calls = [m for m in SAME_CLASS_CALL_RE.findall(body) if m not in {"if", "for", "while", "switch", "return", "new", "catch", "try"}]
        redis_keys = sorted(k for k in set(REDIS_KEY_RE.findall(body)) if classify_constant_ref(k)[0])
        uses_local_cache = "CacheManager" in text or ".getCache(" in body or "cache.get(" in body or "cache.put(" in body
        methods.append(
            {
                "name": method_name,
                "id": f"{fqn}#{method_name}",
                "returnType": ret,
                "annotations": ann.strip(),
                "mappings": mappings,
                "calls": [{"receiver": r, "method": m} for r, m in calls],
                "sameClassCalls": same_calls,
                "redisKeys": redis_keys,
                "usesLocalCache": uses_local_cache,
                "line": text[: method_m.start()].count("\n") + 1,
            }
        )

    if kind == "interface":
        existing = {m["name"] for m in methods}
        for method_m in INTERFACE_METHOD_RE.finditer(text):
            method_name = method_m.group("name")
            if method_name in existing:
                continue
            ann = annotation_window(text, method_m.start())
            methods.append(
                {
                    "name": method_name,
                    "id": f"{fqn}#{method_name}",
                    "returnType": method_m.group("ret").strip(),
                    "annotations": ann.strip(),
                    "mappings": [],
                    "calls": [],
                    "sameClassCalls": [],
                    "redisKeys": [],
                    "usesLocalCache": False,
                    "line": text[: method_m.start()].count("\n") + 1,
                }
            )

    return {
        "path": str(path),
        "relativePath": str(path.relative_to(root)),
        "package": package,
        "name": name,
        "fqn": fqn,
        "kind": kind,
        "type": classify(name, package, annotations_prefix),
        "imports": imports,
        "fields": fields,
        "methods": methods,
        "table": table,
        "extendsTail": tail,
    }


def annotation_window(text: str, method_start: int) -> str:
    start = max(0, method_start - 900)
    window = text[start:method_start]
    lines = window.splitlines()
    selected = []
    for line in reversed(lines):
        stripped = line.strip()
        if not stripped:
            if selected:
                break
            continue
        if stripped.startswith("@") or stripped.startswith("*") or stripped.startswith("/*") or stripped.startswith("*/"):
            selected.append(line)
            continue
        if selected:
            break
    return "\n".join(reversed(selected))


def method_node_type(class_type: str) -> str:
    return {
        "Controller": "ControllerMethod",
        "Service": "ServiceMethod",
        "Handler": "HandlerMethod",
        "Helper": "HelperMethod",
        "DAO": "RepositoryMethod",
        "Mapper": "MapperMethod",
        "Converter": "ConverterMethod",
    }.get(class_type, "Method")


def add_node(nodes: dict, node_id: str, typ: str, label: str, meta: dict | None = None) -> None:
    if node_id not in nodes:
        nodes[node_id] = {"id": node_id, "type": typ, "label": label, "meta": meta or {}}


def add_edge(edges: list, source: str, target: str, typ: str, meta: dict | None = None) -> None:
    edges.append({"source": source, "target": target, "type": typ, "meta": meta or {}})


def build_ontology(root: Path) -> dict:
    ignored = {"target", ".git", ".idea", ".vscode", "node_modules", "build", "out"}
    java_files = [
        p
        for p in root.rglob("*.java")
        if not ignored.intersection(p.parts)
        and "src\\test" not in str(p)
        and "/src/test" not in str(p).replace("\\", "/")
    ]
    classes = [c for p in java_files if (c := parse_java(p, root))]
    by_fqn = {c["fqn"]: c for c in classes}
    by_simple = {c["name"]: c for c in classes}
    methods = {m["id"]: (c, m) for c in classes for m in c["methods"]}
    method_by_class_name = defaultdict(dict)
    for c in classes:
        for m in c["methods"]:
            method_by_class_name[c["name"]][m["name"]] = m["id"]

    nodes = {}
    edges = []
    system_id = f"system:{root.name}"
    add_node(nodes, system_id, "System", root.name, {"path": str(root)})

    for c in classes:
        add_node(nodes, c["fqn"], c["type"], c["name"], {"path": c["relativePath"], "package": c["package"]})
        add_edge(edges, system_id, c["fqn"], "contains")
        for parent_name in re.findall(r"\b(?:implements|extends)\s+([A-Z][A-Za-z0-9_]*)", c.get("extendsTail") or ""):
            parent = by_simple.get(parent_name)
            if parent:
                add_edge(edges, parent["fqn"], c["fqn"], "implemented_by")
        if c["type"] == "Entity":
            table_name = c["table"] or camel_to_snake(c["name"])
            table_id = f"dm:{table_name}"
            add_node(nodes, table_id, "DM", table_name, {"entity": c["fqn"], "source": "entity"})
            add_edge(edges, c["fqn"], table_id, "maps_to")
        for field, info in c["fields"].items():
            target = info.get("fqn")
            if target and target in by_fqn:
                add_edge(edges, c["fqn"], target, "injects", {"field": field})
        for m in c["methods"]:
            mn_type = method_node_type(c["type"])
            add_node(nodes, m["id"], mn_type, f"{c['name']}.{m['name']}", {"path": c["relativePath"], "line": m["line"], "returnType": m["returnType"]})
            add_edge(edges, c["fqn"], m["id"], "declares")
            for mapping in m["mappings"]:
                api_id = f"api:{mapping['method']} {mapping['path']}"
                add_node(nodes, api_id, "API", f"{mapping['method']} {mapping['path']}", {"method": mapping["method"], "path": mapping["path"]})
                add_edge(edges, api_id, m["id"], "implemented_by")
                add_edge(edges, c["fqn"], api_id, "exposes")
            for key in m["redisKeys"]:
                node_type, prefix, relation = classify_constant_ref(key)
                if not node_type:
                    continue
                key_id = f"{prefix}:{key}"
                add_node(nodes, key_id, node_type, key, {"constant": key, "constantKind": node_type})
                add_edge(edges, m["id"], key_id, relation)
            if m["usesLocalCache"]:
                cache_id = "cache:metaCacheManager"
                add_node(nodes, cache_id, "LocalCache", "metaCacheManager", {"kind": "Spring Cache / Caffeine"})
                add_edge(edges, m["id"], cache_id, "uses_local_cache")
            return_simple = extract_return_simple(m["returnType"])
            if return_simple in by_simple:
                add_edge(edges, m["id"], by_simple[return_simple]["fqn"], "returns")

    for c in classes:
        for parent_name in re.findall(r"\b(?:implements|extends)\s+([A-Z][A-Za-z0-9_]*)", c.get("extendsTail") or ""):
            parent = by_simple.get(parent_name)
            if not parent:
                continue
            for m in c["methods"]:
                parent_mid = method_by_class_name[parent["name"]].get(m["name"])
                if parent_mid:
                    add_edge(edges, parent_mid, m["id"], "implemented_by")

    for c in classes:
        for m in c["methods"]:
            src = m["id"]
            for call in m["calls"]:
                receiver = call["receiver"]
                method_name = call["method"]
                if receiver in c["fields"]:
                    target_fqn = c["fields"][receiver].get("fqn")
                    target_class = by_fqn.get(target_fqn) if target_fqn else by_simple.get(c["fields"][receiver]["type"])
                    if target_class:
                        target_mid = method_by_class_name[target_class["name"]].get(method_name)
                        if target_mid:
                            add_edge(edges, src, target_mid, edge_for_target(target_class["type"]))
                        else:
                            add_edge(edges, src, target_class["fqn"], "uses_component", {"field": receiver, "method": method_name})
                    else:
                        add_infra_call(nodes, edges, src, receiver, method_name)
                elif receiver in {"redisManager"}:
                    add_node(nodes, "middleware:Redis", "Middleware", "Redis", {"client": "IRedisManager"})
                    add_edge(edges, src, "middleware:Redis", "uses_middleware", {"operation": method_name})
                elif receiver in {"cache", "metaCacheManager"}:
                    add_node(nodes, "cache:metaCacheManager", "LocalCache", "metaCacheManager", {"kind": "Spring Cache / Caffeine"})
                    add_edge(edges, src, "cache:metaCacheManager", "uses_local_cache", {"operation": method_name})
                else:
                    target_class = by_simple.get(receiver[0].upper() + receiver[1:])
                    if target_class:
                        target_mid = method_by_class_name[target_class["name"]].get(method_name)
                        if target_mid:
                            add_edge(edges, src, target_mid, edge_for_target(target_class["type"]))
            for same in m["sameClassCalls"]:
                target_mid = method_by_class_name[c["name"]].get(same)
                if target_mid and target_mid != src:
                    add_edge(edges, src, target_mid, "calls")

    add_repository_dm_edges(classes, nodes, edges, by_simple)
    deduped_edges = dedupe_edges(edges)
    api_chains = build_api_chains(nodes, deduped_edges)
    return {
        "schema": "full-implementation-ontology/v1",
        "projectRoot": str(root),
        "summary": {
            "nodeCount": len(nodes),
            "edgeCount": len(deduped_edges),
            "apiCount": sum(1 for n in nodes.values() if n["type"] == "API"),
            "dmCount": sum(1 for n in nodes.values() if n["type"] == "DM"),
            "redisKeyCount": sum(1 for n in nodes.values() if n["type"] == "RedisKey"),
        },
        "nodes": sorted(nodes.values(), key=lambda n: (n["type"], n["id"])),
        "edges": deduped_edges,
        "apiChains": api_chains,
    }


def extract_return_simple(ret: str) -> str:
    tokens = re.findall(r"[A-Za-z_]\w*", ret)
    for token in reversed(tokens):
        if token not in {"List", "Map", "ResultDTO", "String", "Integer", "Long", "Void", "Object"}:
            return token
    return tokens[-1] if tokens else ""


def classify_constant_ref(value: str) -> tuple[str | None, str | None, str | None]:
    if ".INSTANCE" in value:
        return None, None, None
    if value.startswith("Meta."):
        return "LocalCache", "cache", "uses_local_cache"
    if "EXPIRE" in value or value.endswith("WAIT_MILL_86401") or value.endswith("REDIS_LOC_SWITCH_EXPIRE"):
        return "TTL", "ttl", "uses_ttl"
    if value.startswith("RedisKeyConstant."):
        return "RedisKey", "redis", "uses_redis_key"
    if value == "RedisConstant.LOC_IDC_MAP":
        return "RedisKey", "redis", "uses_redis_key"
    if value.startswith("MetaRedisKeyConstant.") and any(
        token in value for token in ["REDIS_PREFIX", "LOC_MERCHANT_STATIC", "KEY_EXTERNAL_ID"]
    ):
        return "RedisKey", "redis", "uses_redis_key"
    if any(value.startswith(prefix) for prefix in [
        "SysConfigConstant.",
        "SysConfigScopeConstant.",
        "LocSwitchScopeConstant.",
        "BrandInfoConstant.",
        "ConfigKey.",
        "ConfigValue.",
        "Status.",
        "IsSwitch.",
        "MetaErrorCode.",
        "ObjectName.",
        "OrderStatus.",
        "OriginContent.",
        "NsfEvn.",
    ]):
        return "BusinessConstant", "constant", "uses_constant"
    return None, None, None


def edge_for_target(class_type: str) -> str:
    return {
        "Service": "calls_service",
        "Handler": "calls_handler",
        "Helper": "calls_helper",
        "DAO": "queries_repository",
        "Mapper": "queries_mapper",
        "Converter": "converts",
    }.get(class_type, "calls")


def add_infra_call(nodes: dict, edges: list, src: str, receiver: str, method: str) -> None:
    if "redis" in receiver.lower():
        add_node(nodes, "middleware:Redis", "Middleware", "Redis", {"client": receiver})
        add_edge(edges, src, "middleware:Redis", "uses_middleware", {"operation": method})


def add_repository_dm_edges(classes: list[dict], nodes: dict, edges: list, by_simple: dict[str, dict]) -> None:
    for c in classes:
        if c["type"] not in {"DAO", "Mapper"}:
            continue
        tail = c.get("extendsTail") or ""
        names = re.findall(r"\b([A-Z][A-Za-z0-9_]*)\b", tail)
        for name in names:
            target = by_simple.get(name)
            if target and target["type"] == "Entity":
                add_edge(edges, c["fqn"], target["fqn"], "uses_entity")
                table_name = target["table"] or camel_to_snake(target["name"])
                table_id = f"dm:{table_name}"
                add_node(nodes, table_id, "DM", table_name, {"entity": target["fqn"], "source": "entity"})
                add_edge(edges, c["fqn"], table_id, "accesses_dm")
                for m in c["methods"]:
                    add_edge(edges, m["id"], table_id, "accesses_dm")


def camel_to_snake(name: str) -> str:
    s1 = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub("([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


def dedupe_edges(edges: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for e in edges:
        key = (e["source"], e["target"], e["type"], json.dumps(e.get("meta", {}), ensure_ascii=False, sort_keys=True))
        if key not in seen:
            seen.add(key)
            out.append(e)
    return sorted(out, key=lambda e: (e["source"], e["type"], e["target"]))


def build_api_chains(nodes: dict, edges: list[dict]) -> list[dict]:
    node_by_id = nodes
    adjacency = defaultdict(list)
    allowed = {
        "implemented_by",
        "calls_service",
        "calls_handler",
        "calls_helper",
        "queries_repository",
        "queries_mapper",
        "calls",
        "uses_middleware",
        "uses_redis_key",
        "uses_local_cache",
        "uses_component",
        "returns",
        "converts",
        "accesses_dm",
        "uses_entity",
        "maps_to",
    }
    for e in edges:
        if e["type"] in allowed:
            adjacency[e["source"]].append(e)
    chains = []
    for api in [n for n in node_by_id.values() if n["type"] == "API"]:
        visited = {api["id"]}
        q = deque([(api["id"], 0)])
        chain_edges = []
        chain_nodes = {api["id"]}
        while q:
            cur, depth = q.popleft()
            if depth >= 8:
                continue
            for e in adjacency.get(cur, []):
                chain_edges.append(e)
                chain_nodes.add(e["target"])
                if e["target"] not in visited:
                    visited.add(e["target"])
                    q.append((e["target"], depth + 1))
        chains.append(
            {
                "api": api["id"],
                "label": api["label"],
                "nodeIds": sorted(chain_nodes),
                "edgeCount": len(chain_edges),
                "dm": sorted(n for n in chain_nodes if node_by_id.get(n, {}).get("type") == "DM"),
                "middleware": sorted(
                    n
                    for n in chain_nodes
                    if node_by_id.get(n, {}).get("type")
                    in {"Middleware", "RedisKey", "LocalCache", "TTL", "BusinessConstant"}
                ),
            }
        )
    return sorted(chains, key=lambda c: c["label"])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("project_root")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    root = Path(args.project_root).resolve()
    data = build_ontology(root)
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(out)
    print(json.dumps(data["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
