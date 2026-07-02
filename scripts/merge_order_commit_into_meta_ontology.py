#!/usr/bin/env python3
"""Merge order commit API ontology into the delivery-meta ontology."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


ORDER_API = "api:POST /order-commit/ocs/create-order"
ORDER_SYSTEM = "system:delivery-order-commit-api-service"
META_SYSTEM = "system:delivery-meta"


EXTERNAL_DEPS = [
    {
        "source": "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateBrand",
        "target": "api:GET /meta/data/brand/info/brand/all-conf",
        "method": "MasterDataManager#queryAllBrandInfo",
        "description": "校验请求品牌是否在线，读取全量品牌配置；公共组件本地缓存和 Redis miss 时调用 delivery-meta。",
        "file": "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java",
        "line": 105,
    },
    {
        "source": "com.yumc.d3.order.commit.core.modules.ocs.handler.OcsCommitOrderHandler#validateBusiness",
        "target": "api:GET /meta/data/shop/info/by-store-code",
        "method": "MasterDataManager#queryShopInfoByStoreCode",
        "description": "按门店编码查询门店基础资料、门店品牌编号、配送资源配置和大网模式配置。",
        "file": "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java",
        "line": 136,
    },
    {
        "source": "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateStoreBrand",
        "target": "api:POST /meta/system-config/switch/query",
        "method": "LocSwitchCacheHelper#queryMetaSwitchState",
        "description": "门店品牌与请求品牌不一致时，读取业务开关 D3_ORDER_CREATE_CHECK_BRAND 判断是否强校验。",
        "file": "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java",
        "line": 189,
    },
    {
        "source": "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateStoreBrand",
        "target": "api:GET /meta/data/brand/info/by-brand-id",
        "method": "MasterDataManager#queryBrandInfoById",
        "description": "门店品牌与请求品牌不一致时，按门店 brandId 查询品牌并回写订单品牌简称。",
        "file": "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java",
        "line": 194,
    },
    {
        "source": "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateStoreBrand",
        "target": "api:GET /meta/data/brand/info/by-brand-id",
        "method": "MasterDataManager#queryBrandInfoById",
        "description": "品牌一致性开关关闭时，按门店 brandId 查询品牌并以门店品牌为准。",
        "file": "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java",
        "line": 203,
    },
]


ORDER_FLOW_STEPS = [
    ("api_entry", ORDER_API, "接收 OCS 提交订单请求", None, "order-commit-api-web/src/main/java/com/yumc/d3/order/commit/web/controller/ocs/OcsOrderController.java", 31),
    ("implemented_by", "com.yumc.d3.order.commit.web.controller.ocs.OcsOrderController#createOrder", "进入 Controller", None, "order-commit-api-web/src/main/java/com/yumc/d3/order/commit/web/controller/ocs/OcsOrderController.java", 31),
    ("calls_service", "com.yumc.d3.order.commit.core.modules.ocs.service.OcsOrderService#createOrder", "调用订单提交服务", None, "order-commit-api-web/src/main/java/com/yumc/d3/order/commit/web/controller/ocs/OcsOrderController.java", 39),
    ("implemented_by", "com.yumc.d3.order.commit.core.modules.ocs.service.impl.OcsOrderServiceImpl#createOrder", "进入订单提交实现", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/service/impl/OcsOrderServiceImpl.java", 29),
    ("calls_handler", "com.yumc.d3.order.commit.core.modules.ocs.handler.OcsCommitOrderHandler#validateParams", "解析并校验 d3Order 报文，补齐取餐号、回调地址、签名和坐标兜底", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/service/impl/OcsOrderServiceImpl.java", 35),
    ("calls_handler", "com.yumc.d3.order.commit.core.modules.ocs.handler.OcsCommitOrderHandler#checkSignature", "执行签名校验", "signatureEnabled == true", "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/service/impl/OcsOrderServiceImpl.java", 39),
    ("calls_handler", "com.yumc.d3.order.commit.core.modules.ocs.handler.OcsCommitOrderHandler#validateBusiness", "执行业务校验", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/service/impl/OcsOrderServiceImpl.java", 42),
    ("calls_helper", "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateBrand", "校验品牌在线", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java", 126),
    ("calls_external_api", "api:GET /meta/data/brand/info/brand/all-conf", "调用 delivery-meta 全量品牌配置", "订单公共组件本地缓存/Redis 不可用时", "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java", 105),
    ("uses_redis_key", "redis:RedisKeyConstant.KEY_PRE_OCC_CANCEL_ORDER", "检查 OCC 取消订单 Redis 标记", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java", 76),
    ("uses_redis_key", "redis:RedisKeyConstant.KEY_PRE_LOCK_CREATE_ORDER", "获取订单提交防重 Redis 锁", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java", 91),
    ("calls_external_api", "api:GET /meta/data/shop/info/by-store-code", "调用 delivery-meta 按门店编码查询门店信息", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java", 136),
    ("calls_helper", "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateStoreBrand", "校验门店品牌和请求品牌一致性", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java", 140),
    ("calls_external_api", "api:POST /meta/system-config/switch/query", "调用 delivery-meta 查询品牌一致性业务开关", "shopBrandId != requestBrandId", "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java", 189),
    ("calls_external_api", "api:GET /meta/data/brand/info/by-brand-id", "调用 delivery-meta 按品牌 ID 查询门店品牌", "shopBrandId != requestBrandId", "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/helper/ValidateCreateOrderHelper.java", 194),
    ("calls_helper", "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateSupplierConfig", "校验门店供应商配置", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java", 143),
    ("calls_helper", "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#checkDbFailSwitch", "校验 DB 故障接单开关", "d3.db.fault.enable == true", "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java", 146),
    ("calls_helper", "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#parseOrderExtra", "解析 orderExtra 扩展字段", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java", 149),
    ("calls_helper", "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateEnterpriseOrder", "校验企业订单", "orderExtra 标识企业订单", "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java", 152),
    ("calls_helper", "com.yumc.d3.order.commit.core.modules.ocs.helper.ValidateCreateOrderHelper#validateRetailOrder", "校验新零售订单", "orderExtra 标识新零售订单", "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java", 155),
    ("calls_handler", "com.yumc.d3.order.commit.core.modules.ocs.handler.OcsCommitOrderHandler#commitOrder", "发送订单创建 MQ", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/service/impl/OcsOrderServiceImpl.java", 49),
    ("uses_middleware", "middleware:RabbitMQ", "投递 ORDER_CORE_CREATE_ORDER", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java", 167),
    ("calls_handler", "com.yumc.d3.order.commit.core.modules.ocs.handler.OcsCommitOrderHandler#resumeSuccess", "上报成功履历", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/service/impl/OcsOrderServiceImpl.java", 52),
    ("calls_handler", "com.yumc.d3.order.commit.core.modules.ocs.handler.OcsCommitOrderHandler#monitorReport", "上报成功监控", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/service/impl/OcsOrderServiceImpl.java", 54),
    ("returns", "com.yumc.d3.order.commit.domain.modules.ocs.dto.CreateOrderResultDTO", "返回同步接单结果", None, "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/service/impl/OcsOrderServiceImpl.java", 57),
    ("calls_handler", "com.yumc.d3.order.commit.core.modules.ocs.handler.OcsCommitOrderHandler#resumeFail", "失败时上报失败履历", "catch Exception", "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/service/impl/OcsOrderServiceImpl.java", 66),
    ("calls_handler", "com.yumc.d3.order.commit.core.modules.ocs.handler.OcsCommitOrderHandler#failToNoticeOh", "失败时通知 OH 状态", "catch Exception", "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/service/impl/OcsOrderServiceImpl.java", 67),
    ("uses_middleware", "middleware:Kafka", "投递 OH 失败状态同步消息", "catch Exception", "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/handler/OcsCommitOrderHandler.java", 239),
    ("calls_handler", "com.yumc.d3.order.commit.core.modules.ocs.handler.OcsCommitOrderHandler#monitorReport", "失败时上报失败监控", "catch Exception", "order-commit-api-core/src/main/java/com/yumc/d3/order/commit/core/modules/ocs/service/impl/OcsOrderServiceImpl.java", 70),
]


def add_node(nodes: dict[str, dict], node_id: str, node_type: str, label: str, meta: dict | None = None) -> None:
    nodes.setdefault(node_id, {"id": node_id, "type": node_type, "label": label, "meta": meta or {}})


def edge_key(edge: dict) -> tuple:
    return (
        edge.get("source"),
        edge.get("type"),
        edge.get("target"),
        json.dumps(edge.get("meta", {}), ensure_ascii=False, sort_keys=True),
    )


def add_edge(edges: list[dict], source: str, target: str, edge_type: str, meta: dict | None = None) -> None:
    edge = {"source": source, "target": target, "type": edge_type, "meta": meta or {}}
    existing = {edge_key(item) for item in edges}
    if edge_key(edge) not in existing:
        edges.append(edge)


def merge(meta_path: Path, order_path: Path, out_path: Path) -> dict:
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    order = json.loads(order_path.read_text(encoding="utf-8"))
    nodes = {node["id"]: node for node in meta.get("nodes", [])}
    edges = list(meta.get("edges", []))

    add_node(nodes, "system:d3-delivery-platform", "System", "D3 Delivery Platform", {"kind": "combined"})
    add_edge(edges, "system:d3-delivery-platform", META_SYSTEM, "contains")
    add_edge(edges, "system:d3-delivery-platform", ORDER_SYSTEM, "contains")

    for node in order.get("nodes", []):
        nodes.setdefault(node["id"], node)
    for edge in order.get("edges", []):
        add_edge(edges, edge["source"], edge["target"], edge["type"], edge.get("meta", {}))

    add_node(nodes, "external:delivery-meta-service", "ExternalService", "delivery-meta-service", {"serviceName": "${service-name.delivery-meta-service}"})
    add_edge(edges, ORDER_SYSTEM, "external:delivery-meta-service", "depends_on", {"protocol": "HTTP", "source": "docs"})

    for middleware_id, label in [("middleware:RabbitMQ", "RabbitMQ"), ("middleware:Kafka", "Kafka")]:
        add_node(nodes, middleware_id, "Middleware", label, {})

    for dep in EXTERNAL_DEPS:
        if dep["target"] in nodes:
            add_edge(
                edges,
                dep["source"],
                dep["target"],
                "calls_external_api",
                {
                    "service": "delivery-meta-service",
                    "method": dep["method"],
                    "description": dep["description"],
                    "evidence": {"file": dep["file"], "line": dep["line"]},
                },
            )
            add_edge(edges, "external:delivery-meta-service", dep["target"], "exposes", {"linkedFrom": dep["method"]})

    meta["nodes"] = sorted(nodes.values(), key=lambda n: (n.get("type", ""), n.get("id", "")))
    meta["edges"] = dedupe_edges(edges)
    merge_api_chains(meta, order)
    merge_flows(meta, order)
    add_order_flow(meta, nodes)

    summary = meta.setdefault("summary", {})
    summary["nodeCount"] = len(meta["nodes"])
    summary["edgeCount"] = len(meta["edges"])
    summary["apiCount"] = sum(1 for n in meta["nodes"] if n.get("type") == "API")
    summary["flowCount"] = len(meta.get("flows", []))
    summary["flowStepCount"] = sum(flow.get("stepCount", len(flow.get("steps", []))) for flow in meta.get("flows", []))
    summary["mergedOrderCommitApiService"] = {
        "nodeCount": order.get("summary", {}).get("nodeCount"),
        "edgeCount": order.get("summary", {}).get("edgeCount"),
        "apiCount": order.get("summary", {}).get("apiCount"),
        "externalMetaDependencies": len(EXTERNAL_DEPS),
    }

    out_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def dedupe_edges(edges: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for edge in edges:
        key = edge_key(edge)
        if key in seen:
            continue
        seen.add(key)
        out.append(edge)
    return sorted(out, key=lambda e: (e.get("source", ""), e.get("type", ""), e.get("target", "")))


def merge_api_chains(meta: dict, order: dict) -> None:
    chains = {chain["api"]: chain for chain in meta.get("apiChains", [])}
    for chain in order.get("apiChains", []):
        chains[chain["api"]] = chain
    meta["apiChains"] = sorted(chains.values(), key=lambda c: c.get("label", c.get("api", "")))


def merge_flows(meta: dict, order: dict) -> None:
    flows = {flow["api"]: flow for flow in meta.get("flows", [])}
    for flow in order.get("flows", []):
        flows[flow["api"]] = flow
    meta["flows"] = sorted(flows.values(), key=lambda f: f.get("label", f.get("api", "")))


def label_for(nodes: dict[str, dict], node_id: str) -> str:
    return nodes.get(node_id, {}).get("label") or node_id.rsplit(".", 1)[-1]


def add_order_flow(meta: dict, nodes: dict[str, dict]) -> None:
    steps = []
    for index, (step_type, node, action, condition, file, line) in enumerate(ORDER_FLOW_STEPS, start=1):
        steps.append(
            {
                "order": index,
                "type": step_type,
                "node": node,
                "label": label_for(nodes, node),
                "action": action,
                "condition": condition,
                "evidence": {
                    "source": "delivery-order-commit-api-service",
                    "file": file,
                    "line": line,
                },
            }
        )
    flow = {
        "api": ORDER_API,
        "label": label_for(nodes, ORDER_API),
        "stepCount": len(steps),
        "steps": steps,
        "meta": {
            "enhancedFromDocs": True,
            "docSources": [
                "docs/接口文档/接单API服务-OCS提交订单接口文档.md",
                "docs/功能设计文档/OCS提交订单-功能详细设计.md",
            ],
        },
    }
    flows = {item["api"]: item for item in meta.get("flows", [])}
    flows[ORDER_API] = flow
    meta["flows"] = sorted(flows.values(), key=lambda f: f.get("label", f.get("api", "")))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--meta", required=True)
    parser.add_argument("--order", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    summary = merge(Path(args.meta), Path(args.order), Path(args.out))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
