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
    r"^\s*(?:(?:(?:@Resource(?:\([^)]*\))?|@Autowired)\s*)+(?:(?:private|protected|public)\s+)?|(?:private|protected|public)\s+)"
    r"([A-Za-z_][\w<>?,\s.]*)\s+([A-Za-z_]\w*)\s*(?:=|;)",
    re.M,
)
METHOD_RE = re.compile(
    r"^\s*(?:public|protected|private)\s+(?:static\s+)?(?P<ret>[\w<>\[\], ?]+)\s+"
    r"(?P<name>[A-Za-z_]\w*)\s*\((?P<params>[^;{}]*?)\)\s*(?:throws\s+[^;{]+)?\{",
    re.M | re.S,
)
INTERFACE_METHOD_RE = re.compile(
    r"^\s*(?:public\s+)?(?P<ret>[\w<>\[\], ?]+)\s+"
    r"(?P<name>[A-Za-z_]\w*)\s*\((?P<params>[^;{}]*?)\)\s*;",
    re.M | re.S,
)
MAPPING_RE = re.compile(r"@(RequestMapping|GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping)\b(?:\((.*?)\))?", re.S)
STRING_RE = re.compile(r'"([^"]+)"')
CALL_RE = re.compile(r"\b([A-Za-z_]\w*)\.([A-Za-z_]\w*)\s*\(")
SAME_CLASS_CALL_RE = re.compile(r"(?<![\w.])([A-Za-z_]\w*)\s*\(")
LOCAL_VAR_RE = re.compile(r"\b([A-Z][A-Za-z0-9_<>, ?.]*)\s+([a-z_]\w*)\s*=")
MYBATIS_PLUS_SERVICE_CALL_RE = re.compile(
    r"(?:(?:this|baseMapper)\s*\.\s*)?"
    r"\b(list|getById|getOne|count|save|insert|updateById|removeById|remove|page)\s*\("
)
REDIS_KEY_RE = re.compile(r"\b([A-Za-z_]\w*(?:Constant)?\.[A-Z][A-Z0-9_]*(?:\.[A-Z][A-Z0-9_]*)?)\b")
TABLE_RE = re.compile(r"@TableName\s*\(\s*\"([^\"]+)\"")
CONSTANT_DECL_RE = re.compile(
    r"^\s*(?:(?:public|private|protected)\s+)?(?:(?:static|final)\s+)*"
    r"(?P<type>String|Integer|int|Long|long|Boolean|boolean)\s+"
    r"(?P<name>[A-Z][A-Z0-9_]*)\s*=\s*(?P<value>[^;]+);",
    re.M,
)


TYPE_BY_SUFFIX = [
    ("Controller", "Controller"),
    ("ServiceImpl", "Service"),
    ("Service", "Service"),
    ("Handler", "Handler"),
    ("Helper", "Helper"),
    ("Manager", "Service"),
    ("Client", "Service"),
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
        local_var_types = {var: clean_type(typ) for typ, var in LOCAL_VAR_RE.findall(body)}
        mybatis_plus_calls = sorted(set(MYBATIS_PLUS_SERVICE_CALL_RE.findall(body)))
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
                "localVarTypes": local_var_types,
                "mybatisPlusCalls": mybatis_plus_calls,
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
            mappings = []
            for map_ann, raw in MAPPING_RE.findall(ann):
                method_paths = paths_from_args(raw) or [""]
                for p in method_paths:
                    mappings.append({"method": HTTP_METHOD.get(map_ann, "ANY"), "path": join_paths(base, p)})
            methods.append(
                {
                    "name": method_name,
                    "id": f"{fqn}#{method_name}",
                    "returnType": method_m.group("ret").strip(),
                    "annotations": ann.strip(),
                    "mappings": mappings,
                    "calls": [],
                    "sameClassCalls": [],
                    "localVarTypes": {},
                    "mybatisPlusCalls": [],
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
        "constants": parse_constants(text),
        "methods": methods,
        "table": table,
        "extendsTail": tail,
    }


def parse_constants(text: str) -> dict[str, dict]:
    constants = {}
    for match in CONSTANT_DECL_RE.finditer(text):
        raw_value = normalize_expression(match.group("value"))
        strings = STRING_RE.findall(raw_value)
        constants[match.group("name")] = {
            "name": match.group("name"),
            "javaType": match.group("type"),
            "valueExpression": raw_value,
            "value": "".join(strings) if strings else raw_value,
            "hasStringLiteral": bool(strings),
            "line": text[: match.start()].count("\n") + 1,
        }
    return constants


def normalize_expression(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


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
    constants = build_constant_index(classes)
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
            # Store tableName in Entity meta
            nodes[c["fqn"]]["meta"]["tableName"] = table_name
            # Create DatabaseTable node (符合 SKILL.md 规范)
            table_id = f"dbtable:{root.name}.{table_name}"
            add_node(nodes, table_id, "DatabaseTable", table_name, {
                "database": root.name,
                "table": table_name,
                "entity": c["fqn"],
                "source": "entity"
            })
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
                add_node(nodes, key_id, node_type, key, constant_node_meta(key, node_type, constants))
                add_edge(edges, m["id"], key_id, relation, constant_edge_meta(key, constants))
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
                    elif target_fqn:
                        add_external_method_call(nodes, edges, src, target_fqn, c["fields"][receiver]["type"], receiver, method_name)
                    else:
                        add_infra_call(nodes, edges, src, receiver, method_name)
                elif receiver in {"redisManager"}:
                    add_node(nodes, "middleware:Redis", "Middleware", "Redis", {"client": "IRedisManager"})
                    add_edge(edges, src, "middleware:Redis", "uses_middleware", {"operation": method_name})
                elif receiver in {"cache", "metaCacheManager"}:
                    add_node(nodes, "cache:metaCacheManager", "LocalCache", "metaCacheManager", {"kind": "Spring Cache / Caffeine"})
                    add_edge(edges, src, "cache:metaCacheManager", "uses_local_cache", {"operation": method_name})
                elif receiver in m.get("localVarTypes", {}):
                    target_class = by_simple.get(m["localVarTypes"][receiver])
                    if target_class:
                        target_mid = method_by_class_name[target_class["name"]].get(method_name)
                        if target_mid:
                            add_edge(edges, src, target_mid, edge_for_target(target_class["type"]), {"localVariable": receiver})
                        else:
                            add_edge(edges, src, target_class["fqn"], "uses_component", {"localVariable": receiver, "method": method_name})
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

    add_repository_dm_edges(classes, nodes, edges, by_simple, root)
    add_redis_infrastructure(nodes, edges)
    deduped_edges = dedupe_edges(edges)
    api_chains = build_api_chains(nodes, deduped_edges)
    return {
        "schema": "full-implementation-ontology/v1",
        "projectRoot": str(root),
        "summary": {
            "nodeCount": len(nodes),
            "edgeCount": len(deduped_edges),
            "apiCount": sum(1 for n in nodes.values() if n["type"] == "API"),
            "databaseTableCount": sum(1 for n in nodes.values() if n["type"] == "DatabaseTable"),
            "sqlCount": sum(1 for n in nodes.values() if n["type"] == "SQL"),
            "redisKeyCount": sum(1 for n in nodes.values() if n["type"] == "RedisKey"),
            "redisCount": sum(1 for n in nodes.values() if n["type"] == "Redis"),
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


def build_constant_index(classes: list[dict]) -> dict[str, dict]:
    index = {}
    for c in classes:
        for name, meta in c.get("constants", {}).items():
            item = {
                **meta,
                "class": c["fqn"],
                "className": c["name"],
                "path": c["relativePath"],
            }
            index[f"{c['name']}.{name}"] = item
            index[f"{c['fqn']}.{name}"] = item
    return index


def constant_node_meta(constant: str, node_type: str, constants: dict[str, dict]) -> dict:
    definition = constants.get(constant)
    meta = {
        "constant": constant,
        "constantKind": node_type,
    }
    if not definition:
        return meta
    meta.update(
        {
            "definedIn": definition.get("class"),
            "definitionPath": definition.get("path"),
            "definitionLine": definition.get("line"),
            "javaType": definition.get("javaType"),
            "valueExpression": definition.get("valueExpression"),
        }
    )
    value = definition.get("value")
    if node_type == "RedisKey":
        meta["keyPattern"] = value
        meta["valueType"] = "unknown"
    elif node_type == "LocalCache":
        meta["cacheName"] = value
    elif node_type == "TTL":
        meta["ttlExpression"] = value
    else:
        meta["value"] = value
    return meta


def constant_edge_meta(constant: str, constants: dict[str, dict]) -> dict:
    definition = constants.get(constant)
    if not definition:
        return {}
    return {
        "constant": constant,
        "keyPattern": definition.get("value"),
        "definitionPath": definition.get("path"),
        "definitionLine": definition.get("line"),
    }


def add_external_method_call(nodes: dict, edges: list, src: str, target_fqn: str, target_simple: str, receiver: str, method: str) -> None:
    class_type = classify_external_type(target_simple)
    method_type = method_node_type(class_type)
    method_id = f"{target_fqn}#{method}"
    add_node(
        nodes,
        target_fqn,
        class_type,
        target_simple,
        {"fqn": target_fqn, "source": "external_import", "resolution": "pending_merge"},
    )
    add_node(
        nodes,
        method_id,
        method_type,
        f"{target_simple}.{method}",
        {
            "classFqn": target_fqn,
            "source": "external_import",
            "resolution": "pending_merge",
            "receiver": receiver,
        },
    )
    add_edge(edges, target_fqn, method_id, "declares", {"external": True})
    add_edge(edges, src, method_id, edge_for_target(class_type), {"field": receiver, "external": True, "resolution": "pending_merge"})


def classify_external_type(name: str) -> str:
    for suffix, typ in TYPE_BY_SUFFIX:
        if name.endswith(suffix):
            return typ
    return "SharedComponent"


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


def add_repository_dm_edges(classes: list[dict], nodes: dict, edges: list, by_simple: dict[str, dict], root: Path) -> None:
    """Add edges from Mapper/DAO to DatabaseTable, and generate MyBatis-Plus BaseMapper methods."""
    service_impl_daos = []
    for c in classes:
        if c["type"] not in {"DAO", "Mapper"}:
            continue
        tail = c.get("extendsTail") or ""
        names = re.findall(r"\b([A-Z][A-Za-z0-9_]*)\b", tail)

        # Check if extends BaseMapper
        extends_base_mapper = "BaseMapper" in tail
        service_impl_match = re.search(r"\bServiceImpl\s*<\s*([A-Z][A-Za-z0-9_]*)\s*,\s*([A-Z][A-Za-z0-9_]*)\s*>", tail)

        for name in names:
            target = by_simple.get(name)
            if target and target["type"] == "Entity":
                add_edge(edges, c["fqn"], target["fqn"], "uses_entity")
                table_name = target["table"] or camel_to_snake(target["name"])
                table_id = f"dbtable:{root.name}.{table_name}"

                # 确保 DatabaseTable 节点存在
                if table_id not in nodes:
                    add_node(nodes, table_id, "DatabaseTable", table_name, {
                        "database": root.name,
                        "table": table_name,
                        "entity": target["fqn"],
                        "source": "entity"
                    })

                add_edge(edges, c["fqn"], table_id, "accesses_table")

                # 如果继承了 BaseMapper，生成隐式 CRUD 方法和 SQL 节点
                if extends_base_mapper:
                    add_mybatis_plus_methods(c, target, table_name, table_id, nodes, edges)

        if c["type"] == "DAO" and service_impl_match:
            mapper_name, entity_name = service_impl_match.groups()
            mapper_class = by_simple.get(mapper_name)
            entity_class = by_simple.get(entity_name)
            if mapper_class and entity_class and entity_class["type"] == "Entity":
                service_impl_daos.append((c, mapper_class, entity_class))

    for dao_class, mapper_class, entity_class in service_impl_daos:
        add_service_impl_repository_bridge(dao_class, mapper_class, entity_class, nodes, edges, root)


def add_service_impl_repository_bridge(
    dao_class: dict,
    mapper_class: dict,
    entity_class: dict,
    nodes: dict,
    edges: list,
    root: Path,
) -> None:
    """Bridge MyBatis-Plus ServiceImpl DAO calls to implicit BaseMapper SQL/table nodes."""
    call_to_mapper_method = {
        "list": "selectList",
        "page": "selectList",
        "getById": "selectById",
        "getOne": "selectOne",
        "count": "selectCount",
        "save": "insert",
        "insert": "insert",
        "updateById": "updateById",
        "removeById": "deleteById",
        "remove": "deleteById",
    }
    read_methods = {"selectList", "selectById", "selectOne", "selectCount"}
    table_name = entity_class.get("table") or camel_to_snake(entity_class["name"])
    table_id = f"dbtable:{root.name}.{table_name}"

    add_edge(edges, dao_class["fqn"], mapper_class["fqn"], "depends_on", {"source": "mybatis_plus_serviceimpl_generic"})

    def add_call_edges(source_id: str, call: str, meta: dict | None = None) -> None:
        mapper_method = call_to_mapper_method.get(call)
        if not mapper_method:
            return
        edge_meta = {"source": "mybatis_plus_serviceimpl_bridge", "serviceImplCall": call}
        if meta:
            edge_meta.update(meta)
        mapper_method_id = f"{mapper_class['fqn']}#{mapper_method}"
        sql_id = f"sql:{mapper_class['name']}.{mapper_method}"
        if mapper_method_id in nodes:
            add_edge(edges, source_id, mapper_method_id, "queries_mapper", edge_meta)
        if sql_id in nodes:
            add_edge(edges, source_id, sql_id, "executes_sql", {**edge_meta, "via": mapper_method_id})
        if table_id in nodes:
            add_edge(
                edges,
                source_id,
                table_id,
                "queries_table" if mapper_method in read_methods else "updates_table",
                {**edge_meta, "via": sql_id},
            )

    for method in dao_class.get("methods", []):
        for call in method.get("mybatisPlusCalls", []):
            add_call_edges(method["id"], call)

    for edge in list(edges):
        if edge.get("type") != "uses_component" or edge.get("target") != dao_class["fqn"]:
            continue
        call = (edge.get("meta") or {}).get("method")
        if call not in call_to_mapper_method:
            continue
        add_edge(
            edges,
            edge["source"],
            dao_class["fqn"],
            "queries_repository",
            {"source": "mybatis_plus_serviceimpl_receiver", "serviceImplCall": call},
        )
        add_call_edges(edge["source"], call, {"receiverDao": dao_class["fqn"]})


def camel_to_snake(name: str) -> str:
    s1 = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub("([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


def add_mybatis_plus_methods(mapper_class: dict, entity: dict, table_name: str, table_id: str, nodes: dict, edges: list) -> None:
    """Generate implicit BaseMapper CRUD methods and corresponding SQL nodes."""
    BASE_MAPPER_METHODS = [
        ("insert", "INSERT", "updates_table"),
        ("updateById", "UPDATE", "updates_table"),
        ("selectById", "SELECT", "queries_table"),
        ("deleteById", "DELETE", "updates_table"),
        ("selectList", "SELECT", "queries_table"),
        ("selectOne", "SELECT", "queries_table"),
        ("selectCount", "SELECT", "queries_table"),
    ]

    for method_name, sql_op, table_edge_type in BASE_MAPPER_METHODS:
        # 创建方法节点 ID
        method_id = f"{mapper_class['fqn']}#{method_name}"

        # 如果方法节点已存在（用户自定义了同名方法），跳过
        if method_id in nodes:
            continue

        # 创建隐式方法节点
        add_node(nodes, method_id, "MapperMethod", f"{mapper_class['name']}.{method_name}", {
            "path": mapper_class["relativePath"],
            "source": "BaseMapper",
            "implicit": True,
            "returnType": "T" if sql_op == "SELECT" else "int"
        })
        add_edge(edges, mapper_class["fqn"], method_id, "declares", {"implicit": True})

        # 创建 SQL 节点
        sql_id = f"sql:{mapper_class['name']}.{method_name}"
        add_node(nodes, sql_id, "SQL", f"{sql_op} {table_name}", {
            "operation": sql_op,
            "table": table_name,
            "mapper": mapper_class["fqn"],
            "source": "BaseMapper",
            "implicit": True
        })

        # 连接边：方法 -> executes_sql -> SQL -> queries_table/updates_table -> DatabaseTable
        add_edge(edges, method_id, sql_id, "executes_sql", {"implicit": True})
        add_edge(edges, sql_id, table_id, table_edge_type, {"implicit": True})


def add_redis_infrastructure(nodes: dict, edges: list) -> None:
    """Add Redis infrastructure node and connect RedisKey nodes to it."""
    # 收集所有 RedisKey 节点
    redis_keys = [node_id for node_id, node in nodes.items() if node["type"] == "RedisKey"]

    if not redis_keys:
        return

    # 创建 Redis 基础设施节点
    redis_id = "redis:infrastructure"
    add_node(nodes, redis_id, "Redis", "Redis", {
        "role": "cache",
        "keyCount": len(redis_keys)
    })

    # 为每个 RedisKey 创建 stored_in 边
    for key_id in redis_keys:
        add_edge(edges, key_id, redis_id, "stored_in")

    # 分析并区分 Redis 读写操作
    enhance_redis_operations(nodes, edges)


def enhance_redis_operations(nodes: dict, edges: list) -> None:
    """Enhance Redis operations by distinguishing reads from writes."""
    # 收集所有 uses_redis_key 边
    redis_edges = [e for e in edges if e["type"] == "uses_redis_key"]

    for edge in redis_edges:
        # 尝试从方法节点获取更多信息
        method_node = nodes.get(edge["source"])
        if not method_node:
            continue

        # 通过方法名推断操作类型
        method_label = method_node.get("label", "")
        if any(keyword in method_label.lower() for keyword in ["get", "query", "find", "select", "load"]):
            edge["type"] = "reads_redis_key"
        elif any(keyword in method_label.lower() for keyword in ["set", "put", "save", "update", "delete", "remove", "clear"]):
            edge["type"] = "writes_redis_key"
        # 否则保持 uses_redis_key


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
        "reads_redis_key",
        "writes_redis_key",
        "uses_local_cache",
        "uses_component",
        "returns",
        "converts",
        "accesses_table",
        "executes_sql",
        "queries_table",
        "updates_table",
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
                "dm": sorted(n for n in chain_nodes if node_by_id.get(n, {}).get("type") == "DatabaseTable"),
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
