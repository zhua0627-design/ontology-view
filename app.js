const canvas = document.getElementById("graphCanvas");
const ctx = canvas.getContext("2d");
const fileInput = document.getElementById("fileInput");
const dropZone = document.getElementById("dropZone");
const loadSampleBtn = document.getElementById("loadSampleBtn");
const searchInput = document.getElementById("searchInput");
const showDbBtn = document.getElementById("showDbBtn");
const showRedisBtn = document.getElementById("showRedisBtn");
const showCacheBtn = document.getElementById("showCacheBtn");
const showInfraBtn = document.getElementById("showInfraBtn");
const showAllTypesBtn = document.getElementById("showAllTypesBtn");
const typeFilters = document.getElementById("typeFilters");
const detailsBody = document.getElementById("detailsBody");
const emptyState = document.getElementById("emptyState");
const projectLabel = document.getElementById("projectLabel");
const nodeCount = document.getElementById("nodeCount");
const edgeCount = document.getElementById("edgeCount");
const moduleCount = document.getElementById("moduleCount");
const fitBtn = document.getElementById("fitBtn");
const resetBtn = document.getElementById("resetBtn");
const contextMenu = document.getElementById("contextMenu");
const showRelatedBtn = document.getElementById("showRelatedBtn");
const traceDownBtn = document.getElementById("traceDownBtn");
const traceUpBtn = document.getElementById("traceUpBtn");
const traceBothBtn = document.getElementById("traceBothBtn");
const showAllFromMenuBtn = document.getElementById("showAllFromMenuBtn");
const clearFocusBtn = document.getElementById("clearFocusBtn");
const focusBanner = document.getElementById("focusBanner");
const focusText = document.getElementById("focusText");
const flowOverlay = document.getElementById("flowOverlay");
const flowOverlayTitle = document.getElementById("flowOverlayTitle");
const flowOverlayMeta = document.getElementById("flowOverlayMeta");
const flowOverlaySteps = document.getElementById("flowOverlaySteps");
const closeFlowOverlayBtn = document.getElementById("closeFlowOverlayBtn");

const colors = {
  System: "#1f7a8c",
  MavenModule: "#4f6f52",
  PackageModule: "#8768a6",
  API: "#b23a48",
  Controller: "#b23a48",
  ControllerMethod: "#d1495b",
  Service: "#2968a3",
  ServiceMethod: "#2d6cdf",
  Handler: "#c26d26",
  HandlerMethod: "#e07a2f",
  Helper: "#7a7f2b",
  HelperMethod: "#8a9a37",
  Repository: "#6f4e37",
  RepositoryMethod: "#7f5539",
  DAO: "#6f4e37",
  Mapper: "#6f4e37",
  MapperMethod: "#7f5539",
  Entity: "#2d8f6f",
  DM: "#2d8f6f",
  DatabaseTable: "#2d8f6f",
  SQL: "#5a4a2a",
  DTO: "#6c757d",
  Config: "#8a5a99",
  Constant: "#586069",
  Converter: "#577590",
  Middleware: "#111827",
  Redis: "#8b0000",
  RedisKey: "#c1121f",
  LocalCache: "#006d77",
  TTL: "#9a6700",
  BusinessConstant: "#586069",
  SharedComponent: "#31572c",
  ExternalService: "#5c677d",
  Class: "#8d99ae",
};

const excludedTraceEdges = new Set(["contains", "declares"]);

const typeLabels = {
  DM: "DB Tables",
  DatabaseTable: "DB Tables",
  SQL: "SQL Queries",
  Redis: "Redis",
  RedisKey: "Redis Keys",
  LocalCache: "Local Cache",
  TTL: "Cache TTL",
  DAO: "DAO",
  Mapper: "Mapper",
  Entity: "DB Entities",
};

const typeSortOrder = [
  "System",
  "MavenModule",
  "PackageModule",
  "API",
  "Controller",
  "ControllerMethod",
  "Service",
  "ServiceMethod",
  "Handler",
  "HandlerMethod",
  "Helper",
  "HelperMethod",
  "DAO",
  "Mapper",
  "Repository",
  "RepositoryMethod",
  "MapperMethod",
  "Entity",
  "DM",
  "DatabaseTable",
  "SQL",
  "Redis",
  "RedisKey",
  "LocalCache",
  "TTL",
];

const dbTypes = ["DM", "DatabaseTable", "SQL", "Entity", "DAO", "Mapper", "Repository", "RepositoryMethod", "MapperMethod"];
const redisTypes = ["Redis", "RedisKey", "TTL", "Middleware"];
const localCacheTypes = ["LocalCache", "TTL"];
const infraTypes = [...dbTypes, ...redisTypes, ...localCacheTypes];

let rawData = null;
let graph = { nodes: [], edges: [] };
let visibleNodes = [];
let visibleEdges = [];
let selectedNode = null;
let activeTypes = new Set();
let searchTerm = "";
let focusNodeId = null;
let focusNodeIds = null;
let focusEdgeKeys = null;
let activeFlow = null;
let activeFlowStepByNode = new Map();
let activeFlowEdgeKeys = new Set();
let contextNode = null;
let animationId = null;
let running = false;
let transform = { x: 0, y: 0, scale: 1 };
let pointer = { down: false, mode: "pan", node: null, lastX: 0, lastY: 0 };

function resizeCanvas() {
  const rect = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.floor(rect.width * ratio));
  canvas.height = Math.max(1, Math.floor(rect.height * ratio));
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  draw();
}

function readFile(file) {
  const reader = new FileReader();
  reader.onload = () => {
    try {
      loadData(JSON.parse(reader.result), file.name);
    } catch (error) {
      alert(`JSON 解析失败：${error.message}`);
    }
  };
  reader.readAsText(file, "utf-8");
}

async function loadDefaultScan() {
  const candidates = [
    "../ontology/V3/merged.full-implementation-ontology.json",
    "../ontology/V3/delivery-meta.full-implementation-ontology.json",
    "../D3_SRC/delivery-meta/full-implementation-ontology.json",
    "../D3_SRC/delivery-meta/system-module-ontology-scan.json",
  ];
  for (const url of candidates) {
    try {
      const response = await fetch(url);
      if (!response.ok) continue;
      const data = await response.json();
      loadData(data, url.split("/").pop());
      return;
    } catch {
      // Try the next candidate.
    }
  }
  alert("无法自动加载默认 JSON，请手动选择或拖入 ontology JSON 文件。");
}

function loadData(data, label) {
  rawData = data;
  graph = normalizeOntology(data);
  activeTypes = new Set([...new Set(graph.nodes.map((n) => n.type))]);
  selectedNode = null;
  clearRelationFocus({ redraw: false });
  projectLabel.textContent = label || data.projectRoot || "已加载 JSON";
  buildTypeFilters();
  applyFilters();
  resetLayout(graph.nodes);
  emptyState.style.display = "none";
  startSimulation();
}

function normalizeOntology(data) {
  if (Array.isArray(data.nodes) && Array.isArray(data.edges)) {
    return normalizeNodeEdgeOntology(data);
  }

  const nodes = [];
  const edges = [];
  const seen = new Map();

  function addNode(id, type, label, meta = {}) {
    if (!id) return null;
    if (seen.has(id)) return seen.get(id);
    const node = baseNode(id, type, label || basename(id), meta);
    seen.set(id, node);
    nodes.push(node);
    return node;
  }

  const systemId = data.projectRoot || "System";
  addNode(systemId, "System", basename(systemId), { path: data.projectRoot });

  for (const pom of data.maven || []) {
    const id = pom.path || pom.artifactId;
    const node = addNode(id, "MavenModule", pom.artifactId || basename(id), pom);
    edges.push({ source: systemId, target: node.id, type: "contains", meta: {} });
  }

  for (const cls of data.classes || []) {
    const moduleId = `module:${cls.moduleHint || cls.package}`;
    addNode(moduleId, "PackageModule", cls.moduleHint || cls.package, { package: cls.package });
    const node = addNode(cls.fqn, cls.type || "Class", cls.name, cls);
    edges.push({ source: moduleId, target: node.id, type: "contains", meta: {} });
  }

  for (const edge of data.edges || []) {
    if (seen.has(edge.source) && seen.has(edge.target)) {
      edges.push({ source: edge.source, target: edge.target, type: edge.type || "depends_on", meta: edge.meta || {} });
    }
  }

  for (const node of nodes.filter((n) => n.type === "PackageModule")) {
    edges.push({ source: systemId, target: node.id, type: "contains", meta: {} });
  }
  return { nodes, edges };
}

function normalizeNodeEdgeOntology(data) {
  const nodes = [];
  const seen = new Map();
  for (const raw of data.nodes) {
    const node = baseNode(raw.id, raw.type || "Class", raw.label || basename(raw.id), raw.meta || {});
    seen.set(node.id, node);
    nodes.push(node);
  }
  const edges = [];
  for (const raw of data.edges) {
    if (seen.has(raw.source) && seen.has(raw.target)) {
      edges.push({ source: raw.source, target: raw.target, type: raw.type || "relates_to", meta: raw.meta || {} });
    }
  }
  const edgeKeys = new Set(edges.map(edgeKey));
  for (const link of data.crossServiceLinks || []) {
    if (!seen.has(link.source) || !seen.has(link.target)) continue;
    const edge = {
      source: link.source,
      target: link.target,
      type: "calls_external_api",
      meta: {
        sourceService: link.sourceService,
        targetService: link.targetService,
        protocol: link.protocol,
        client: link.client,
        confidence: link.confidence,
        description: link.description,
        evidence: link.evidence,
      },
    };
    const key = edgeKey(edge);
    if (!edgeKeys.has(key)) {
      edges.push(edge);
      edgeKeys.add(key);
    }
  }
  return { nodes, edges };
}

function baseNode(id, type, label, meta) {
  return { id, type, label, meta, x: 0, y: 0, vx: 0, vy: 0, radius: radiusForType(type) };
}

function basename(value) {
  return String(value || "").split(/[\\/]/).filter(Boolean).pop() || String(value);
}

function radiusForType(type) {
  if (type === "System") return 18;
  if (type === "MavenModule") return 14;
  if (type === "PackageModule") return 13;
  if (type === "API" || type === "DM" || type === "DatabaseTable") return 12;
  if (type === "SQL") return 9;
  if (String(type || "").endsWith("Method")) return 7;
  if (type === "Middleware" || type === "Redis" || type === "RedisKey" || type === "LocalCache") return 10;
  return 8;
}

function buildTypeFilters() {
  const counts = graph.nodes.reduce((acc, node) => {
    acc[node.type] = (acc[node.type] || 0) + 1;
    return acc;
  }, {});
  typeFilters.innerHTML = "";
  Object.keys(counts).sort(sortTypes).forEach((type) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "type-chip active";
    chip.dataset.type = type;
    chip.innerHTML = `<span class="swatch" style="background:${colorFor(type)}"></span><strong>${escapeHtml(displayType(type))}</strong><small>${type} ${counts[type]}</small>`;
    chip.addEventListener("click", () => {
      if (activeTypes.has(type)) activeTypes.delete(type);
      else activeTypes.add(type);
      chip.classList.toggle("active", activeTypes.has(type));
      applyFilters();
    });
    typeFilters.appendChild(chip);
  });
}

function sortTypes(a, b) {
  const left = typeSortOrder.includes(a) ? typeSortOrder.indexOf(a) : Number.MAX_SAFE_INTEGER;
  const right = typeSortOrder.includes(b) ? typeSortOrder.indexOf(b) : Number.MAX_SAFE_INTEGER;
  if (left !== right) return left - right;
  return a.localeCompare(b);
}

function displayType(type) {
  return typeLabels[type] || type;
}

function syncTypeFilterChips() {
  for (const chip of typeFilters.querySelectorAll(".type-chip")) {
    chip.classList.toggle("active", activeTypes.has(chip.dataset.type));
  }
}

function showOnlyTypes(types) {
  const available = new Set(graph.nodes.map((node) => node.type));
  activeTypes = new Set(types.filter((type) => available.has(type)));
  syncTypeFilterChips();
  clearRelationFocus({ redraw: false });
  applyFilters();
  resetLayout(visibleNodes.length ? visibleNodes : graph.nodes);
  startSimulation();
  fitToView();
}

function applyFilters() {
  const term = searchTerm.trim().toLowerCase();
  visibleNodes = graph.nodes.filter((node) => {
    if (focusNodeIds && !focusNodeIds.has(node.id)) return false;
    if (!activeTypes.has(node.type)) return false;
    if (!term) return true;
    return JSON.stringify([node.id, node.label, node.type, node.meta]).toLowerCase().includes(term);
  });
  const ids = new Set(visibleNodes.map((node) => node.id));
  visibleEdges = graph.edges.filter((edge) => {
    if (!ids.has(edge.source) || !ids.has(edge.target)) return false;
    if (focusEdgeKeys && !focusEdgeKeys.has(edgeKey(edge))) return false;
    return true;
  });
  nodeCount.textContent = visibleNodes.length;
  edgeCount.textContent = visibleEdges.length;
  moduleCount.textContent = visibleNodes.filter((n) => n.type === "PackageModule").length;
  if (selectedNode && !ids.has(selectedNode.id)) {
    selectedNode = null;
    clearActiveFlow();
    renderDetails(null);
  }
  updateFocusBanner();
  draw();
}

function focusRelatedTo(node) {
  if (!node) return;
  applyTraceFocus(node, collectDirectRelations(node.id), "直接相关");
}

function traceFromNode(node, direction) {
  if (!node) return;
  const labels = { down: "向下追溯", up: "向上追溯", both: "双向追溯" };
  applyTraceFocus(node, collectTraceRelations(node.id, direction), labels[direction] || "追溯");
}

function applyTraceFocus(node, related, modeLabel) {
  focusNodeId = node.id;
  focusNodeIds = related.nodeIds;
  focusEdgeKeys = related.edgeKeys;
  setSelectedNode(node);
  searchTerm = "";
  searchInput.value = "";
  setAllTypeFiltersActive();
  hideContextMenu();
  applyFilters();
  resetLayout(visibleNodes);
  startSimulation();
  fitToView();
  focusText.textContent = `${modeLabel}：${node.label}，${focusNodeIds.size} 个节点，${focusEdgeKeys.size} 条关系`;
}

function collectDirectRelations(startId) {
  const nodeIds = new Set([startId]);
  const edgeKeys = new Set();
  for (const edge of graph.edges) {
    if (edge.source === startId || edge.target === startId) {
      nodeIds.add(edge.source);
      nodeIds.add(edge.target);
      edgeKeys.add(edgeKey(edge));
    }
  }
  return { nodeIds, edgeKeys };
}

function collectTraceRelations(startId, direction) {
  const nodeIds = new Set([startId]);
  const edgeKeys = new Set();
  const queue = [startId];
  while (queue.length) {
    const current = queue.shift();
    for (const edge of graph.edges) {
      if (excludedTraceEdges.has(edge.type)) continue;
      const down = (direction === "down" || direction === "both") && edge.source === current;
      const up = (direction === "up" || direction === "both") && edge.target === current;
      if (!down && !up) continue;
      const next = down ? edge.target : edge.source;
      edgeKeys.add(edgeKey(edge));
      if (!nodeIds.has(next)) {
        nodeIds.add(next);
        queue.push(next);
      }
    }
  }
  return { nodeIds, edgeKeys };
}

function edgeKey(edge) {
  return `${edge.source}\u0000${edge.type}\u0000${edge.target}\u0000${JSON.stringify(edge.meta || {})}`;
}

function setSelectedNode(node) {
  selectedNode = node;
  updateActiveFlowForNode(node);
  renderDetails(node);
}

function updateActiveFlowForNode(node) {
  activeFlow = findFlowForNode(node);
  activeFlowStepByNode = new Map();
  activeFlowEdgeKeys = new Set();
  if (!activeFlow) {
    renderFlowOverlay(null);
    return;
  }
  for (const step of activeFlow.steps || []) {
    if (!step.node || !graph.nodes.some((nodeItem) => nodeItem.id === step.node)) continue;
    if (!activeFlowStepByNode.has(step.node)) {
      activeFlowStepByNode.set(step.node, step);
    }
    const evidence = step.evidence || {};
    if (evidence.source && evidence.target) {
      for (const edge of graph.edges) {
        if (edge.source === evidence.source && edge.target === evidence.target) {
          if (!evidence.edgeType || edge.type === evidence.edgeType) {
            activeFlowEdgeKeys.add(edgeKey(edge));
          }
        }
      }
    }
  }
  renderFlowOverlay(activeFlow);
}

function clearActiveFlow() {
  activeFlow = null;
  activeFlowStepByNode = new Map();
  activeFlowEdgeKeys = new Set();
  renderFlowOverlay(null);
}

function renderFlowOverlay(flow) {
  if (!flow || !flow.steps?.length) {
    flowOverlay.hidden = true;
    flowOverlayTitle.textContent = "";
    flowOverlayMeta.textContent = "";
    flowOverlaySteps.innerHTML = "";
    return;
  }
  flowOverlay.hidden = false;
  flowOverlayTitle.textContent = flow.label || flow.api;
  flowOverlayMeta.textContent = `${flow.stepCount || flow.steps.length} 个步骤`;
  flowOverlaySteps.innerHTML = flow.steps
    .map((step) => {
      const nodeExists = graph.nodes.some((node) => node.id === step.node);
      const current = selectedNode && selectedNode.id === step.node ? " current" : "";
      const disabled = nodeExists ? "" : " disabled";
      const condition = step.condition ? `<span>if ${escapeHtml(step.condition)}</span>` : "";
      return `
        <button class="flow-step-card${current}${disabled}" type="button" data-node-id="${escapeHtml(step.node || "")}" ${nodeExists ? "" : "disabled"}>
          <strong>${escapeHtml(step.order)}</strong>
          <span>${escapeHtml(step.action || step.type)}</span>
          <em>${escapeHtml(step.label || step.node || "")}</em>
          ${condition}
        </button>
      `;
    })
    .join("");
}

function focusFlowStepNode(nodeId) {
  const node = graph.nodes.find((item) => item.id === nodeId);
  if (!node) return;
  setSelectedNode(node);
  centerNode(node);
  draw();
}

function centerNode(node) {
  const rect = canvas.getBoundingClientRect();
  transform.x = rect.width / 2 - node.x * transform.scale;
  transform.y = rect.height / 2 - node.y * transform.scale;
}

function clearRelationFocus(options = {}) {
  focusNodeId = null;
  focusNodeIds = null;
  focusEdgeKeys = null;
  clearActiveFlow();
  hideContextMenu();
  if (options.redraw !== false) {
    applyFilters();
    startSimulation();
  }
}

function updateFocusBanner() {
  if (!focusNodeId || !focusNodeIds) {
    focusBanner.hidden = true;
    focusText.textContent = "";
    return;
  }
  const node = graph.nodes.find((item) => item.id === focusNodeId);
  focusBanner.hidden = false;
  focusText.textContent = `已聚焦：${node ? node.label : focusNodeId}，${focusNodeIds.size} 个相关节点`;
}

function setAllTypeFiltersActive() {
  activeTypes = new Set([...new Set(graph.nodes.map((n) => n.type))]);
  syncTypeFilterChips();
}

function resetLayout(nodes = graph.nodes) {
  const rect = canvas.getBoundingClientRect();
  const cx = rect.width / 2;
  const cy = rect.height / 2;
  const total = nodes.length || 1;
  nodes.forEach((node, index) => {
    const angle = (Math.PI * 2 * index) / total;
    const ring = 100 + (index % 9) * 26;
    node.x = cx + Math.cos(angle) * ring;
    node.y = cy + Math.sin(angle) * ring;
    node.vx = 0;
    node.vy = 0;
  });
  transform = { x: 0, y: 0, scale: 1 };
}

function startSimulation() {
  running = true;
  let ticks = 0;
  cancelAnimationFrame(animationId);
  function step() {
    if (!running) return;
    simulate();
    draw();
    ticks += 1;
    if (ticks < 900) animationId = requestAnimationFrame(step);
    else running = false;
  }
  animationId = requestAnimationFrame(step);
}

function simulate() {
  const nodeById = new Map(graph.nodes.map((node) => [node.id, node]));
  const rect = canvas.getBoundingClientRect();
  const centerX = rect.width / 2;
  const centerY = rect.height / 2;

  for (let i = 0; i < visibleNodes.length; i++) {
    const a = visibleNodes[i];
    for (let j = i + 1; j < visibleNodes.length; j++) {
      const b = visibleNodes[j];
      const dx = a.x - b.x || 0.01;
      const dy = a.y - b.y || 0.01;
      const distSq = dx * dx + dy * dy;
      const force = Math.min(4200 / distSq, 1.6);
      a.vx += dx * force * 0.006;
      a.vy += dy * force * 0.006;
      b.vx -= dx * force * 0.006;
      b.vy -= dy * force * 0.006;
    }
  }

  for (const edge of visibleEdges) {
    const a = nodeById.get(edge.source);
    const b = nodeById.get(edge.target);
    if (!a || !b) continue;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const dist = Math.hypot(dx, dy) || 1;
    const target = edge.type === "contains" ? 95 : 150;
    const force = (dist - target) * 0.004;
    a.vx += (dx / dist) * force;
    a.vy += (dy / dist) * force;
    b.vx -= (dx / dist) * force;
    b.vy -= (dy / dist) * force;
  }

  for (const node of visibleNodes) {
    node.vx += (centerX - node.x) * 0.0009;
    node.vy += (centerY - node.y) * 0.0009;
    node.vx *= 0.88;
    node.vy *= 0.88;
    if (pointer.node !== node) {
      node.x += node.vx;
      node.y += node.vy;
    }
  }
}

function draw() {
  const rect = canvas.getBoundingClientRect();
  ctx.clearRect(0, 0, rect.width, rect.height);
  ctx.save();
  ctx.translate(transform.x, transform.y);
  ctx.scale(transform.scale, transform.scale);

  const nodeById = new Map(graph.nodes.map((node) => [node.id, node]));
  ctx.lineWidth = 1 / transform.scale;
  for (const edge of visibleEdges) {
    const a = nodeById.get(edge.source);
    const b = nodeById.get(edge.target);
    if (!a || !b) continue;
    drawArrowEdge(a, b, edge, activeFlowEdgeKeys.has(edgeKey(edge)));
  }

  for (const node of visibleNodes) {
    const selected = selectedNode && selectedNode.id === node.id;
    const flowStep = activeFlowStepByNode.get(node.id);
    if (flowStep) {
      ctx.beginPath();
      ctx.fillStyle = "rgba(245, 158, 11, 0.12)";
      ctx.strokeStyle = "#f59e0b";
      ctx.lineWidth = 2.5 / transform.scale;
      ctx.arc(node.x, node.y, node.radius + 8 / transform.scale, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.fillStyle = colorFor(node.type);
    ctx.strokeStyle = selected ? "#111827" : flowStep ? "#f59e0b" : "#ffffff";
    ctx.lineWidth = selected ? 3 / transform.scale : 1.5 / transform.scale;
    ctx.arc(node.x, node.y, node.radius, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    if (flowStep) {
      drawFlowBadge(node, flowStep.order);
    }
  }

  ctx.font = `${Math.max(10, 12 / transform.scale)}px Segoe UI, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (const node of visibleNodes) {
    const label = trimLabel(node.label);
    const y = node.y + node.radius + 4 / transform.scale;
    const metrics = ctx.measureText(label);
    const padX = 4 / transform.scale;
    const padY = 2 / transform.scale;
    ctx.fillStyle = "rgba(255,255,255,0.82)";
    ctx.fillRect(
      node.x - metrics.width / 2 - padX,
      y - padY,
      metrics.width + padX * 2,
      Math.max(12, 12 / transform.scale) + padY * 2
    );
    ctx.fillStyle = "#1f2937";
    ctx.fillText(label, node.x, y);
  }
  ctx.restore();
}

function drawArrowEdge(source, target, edge, highlighted = false) {
  const dx = target.x - source.x;
  const dy = target.y - source.y;
  const dist = Math.hypot(dx, dy) || 1;
  const ux = dx / dist;
  const uy = dy / dist;
  const startX = source.x + ux * (source.radius + 2 / transform.scale);
  const startY = source.y + uy * (source.radius + 2 / transform.scale);
  const endX = target.x - ux * (target.radius + 4 / transform.scale);
  const endY = target.y - uy * (target.radius + 4 / transform.scale);
  const arrowSize = Math.max(6, 8 / transform.scale);

  ctx.beginPath();
  ctx.strokeStyle = highlighted ? "#f59e0b" : edge.type === "contains" ? "rgba(31,122,140,0.35)" : "rgba(73,83,97,0.42)";
  ctx.fillStyle = ctx.strokeStyle;
  ctx.lineWidth = highlighted ? 3 / transform.scale : 1 / transform.scale;
  ctx.moveTo(startX, startY);
  ctx.lineTo(endX, endY);
  ctx.stroke();

  const angle = Math.atan2(endY - startY, endX - startX);
  ctx.beginPath();
  ctx.moveTo(endX, endY);
  ctx.lineTo(endX - arrowSize * Math.cos(angle - Math.PI / 6), endY - arrowSize * Math.sin(angle - Math.PI / 6));
  ctx.lineTo(endX - arrowSize * Math.cos(angle + Math.PI / 6), endY - arrowSize * Math.sin(angle + Math.PI / 6));
  ctx.closePath();
  ctx.fill();

  drawEdgeLabel(edge.type, (startX + endX) / 2, (startY + endY) / 2, angle, highlighted);
}

function drawFlowBadge(node, order) {
  const text = String(order);
  const radius = Math.max(7, 9 / transform.scale);
  const x = node.x + node.radius + 4 / transform.scale;
  const y = node.y - node.radius - 4 / transform.scale;
  ctx.beginPath();
  ctx.fillStyle = "#f59e0b";
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 1.5 / transform.scale;
  ctx.arc(x, y, radius, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = "#111827";
  ctx.font = `700 ${Math.max(8, 10 / transform.scale)}px Segoe UI, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(text, x, y);
}

function drawEdgeLabel(label, x, y, angle, highlighted = false) {
  const text = trimEdgeLabel(label);
  const fontSize = Math.max(9, 10 / transform.scale);
  ctx.save();
  ctx.translate(x, y);
  const readableAngle = Math.abs(angle) > Math.PI / 2 ? angle + Math.PI : angle;
  ctx.rotate(readableAngle);
  ctx.font = `${fontSize}px Segoe UI, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const metrics = ctx.measureText(text);
  const padX = 4 / transform.scale;
  const padY = 2 / transform.scale;
  ctx.fillStyle = highlighted ? "rgba(255,247,237,0.95)" : "rgba(255,255,255,0.88)";
  ctx.fillRect(-metrics.width / 2 - padX, -fontSize / 2 - padY, metrics.width + padX * 2, fontSize + padY * 2);
  ctx.fillStyle = highlighted ? "#92400e" : "#4b5563";
  ctx.fillText(text, 0, 0);
  ctx.restore();
}

function trimEdgeLabel(label) {
  const text = String(label || "");
  return text.length > 26 ? `${text.slice(0, 24)}...` : text;
}

function colorFor(type) {
  return colors[type] || colors.Class;
}

function trimLabel(label) {
  const text = String(label || "");
  return text.length > 40 ? `${text.slice(0, 38)}...` : text;
}

function screenToWorld(x, y) {
  return { x: (x - transform.x) / transform.scale, y: (y - transform.y) / transform.scale };
}

function findNodeAt(x, y) {
  const point = screenToWorld(x, y);
  for (let i = visibleNodes.length - 1; i >= 0; i--) {
    const node = visibleNodes[i];
    if (Math.hypot(point.x - node.x, point.y - node.y) <= node.radius + 4) return node;
  }
  return null;
}

function renderDetails(node) {
  if (!node) {
    detailsBody.className = "details-body muted";
    detailsBody.textContent = "点击图中的节点查看详情。";
    return;
  }
  detailsBody.className = "details-body";
  const related = graph.edges
    .filter((edge) => edge.source === node.id || edge.target === node.id)
    .slice(0, 80)
    .map((edge) => {
      const direction = edge.source === node.id ? "->" : "<-";
      const otherId = edge.source === node.id ? edge.target : edge.source;
      const other = graph.nodes.find((item) => item.id === otherId);
      return `${edge.type} ${direction} ${other ? other.label : otherId}`;
    });

  detailsBody.innerHTML = `
    <dl>
      <dt>名称</dt><dd>${escapeHtml(node.label)}</dd>
      <dt>类型</dt><dd>${escapeHtml(node.type)}</dd>
      <dt>ID</dt><dd>${escapeHtml(node.id)}</dd>
      ${node.meta.businessName ? `<dt>业务名称</dt><dd>${escapeHtml(node.meta.businessName)}</dd>` : ""}
      ${node.meta.businessDescription ? `<dt>业务描述</dt><dd>${escapeHtml(node.meta.businessDescription)}</dd>` : ""}
      ${node.meta.package ? `<dt>包</dt><dd>${escapeHtml(node.meta.package)}</dd>` : ""}
      ${node.meta.relativePath ? `<dt>文件</dt><dd>${escapeHtml(node.meta.relativePath)}</dd>` : ""}
      ${node.meta.path ? `<dt>路径</dt><dd>${escapeHtml(node.meta.path)}</dd>` : ""}
      ${node.meta.line ? `<dt>行号</dt><dd>${escapeHtml(node.meta.line)}</dd>` : ""}
      ${node.meta.method ? `<dt>方法</dt><dd>${escapeHtml(node.meta.method)}</dd>` : ""}
      ${node.meta.signature ? `<dt>签名</dt><dd>${escapeHtml(node.meta.signature)}</dd>` : ""}
      ${node.meta.returnType ? `<dt>返回</dt><dd>${escapeHtml(node.meta.returnType)}</dd>` : ""}
      ${renderStorageSummary(node)}
      ${renderInfraSummary(node)}
      ${renderContractSummary(node)}
      ${node.meta.docSources?.length ? `<dt>文档来源</dt><dd>${escapeHtml(node.meta.docSources.map((source) => source.file).join(", "))}</dd>` : ""}
      ${renderMetaSummary(node)}
    </dl>
    ${renderCrossServiceDetails(node)}
    ${renderFlowDetails(node)}
    <div class="edge-list">${related.length ? related.map(escapeHtml).join("<br>") : "暂无关系"}</div>
  `;
}

function renderInfraSummary(node) {
  if (!["RedisKey", "LocalCache", "TTL", "Middleware"].includes(node.type)) return "";
  const meta = node.meta || {};
  const pairs = [
    ["常量", meta.constant],
    ["Key Pattern", meta.keyPattern],
    ["值类型", meta.valueType],
    ["缓存名", meta.cacheName],
    ["TTL", meta.ttlExpression || meta.ttlSeconds],
    ["定义类", meta.definedIn],
    ["定义位置", formatEvidence({ file: meta.definitionPath, line: meta.definitionLine })],
    ["解析状态", meta.resolution],
  ];
  return pairs
    .filter(([, value]) => value !== undefined && value !== null && value !== "")
    .map(([label, value]) => `<dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd>`)
    .join("");
}

function renderStorageSummary(node) {
  if (!["DM", "DatabaseTable", "Entity", "SQL"].includes(node.type)) return "";
  const meta = node.meta || {};
  const pairs = [
    ["Storage Type", displayType(node.type)],
    ["Table", meta.table || (node.type === "DM" || node.type === "DatabaseTable" ? node.label : "")],
    ["Entity", meta.entity],
    ["Database", meta.database],
    ["Operation", meta.operation],
    ["Mapper", meta.mapper],
    ["Source", meta.source],
    ["Implicit", meta.implicit ? "Yes (BaseMapper)" : undefined],
    ["Module", meta.module],
    ["File", meta.relativePath || meta.path],
    ["Service", meta.service],
  ];
  return pairs
    .filter(([, value]) => value !== undefined && value !== null && value !== "")
    .map(([label, value]) => `<dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd>`)
    .join("");
}

function renderMetaSummary(node) {
  const meta = node.meta || {};
  const hidden = new Set([
    "businessName",
    "businessDescription",
    "package",
    "relativePath",
    "path",
    "line",
    "method",
    "signature",
    "returnType",
    "request",
    "response",
    "parameters",
    "input",
    "output",
    "docSources",
    "constant",
    "constantKind",
    "preferredRelation",
    "keyPattern",
    "valueType",
    "cacheName",
    "ttlExpression",
    "ttlSeconds",
    "definedIn",
    "definitionPath",
    "definitionLine",
  ]);
  const rows = Object.entries(meta)
    .filter(([key, value]) => !hidden.has(key) && value !== undefined && value !== null && value !== "")
    .slice(0, 40);
  if (!rows.length) return "";
  return `
    <dt>元数据</dt>
    <dd class="meta-grid">
      ${rows.map(([key, value]) => `<span>${escapeHtml(key)}</span><code>${escapeHtml(formatMetaValue(value))}</code>`).join("")}
    </dd>
  `;
}

function formatMetaValue(value) {
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return value;
  return JSON.stringify(value);
}

function renderCrossServiceDetails(node) {
  const links = (rawData?.crossServiceLinks || []).filter((link) => link.source === node.id || link.target === node.id);
  if (!links.length) return "";
  return `
    <section class="cross-service-section">
      <h3>跨服务关系</h3>
      <ul>
        ${links.map((link) => `
          <li>
            <strong>${escapeHtml(link.sourceService || "")} -> ${escapeHtml(link.targetService || "")}</strong>
            <span>${escapeHtml(link.client || link.protocol || "calls_external_api")}</span>
            ${link.description ? `<em>${escapeHtml(link.description)}</em>` : ""}
            ${link.evidence ? `<small>${escapeHtml(formatEvidence(link.evidence))}</small>` : ""}
          </li>
        `).join("")}
      </ul>
    </section>
  `;
}

function formatEvidence(evidence) {
  if (!evidence) return "";
  if (typeof evidence === "string") return evidence;
  const file = evidence.file || evidence.path;
  if (!file) return "";
  return evidence.line ? `${file}:${evidence.line}` : file;
}

function renderContractSummary(node) {
  const request = node.meta.request;
  const parameters = node.meta.parameters || request?.parameters || [];
  const response = node.meta.response || node.meta.output;
  const parts = [];
  if (parameters.length) {
    parts.push(`<dt>入参</dt><dd>${parameters.map(formatParam).join("<br>")}</dd>`);
  } else if (node.type === "API" || String(node.type || "").endsWith("Method")) {
    parts.push("<dt>入参</dt><dd>无</dd>");
  }
  if (response?.type) {
    parts.push(`<dt>出参</dt><dd>${escapeHtml(response.type)}</dd>`);
  }
  return parts.join("");
}

function formatParam(param) {
  const source = param.source && param.source !== "java" ? `[${param.source}] ` : "";
  const ann = (param.annotations || [])
    .map((item) => item.value ? `@${item.name}(${item.value})` : `@${item.name}`)
    .join(" ");
  return `${escapeHtml(source)}<strong>${escapeHtml(param.name)}</strong>: ${escapeHtml(param.type)}${ann ? ` <span class="muted">${escapeHtml(ann)}</span>` : ""}`;
}

function renderFlowDetails(node) {
  const flow = findFlowForNode(node);
  if (!flow) return "";
  const title = node.type === "API" ? "调用顺序" : "相关调用顺序";
  const steps = (flow.steps || []).slice(0, 140).map((step) => {
    const condition = step.condition ? `<span class="flow-condition">if ${escapeHtml(step.condition)}</span>` : "";
    const evidence = step.evidence?.file
      ? `<span class="flow-evidence">${escapeHtml(step.evidence.file)}${step.evidence.line ? `:${escapeHtml(step.evidence.line)}` : ""}</span>`
      : "";
    return `
      <li class="${step.node === node.id ? "current" : ""}">
        <span class="flow-order">${escapeHtml(step.order)}</span>
        <div>
          <strong>${escapeHtml(step.action || step.type)}</strong>
          <span>${escapeHtml(step.label || step.node)}</span>
          ${condition}
          ${evidence}
        </div>
      </li>
    `;
  });
  return `
    <section class="flow-section">
      <h3>${title}</h3>
      <div class="flow-api">${escapeHtml(flow.label || flow.api)}</div>
      <ol class="flow-list">${steps.join("")}</ol>
    </section>
  `;
}

function findFlowForNode(node) {
  const flows = rawData?.flows || [];
  if (!flows.length || !node) return null;
  if (node.type === "API") {
    return flows.find((flow) => flow.api === node.id) || null;
  }
  return flows.find((flow) => (flow.steps || []).some((step) => step.node === node.id)) || null;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function fitToView() {
  if (!visibleNodes.length) return;
  const rect = canvas.getBoundingClientRect();
  const xs = visibleNodes.map((n) => n.x);
  const ys = visibleNodes.map((n) => n.y);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const width = Math.max(1, maxX - minX + 80);
  const height = Math.max(1, maxY - minY + 80);
  const scale = Math.min(rect.width / width, rect.height / height, 1.8);
  transform.scale = scale;
  transform.x = rect.width / 2 - ((minX + maxX) / 2) * scale;
  transform.y = rect.height / 2 - ((minY + maxY) / 2) * scale;
  draw();
}

function showContextMenu(x, y, node) {
  contextNode = node;
  setSelectedNode(node);
  const menuWidth = 170;
  const menuHeight = 190;
  contextMenu.style.left = `${Math.max(8, Math.min(x, window.innerWidth - menuWidth - 8))}px`;
  contextMenu.style.top = `${Math.max(8, Math.min(y, window.innerHeight - menuHeight - 8))}px`;
  contextMenu.hidden = false;
  draw();
}

function hideContextMenu() {
  contextMenu.hidden = true;
  contextNode = null;
}

fileInput.addEventListener("change", (event) => {
  const file = event.target.files?.[0];
  if (file) readFile(file);
});

dropZone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropZone.classList.add("dragover");
});

dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));

dropZone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropZone.classList.remove("dragover");
  const file = event.dataTransfer.files?.[0];
  if (file) readFile(file);
});

loadSampleBtn.addEventListener("click", loadDefaultScan);

searchInput.addEventListener("input", () => {
  searchTerm = searchInput.value;
  applyFilters();
});

showDbBtn.addEventListener("click", () => showOnlyTypes(dbTypes));
showRedisBtn.addEventListener("click", () => showOnlyTypes(redisTypes));
showCacheBtn.addEventListener("click", () => showOnlyTypes(localCacheTypes));
showInfraBtn.addEventListener("click", () => showOnlyTypes(infraTypes));
showAllTypesBtn.addEventListener("click", () => {
  setAllTypeFiltersActive();
  clearRelationFocus({ redraw: false });
  applyFilters();
  resetLayout(graph.nodes);
  startSimulation();
  fitToView();
});

fitBtn.addEventListener("click", fitToView);

resetBtn.addEventListener("click", () => {
  resetLayout(visibleNodes.length ? visibleNodes : graph.nodes);
  startSimulation();
});

clearFocusBtn.addEventListener("click", () => clearRelationFocus());
showRelatedBtn.addEventListener("click", () => focusRelatedTo(contextNode));
traceDownBtn.addEventListener("click", () => traceFromNode(contextNode, "down"));
traceUpBtn.addEventListener("click", () => traceFromNode(contextNode, "up"));
traceBothBtn.addEventListener("click", () => traceFromNode(contextNode, "both"));
showAllFromMenuBtn.addEventListener("click", () => clearRelationFocus());
closeFlowOverlayBtn.addEventListener("click", () => {
  clearActiveFlow();
  draw();
});
flowOverlaySteps.addEventListener("click", (event) => {
  const button = event.target.closest(".flow-step-card");
  if (!button || button.disabled) return;
  focusFlowStepNode(button.dataset.nodeId);
});

document.addEventListener("click", (event) => {
  if (!contextMenu.hidden && !contextMenu.contains(event.target)) hideContextMenu();
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") hideContextMenu();
});

canvas.addEventListener("contextmenu", (event) => {
  event.preventDefault();
  const node = findNodeAt(event.offsetX, event.offsetY);
  if (node) showContextMenu(event.clientX, event.clientY, node);
  else hideContextMenu();
});

canvas.addEventListener("pointerdown", (event) => {
  if (event.button === 2) return;
  hideContextMenu();
  canvas.setPointerCapture(event.pointerId);
  const node = findNodeAt(event.offsetX, event.offsetY);
  pointer = {
    down: true,
    mode: node ? "node" : "pan",
    node,
    lastX: event.offsetX,
    lastY: event.offsetY,
  };
  canvas.classList.add("dragging");
  if (node) {
    setSelectedNode(node);
    draw();
  }
});

canvas.addEventListener("pointermove", (event) => {
  if (!pointer.down) return;
  const dx = event.offsetX - pointer.lastX;
  const dy = event.offsetY - pointer.lastY;
  pointer.lastX = event.offsetX;
  pointer.lastY = event.offsetY;
  if (pointer.mode === "node" && pointer.node) {
    pointer.node.x += dx / transform.scale;
    pointer.node.y += dy / transform.scale;
    pointer.node.vx = 0;
    pointer.node.vy = 0;
    running = true;
    simulate();
  } else {
    transform.x += dx;
    transform.y += dy;
  }
  draw();
});

canvas.addEventListener("pointerup", () => {
  pointer.down = false;
  pointer.node = null;
  canvas.classList.remove("dragging");
});

canvas.addEventListener("wheel", (event) => {
  event.preventDefault();
  const before = screenToWorld(event.offsetX, event.offsetY);
  const factor = event.deltaY > 0 ? 0.9 : 1.1;
  transform.scale = Math.max(0.16, Math.min(4, transform.scale * factor));
  transform.x = event.offsetX - before.x * transform.scale;
  transform.y = event.offsetY - before.y * transform.scale;
  draw();
}, { passive: false });

window.addEventListener("resize", resizeCanvas);
resizeCanvas();
