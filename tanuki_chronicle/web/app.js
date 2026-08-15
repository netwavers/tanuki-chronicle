/**
 * TANUKI Chronicle - World Tree Web Dashboard JavaScript Engine (v0.1)
 * High-performance DAG & Merkle Lineage Visualizer
 */

(function() {
  'use strict';

  // --- Core State ---
  const state = {
    runs: [],
    currentRunId: null,
    traceData: null,
    events: [],
    eventsMap: new Map(),
    dagNodes: [],
    dagEdges: [],
    artifactsMap: new Map(),
    stagesMap: new Map(),
    
    // Selection & Lineage
    selectedNodeId: null,
    activeLineageArtifactId: null,
    lineageAncestorEventIds: new Set(),
    lineageAncestorArtifactIds: new Set(),

    // Viewport & Transform
    transform: { x: 80, y: 80, k: 1 },
    isPanning: false,
    panStart: { x: 0, y: 0 },
    layoutDirection: 'TB', // 'TB' (Top-to-Bottom) or 'LR' (Left-to-Right)
    
    // Filters & Search
    filters: {
      stage: null,
      agent: null,
      type: null,
      status: null,
      search: ''
    },
    searchResults: [],
    searchIndex: -1,

    // UI Toggles
    livePolling: false,
    pollInterval: null,
    isMinimapVisible: true,
    isTimelineCollapsed: false,
    theme: 'dark'
  };

  // --- Constants & Node Dimensions ---
  const NODE_WIDTH = 220;
  const NODE_HEIGHT = 80;
  const RANK_SEPARATION = 90;
  const SIBLING_SEPARATION = 40;

  // --- Preset Demo Traces ---
  const DEMO_TRACES = {
    complex: generateComplexDemoTrace(),
    hypothesis: generateHypothesisDemoTrace()
  };

  // --- DOM Elements Cache ---
  const dom = {};

  function initDomElements() {
    dom.runSelect = document.getElementById('run-select');
    dom.btnRefresh = document.getElementById('btn-refresh');
    dom.toggleLive = document.getElementById('toggle-live-polling');
    dom.liveIndicator = document.getElementById('live-indicator');
    dom.headerStats = document.getElementById('header-stats');
    dom.statEventsCount = document.getElementById('stat-events-count');
    dom.statStagesCount = document.getElementById('stat-stages-count');
    dom.statArtifactsCount = document.getElementById('stat-artifacts-count');
    dom.statStatusText = document.getElementById('stat-status-text');
    dom.statStatusPill = document.getElementById('stat-status-pill');

    dom.btnLayoutToggle = document.getElementById('btn-layout-toggle');
    dom.layoutDirectionLabel = document.getElementById('layout-direction-label');
    dom.btnExportMenu = document.getElementById('btn-export-menu');
    dom.exportDropdown = document.getElementById('export-dropdown');
    dom.btnOpenImport = document.getElementById('btn-open-import');
    dom.btnToggleTimeline = document.getElementById('btn-toggle-timeline');
    dom.btnThemeToggle = document.getElementById('btn-theme-toggle');

    dom.lineageBanner = document.getElementById('lineage-banner');
    dom.lineageTargetName = document.getElementById('lineage-target-name');
    dom.lineageTargetHash = document.getElementById('lineage-target-hash');
    dom.lineageAncestorCount = document.getElementById('lineage-ancestor-count');
    dom.lineageParentArtCount = document.getElementById('lineage-parent-art-count');
    dom.btnClearLineage = document.getElementById('btn-clear-lineage');
    dom.btnExportLineage = document.getElementById('btn-export-lineage');

    dom.mainWorkspace = document.getElementById('main-workspace');
    dom.graphViewport = document.getElementById('graph-viewport-container');
    dom.svg = document.getElementById('world-tree-svg');
    dom.svgTransformGroup = document.getElementById('svg-transform-group');
    dom.svgStagesLayer = document.getElementById('svg-stages-layer');
    dom.svgEdgesLayer = document.getElementById('svg-edges-layer');
    dom.svgNodesLayer = document.getElementById('svg-nodes-layer');
    dom.graphTooltip = document.getElementById('graph-tooltip');
    
    dom.minimapContainer = document.getElementById('minimap-container');
    dom.minimapSvg = document.getElementById('minimap-svg');
    dom.minimapIndicator = document.getElementById('minimap-viewport-indicator');
    dom.canvasOverlay = document.getElementById('canvas-overlay-state');

    // Controls
    dom.searchInput = document.getElementById('graph-search-input');
    dom.searchCounter = document.getElementById('search-counter');
    dom.btnSearchPrev = document.getElementById('btn-search-prev');
    dom.btnSearchNext = document.getElementById('btn-search-next');
    dom.btnSearchClear = document.getElementById('btn-search-clear');
    dom.btnZoomIn = document.getElementById('btn-zoom-in');
    dom.btnZoomOut = document.getElementById('btn-zoom-out');
    dom.btnZoomFit = document.getElementById('btn-zoom-fit');
    dom.btnZoomReset = document.getElementById('btn-zoom-reset');
    dom.zoomLevelIndicator = document.getElementById('zoom-level-indicator');
    dom.btnToggleMinimap = document.getElementById('btn-toggle-minimap');

    // Filters
    dom.btnFilterStage = document.getElementById('btn-filter-stage');
    dom.stageFilterMenu = document.getElementById('stage-filter-menu');
    dom.filterStageLabel = document.getElementById('filter-stage-label');
    dom.btnFilterAgent = document.getElementById('btn-filter-agent');
    dom.agentFilterMenu = document.getElementById('agent-filter-menu');
    dom.filterAgentLabel = document.getElementById('filter-agent-label');
    dom.btnFilterType = document.getElementById('btn-filter-type');
    dom.typeFilterMenu = document.getElementById('type-filter-menu');
    dom.filterTypeLabel = document.getElementById('filter-type-label');
    dom.btnFilterStatus = document.getElementById('btn-filter-status');
    dom.statusFilterMenu = document.getElementById('status-filter-menu');
    dom.filterStatusLabel = document.getElementById('filter-status-label');
    dom.btnResetFilters = document.getElementById('btn-reset-filters');

    // Inspector
    dom.inspector = document.getElementById('inspector-drawer');
    dom.btnCloseInspector = document.getElementById('btn-close-inspector');
    dom.insTitle = document.getElementById('ins-title');
    dom.insSubtitle = document.getElementById('ins-subtitle');
    dom.insTypeIcon = document.getElementById('ins-type-icon');
    dom.tabButtons = document.querySelectorAll('.inspector-tabs .tab-btn');
    dom.tabPanes = document.querySelectorAll('.inspector-body .tab-pane');

    // Overview Tab
    dom.insEventId = document.getElementById('ins-event-id');
    dom.insEventType = document.getElementById('ins-event-type');
    dom.insStageId = document.getElementById('ins-stage-id');
    dom.insAgentName = document.getElementById('ins-agent-name');
    dom.insAgentId = document.getElementById('ins-agent-id');
    dom.insStatusBadge = document.getElementById('ins-status-badge');
    dom.insTimestamp = document.getElementById('ins-timestamp');
    dom.insRelTime = document.getElementById('ins-rel-time');
    dom.insParentsList = document.getElementById('ins-parents-list');
    dom.insChildrenList = document.getElementById('ins-children-list');
    dom.insCustomMetadata = document.getElementById('ins-custom-metadata');

    // Tool & I/O Tab
    dom.insToolContainer = document.getElementById('ins-tool-container');
    dom.insNoToolMsg = document.getElementById('ins-no-tool-msg');
    dom.insToolName = document.getElementById('ins-tool-name');
    dom.insToolDuration = document.getElementById('ins-tool-duration');
    dom.insToolCallId = document.getElementById('ins-tool-call-id');
    dom.insToolArguments = document.getElementById('ins-tool-arguments');
    dom.insToolResult = document.getElementById('ins-tool-result');
    dom.insToolErrorSection = document.getElementById('ins-tool-error-section');
    dom.insToolError = document.getElementById('ins-tool-error');
    dom.btnCopyArgs = document.getElementById('btn-copy-args');
    dom.btnCopyResult = document.getElementById('btn-copy-result');

    // Hypothesis Tab
    dom.insHypoContainer = document.getElementById('ins-hypothesis-container');
    dom.insWtBranch = document.getElementById('ins-wt-branch');
    dom.insWtHypo = document.getElementById('ins-wt-hypo');
    dom.insWtCommit = document.getElementById('ins-wt-commit');
    dom.insWtFalsification = document.getElementById('ins-wt-falsification');
    dom.insWtParentCommits = document.getElementById('ins-wt-parent-commits');

    // Artifact Tab
    dom.insArtifactContainer = document.getElementById('ins-artifact-container');
    dom.insNoArtMsg = document.getElementById('ins-no-art-msg');
    dom.insArtName = document.getElementById('ins-art-name');
    dom.insArtMime = document.getElementById('ins-art-mime');
    dom.insArtHash = document.getElementById('ins-art-hash');
    dom.insArtSize = document.getElementById('ins-art-size');
    dom.btnTraceThisArtifact = document.getElementById('btn-trace-this-artifact');
    dom.insArtInputs = document.getElementById('ins-art-inputs');
    dom.insArtOutputs = document.getElementById('ins-art-outputs');
    dom.insArtContentCode = document.getElementById('ins-art-content-code');
    dom.btnCopyArtifactContent = document.getElementById('btn-copy-artifact-content');
    dom.btnDownloadArtifact = document.getElementById('btn-download-artifact');

    // Timeline
    dom.timelinePanel = document.getElementById('timeline-panel');
    dom.timelineCount = document.getElementById('timeline-count');
    dom.timelineTrack = document.getElementById('timeline-track');
    dom.timelineStagePills = document.getElementById('timeline-stage-pills');
    dom.btnCollapseTimeline = document.getElementById('btn-collapse-timeline');

    // Modals
    dom.importModal = document.getElementById('import-modal');
    dom.btnCloseImportModal = document.getElementById('btn-close-import-modal');
    dom.btnLoadDemoComplex = document.getElementById('btn-load-demo-complex');
    dom.btnLoadDemoHypothesis = document.getElementById('btn-load-demo-hypothesis');
    dom.fileDropZone = document.getElementById('file-drop-zone');
    dom.fileInput = document.getElementById('file-input');

    dom.exportModal = document.getElementById('export-modal');
    dom.btnCloseExportModal = document.getElementById('btn-close-export-modal');
    dom.exportModalTitle = document.getElementById('export-modal-title');
    dom.exportFormatBadge = document.getElementById('export-format-badge');
    dom.exportTextArea = document.getElementById('export-text-area');
    dom.btnCopyExportText = document.getElementById('btn-copy-export-text');
    dom.btnExportStandaloneHtml = document.getElementById('btn-export-standalone-html');
    dom.btnExportMermaid = document.getElementById('btn-export-mermaid');
    dom.btnExportMarkdown = document.getElementById('btn-export-markdown');
    dom.btnExportJson = document.getElementById('btn-export-json');
  }

  // --- Initialization ---
  document.addEventListener('DOMContentLoaded', () => {
    initDomElements();
    setupEventListeners();
    setupDropZone();
    loadRuns();
  });

  // --- API & Data Loading ---
  async function loadRuns() {
    if (window.__EMBEDDED_CHRONICLE_TRACE__) {
      const embedded = window.__EMBEDDED_CHRONICLE_TRACE__;
      state.runs = [{ run_id: embedded.run_id, event_count: (embedded.events || []).length }];
      populateRunSelect(state.runs);
      dom.runSelect.value = embedded.run_id;
      processTraceData(embedded);
      hideLoading();
      return;
    }

    try {
      showLoading('Loading runs list...');
      const response = await fetch('/api/runs');
      if (response.ok) {
        const data = await response.json();
        state.runs = data.runs || [];
        populateRunSelect(state.runs);
        if (state.runs.length > 0) {
          const firstRun = state.runs[0].run_id;
          loadRunData(firstRun);
        } else {
          // Fallback to rich demo trace if no runs in store
          loadDemoTrace('complex');
        }
      } else {
        // Standalone mode or API unavailable
        loadDemoTrace('complex');
      }
    } catch (e) {
      console.warn('API /api/runs unavailable, defaulting to demo trace.', e);
      loadDemoTrace('complex');
    } finally {
      hideLoading();
    }
  }

  function populateRunSelect(runs) {
    dom.runSelect.innerHTML = '';
    if (!runs || runs.length === 0) {
      const opt = document.createElement('option');
      opt.value = 'demo-complex';
      opt.textContent = '🌟 Demo: SeaCafe Full Pipeline';
      dom.runSelect.appendChild(opt);
      return;
    }

    runs.forEach(r => {
      const opt = document.createElement('option');
      opt.value = r.run_id;
      const count = r.event_count !== undefined ? ` (${r.event_count} events)` : '';
      opt.textContent = `${r.run_id}${count}`;
      dom.runSelect.appendChild(opt);
    });
  }

  async function loadRunData(runId) {
    state.currentRunId = runId;
    dom.runSelect.value = runId;
    clearLineageMode();

    if (runId === 'demo-complex') {
      processTraceData(DEMO_TRACES.complex);
      return;
    }
    if (runId === 'demo-hypothesis') {
      processTraceData(DEMO_TRACES.hypothesis);
      return;
    }

    try {
      showLoading(`Loading trace ${runId}...`);
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}`);
      if (!response.ok) throw new Error(`HTTP error ${response.status}`);
      const data = await response.json();
      processTraceData(data);
    } catch (err) {
      console.error('Failed to load run data from API:', err);
      // Fallback
      processTraceData(DEMO_TRACES.complex);
    } finally {
      hideLoading();
    }
  }

  function loadDemoTrace(type) {
    const trace = DEMO_TRACES[type] || DEMO_TRACES.complex;
    state.currentRunId = trace.run_id;
    populateRunSelect([
      { run_id: 'demo-complex', event_count: DEMO_TRACES.complex.events.length },
      { run_id: 'demo-hypothesis', event_count: DEMO_TRACES.hypothesis.events.length }
    ]);
    dom.runSelect.value = type === 'hypothesis' ? 'demo-hypothesis' : 'demo-complex';
    clearLineageMode();
    processTraceData(trace);
  }

  // --- Trace Processing & Graph Construction ---
  function processTraceData(data) {
    state.traceData = data;
    state.events = data.events || [];
    state.eventsMap.clear();
    state.artifactsMap.clear();
    state.stagesMap.clear();

    // Index events
    state.events.forEach(ev => {
      state.eventsMap.set(ev.event_id, ev);
      const sKey = String(ev.stage_id);
      if (!state.stagesMap.has(sKey)) {
        state.stagesMap.set(sKey, { stage_id: ev.stage_id, events: [] });
      }
      state.stagesMap.get(sKey).events.push(ev);

      // Collect artifacts
      if (ev.output_artifact_ids) {
        ev.output_artifact_ids.forEach(artId => {
          if (!state.artifactsMap.has(artId)) {
            state.artifactsMap.set(artId, {
              artifact_id: artId,
              name: artId.split('/').pop() || artId,
              created_by_event_id: ev.event_id,
              derived_from_artifact_ids: ev.input_artifact_ids || []
            });
          }
        });
      }
    });

    // Merge any artifact dictionary provided by API
    if (data.artifacts) {
      Object.keys(data.artifacts).forEach(k => {
        state.artifactsMap.set(k, { ...state.artifactsMap.get(k), ...data.artifacts[k] });
      });
    }

    updateHeaderStats();
    populateFilterMenus();
    buildDagLayout();
    renderGraph();
    renderTimeline();
    renderMinimap();

    // Auto select first or root node
    if (state.events.length > 0) {
      selectNode(state.events[0].event_id, false);
    }
  }

  function updateHeaderStats() {
    dom.statEventsCount.textContent = state.events.length;
    dom.statStagesCount.textContent = state.stagesMap.size;
    dom.statArtifactsCount.textContent = state.artifactsMap.size;

    // Determine status
    let status = 'Success';
    let statusClass = 'status-dot-success';
    if (state.events.some(e => e.status === 'failure' || e.event_type === 'failure_captured')) {
      status = 'Has Failures';
      statusClass = 'status-dot-failure';
    } else if (state.events.some(e => e.status === 'in_progress')) {
      status = 'In Progress';
      statusClass = 'status-dot-in_progress';
    }
    dom.statStatusText.textContent = status;
    dom.statStatusPill.querySelector('.status-dot').className = `status-dot ${statusClass}`;
  }

  // --- Sugiyama-Style Hierarchical DAG Layout Algorithm ---
  function buildDagLayout() {
    state.dagNodes = [];
    state.dagEdges = [];

    if (state.events.length === 0) return;

    // 1. Calculate ranks (topological layers)
    const inDegree = new Map();
    const childrenMap = new Map();
    const parentsMap = new Map();

    state.events.forEach(ev => {
      inDegree.set(ev.event_id, 0);
      childrenMap.set(ev.event_id, []);
      parentsMap.set(ev.event_id, ev.parent_event_ids || []);
    });

    state.events.forEach(ev => {
      const parents = ev.parent_event_ids || [];
      parents.forEach(pid => {
        if (state.eventsMap.has(pid)) {
          inDegree.set(ev.event_id, (inDegree.get(ev.event_id) || 0) + 1);
          childrenMap.get(pid).push(ev.event_id);
          
          state.dagEdges.push({
            id: `edge-${pid}-${ev.event_id}`,
            source: pid,
            target: ev.event_id,
            type: 'causal'
          });
        }
      });

      // Also add artifact dataflow edges if not already covered by parent links
      (ev.input_artifact_ids || []).forEach(artId => {
        const art = state.artifactsMap.get(artId);
        if (art && art.created_by_event_id && art.created_by_event_id !== ev.event_id) {
          const srcId = art.created_by_event_id;
          const edgeId = `art-edge-${srcId}-${ev.event_id}`;
          if (!state.dagEdges.some(e => e.source === srcId && e.target === ev.event_id)) {
            state.dagEdges.push({
              id: edgeId,
              source: srcId,
              target: ev.event_id,
              type: 'artifact_dataflow',
              artifactId: artId
            });
          }
        }
      });
    });

    // Assign rank layers based on topological level + stage constraint
    const ranks = new Map();
    state.events.forEach(ev => {
      let maxParentRank = -1;
      (parentsMap.get(ev.event_id) || []).forEach(pid => {
        if (ranks.has(pid)) {
          maxParentRank = Math.max(maxParentRank, ranks.get(pid));
        }
      });
      const stageBaseRank = (parseInt(ev.stage_id, 10) || 1) * 2;
      const calculatedRank = Math.max(maxParentRank + 1, stageBaseRank - 2);
      ranks.set(ev.event_id, calculatedRank);
    });

    // Group nodes by rank
    const rankLayers = new Map();
    state.events.forEach(ev => {
      const r = ranks.get(ev.event_id) || 0;
      if (!rankLayers.has(r)) rankLayers.set(r, []);
      rankLayers.get(r).push(ev);
    });

    // Sort rank layers
    const sortedRanks = Array.from(rankLayers.keys()).sort((a, b) => a - b);
    
    // Assign coordinate positions
    const isTB = state.layoutDirection === 'TB';

    sortedRanks.forEach((r, rankIdx) => {
      const nodesInRank = rankLayers.get(r);
      const totalWidth = nodesInRank.length * NODE_WIDTH + (nodesInRank.length - 1) * SIBLING_SEPARATION;
      const startPos = -(totalWidth / 2);

      nodesInRank.forEach((ev, nodeIdx) => {
        const siblingPos = startPos + nodeIdx * (NODE_WIDTH + SIBLING_SEPARATION) + 400; // offset center
        const rankPos = rankIdx * (NODE_HEIGHT + RANK_SEPARATION) + 60;

        const x = isTB ? siblingPos : rankPos;
        const y = isTB ? rankPos : siblingPos;

        state.dagNodes.push({
          id: ev.event_id,
          event: ev,
          x,
          y,
          width: NODE_WIDTH,
          height: NODE_HEIGHT,
          rank: r
        });
      });
    });
  }

  // --- SVG Rendering Engine ---
  function renderGraph() {
    dom.svgStagesLayer.innerHTML = '';
    dom.svgEdgesLayer.innerHTML = '';
    dom.svgNodesLayer.innerHTML = '';

    if (state.dagNodes.length === 0) return;

    renderStageSwimlanes();
    renderEdges();
    renderNodes();
    applyTransform();
  }

  function renderStageSwimlanes() {
    const isTB = state.layoutDirection === 'TB';
    // Group nodes by stage
    const stageBounds = new Map();

    state.dagNodes.forEach(node => {
      const sKey = String(node.event.stage_id);
      if (!stageBounds.has(sKey)) {
        stageBounds.set(sKey, {
          minX: node.x,
          minY: node.y,
          maxX: node.x + node.width,
          maxY: node.y + node.height,
          stage_id: node.event.stage_id
        });
      } else {
        const b = stageBounds.get(sKey);
        b.minX = Math.min(b.minX, node.x);
        b.minY = Math.min(b.minY, node.y);
        b.maxX = Math.max(b.maxX, node.x + node.width);
        b.maxY = Math.max(b.maxY, node.y + node.height);
      }
    });

    stageBounds.forEach((b, sKey) => {
      const pad = 24;
      const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
      rect.setAttribute('class', 'stage-lane-rect');
      rect.setAttribute('x', b.minX - pad);
      rect.setAttribute('y', b.minY - pad);
      rect.setAttribute('width', (b.maxX - b.minX) + pad * 2);
      rect.setAttribute('height', (b.maxY - b.minY) + pad * 2);
      dom.svgStagesLayer.appendChild(rect);

      const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      text.setAttribute('class', 'stage-lane-label');
      text.setAttribute('x', b.minX - pad + 12);
      text.setAttribute('y', b.minY - pad + 18);
      text.textContent = `Stage ${b.stage_id}`;
      dom.svgStagesLayer.appendChild(text);
    });
  }

  function renderEdges() {
    const isTB = state.layoutDirection === 'TB';
    const nodeCoords = new Map(state.dagNodes.map(n => [n.id, n]));

    state.dagEdges.forEach(edge => {
      const src = nodeCoords.get(edge.source);
      const tgt = nodeCoords.get(edge.target);
      if (!src || !tgt) return;

      let x1, y1, x2, y2, cp1x, cp1y, cp2x, cp2y;

      if (isTB) {
        x1 = src.x + src.width / 2;
        y1 = src.y + src.height;
        x2 = tgt.x + tgt.width / 2;
        y2 = tgt.y;
        const dy = y2 - y1;
        cp1x = x1;
        cp1y = y1 + dy * 0.5;
        cp2x = x2;
        cp2y = y2 - dy * 0.5;
      } else {
        x1 = src.x + src.width;
        y1 = src.y + src.height / 2;
        x2 = tgt.x;
        y2 = tgt.y + tgt.height / 2;
        const dx = x2 - x1;
        cp1x = x1 + dx * 0.5;
        cp1y = y1;
        cp2x = x2 - dx * 0.5;
        cp2y = y2;
      }

      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute('id', edge.id);
      path.setAttribute('d', `M ${x1} ${y1} C ${cp1x} ${cp1y}, ${cp2x} ${cp2y}, ${x2} ${y2}`);

      // Edge classes
      let edgeClass = 'dag-edge';
      let markerUrl = 'url(#arrow-causal)';

      if (edge.type === 'artifact_dataflow') {
        edgeClass += ' edge-artifact';
        markerUrl = 'url(#arrow-artifact)';
      }

      // Check if edge is in active lineage
      if (state.activeLineageArtifactId) {
        if (state.lineageAncestorEventIds.has(edge.source) && state.lineageAncestorEventIds.has(edge.target)) {
          edgeClass += ' edge-lineage-active';
          markerUrl = 'url(#arrow-lineage-active)';
        } else {
          edgeClass += ' edge-dimmed';
        }
      }

      path.setAttribute('class', edgeClass);
      path.setAttribute('marker-end', markerUrl);
      dom.svgEdgesLayer.appendChild(path);
    });
  }

  function renderNodes() {
    state.dagNodes.forEach(node => {
      const ev = node.event;
      const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
      g.setAttribute('class', 'dag-node-group');
      g.setAttribute('id', `node-group-${ev.event_id}`);
      g.setAttribute('transform', `translate(${node.x}, ${node.y})`);

      // Card Background Rect
      const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
      rect.setAttribute('class', 'node-card-rect');
      rect.setAttribute('width', node.width);
      rect.setAttribute('height', node.height);
      g.appendChild(rect);

      // Embedded HTML inside foreignObject
      const fo = document.createElementNS('http://www.w3.org/2000/svg', 'foreignObject');
      fo.setAttribute('width', node.width);
      fo.setAttribute('height', node.height);

      const htmlCard = createNodeHtmlCard(ev);
      fo.appendChild(htmlCard);
      g.appendChild(fo);

      // Node Event Listeners
      g.addEventListener('click', (e) => {
        e.stopPropagation();
        selectNode(ev.event_id, true);
      });

      g.addEventListener('mouseenter', (e) => showTooltip(e, ev));
      g.addEventListener('mouseleave', hideTooltip);

      // Lineage & Dimming Classes
      if (state.activeLineageArtifactId) {
        if (state.lineageAncestorEventIds.has(ev.event_id)) {
          g.classList.add('node-lineage-active');
        } else {
          g.classList.add('node-dimmed');
        }
      }

      if (state.selectedNodeId === ev.event_id) {
        g.classList.add('node-selected');
      }

      // Filter Visibility
      if (!isNodeMatchingFilters(ev)) {
        g.classList.add('node-dimmed');
      }

      dom.svgNodesLayer.appendChild(g);
    });
  }

  function createNodeHtmlCard(ev) {
    const card = document.createElement('div');
    card.className = `node-html-card`;

    // Type Badge & Status Dot
    const topRow = document.createElement('div');
    topRow.className = 'node-top-row';

    const typeBadge = document.createElement('span');
    typeBadge.className = `node-type-badge badge-type-${ev.event_type}`;
    typeBadge.innerHTML = `${getEventTypeIcon(ev.event_type)} ${formatEventType(ev.event_type)}`;

    const statusDot = document.createElement('span');
    statusDot.className = `node-status-dot status-dot-${ev.status || 'success'}`;

    topRow.appendChild(typeBadge);
    topRow.appendChild(statusDot);

    // Title Row
    const titleRow = document.createElement('div');
    titleRow.className = 'node-title-row';
    const mainTitle = document.createElement('div');
    mainTitle.className = 'node-main-title';
    mainTitle.textContent = getNodeDisplayTitle(ev);
    titleRow.appendChild(mainTitle);

    // Bottom Row (Agent + Metadata / Latency / CAS)
    const bottomRow = document.createElement('div');
    bottomRow.className = 'node-bottom-row';

    const agentSpan = document.createElement('span');
    agentSpan.className = 'node-agent-name';
    agentSpan.textContent = ev.agent_name || (ev.agent_id ? ev.agent_id.substring(0, 8) : 'System');

    const metaTag = document.createElement('span');
    metaTag.className = 'node-meta-tag';
    if (ev.tool_call && ev.tool_call.duration_ms !== undefined) {
      metaTag.textContent = `${Math.round(ev.tool_call.duration_ms)}ms`;
    } else if (ev.output_artifact_ids && ev.output_artifact_ids.length > 0) {
      metaTag.textContent = `CAS:${ev.output_artifact_ids[0].substring(0, 6)}`;
    } else if (ev.world_tree && ev.world_tree.branch_id) {
      metaTag.textContent = `🌿 ${ev.world_tree.branch_id.substring(0, 7)}`;
    } else {
      metaTag.textContent = `#${ev.event_id.substring(0, 6)}`;
    }

    bottomRow.appendChild(agentSpan);
    bottomRow.appendChild(metaTag);

    card.appendChild(topRow);
    card.appendChild(titleRow);
    card.appendChild(bottomRow);

    return card;
  }

  // --- Pan & Zoom Engine ---
  function applyTransform() {
    const { x, y, k } = state.transform;
    dom.svgTransformGroup.setAttribute('transform', `translate(${x}, ${y}) scale(${k})`);
    dom.zoomLevelIndicator.textContent = `${Math.round(k * 100)}%`;
    updateMinimapViewport();
  }

  function setupViewportInteractions() {
    const vp = dom.graphViewport;

    vp.addEventListener('mousedown', (e) => {
      if (e.target.closest('.canvas-controls-floating') || e.target.closest('#minimap-container')) return;
      state.isPanning = true;
      state.panStart = { x: e.clientX - state.transform.x, y: e.clientY - state.transform.y };
      vp.classList.add('panning');
    });

    window.addEventListener('mousemove', (e) => {
      if (!state.isPanning) return;
      state.transform.x = e.clientX - state.panStart.x;
      state.transform.y = e.clientY - state.panStart.y;
      applyTransform();
    });

    window.addEventListener('mouseup', () => {
      if (state.isPanning) {
        state.isPanning = false;
        vp.classList.remove('panning');
      }
    });

    vp.addEventListener('wheel', (e) => {
      e.preventDefault();
      const zoomFactor = e.deltaY < 0 ? 1.12 : 0.89;
      zoomAroundPoint(zoomFactor, e.clientX, e.clientY);
    }, { passive: false });
  }

  function zoomAroundPoint(factor, clientX, clientY) {
    const rect = dom.graphViewport.getBoundingClientRect();
    const mouseX = clientX - rect.left;
    const mouseY = clientY - rect.top;

    const newK = Math.min(Math.max(state.transform.k * factor, 0.15), 4.0);
    const scaleChange = newK / state.transform.k;

    state.transform.x = mouseX - (mouseX - state.transform.x) * scaleChange;
    state.transform.y = mouseY - (mouseY - state.transform.y) * scaleChange;
    state.transform.k = newK;

    applyTransform();
  }

  function zoomFit() {
    if (state.dagNodes.length === 0) return;

    const rect = dom.graphViewport.getBoundingClientRect();
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;

    state.dagNodes.forEach(n => {
      minX = Math.min(minX, n.x);
      minY = Math.min(minY, n.y);
      maxX = Math.max(maxX, n.x + n.width);
      maxY = Math.max(maxY, n.y + n.height);
    });

    const graphW = maxX - minX + 80;
    const graphH = maxY - minY + 80;
    const scaleX = rect.width / graphW;
    const scaleY = rect.height / graphH;
    const k = Math.min(Math.max(Math.min(scaleX, scaleY) * 0.9, 0.2), 1.5);

    state.transform.k = k;
    state.transform.x = (rect.width - graphW * k) / 2 - minX * k + 40 * k;
    state.transform.y = (rect.height - graphH * k) / 2 - minY * k + 40 * k;

    applyTransform();
  }

  function zoomReset() {
    state.transform.k = 1.0;
    state.transform.x = 80;
    state.transform.y = 80;
    applyTransform();
  }

  function centerOnNode(nodeId) {
    const node = state.dagNodes.find(n => n.id === nodeId);
    if (!node) return;

    const rect = dom.graphViewport.getBoundingClientRect();
    state.transform.x = rect.width / 2 - (node.x + node.width / 2) * state.transform.k;
    state.transform.y = rect.height / 2 - (node.y + node.height / 2) * state.transform.k;
    applyTransform();
  }

  // --- Minimap Engine ---
  function renderMinimap() {
    dom.minimapSvg.innerHTML = '';
    if (state.dagNodes.length === 0) return;

    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    state.dagNodes.forEach(n => {
      minX = Math.min(minX, n.x);
      minY = Math.min(minY, n.y);
      maxX = Math.max(maxX, n.x + n.width);
      maxY = Math.max(maxY, n.y + n.height);
    });

    const pad = 40;
    const boundsW = (maxX - minX) + pad * 2;
    const boundsH = (maxY - minY) + pad * 2;

    dom.minimapSvg.setAttribute('viewBox', `${minX - pad} ${minY - pad} ${boundsW} ${boundsH}`);

    // Render mini nodes
    state.dagNodes.forEach(n => {
      const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
      rect.setAttribute('x', n.x);
      rect.setAttribute('y', n.y);
      rect.setAttribute('width', n.width);
      rect.setAttribute('height', n.height);
      rect.setAttribute('rx', '4');
      rect.setAttribute('fill', n.event.status === 'failure' ? '#f43f5e' : (n.event.output_artifact_ids ? '#10b981' : '#38bdf8'));
      rect.setAttribute('opacity', '0.7');
      dom.minimapSvg.appendChild(rect);
    });

    updateMinimapViewport();
  }

  function updateMinimapViewport() {
    if (!dom.minimapSvg.viewBox || !dom.minimapSvg.viewBox.baseVal) return;
    const vb = dom.minimapSvg.viewBox.baseVal;
    if (!vb.width || !vb.height) return;

    const vpRect = dom.graphViewport.getBoundingClientRect();
    const mmRect = dom.minimapBody ? dom.minimapBody.getBoundingClientRect() : { width: 180, height: 100 };

    const scaleX = mmRect.width / vb.width;
    const scaleY = mmRect.height / vb.height;

    // Viewport bounds in world coordinates
    const viewWorldX = (-state.transform.x) / state.transform.k;
    const viewWorldY = (-state.transform.y) / state.transform.k;
    const viewWorldW = vpRect.width / state.transform.k;
    const viewWorldH = vpRect.height / state.transform.k;

    const indX = (viewWorldX - vb.x) * scaleX;
    const indY = (viewWorldY - vb.y) * scaleY;
    const indW = viewWorldW * scaleX;
    const indH = viewWorldH * scaleY;

    dom.minimapIndicator.style.left = `${Math.max(0, indX)}px`;
    dom.minimapIndicator.style.top = `${Math.max(0, indY)}px`;
    dom.minimapIndicator.style.width = `${Math.min(mmRect.width, indW)}px`;
    dom.minimapIndicator.style.height = `${Math.min(mmRect.height, indH)}px`;
  }

  // --- Inspector & Node Details Drawer ---
  function selectNode(nodeId, doCenter = false) {
    state.selectedNodeId = nodeId;
    const ev = state.eventsMap.get(nodeId);
    if (!ev) return;

    // Update DAG node highlighting
    document.querySelectorAll('.dag-node-group').forEach(g => {
      g.classList.remove('node-selected');
    });
    const selectedGroup = document.getElementById(`node-group-${nodeId}`);
    if (selectedGroup) selectedGroup.classList.add('node-selected');

    // Update Timeline Card highlighting
    document.querySelectorAll('.timeline-card').forEach(c => {
      c.classList.remove('selected');
    });
    const selectedTimelineCard = document.getElementById(`tl-card-${nodeId}`);
    if (selectedTimelineCard) {
      selectedTimelineCard.classList.add('selected');
      selectedTimelineCard.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
    }

    if (doCenter) {
      centerOnNode(nodeId);
    }

    populateInspector(ev);
  }

  function populateInspector(ev) {
    dom.inspector.classList.remove('closed');

    // Header
    dom.insTitle.textContent = getNodeDisplayTitle(ev);
    dom.insSubtitle.textContent = `Event #${ev.event_id.substring(0, 8)} • Stage ${ev.stage_id}`;
    dom.insTypeIcon.textContent = getEventTypeIcon(ev.event_type);

    // Tab 1: Overview
    dom.insEventId.textContent = ev.event_id;
    dom.insEventType.textContent = ev.event_type;
    dom.insStageId.textContent = `Stage ${ev.stage_id}`;
    dom.insAgentName.textContent = ev.agent_name || 'N/A';
    dom.insAgentId.textContent = ev.agent_id;
    dom.insStatusBadge.innerHTML = `<span class="badge badge-version">${ev.status || 'success'}</span>`;
    dom.insTimestamp.textContent = ev.timestamp;
    dom.insRelTime.textContent = formatRelativeTime(ev.timestamp);

    // Parents Chips
    dom.insParentsList.innerHTML = '';
    const parents = ev.parent_event_ids || [];
    if (parents.length === 0) {
      dom.insParentsList.innerHTML = '<span class="empty-text">なし (Root Node)</span>';
    } else {
      parents.forEach(pid => {
        const chip = document.createElement('span');
        chip.className = 'node-chip';
        chip.textContent = `↳ ${pid.substring(0, 8)}`;
        chip.title = `Jump to parent event: ${pid}`;
        chip.addEventListener('click', () => selectNode(pid, true));
        dom.insParentsList.appendChild(chip);
      });
    }

    // Children Chips
    dom.insChildrenList.innerHTML = '';
    const children = state.dagEdges.filter(e => e.source === ev.event_id).map(e => e.target);
    if (children.length === 0) {
      dom.insChildrenList.innerHTML = '<span class="empty-text">なし (Leaf Node)</span>';
    } else {
      children.forEach(cid => {
        const chip = document.createElement('span');
        chip.className = 'node-chip';
        chip.textContent = `↴ ${cid.substring(0, 8)}`;
        chip.title = `Jump to child event: ${cid}`;
        chip.addEventListener('click', () => selectNode(cid, true));
        dom.insChildrenList.appendChild(chip);
      });
    }

    // Custom Metadata
    dom.insCustomMetadata.textContent = JSON.stringify(ev.metadata || {}, null, 2);

    // Tab 2: Tool & I/O
    if (ev.tool_call) {
      dom.insToolContainer.classList.remove('hidden');
      dom.insNoToolMsg.classList.add('hidden');

      dom.insToolName.textContent = ev.tool_call.tool_name || '-';
      dom.insToolDuration.textContent = ev.tool_call.duration_ms !== undefined ? `${ev.tool_call.duration_ms} ms` : 'N/A';
      dom.insToolCallId.textContent = ev.tool_call.call_id || '-';
      dom.insToolArguments.textContent = JSON.stringify(ev.tool_call.arguments || {}, null, 2);
      dom.insToolResult.textContent = ev.tool_call.result_summary || 'No output summary captured.';

      if (ev.tool_call.error) {
        dom.insToolErrorSection.classList.remove('hidden');
        dom.insToolError.textContent = ev.tool_call.error;
      } else {
        dom.insToolErrorSection.classList.add('hidden');
      }
    } else {
      dom.insToolContainer.classList.add('hidden');
      dom.insNoToolMsg.classList.remove('hidden');
    }

    // Tab 3: Hypothesis & World Tree
    const wt = ev.world_tree;
    dom.insWtBranch.textContent = (wt && wt.branch_id) || '-';
    dom.insWtHypo.textContent = (wt && wt.hypothesis_id) || '-';
    dom.insWtCommit.textContent = (wt && wt.commit_id) || '-';
    dom.insWtFalsification.textContent = (wt && wt.falsification_note) || '反証ノートは記録されていません。';

    dom.insWtParentCommits.innerHTML = '';
    const parentCommits = (wt && wt.parent_commit_ids) || [];
    if (parentCommits.length === 0) {
      dom.insWtParentCommits.innerHTML = '<span class="empty-text">なし</span>';
    } else {
      parentCommits.forEach(c => {
        const chip = document.createElement('span');
        chip.className = 'node-chip';
        chip.textContent = c.substring(0, 10);
        dom.insWtParentCommits.appendChild(chip);
      });
    }

    // Tab 4: Artifact CAS
    const outArts = ev.output_artifact_ids || [];
    const inArts = ev.input_artifact_ids || [];

    if (outArts.length > 0 || inArts.length > 0) {
      dom.insArtifactContainer.classList.remove('hidden');
      dom.insNoArtMsg.classList.add('hidden');

      const primaryArtId = outArts[0] || inArts[0];
      const artObj = state.artifactsMap.get(primaryArtId) || { artifact_id: primaryArtId, name: primaryArtId };

      dom.insArtName.textContent = artObj.name || primaryArtId;
      dom.insArtMime.textContent = artObj.mime_type || 'text/markdown';
      dom.insArtHash.textContent = artObj.content_hash || primaryArtId;
      dom.insArtSize.textContent = artObj.size_bytes ? `${artObj.size_bytes} bytes` : 'Stored in CAS';

      dom.btnTraceThisArtifact.onclick = () => {
        activateArtifactLineage(primaryArtId);
      };

      // Input Artifacts
      dom.insArtInputs.innerHTML = '';
      if (inArts.length === 0) {
        dom.insArtInputs.innerHTML = '<span class="empty-text">なし (Root Artifact)</span>';
      } else {
        inArts.forEach(aid => {
          const chip = document.createElement('span');
          chip.className = 'node-chip';
          chip.textContent = aid.split('/').pop() || aid;
          chip.addEventListener('click', () => activateArtifactLineage(aid));
          dom.insArtInputs.appendChild(chip);
        });
      }

      // Output Artifacts
      dom.insArtOutputs.innerHTML = '';
      if (outArts.length === 0) {
        dom.insArtOutputs.innerHTML = '<span class="empty-text">なし</span>';
      } else {
        outArts.forEach(aid => {
          const chip = document.createElement('span');
          chip.className = 'node-chip';
          chip.textContent = aid.split('/').pop() || aid;
          chip.addEventListener('click', () => activateArtifactLineage(aid));
          dom.insArtOutputs.appendChild(chip);
        });
      }

      // Load Preview Content
      loadArtifactPreview(primaryArtId, artObj);
    } else {
      dom.insArtifactContainer.classList.add('hidden');
      dom.insNoArtMsg.classList.remove('hidden');
    }
  }

  async function loadArtifactPreview(artId, artObj) {
    dom.insArtContentCode.textContent = 'Loading CAS artifact content...';
    
    // Check if content already embedded in demo trace
    if (artObj.content) {
      dom.insArtContentCode.textContent = artObj.content;
      return;
    }

    try {
      const response = await fetch(`/api/artifacts/${encodeURIComponent(artId)}`);
      if (response.ok) {
        const text = await response.text();
        dom.insArtContentCode.textContent = text;
      } else {
        dom.insArtContentCode.textContent = `# CAS Artifact: ${artObj.name || artId}\nSHA-256: ${artObj.content_hash || artId}\nURI: ${artObj.uri || '.chronicle/artifacts/...'}`;
      }
    } catch (e) {
      dom.insArtContentCode.textContent = `# CAS Artifact: ${artObj.name || artId}\nContent stored securely in immutable CAS storage.`;
    }
  }

  // --- Artifact Lineage Tracer (Merkle Lineage Engine) ---
  function activateArtifactLineage(artifactId) {
    state.activeLineageArtifactId = artifactId;
    state.lineageAncestorEventIds.clear();
    state.lineageAncestorArtifactIds.clear();

    const targetArt = state.artifactsMap.get(artifactId) || { artifact_id: artifactId, name: artifactId };

    // Merkle DFS Backtracking
    function backtrackArtifact(artId) {
      if (state.lineageAncestorArtifactIds.has(artId)) return;
      state.lineageAncestorArtifactIds.add(artId);

      // Find event producing this artifact
      state.events.forEach(ev => {
        if (ev.output_artifact_ids && ev.output_artifact_ids.includes(artId)) {
          state.lineageAncestorEventIds.add(ev.event_id);
          // Trace antecedent input artifacts
          (ev.input_artifact_ids || []).forEach(parentArtId => {
            backtrackArtifact(parentArtId);
          });
          // Also trace parent causal events
          (ev.parent_event_ids || []).forEach(pid => {
            state.lineageAncestorEventIds.add(pid);
          });
        }
      });
    }

    backtrackArtifact(artifactId);

    // Update Lineage Banner
    dom.lineageBanner.classList.remove('hidden');
    dom.lineageTargetName.textContent = targetArt.name || artifactId;
    dom.lineageTargetHash.textContent = (targetArt.content_hash || artifactId).substring(0, 16) + '...';
    dom.lineageAncestorCount.textContent = state.lineageAncestorEventIds.size;
    dom.lineageParentArtCount.textContent = state.lineageAncestorArtifactIds.size;

    // Re-render graph with highlighted paths
    renderGraph();
    renderTimeline();
  }

  function clearLineageMode() {
    state.activeLineageArtifactId = null;
    state.lineageAncestorEventIds.clear();
    state.lineageAncestorArtifactIds.clear();
    dom.lineageBanner.classList.add('hidden');
    renderGraph();
    renderTimeline();
  }

  // --- Timeline Bottom Panel ---
  function renderTimeline() {
    dom.timelineTrack.innerHTML = '';
    dom.timelineStagePills.innerHTML = '';
    dom.timelineCount.textContent = `(${state.events.length} events)`;

    // Populate Stage Filter Pills on Timeline Header
    state.stagesMap.forEach((sData, sKey) => {
      const pill = document.createElement('span');
      pill.className = 'stage-summary-pill';
      pill.textContent = `Stage ${sKey} (${sData.events.length})`;
      pill.addEventListener('click', () => {
        setFilter('stage', state.filters.stage === sKey ? null : sKey);
      });
      dom.timelineStagePills.appendChild(pill);
    });

    state.events.forEach((ev, idx) => {
      const card = document.createElement('div');
      card.className = 'timeline-card';
      card.id = `tl-card-${ev.event_id}`;

      if (state.selectedNodeId === ev.event_id) card.classList.add('selected');
      if (state.activeLineageArtifactId && state.lineageAncestorEventIds.has(ev.event_id)) {
        card.classList.add('lineage-active');
      }

      // Filter check
      if (!isNodeMatchingFilters(ev)) {
        card.style.opacity = '0.25';
      }

      card.innerHTML = `
        <div class="tl-header">
          <span class="tl-stage-tag">Stage ${ev.stage_id}</span>
          <span class="tl-type-badge badge-type-${ev.event_type}">${formatEventType(ev.event_type)}</span>
        </div>
        <div class="tl-title">${getNodeDisplayTitle(ev)}</div>
        <div class="tl-footer">
          <span>${ev.agent_name || (ev.agent_id ? ev.agent_id.substring(0, 6) : 'System')}</span>
          <span class="tl-time">${ev.timestamp ? ev.timestamp.substring(11, 19) : ''}</span>
        </div>
      `;

      card.addEventListener('click', () => {
        selectNode(ev.event_id, true);
      });

      dom.timelineTrack.appendChild(card);
    });
  }

  // --- Filters & Search Engine ---
  function populateFilterMenus() {
    // Stage Filter
    dom.stageFilterMenu.innerHTML = '<button class="filter-item" data-val="">All Stages</button>';
    state.stagesMap.forEach((_, sKey) => {
      const btn = document.createElement('button');
      btn.className = 'filter-item';
      btn.dataset.val = sKey;
      btn.textContent = `Stage ${sKey}`;
      dom.stageFilterMenu.appendChild(btn);
    });

    // Agent Filter
    const agents = new Set(state.events.map(e => e.agent_name || e.agent_id).filter(Boolean));
    dom.agentFilterMenu.innerHTML = '<button class="filter-item" data-val="">All Agents</button>';
    agents.forEach(ag => {
      const btn = document.createElement('button');
      btn.className = 'filter-item';
      btn.dataset.val = ag;
      btn.textContent = ag;
      dom.agentFilterMenu.appendChild(btn);
    });

    // Event Type Filter
    const types = new Set(state.events.map(e => e.event_type).filter(Boolean));
    dom.typeFilterMenu.innerHTML = '<button class="filter-item" data-val="">All Types</button>';
    types.forEach(tp => {
      const btn = document.createElement('button');
      btn.className = 'filter-item';
      btn.dataset.val = tp;
      btn.textContent = formatEventType(tp);
      dom.typeFilterMenu.appendChild(btn);
    });

    // Status Filter
    dom.statusFilterMenu.innerHTML = `
      <button class="filter-item" data-val="">All Status</button>
      <button class="filter-item" data-val="success">Success</button>
      <button class="filter-item" data-val="failure">Failure</button>
      <button class="filter-item" data-val="in_progress">In Progress</button>
    `;
  }

  function setFilter(key, value) {
    state.filters[key] = value;
    
    // Update label
    if (key === 'stage') dom.filterStageLabel.textContent = value ? `Stage ${value}` : 'All';
    if (key === 'agent') dom.filterAgentLabel.textContent = value || 'All';
    if (key === 'type') dom.filterTypeLabel.textContent = value ? formatEventType(value) : 'All';
    if (key === 'status') dom.filterStatusLabel.textContent = value || 'All';

    // Toggle reset button
    const hasActiveFilters = Object.values(state.filters).some(Boolean);
    dom.btnResetFilters.classList.toggle('hidden', !hasActiveFilters);

    renderGraph();
    renderTimeline();
  }

  function resetAllFilters() {
    state.filters = { stage: null, agent: null, type: null, status: null, search: '' };
    dom.filterStageLabel.textContent = 'All';
    dom.filterAgentLabel.textContent = 'All';
    dom.filterTypeLabel.textContent = 'All';
    dom.filterStatusLabel.textContent = 'All';
    dom.searchInput.value = '';
    dom.searchCounter.classList.add('hidden');
    dom.btnSearchPrev.classList.add('hidden');
    dom.btnSearchNext.classList.add('hidden');
    dom.btnSearchClear.classList.add('hidden');
    dom.btnResetFilters.classList.add('hidden');

    renderGraph();
    renderTimeline();
  }

  function isNodeMatchingFilters(ev) {
    if (state.filters.stage && String(ev.stage_id) !== String(state.filters.stage)) return false;
    if (state.filters.agent && (ev.agent_name !== state.filters.agent && ev.agent_id !== state.filters.agent)) return false;
    if (state.filters.type && ev.event_type !== state.filters.type) return false;
    if (state.filters.status && ev.status !== state.filters.status) return false;

    if (state.filters.search) {
      const q = state.filters.search.toLowerCase();
      const title = getNodeDisplayTitle(ev).toLowerCase();
      const agent = (ev.agent_name || ev.agent_id || '').toLowerCase();
      const tool = (ev.tool_call && ev.tool_call.tool_name ? ev.tool_call.tool_name : '').toLowerCase();
      const evId = ev.event_id.toLowerCase();
      if (!title.includes(q) && !agent.includes(q) && !tool.includes(q) && !evId.includes(q)) {
        return false;
      }
    }
    return true;
  }

  function handleSearch(query) {
    state.filters.search = query.trim();
    if (!state.filters.search) {
      dom.searchCounter.classList.add('hidden');
      dom.btnSearchPrev.classList.add('hidden');
      dom.btnSearchNext.classList.add('hidden');
      dom.btnSearchClear.classList.add('hidden');
      renderGraph();
      return;
    }

    state.searchResults = state.events.filter(isNodeMatchingFilters).map(e => e.event_id);
    state.searchIndex = state.searchResults.length > 0 ? 0 : -1;

    dom.searchCounter.classList.remove('hidden');
    dom.btnSearchPrev.classList.remove('hidden');
    dom.btnSearchNext.classList.remove('hidden');
    dom.btnSearchClear.classList.remove('hidden');
    dom.searchCounter.textContent = `${state.searchResults.length > 0 ? state.searchIndex + 1 : 0}/${state.searchResults.length}`;

    if (state.searchResults.length > 0) {
      selectNode(state.searchResults[0], true);
    }
    renderGraph();
  }

  // --- Export & Standalone Generator ---
  function openExportModal(type) {
    dom.exportModal.classList.remove('hidden');

    if (type === 'mermaid') {
      dom.exportModalTitle.textContent = '📊 Mermaid DAG グラフコード';
      dom.exportFormatBadge.textContent = 'Mermaid';
      dom.exportTextArea.value = generateMermaidCode();
    } else if (type === 'markdown') {
      dom.exportModalTitle.textContent = '📝 トレース要約 Markdown レポート';
      dom.exportFormatBadge.textContent = 'Markdown';
      dom.exportTextArea.value = generateMarkdownReport();
    } else if (type === 'json') {
      dom.exportModalTitle.textContent = '💾 Raw JSON トレース';
      dom.exportFormatBadge.textContent = 'JSON';
      dom.exportTextArea.value = JSON.stringify(state.traceData || { events: state.events }, null, 2);
    } else if (type === 'lineage') {
      dom.exportModalTitle.textContent = '🌿 成果物系譜 (Lineage) レポート';
      dom.exportFormatBadge.textContent = 'Lineage Markdown';
      dom.exportTextArea.value = generateLineageReport();
    }
  }

  function generateMermaidCode() {
    const lines = ['```mermaid', 'graph TD'];
    state.events.forEach(ev => {
      const label = `E_${ev.event_id.substring(0, 6)}["${ev.event_type}<br/>stage:${ev.stage_id}"]`;
      lines.push(`    ${label}`);
      (ev.parent_event_ids || []).forEach(pid => {
        lines.push(`    E_${pid.substring(0, 6)} --> E_${ev.event_id.substring(0, 6)}`);
      });
    });
    lines.push('```');
    return lines.join('\n');
  }

  function generateMarkdownReport() {
    const lines = [
      `# Chronicle Execution Trace Report: \`${state.currentRunId}\``,
      '',
      `- **Total Events:** ${state.events.length}`,
      `- **Stages:** ${state.stagesMap.size}`,
      `- **Artifacts Recorded:** ${state.artifactsMap.size}`,
      '',
      '## Event Flow',
      '',
      '| # | Stage | Type | Agent | Status | Details |',
      '| :---: | :---: | :--- | :--- | :---: | :--- |'
    ];

    state.events.forEach((ev, idx) => {
      let detail = '';
      if (ev.tool_call) detail = `tool: \`${ev.tool_call.tool_name}\` (${ev.tool_call.duration_ms || 0}ms)`;
      else if (ev.output_artifact_ids) detail = `art: \`${ev.output_artifact_ids.join(', ')}\``;
      else if (ev.metadata && ev.metadata.title) detail = ev.metadata.title;

      lines.push(`| ${idx + 1} | ${ev.stage_id} | \`${ev.event_type}\` | ${ev.agent_name || ev.agent_id} | \`${ev.status || 'success'}\` | ${detail} |`);
    });

    return lines.join('\n');
  }

  function generateLineageReport() {
    const artId = state.activeLineageArtifactId || 'all';
    const lines = [
      `# 🌿 Merkle Artifact Lineage Report: \`${artId}\``,
      '',
      `**Target Artifact:** \`${artId}\``,
      `**Contributing Events:** ${state.lineageAncestorEventIds.size}`,
      `**Antecedent Artifacts:** ${state.lineageAncestorArtifactIds.size}`,
      '',
      '## Ancestral Execution Path',
      ''
    ];

    Array.from(state.lineageAncestorEventIds).forEach(eid => {
      const ev = state.eventsMap.get(eid);
      if (ev) {
        lines.push(`- **[Stage ${ev.stage_id}]** \`${ev.event_type}\` by **${ev.agent_name || ev.agent_id}** (${ev.timestamp})`);
        if (ev.output_artifact_ids) {
          lines.push(`  - Created Artifacts: \`${ev.output_artifact_ids.join(', ')}\``);
        }
      }
    });

    return lines.join('\n');
  }

  function exportStandaloneHtml() {
    // Download current view as an offline self-contained HTML
    const html = document.documentElement.outerHTML;
    const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `tanuki-chronicle-${state.currentRunId || 'dashboard'}.html`;
    a.click();
    URL.revokeObjectURL(url);
  }

  // --- Drag & Drop JSONL Import ---
  function setupDropZone() {
    const dz = dom.fileDropZone;
    const fi = dom.fileInput;

    dz.addEventListener('click', () => fi.click());

    dz.addEventListener('dragover', (e) => {
      e.preventDefault();
      dz.classList.add('dragover');
    });

    dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));

    dz.addEventListener('drop', (e) => {
      e.preventDefault();
      dz.classList.remove('dragover');
      if (e.dataTransfer.files.length > 0) {
        handleFileImport(e.dataTransfer.files[0]);
      }
    });

    fi.addEventListener('change', (e) => {
      if (e.target.files.length > 0) {
        handleFileImport(e.target.files[0]);
      }
    });
  }

  function handleFileImport(file) {
    const reader = new FileReader();
    reader.onload = (e) => {
      const content = e.target.result;
      try {
        const events = [];
        const lines = content.split('\n').map(l => l.trim()).filter(Boolean);
        lines.forEach(l => {
          try {
            events.push(JSON.parse(l));
          } catch (err) {}
        });

        if (events.length === 0) {
          // Try parse full JSON
          const fullJson = JSON.parse(content);
          if (fullJson.events) {
            processTraceData(fullJson);
          } else {
            alert('有効な JSONL または JSON トレースが見つかりませんでした。');
            return;
          }
        } else {
          processTraceData({ run_id: file.name.replace('.jsonl', ''), events });
        }

        dom.importModal.classList.add('hidden');
      } catch (err) {
        alert(`ファイル解析エラー: ${err.message}`);
      }
    };
    reader.readAsText(file);
  }

  // --- Tooltip & UI Helpers ---
  function showTooltip(e, ev) {
    dom.ttType.textContent = formatEventType(ev.event_type);
    dom.ttStatus.textContent = ev.status || 'success';
    dom.ttTitle.textContent = getNodeDisplayTitle(ev);
    
    let details = `Agent: ${ev.agent_name || ev.agent_id}<br/>Stage: ${ev.stage_id}`;
    if (ev.tool_call) {
      details += `<br/>Tool: <code>${ev.tool_call.tool_name}</code> (${ev.tool_call.duration_ms || 0}ms)`;
    }
    if (ev.output_artifact_ids && ev.output_artifact_ids.length > 0) {
      details += `<br/>Artifact: <code>${ev.output_artifact_ids[0].split('/').pop()}</code>`;
    }
    dom.ttDetails.innerHTML = details;

    dom.graphTooltip.classList.remove('hidden');
    positionTooltip(e.clientX, e.clientY);
  }

  function positionTooltip(x, y) {
    dom.graphTooltip.style.left = `${x + 12}px`;
    dom.graphTooltip.style.top = `${y + 12}px`;
  }

  function hideTooltip() {
    dom.graphTooltip.classList.add('hidden');
  }

  function getNodeDisplayTitle(ev) {
    if (ev.tool_call && ev.tool_call.tool_name) {
      return `Tool: ${ev.tool_call.tool_name}`;
    }
    if (ev.output_artifact_ids && ev.output_artifact_ids.length > 0) {
      const art = ev.output_artifact_ids[0];
      return `Art: ${art.split('/').pop() || art}`;
    }
    if (ev.metadata && ev.metadata.title) {
      return ev.metadata.title;
    }
    if (ev.world_tree && ev.world_tree.branch_id) {
      return `Branch: ${ev.world_tree.branch_id}`;
    }
    return formatEventType(ev.event_type);
  }

  function getEventTypeIcon(type) {
    switch(type) {
      case 'task_init': return '🌱';
      case 'stage_transition': return '🔄';
      case 'agent_invoked': return '🤖';
      case 'tool_call_started':
      case 'tool_call_completed': return '🛠️';
      case 'artifact_created':
      case 'artifact_updated': return '📦';
      case 'artifact_consumed': return '📥';
      case 'review_evaluated': return '⚖️';
      case 'hypothesis_branched': return '🌿';
      case 'branch_merged': return '🔀';
      case 'failure_captured': return '⚠️';
      case 'task_completed': return '👑';
      default: return '📍';
    }
  }

  function formatEventType(type) {
    if (!type) return 'Event';
    return type.replace(/_/g, ' ');
  }

  function formatRelativeTime(isoStr) {
    if (!isoStr) return '-';
    try {
      const date = new Date(isoStr);
      const now = new Date();
      const diffSec = Math.round((now - date) / 1000);
      if (diffSec < 60) return `${diffSec}秒前`;
      if (diffSec < 3600) return `${Math.floor(diffSec / 60)}分前`;
      return date.toLocaleTimeString();
    } catch (e) {
      return isoStr;
    }
  }

  function showLoading(msg) {
    dom.canvasOverlay.classList.remove('hidden');
    dom.canvasOverlay.querySelector('.state-title').textContent = msg || 'Loading...';
  }

  function hideLoading() {
    dom.canvasOverlay.classList.add('hidden');
  }

  // --- Event Listeners Setup ---
  function setupEventListeners() {
    setupViewportInteractions();

    // Run Selector
    dom.runSelect.addEventListener('change', (e) => loadRunData(e.target.value));
    dom.btnRefresh.addEventListener('click', () => {
      if (state.currentRunId) loadRunData(state.currentRunId);
    });

    // Live Polling
    dom.toggleLive.addEventListener('change', (e) => {
      state.livePolling = e.target.checked;
      dom.liveIndicator.classList.toggle('active', state.livePolling);
      if (state.livePolling) {
        state.pollInterval = setInterval(() => {
          if (state.currentRunId && !state.currentRunId.startsWith('demo-')) {
            loadRunData(state.currentRunId);
          }
        }, 3000);
      } else {
        clearInterval(state.pollInterval);
      }
    });

    // Layout Toggle
    dom.btnLayoutToggle.addEventListener('click', () => {
      state.layoutDirection = state.layoutDirection === 'TB' ? 'LR' : 'TB';
      dom.layoutDirectionLabel.textContent = state.layoutDirection === 'TB' ? '縦向き (TB)' : '横向き (LR)';
      buildDagLayout();
      renderGraph();
    });

    // Zoom Buttons
    dom.btnZoomIn.addEventListener('click', () => zoomAroundPoint(1.2, window.innerWidth / 2, window.innerHeight / 2));
    dom.btnZoomOut.addEventListener('click', () => zoomAroundPoint(0.8, window.innerWidth / 2, window.innerHeight / 2));
    dom.btnZoomFit.addEventListener('click', zoomFit);
    dom.btnZoomReset.addEventListener('click', zoomReset);
    dom.btnToggleMinimap.addEventListener('click', () => {
      state.isMinimapVisible = !state.isMinimapVisible;
      dom.minimapContainer.classList.toggle('hidden', !state.isMinimapVisible);
      dom.btnToggleMinimap.classList.toggle('active', state.isMinimapVisible);
    });

    // Search
    dom.searchInput.addEventListener('input', (e) => handleSearch(e.target.value));
    dom.btnSearchClear.addEventListener('click', () => {
      dom.searchInput.value = '';
      handleSearch('');
    });
    dom.btnSearchNext.addEventListener('click', () => {
      if (state.searchResults.length === 0) return;
      state.searchIndex = (state.searchIndex + 1) % state.searchResults.length;
      dom.searchCounter.textContent = `${state.searchIndex + 1}/${state.searchResults.length}`;
      selectNode(state.searchResults[state.searchIndex], true);
    });
    dom.btnSearchPrev.addEventListener('click', () => {
      if (state.searchResults.length === 0) return;
      state.searchIndex = (state.searchIndex - 1 + state.searchResults.length) % state.searchResults.length;
      dom.searchCounter.textContent = `${state.searchIndex + 1}/${state.searchResults.length}`;
      selectNode(state.searchResults[state.searchIndex], true);
    });

    // Filters
    setupDropdownToggle(dom.btnFilterStage, dom.stageFilterMenu);
    setupDropdownToggle(dom.btnFilterAgent, dom.agentFilterMenu);
    setupDropdownToggle(dom.btnFilterType, dom.typeFilterMenu);
    setupDropdownToggle(dom.btnFilterStatus, dom.statusFilterMenu);

    dom.stageFilterMenu.addEventListener('click', (e) => {
      if (e.target.dataset.val !== undefined) setFilter('stage', e.target.dataset.val || null);
    });
    dom.agentFilterMenu.addEventListener('click', (e) => {
      if (e.target.dataset.val !== undefined) setFilter('agent', e.target.dataset.val || null);
    });
    dom.typeFilterMenu.addEventListener('click', (e) => {
      if (e.target.dataset.val !== undefined) setFilter('type', e.target.dataset.val || null);
    });
    dom.statusFilterMenu.addEventListener('click', (e) => {
      if (e.target.dataset.val !== undefined) setFilter('status', e.target.dataset.val || null);
    });
    dom.btnResetFilters.addEventListener('click', resetAllFilters);

    // Inspector Tabs & Close
    dom.btnCloseInspector.addEventListener('click', () => dom.inspector.classList.add('closed'));
    dom.tabButtons.forEach(btn => {
      btn.addEventListener('click', () => {
        dom.tabButtons.forEach(b => b.classList.remove('active'));
        dom.tabPanes.forEach(p => p.classList.remove('active'));
        btn.classList.add('active');
        const targetPane = document.getElementById(btn.dataset.tab);
        if (targetPane) targetPane.classList.add('active');
      });
    });

    // Timeline Collapse Toggle
    dom.btnCollapseTimeline.addEventListener('click', () => {
      state.isTimelineCollapsed = !state.isTimelineCollapsed;
      dom.timelinePanel.classList.toggle('collapsed', state.isTimelineCollapsed);
      dom.mainWorkspace.classList.toggle('timeline-collapsed', state.isTimelineCollapsed);
      dom.btnToggleTimeline.classList.toggle('active', !state.isTimelineCollapsed);
    });

    dom.btnToggleTimeline.addEventListener('click', () => {
      state.isTimelineCollapsed = !state.isTimelineCollapsed;
      dom.timelinePanel.classList.toggle('collapsed', state.isTimelineCollapsed);
      dom.mainWorkspace.classList.toggle('timeline-collapsed', state.isTimelineCollapsed);
      dom.btnToggleTimeline.classList.toggle('active', !state.isTimelineCollapsed);
    });

    // Lineage Banner Actions
    dom.btnClearLineage.addEventListener('click', clearLineageMode);
    dom.btnExportLineage.addEventListener('click', () => openExportModal('lineage'));

    // Export Dropdown
    setupDropdownToggle(dom.btnExportMenu, dom.exportDropdown);
    dom.btnExportStandaloneHtml.addEventListener('click', exportStandaloneHtml);
    dom.btnExportMermaid.addEventListener('click', () => openExportModal('mermaid'));
    dom.btnExportMarkdown.addEventListener('click', () => openExportModal('markdown'));
    dom.btnExportJson.addEventListener('click', () => openExportModal('json'));

    // Copy in Export Modal
    dom.btnCopyExportText.addEventListener('click', () => {
      navigator.clipboard.writeText(dom.exportTextArea.value);
      dom.btnCopyExportText.textContent = 'コピー完了！';
      setTimeout(() => dom.btnCopyExportText.textContent = 'クリップボードにコピー', 2000);
    });
    dom.btnCloseExportModal.addEventListener('click', () => dom.exportModal.classList.add('hidden'));

    // Import / Demo Modal
    dom.btnOpenImport.addEventListener('click', () => dom.importModal.classList.remove('hidden'));
    dom.btnCloseImportModal.addEventListener('click', () => dom.importModal.classList.add('hidden'));
    dom.btnLoadDemoComplex.addEventListener('click', () => {
      loadDemoTrace('complex');
      dom.importModal.classList.add('hidden');
    });
    dom.btnLoadDemoHypothesis.addEventListener('click', () => {
      loadDemoTrace('hypothesis');
      dom.importModal.classList.add('hidden');
    });

    // Theme Toggle
    dom.btnThemeToggle.addEventListener('click', () => {
      state.theme = state.theme === 'dark' ? 'light' : 'dark';
      document.body.className = `theme-${state.theme}`;
    });

    // Copy buttons in Inspector
    dom.btnCopyArgs.addEventListener('click', () => {
      navigator.clipboard.writeText(dom.insToolArguments.textContent);
      dom.btnCopyArgs.textContent = 'OK';
      setTimeout(() => dom.btnCopyArgs.textContent = 'コピー', 1500);
    });
    dom.btnCopyResult.addEventListener('click', () => {
      navigator.clipboard.writeText(dom.insToolResult.textContent);
      dom.btnCopyResult.textContent = 'OK';
      setTimeout(() => dom.btnCopyResult.textContent = 'コピー', 1500);
    });
    dom.btnCopyArtifactContent.addEventListener('click', () => {
      navigator.clipboard.writeText(dom.insArtContentCode.textContent);
      dom.btnCopyArtifactContent.textContent = 'OK';
      setTimeout(() => dom.btnCopyArtifactContent.textContent = 'コピー', 1500);
    });

    // Background click to clear selection
    dom.svg.addEventListener('click', (e) => {
      if (e.target === dom.svg || e.target.id === 'svg-grid-layer') {
        // do not close inspector automatically, keep focus
      }
    });
  }

  function setupDropdownToggle(triggerBtn, menu) {
    triggerBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      const parent = triggerBtn.parentElement;
      const isOpen = parent.classList.contains('open');
      document.querySelectorAll('.dropdown-wrapper, .filter-dropdown-wrapper').forEach(w => w.classList.remove('open'));
      if (!isOpen) parent.classList.add('open');
    });

    window.addEventListener('click', () => {
      document.querySelectorAll('.dropdown-wrapper, .filter-dropdown-wrapper').forEach(w => w.classList.remove('open'));
    });
  }

  // --- Demo Scenario Generators ---
  function generateComplexDemoTrace() {
    const e1 = 'e101-init';
    const e2 = 'e102-req';
    const e3 = 'e103-res';
    const e4 = 'e104-spec';
    const e5 = 'e105-code';
    const e6 = 'e106-rev';
    const e7 = 'e107-done';

    return {
      run_id: 'run-seacafe-full-pipeline',
      events: [
        {
          event_id: e1,
          run_id: 'run-seacafe-full-pipeline',
          stage_id: 1,
          agent_id: 'agent-tanuki',
          agent_name: '天知たぬき',
          event_type: 'task_init',
          status: 'success',
          timestamp: '2026-08-15T12:00:00Z',
          metadata: { title: 'タスク初期化: 世界樹システム構築' }
        },
        {
          event_id: e2,
          run_id: 'run-seacafe-full-pipeline',
          stage_id: 1,
          agent_id: 'agent-tanuki',
          agent_name: '天知たぬき',
          parent_event_ids: [e1],
          event_type: 'artifact_created',
          status: 'success',
          timestamp: '2026-08-15T12:01:00Z',
          output_artifact_ids: ['requirements.md'],
          metadata: { title: '要件定義書作成' }
        },
        {
          event_id: e3,
          run_id: 'run-seacafe-full-pipeline',
          stage_id: 2,
          agent_id: 'agent-homura',
          agent_name: '和賀江ほむら',
          parent_event_ids: [e2],
          input_artifact_ids: ['requirements.md'],
          output_artifact_ids: ['research_findings.md'],
          event_type: 'tool_call_completed',
          status: 'success',
          timestamp: '2026-08-15T12:03:00Z',
          tool_call: {
            tool_name: 'deep_research',
            call_id: 'call-res-01',
            arguments: { topic: 'Merkle DAG & Vector Clocks in Multi-Agent Systems' },
            result_summary: 'Merkle Tree と CAS (Content-Addressable Storage) を用いた完全因果追跡のアーキテクチャを策定',
            duration_ms: 320.5
          }
        },
        {
          event_id: e4,
          run_id: 'run-seacafe-full-pipeline',
          stage_id: 2,
          agent_id: 'agent-rin',
          agent_name: '七里ヶ浜りん',
          parent_event_ids: [e2],
          input_artifact_ids: ['requirements.md'],
          output_artifact_ids: ['architecture_spec.md'],
          event_type: 'artifact_created',
          status: 'success',
          timestamp: '2026-08-15T12:04:00Z',
          metadata: { title: 'アーキテクチャ詳細設計書' }
        },
        {
          event_id: e5,
          run_id: 'run-seacafe-full-pipeline',
          stage_id: 3,
          agent_id: 'agent-mizore',
          agent_name: '稲村ヶ崎みぞれ',
          parent_event_ids: [e3, e4],
          input_artifact_ids: ['research_findings.md', 'architecture_spec.md'],
          output_artifact_ids: ['tanuki_chronicle_core.py'],
          event_type: 'tool_call_completed',
          status: 'success',
          timestamp: '2026-08-15T12:07:00Z',
          tool_call: {
            tool_name: 'code_generator',
            call_id: 'call-impl-01',
            arguments: { target: 'tanuki_chronicle/core.py', tests: true },
            result_summary: '22件のテストをすべてクリア。377,000 events/sec の高スループットを達成。',
            duration_ms: 540.2
          }
        },
        {
          event_id: e6,
          run_id: 'run-seacafe-full-pipeline',
          stage_id: 4,
          agent_id: 'agent-rin',
          agent_name: '七里ヶ浜りん',
          parent_event_ids: [e5],
          input_artifact_ids: ['architecture_spec.md', 'tanuki_chronicle_core.py'],
          output_artifact_ids: ['review_report.md'],
          event_type: 'review_evaluated',
          status: 'success',
          timestamp: '2026-08-15T12:09:00Z',
          metadata: { title: '品質レビュー自動承認 (Auto-Approved)' }
        },
        {
          event_id: e7,
          run_id: 'run-seacafe-full-pipeline',
          stage_id: 4,
          agent_id: 'agent-mizore',
          agent_name: '稲村ヶ崎みぞれ',
          parent_event_ids: [e6],
          input_artifact_ids: ['review_report.md'],
          output_artifact_ids: ['final_release.tar.gz'],
          event_type: 'task_completed',
          status: 'success',
          timestamp: '2026-08-15T12:10:00Z',
          metadata: { title: '全タスク正常完了' }
        }
      ],
      artifacts: {
        'requirements.md': {
          name: 'requirements.md',
          mime_type: 'text/markdown',
          content_hash: 'sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
          size_bytes: 1240,
          content: '# 🌲 TANUKI Chronicle 要件定義書\n\nマルチエージェント環境における思考・因果・成果物の決定論的系譜追跡を実現する。'
        },
        'research_findings.md': {
          name: 'research_findings.md',
          mime_type: 'text/markdown',
          content_hash: 'sha256:4b227777d4dd1fc61c6f884f48641d02b4d121d3fd328cb08b5531fcacdabf8a',
          size_bytes: 2480,
          content: '# 🔬 調査レポート: Merkle DAG と CAS\n\nJSON Lines によるストリーミングと SHA-256 CAS の併用によりゼロオーバーヘッドを実現。'
        },
        'architecture_spec.md': {
          name: 'architecture_spec.md',
          mime_type: 'text/markdown',
          content_hash: 'sha256:ef2d127de37b942baad06145e54b0c619a1f22327b2ebbcfbec78f5564afe39d',
          size_bytes: 4120,
          content: '# 📐 アーキテクチャ仕様書 (v0.1)\n\n3層モデル (Event Log, Execution Trace, Artifact Lineage) の境界設計。'
        },
        'tanuki_chronicle_core.py': {
          name: 'tanuki_chronicle_core.py',
          mime_type: 'text/x-python',
          content_hash: 'sha256:ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb',
          size_bytes: 8640,
          content: '"""\nTANUKI Chronicle - Core Engine\n"""\n\nclass ChronicleLogger:\n    def __init__(self, run_id, storage, cas):\n        self.run_id = run_id...'
        },
        'review_report.md': {
          name: 'review_report.md',
          mime_type: 'text/markdown',
          content_hash: 'sha256:7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b',
          size_bytes: 980,
          content: '# ⚖️ レビュー報告書\n\n自動完了判定ルールに基づき、重大な欠陥がないことを確認。「自動承認 (Auto-Approved)」として Stage 完了。'
        }
      }
    };
  }

  function generateHypothesisDemoTrace() {
    const h1 = 'hypo-01';
    const h2 = 'hypo-02-fail';
    const h3 = 'hypo-03-retry';
    const h4 = 'hypo-04-merge';

    return {
      run_id: 'run-hypothesis-falsification-recovery',
      events: [
        {
          event_id: h1,
          run_id: 'run-hypothesis-falsification-recovery',
          stage_id: 1,
          agent_id: 'agent-homura',
          agent_name: '和賀江ほむら',
          event_type: 'hypothesis_branched',
          status: 'success',
          timestamp: '2026-08-15T14:00:00Z',
          world_tree: {
            branch_id: 'branch-fast-index',
            hypothesis_id: 'H1-InMemoryTrie',
            commit_id: 'commit-a1b2c3'
          },
          metadata: { title: '仮説H1立案: インメモリーTrieによる超高速インデックス' }
        },
        {
          event_id: h2,
          run_id: 'run-hypothesis-falsification-recovery',
          stage_id: 2,
          agent_id: 'agent-mizore',
          agent_name: '稲村ヶ崎みぞれ',
          parent_event_ids: [h1],
          event_type: 'failure_captured',
          status: 'failure',
          timestamp: '2026-08-15T14:02:00Z',
          world_tree: {
            branch_id: 'branch-fast-index',
            hypothesis_id: 'H1-InMemoryTrie',
            commit_id: 'commit-d4e5f6',
            falsification_note: '【反証・失敗知識】100万件データセットにおいてメモリ消費量が 512MB 閾値を超過（OOMリスク）。ディスクバックドストアが必要。'
          },
          tool_call: {
            tool_name: 'benchmark_runner',
            arguments: { dataset_size: 1000000 },
            duration_ms: 1240.0,
            error: 'MemoryLimitExceeded: Trie nodes consumed 780MB (>512MB cap)'
          },
          metadata: { title: '仮説H1棄却 & 失敗知識の獲得' }
        },
        {
          event_id: h3,
          run_id: 'run-hypothesis-falsification-recovery',
          stage_id: 2,
          agent_id: 'agent-homura',
          agent_name: '和賀江ほむら',
          parent_event_ids: [h2],
          event_type: 'hypothesis_branched',
          status: 'success',
          timestamp: '2026-08-15T14:04:00Z',
          world_tree: {
            branch_id: 'branch-sqlite-hybrid',
            hypothesis_id: 'H2-SQLiteHybrid',
            commit_id: 'commit-7g8h9i',
            parent_commit_ids: ['commit-d4e5f6']
          },
          metadata: { title: '仮説H2立案: SQLite + JSONL ハイブリッドキャッシュ' }
        },
        {
          event_id: h4,
          run_id: 'run-hypothesis-falsification-recovery',
          stage_id: 3,
          agent_id: 'agent-mizore',
          agent_name: '稲村ヶ崎みぞれ',
          parent_event_ids: [h3],
          event_type: 'branch_merged',
          status: 'success',
          timestamp: '2026-08-15T14:06:00Z',
          world_tree: {
            branch_id: 'branch-main',
            commit_id: 'commit-final-ok',
            parent_commit_ids: ['commit-7g8h9i']
          },
          output_artifact_ids: ['dual_backend.py'],
          metadata: { title: '仮説H2検証成功 & メインライン合流' }
        }
      ],
      artifacts: {
        'dual_backend.py': {
          name: 'dual_backend.py',
          mime_type: 'text/x-python',
          content_hash: 'sha256:11223344556677889900aabbccddeeff11223344556677889900aabbccddeeff',
          size_bytes: 3400,
          content: '# Dual Backend implementation with memory bounded disk caching.'
        }
      }
    };
  }

})();
