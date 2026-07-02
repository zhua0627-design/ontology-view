#!/usr/bin/env python3
"""Enrich full implementation ontology API nodes with business descriptions from docs."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


PATH_RE = re.compile(r"`(/[^`]+)`")
HTTP_LINE_RE = re.compile(r"\b(GET|POST|PUT|DELETE|PATCH)\b\s+(/[^\s`|]+)")
TABLE_ROW_RE = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(.*?)\s*\|\s*$", re.M)


def read_text(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def clean_cell(value: str) -> str:
    value = re.sub(r"<br\s*/?>", " ", value, flags=re.I)
    value = re.sub(r"`([^`]+)`", r"\1", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def title_from_doc(path: Path, text: str) -> str:
    for line in text.splitlines():
        if line.startswith("#"):
            title = line.lstrip("#").strip()
            title = re.sub(r"\s*-\s*(接口文档|功能详细设计)\s*$", "", title)
            return clean_cell(title)
    return re.sub(r"-(接口文档|功能详细设计)\.md$", "", path.name)


def table_map(text: str) -> dict[str, str]:
    rows = {}
    for key, value in TABLE_ROW_RE.findall(text):
        key = clean_cell(key)
        value = clean_cell(value)
        if key and key not in {"----", "------", "属性", "说明", "项目", "内容"}:
            rows[key] = value
    return rows


def find_method(text: str) -> str | None:
    row_method = re.search(r"\|\s*请求方式\s*\|\s*(GET|POST|PUT|DELETE|PATCH)\s*\|", text)
    if row_method:
        return row_method.group(1)
    line_method = HTTP_LINE_RE.search(text)
    if line_method:
        return line_method.group(1)
    return None


def find_paths(text: str) -> list[str]:
    paths = []
    for path in PATH_RE.findall(text):
        if path not in paths:
            paths.append(path)
    for _, path in HTTP_LINE_RE.findall(text):
        if path not in paths:
            paths.append(path)
    return paths


def first_meaningful_paragraph_after(text: str, marker: str) -> str | None:
    idx = text.find(marker)
    if idx < 0:
        return None
    tail = text[idx + len(marker):]
    lines = []
    for line in tail.splitlines()[1:]:
        stripped = line.strip()
        if not stripped:
            if lines:
                break
            continue
        if stripped.startswith("#") or stripped.startswith("|") or stripped.startswith("```") or stripped.startswith("---"):
            if lines:
                break
            continue
        lines.append(stripped)
        if len("".join(lines)) > 500:
            break
    return clean_cell(" ".join(lines)) if lines else None


def doc_kind(path: Path) -> str:
    parent = path.parent.name
    if "接口" in parent:
        return "interface"
    if "功能" in parent:
        return "design"
    return "doc"


def extract_doc_info(path: Path, docs_root: Path) -> list[dict]:
    text = read_text(path)
    title = title_from_doc(path, text)
    rows = table_map(text)
    paths = find_paths(text)
    method = find_method(text)
    kind = doc_kind(path)

    description = (
        rows.get("功能描述")
        or rows.get("描述")
        or rows.get("功能")
        or first_meaningful_paragraph_after(text, "功能入口")
    )
    entry = rows.get("入口")
    if entry and not paths:
        paths = find_paths(entry)

    items = []
    for p in paths:
        # Skip examples with query strings for node matching, but retain the raw path in source metadata.
        clean_path = p.split("?", 1)[0]
        if not clean_path.startswith("/"):
            continue
        items.append(
            {
                "method": method,
                "path": clean_path,
                "businessName": title,
                "businessDescription": description or title,
                "docKind": kind,
                "docPath": str(path.relative_to(docs_root.parent.parent)),
                "docFile": path.name,
            }
        )
    return items


def merge_doc_infos(infos: list[dict]) -> dict[tuple[str | None, str], dict]:
    merged: dict[tuple[str | None, str], dict] = {}
    seen_sources = set()
    for info in infos:
        key = (info["method"], info["path"])
        item = merged.setdefault(
            key,
            {
                "method": info["method"],
                "path": info["path"],
                "businessName": info["businessName"],
                "businessDescription": info["businessDescription"],
                "docSources": [],
            },
        )
        if info["docKind"] == "interface":
            item["businessName"] = info["businessName"]
        if info["docKind"] == "design" and info.get("businessDescription"):
            item["businessDescription"] = info["businessDescription"]
        source_key = (key, info["docKind"], info["docPath"])
        if source_key not in seen_sources:
            seen_sources.add(source_key)
            item["docSources"].append(
                {"kind": info["docKind"], "path": info["docPath"], "file": info["docFile"]}
            )
    return merged


def enrich(ontology_path: Path, docs_root: Path, out_path: Path) -> dict:
    data = json.loads(read_text(ontology_path))
    infos = []
    for path in docs_root.rglob("*.md"):
        infos.extend(extract_doc_info(path, docs_root))
    by_method_path = merge_doc_infos(infos)
    by_path = {}
    for (method, path), info in by_method_path.items():
        by_path.setdefault(path, []).append(info)

    matched = 0
    for node in data.get("nodes", []):
        if node.get("type") != "API":
            continue
        meta = node.setdefault("meta", {})
        method = meta.get("method")
        path = meta.get("path")
        info = by_method_path.get((method, path))
        if not info and path in by_path and len(by_path[path]) == 1:
            info = by_path[path][0]
        if not info:
            continue
        meta["businessName"] = info["businessName"]
        meta["businessDescription"] = info["businessDescription"]
        meta["docSources"] = info["docSources"]
        node["label"] = f"{method} {path}｜{info['businessName']}"
        matched += 1

    data.setdefault("summary", {})["docApiDescriptions"] = len(by_method_path)
    data.setdefault("summary", {})["apiBusinessDescriptionsMatched"] = matched
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data["summary"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ontology", required=True)
    parser.add_argument("--docs", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    summary = enrich(Path(args.ontology), Path(args.docs), Path(args.out))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
