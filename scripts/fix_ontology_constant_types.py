#!/usr/bin/env python3
"""Fix constants that were over-classified as RedisKey nodes in ontology JSON."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def classify_constant(constant: str) -> tuple[str, str, str]:
    if constant.startswith("Meta."):
        return "LocalCache", "cache", "uses_local_cache"
    if "EXPIRE" in constant or constant.endswith("WAIT_MILL_86401") or constant.endswith("REDIS_LOC_SWITCH_EXPIRE"):
        return "TTL", "ttl", "uses_ttl"
    if constant.startswith("RedisKeyConstant."):
        return "RedisKey", "redis", "uses_redis_key"
    if constant == "RedisConstant.LOC_IDC_MAP":
        return "RedisKey", "redis", "uses_redis_key"
    if constant.startswith("MetaRedisKeyConstant."):
        if any(token in constant for token in ["REDIS_PREFIX", "LOC_MERCHANT_STATIC", "KEY_EXTERNAL_ID"]):
            return "RedisKey", "redis", "uses_redis_key"
    return "BusinessConstant", "constant", "uses_constant"


def migrate_id(old_id: str, node_type: str, prefix: str, constant: str) -> str:
    if node_type == "RedisKey":
        return old_id
    return f"{prefix}:{constant}"


def fix(path: Path, out: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    id_map = {}
    stats = {"localCache": 0, "ttl": 0, "businessConstant": 0, "redisKeyKept": 0}

    for node in data.get("nodes", []):
        if node.get("type") != "RedisKey":
            continue
        constant = node.get("meta", {}).get("constant") or node.get("label") or node["id"].removeprefix("redis:")
        node_type, prefix, relation = classify_constant(constant)
        new_id = migrate_id(node["id"], node_type, prefix, constant)
        id_map[node["id"]] = new_id
        node["id"] = new_id
        node["type"] = node_type
        node["label"] = constant
        node.setdefault("meta", {})["constantKind"] = node_type
        node["meta"]["preferredRelation"] = relation
        if node_type == "LocalCache":
            stats["localCache"] += 1
        elif node_type == "TTL":
            stats["ttl"] += 1
        elif node_type == "BusinessConstant":
            stats["businessConstant"] += 1
        else:
            stats["redisKeyKept"] += 1

    relation_by_target = {}
    for node in data.get("nodes", []):
        relation = node.get("meta", {}).get("preferredRelation")
        if relation:
            relation_by_target[node["id"]] = relation

    for edge in data.get("edges", []):
        if edge.get("source") in id_map:
            edge["source"] = id_map[edge["source"]]
        if edge.get("target") in id_map:
            edge["target"] = id_map[edge["target"]]
        if edge.get("type") == "uses_redis_key":
            edge["type"] = relation_by_target.get(edge.get("target"), edge["type"])

    for chain in data.get("apiChains", []):
        chain["nodeIds"] = sorted(id_map.get(node_id, node_id) for node_id in chain.get("nodeIds", []))
        chain["middleware"] = sorted(id_map.get(node_id, node_id) for node_id in chain.get("middleware", []))

    summary = data.setdefault("summary", {})
    summary["redisKeyCount"] = sum(1 for n in data.get("nodes", []) if n.get("type") == "RedisKey")
    summary["localCacheConstantCount"] = sum(1 for n in data.get("nodes", []) if n.get("type") == "LocalCache")
    summary["ttlConstantCount"] = sum(1 for n in data.get("nodes", []) if n.get("type") == "TTL")
    summary["businessConstantCount"] = sum(1 for n in data.get("nodes", []) if n.get("type") == "BusinessConstant")
    summary["constantTypeFix"] = stats

    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ontology", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    summary = fix(Path(args.ontology), Path(args.out))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
