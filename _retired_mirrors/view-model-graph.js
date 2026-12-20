import { Position } from "@xyflow/react";
import { formatDuration, humanizeIdentifier } from "./view-model-format.js";
let elkPromise = null;
export function buildGraph(bundle, selectedStepIndex, playback = null, layout = null) {
    const orderedNodeIds = layoutNodeIds(bundle.flow, bundle.steps);
    const selectedStep = bundle.steps[selectedStepIndex] ?? null;
    const visibleSteps = bundle.steps.slice(0, Math.max(selectedStepIndex + 1, 0));
    const actualTransitions = new Set();
    const semantics = inferNodeSemantics(bundle.flow);
    const expandedEdges = expandFlowEdges(bundle.flow);
    const resolveNodePosition = createNodePositionResolver(bundle.flow, orderedNodeIds, expandedEdges, semantics.terminalNodeIds, layout);
    const runOutcome = deriveRunOutcomeView(bundle);
    const terminalSelectionSettled = isSettledTerminalSelection(bundle, selectedStep, runOutcome, semantics.terminalNodeIds, playback);
    for (let index = 1; index < visibleSteps.length; index += 1) {
        actualTransitions.add(`${visibleSteps[index - 1]?.nodeId}->${visibleSteps[index]?.nodeId}`);
    }
    const graphNodes = orderedNodeIds.map((nodeId) => {
        const nodeType = bundle.flow.nodes[nodeId]?.nodeType ?? "compute";
        const attemptsForNode = bundle.steps.filter((step) => step.nodeId === nodeId);
        const visibleAttempt = findLatestVisibleAttempt(visibleSteps, nodeId);
        const status = deriveNodeStatus(nodeId, visibleAttempt, selectedStep, terminalSelectionSettled);
        const isStart = nodeId === semantics.startNodeId;
        const isTerminal = semantics.terminalNodeIds.has(nodeId);
        const isDecision = semantics.decisionNodeIds.has(nodeId);
        const branchCount = semantics.outgoingTargets.get(nodeId)?.length ?? 0;
        const branchLabels = semantics.outgoingLabels.get(nodeId) ?? [];
        return {
            id: nodeId,
            type: "flowNode",
            data: {
                nodeId,
                title: humanizeIdentifier(nodeId),
                subtitle: nodeId,
                nodeType,
                status,
                attempts: attemptsForNode.length,
                latestAttemptId: visibleAttempt?.attemptId,
                durationLabel: visibleAttempt
                    ? formatDuration(Date.parse(visibleAttempt.finishedAt) - Date.parse(visibleAttempt.startedAt))
                    : undefined,
                isStart,
                isTerminal,
                isDecision,
                branchCount,
                branchLabels,
                isRunOutcomeNode: runOutcome.nodeId === nodeId,
                runOutcomeLabel: runOutcome.nodeId === nodeId && runOutcome.isTerminal ? runOutcome.shortLabel : undefined,
                runOutcomeAccent: runOutcome.nodeId === nodeId && runOutcome.isTerminal ? runOutcome.accent : undefined,
                playbackProgress: playback && selectedStep?.nodeId === nodeId && !terminalSelectionSettled
                    ? clamp01(playback.stepProgress)
                    : undefined,
            },
            position: resolveNodePosition(nodeId),
            sourcePosition: Position.Bottom,
            targetPosition: Position.Top,
            draggable: false,
            selectable: true,
        };
    });
    const nodePositions = Object.fromEntries(graphNodes.map((node) => [node.id, node.position]));
    const graphEdges = expandedEdges.map((edge) => {
        const isTraversed = actualTransitions.has(`${edge.source}->${edge.target}`);
        const isSelected = !terminalSelectionSettled &&
            selectedStep != null &&
            visibleSteps.at(-2)?.nodeId === edge.source &&
            selectedStep.nodeId === edge.target;
        const isBackEdge = isRenderedBackEdge(edge.source, edge.target, nodePositions);
        const stroke = isSelected
            ? "var(--edge-active)"
            : isTraversed
                ? "var(--edge-complete)"
                : "var(--edge-pending)";
        const routedPoints = layout?.edgeRoutes[edge.edgeId]?.points;
        return {
            id: edge.edgeId,
            source: edge.source,
            target: edge.target,
            sourceHandle: "out-bottom",
            targetHandle: "in-top",
            type: "routedFlow",
            animated: isSelected,
            data: {
                points: routedPoints,
                isBackEdge,
            },
            style: {
                stroke,
                strokeWidth: isSelected || isTraversed ? 2.4 : 1.2,
                opacity: isTraversed || isSelected ? 1 : 0.72,
                strokeDasharray: isBackEdge ? "6 5" : undefined,
            },
            markerEnd: {
                type: "arrowclosed",
                color: stroke,
            },
            zIndex: isBackEdge ? 0 : 1,
        };
    });
    return {
        nodes: graphNodes,
        edges: graphEdges,
    };
}
export function deriveRunOutcomeView(bundle) {
    const lastStep = bundle.steps.at(-1) ?? null;
    const activeNodeId = bundle.run.currentNode ?? bundle.live?.currentNode ?? lastStep?.nodeId ?? null;
    const activeNodeLabel = activeNodeId ? humanizeIdentifier(activeNodeId) : null;
    const activeAttemptId = bundle.run.currentAttemptId ?? bundle.live?.currentAttemptId ?? lastStep?.attemptId ?? null;
    const errorText = typeof bundle.run.error === "string" && bundle.run.error.trim().length > 0
        ? bundle.run.error.trim()
        : null;
    const waitingOn = typeof bundle.run.waitingOn === "string" && bundle.run.waitingOn.trim().length > 0
        ? bundle.run.waitingOn.trim()
        : null;
    switch (bundle.run.status) {
        case "completed":
            return {
                status: bundle.run.status,
                headline: "Run completed",
                detail: activeNodeLabel
                    ? `The final recorded step completed at ${activeNodeLabel}.`
                    : "The flow reached a completed terminal state.",
                shortLabel: "completed",
                accent: "ok",
                nodeId: activeNodeId,
                attemptId: activeAttemptId,
                isTerminal: true,
            };
        case "running":
            return {
                status: bundle.run.status,
                headline: activeNodeLabel ? `Running at ${activeNodeLabel}` : "Run is still active",
                detail: bundle.run.statusDetail?.trim() ||
                    "The run is still in progress. Replay position shows recorded attempts only.",
                shortLabel: "running",
                accent: "active",
                nodeId: activeNodeId,
                attemptId: activeAttemptId,
                isTerminal: false,
            };
        case "waiting":
            return {
                status: bundle.run.status,
                headline: waitingOn
                    ? `Waiting at ${waitingOn}`
                    : activeNodeLabel
                        ? `Waiting at ${activeNodeLabel}`
                        : "Run is waiting",
                detail: bundle.run.statusDetail?.trim() ||
                    "The run paused at a checkpoint or external wait state.",
                shortLabel: "waiting",
                accent: "active",
                nodeId: activeNodeId,
                attemptId: activeAttemptId,
                isTerminal: false,
            };
        case "timed_out":
            return {
                status: bundle.run.status,
                headline: activeNodeLabel ? `Timed out at ${activeNodeLabel}` : "Run timed out",
                detail: errorText || "The run stopped because a node exceeded its timeout budget.",
                shortLabel: "timed out",
                accent: "timed_out",
                nodeId: activeNodeId,
                attemptId: activeAttemptId,
                isTerminal: true,
            };
        case "failed":
        default:
            return {
                status: bundle.run.status,
                headline: activeNodeLabel ? `Stopped at ${activeNodeLabel}` : "Run failed",
                detail: errorText ||
                    "The run exited early because a node failed before reaching a completed terminal state.",
                shortLabel: "stopped",
                accent: "failed",
                nodeId: activeNodeId,
                attemptId: activeAttemptId,
                isTerminal: true,
            };
    }
}
export async function buildGraphLayout(flow, measurements) {
    const orderedNodeIds = layoutNodeIds(flow, []);
    const semantics = inferNodeSemantics(flow);
    const expandedEdges = expandFlowEdges(flow);
    const feedbackEdgeIds = findFeedbackEdgeIds(flow, expandedEdges);
    const elkNodeIds = new Map();
    const nodeIdsByElkId = new Map();
    const edgesByElkId = new Map();
    const children = [];
    const edges = [];
    for (const [index, nodeId] of orderedNodeIds.entries()) {
        const dimensions = measurements.get(nodeId);
        if (!dimensions ||
            !Number.isFinite(dimensions.width) ||
            !Number.isFinite(dimensions.height) ||
            dimensions.width <= 0 ||
            dimensions.height <= 0) {
            return null;
        }
        // ELK shares one ID namespace across nodes and ports; public IDs are opaque.
        const id = `node-${index}`;
        elkNodeIds.set(nodeId, id);
        nodeIdsByElkId.set(id, nodeId);
        const layoutOptions = {
            "elk.priority": `${1000 - index}`,
            "elk.portConstraints": "FIXED_POS",
        };
        if (semantics.terminalNodeIds.has(nodeId)) {
            layoutOptions["elk.layered.layering.layerConstraint"] = "LAST";
        }
        else if (nodeId === flow.startAt) {
            layoutOptions["elk.layered.layering.layerConstraint"] = "FIRST";
        }
        children.push({
            id,
            width: dimensions.width,
            height: dimensions.height,
            layoutOptions,
            ports: [
                {
                    id: `${id}-in`,
                    x: dimensions.width / 2,
                    y: 0,
                    width: 0,
                    height: 0,
                    layoutOptions: { "elk.port.side": "NORTH" },
                },
                {
                    id: `${id}-out`,
                    x: dimensions.width / 2,
                    y: dimensions.height,
                    width: 0,
                    height: 0,
                    layoutOptions: { "elk.port.side": "SOUTH" },
                },
            ],
        });
    }
    for (const [index, edge] of expandedEdges.entries()) {
        const source = elkNodeIds.get(edge.source);
        const target = elkNodeIds.get(edge.target);
        if (source === undefined || target === undefined) {
            return null;
        }
        const id = `edge-${index}`;
        edgesByElkId.set(id, edge);
        edges.push({
            id,
            sources: [`${source}-out`],
            targets: [`${target}-in`],
            layoutOptions: feedbackEdgeIds.has(edge.edgeId)
                ? { "elk.layered.priority.direction": "1" }
                : { "elk.priority": `${1000 - index}` },
        });
    }
    const elkGraph = {
        id: "root",
        layoutOptions: {
            "elk.algorithm": "layered",
            "elk.direction": "DOWN",
            "elk.edgeRouting": "ORTHOGONAL",
            "elk.layered.crossingMinimization.strategy": "LAYER_SWEEP",
            "elk.layered.considerModelOrder.strategy": "PREFER_NODES",
            "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
            "elk.layered.nodePlacement.bk.fixedAlignment": "BALANCED",
            "elk.layered.unnecessaryBendpoints": "true",
            "elk.padding": "[top=48,left=72,bottom=72,right=72]",
            "elk.spacing.nodeNode": "56",
            "elk.layered.spacing.nodeNodeBetweenLayers": "96",
            "elk.spacing.edgeNode": "42",
            "elk.spacing.edgeEdge": "24",
        },
        children,
        edges,
    };
    try {
        const elk = await getElk();
        const layout = await elk.layout(elkGraph);
        const nodePositions = Object.fromEntries((layout.children ?? []).flatMap((child) => {
            const nodeId = nodeIdsByElkId.get(child.id);
            return nodeId === undefined
                ? []
                : [[nodeId, { x: child.x ?? 0, y: child.y ?? 0 }]];
        }));
        const edgeRoutes = Object.fromEntries((layout.edges ?? []).flatMap((edge) => {
            const original = edgesByElkId.get(edge.id);
            const points = extractElkEdgePoints(edge);
            return !original || points.length === 0
                ? []
                : [
                    [
                        original.edgeId,
                        {
                            points,
                            isBackEdge: isRenderedBackEdge(original.source, original.target, nodePositions),
                        },
                    ],
                ];
        }));
        return {
            nodePositions,
            edgeRoutes,
        };
    }
    catch {
        return null;
    }
}
async function getElk() {
    if (!elkPromise) {
        elkPromise = import("elkjs/lib/elk.bundled.js").then(({ default: Elk }) => new Elk());
    }
    return elkPromise;
}
function clamp(value, min, max) {
    return Math.min(Math.max(value, min), max);
}
function clamp01(value) {
    return clamp(value, 0, 1);
}
function humanizeBranchLabel(value) {
    const mapped = {
        close_pr: "close",
        comment_and_escalate_to_human: "human",
        bug_or_feature: "classify",
        judge_initial_conflicts: "assess",
        resolve_initial_conflicts: "resolve",
        reproduce_bug_and_test_fix: "bug path",
        test_feature_directly: "feature path",
        judge_refactor: "refactor",
        collect_review_state: "review",
        do_superficial_refactor: "refactor",
        collect_ci_state: "ci",
        check_final_conflicts: "final conflicts",
        judge_final_conflicts: "assess",
        resolve_final_conflicts: "resolve",
        post_close_pr: "post close",
        post_escalation_comment: "post comment",
    }[value];
    return mapped ?? humanizeIdentifier(value).toLowerCase();
}
function deriveNodeStatus(nodeId, visibleAttempt, selectedStep, terminalSelectionSettled) {
    if (selectedStep?.nodeId === nodeId && !terminalSelectionSettled) {
        return "active";
    }
    if (!visibleAttempt) {
        return "queued";
    }
    return mapOutcomeToStatus(visibleAttempt.outcome);
}
function mapOutcomeToStatus(outcome) {
    switch (outcome) {
        case "ok":
            return "completed";
        case "timed_out":
            return "timed_out";
        case "failed":
            return "failed";
        case "cancelled":
            return "cancelled";
        default:
            return "queued";
    }
}
function isSettledTerminalSelection(bundle, selectedStep, runOutcome, terminalNodeIds, playback) {
    const lastStep = bundle.steps.at(-1) ?? null;
    if (!selectedStep || !lastStep || !runOutcome.isTerminal || playback) {
        return false;
    }
    if (!terminalNodeIds.has(selectedStep.nodeId)) {
        return false;
    }
    if (selectedStep.attemptId !== lastStep.attemptId) {
        return false;
    }
    if (runOutcome.nodeId && runOutcome.nodeId !== selectedStep.nodeId) {
        return false;
    }
    if (runOutcome.attemptId && runOutcome.attemptId !== selectedStep.attemptId) {
        return false;
    }
    return true;
}
function findLatestVisibleAttempt(steps, nodeId) {
    const matching = steps.filter((step) => step.nodeId === nodeId);
    return matching.at(-1);
}
function createNodePositionResolver(flow, orderedNodeIds, expandedEdges, terminalNodeIds, layout) {
    let fallback;
    return (nodeId) => {
        const supplied = layout?.nodePositions[nodeId];
        const x = supplied?.x;
        const y = supplied?.y;
        if (x != null && y != null) {
            return { x, y };
        }
        if (!fallback) {
            const feedbackEdgeIds = findFeedbackEdgeIds(flow, expandedEdges);
            const levels = computeLevels(flow, orderedNodeIds, expandedEdges, feedbackEdgeIds, terminalNodeIds);
            fallback = {
                levels,
                rankOrder: orderNodesWithinRanks(orderedNodeIds, expandedEdges, levels, feedbackEdgeIds),
            };
        }
        const position = deriveFallbackNodePosition(nodeId, fallback.levels, fallback.rankOrder);
        return { x: x ?? position.x, y: y ?? position.y };
    };
}
function deriveFallbackNodePosition(nodeId, levelByNode, rankOrder) {
    const level = levelByNode.get(nodeId) ?? 0;
    const laneNodes = rankOrder.get(level) ?? [];
    const column = laneNodes.indexOf(nodeId);
    const laneWidth = 332;
    return {
        x: (column - (laneNodes.length - 1) / 2) * laneWidth,
        y: level * 236,
    };
}
function extractElkEdgePoints(edge) {
    const points = [];
    for (const section of edge.sections ?? []) {
        if (points.length === 0) {
            points.push(section.startPoint);
        }
        for (const bendPoint of section.bendPoints ?? []) {
            points.push(bendPoint);
        }
        points.push(section.endPoint);
    }
    return dedupeConsecutivePoints(points);
}
function dedupeConsecutivePoints(points) {
    const deduped = [];
    for (const point of points) {
        const previous = deduped.at(-1);
        if (previous && previous.x === point.x && previous.y === point.y) {
            continue;
        }
        deduped.push(point);
    }
    return deduped;
}
function expandFlowEdges(flow) {
    return flow.edges.flatMap((edge, index) => {
        if ("to" in edge) {
            return [
                {
                    source: edge.from,
                    target: edge.to,
                    edgeId: `${edge.from}->${edge.to}-${index}-0`,
                },
            ];
        }
        return Object.values(edge.switch.cases).map((target, branchIndex) => ({
            source: edge.from,
            target,
            edgeId: `${edge.from}->${target}-${index}-${branchIndex}`,
        }));
    });
}
function inferNodeSemantics(flow) {
    const outgoingTargets = new Map();
    const outgoingLabels = new Map();
    for (const edge of flow.edges) {
        const targets = "to" in edge ? [edge.to] : Object.values(edge.switch.cases);
        outgoingTargets.set(edge.from, [...(outgoingTargets.get(edge.from) ?? []), ...targets]);
        if ("switch" in edge) {
            outgoingLabels.set(edge.from, [
                ...(outgoingLabels.get(edge.from) ?? []),
                ...Object.keys(edge.switch.cases).map((caseKey) => humanizeBranchLabel(caseKey)),
            ]);
        }
    }
    const terminalNodeIds = new Set();
    const decisionNodeIds = new Set();
    for (const nodeId of Object.keys(flow.nodes)) {
        const targets = outgoingTargets.get(nodeId) ?? [];
        if (targets.length === 0) {
            terminalNodeIds.add(nodeId);
        }
        if (new Set(targets).size > 1) {
            decisionNodeIds.add(nodeId);
        }
    }
    return {
        startNodeId: flow.startAt,
        terminalNodeIds,
        decisionNodeIds,
        outgoingTargets,
        outgoingLabels,
    };
}
function layoutNodeIds(flow, steps) {
    const stepOrder = Array.from(new Set(steps.map((step) => step.nodeId)));
    const queue = [flow.startAt];
    const visited = new Set();
    const ordered = [];
    while (queue.length > 0) {
        const nodeId = queue.shift();
        if (!nodeId || visited.has(nodeId)) {
            continue;
        }
        visited.add(nodeId);
        ordered.push(nodeId);
        for (const edge of flow.edges) {
            if (edge.from !== nodeId) {
                continue;
            }
            if ("to" in edge) {
                queue.push(edge.to);
                continue;
            }
            for (const target of Object.values(edge.switch.cases)) {
                queue.push(target);
            }
        }
    }
    for (const nodeId of stepOrder) {
        if (!visited.has(nodeId)) {
            ordered.push(nodeId);
            visited.add(nodeId);
        }
    }
    for (const nodeId of Object.keys(flow.nodes).toSorted()) {
        if (!visited.has(nodeId)) {
            ordered.push(nodeId);
        }
    }
    return ordered;
}
function computeLevels(flow, orderedNodeIds, expandedEdges, feedbackEdgeIds, terminalNodeIds) {
    const forwardEdges = expandedEdges.filter((edge) => !feedbackEdgeIds.has(edge.edgeId));
    const topologicalOrder = computeTopologicalOrder(orderedNodeIds, forwardEdges);
    const longestFromStart = computeLongestLevels(flow.startAt, topologicalOrder, forwardEdges);
    const tailDepths = computeTailDepths(orderedNodeIds, forwardEdges, terminalNodeIds);
    const levelByNode = new Map();
    let fallbackLevel = Math.max(...longestFromStart.values(), 0);
    for (const nodeId of orderedNodeIds) {
        const baseLevel = longestFromStart.get(nodeId);
        if (baseLevel == null) {
            fallbackLevel += 1;
            levelByNode.set(nodeId, fallbackLevel);
            continue;
        }
        levelByNode.set(nodeId, baseLevel);
    }
    const maxLevel = Math.max(...levelByNode.values(), 0);
    for (const nodeId of orderedNodeIds) {
        const tailDepth = tailDepths.get(nodeId);
        if (tailDepth == null) {
            continue;
        }
        const currentLevel = levelByNode.get(nodeId) ?? 0;
        levelByNode.set(nodeId, Math.max(currentLevel, maxLevel - tailDepth));
    }
    return levelByNode;
}
function computeTopologicalOrder(orderedNodeIds, forwardEdges) {
    const indegree = new Map();
    const outgoing = new Map();
    for (const nodeId of orderedNodeIds) {
        indegree.set(nodeId, 0);
        outgoing.set(nodeId, []);
    }
    for (const edge of forwardEdges) {
        indegree.set(edge.target, (indegree.get(edge.target) ?? 0) + 1);
        outgoing.set(edge.source, [...(outgoing.get(edge.source) ?? []), edge.target]);
    }
    const queue = orderedNodeIds.filter((nodeId) => (indegree.get(nodeId) ?? 0) === 0);
    const visited = new Set();
    const order = [];
    while (queue.length > 0) {
        const nodeId = queue.shift();
        if (visited.has(nodeId)) {
            continue;
        }
        visited.add(nodeId);
        order.push(nodeId);
        for (const target of outgoing.get(nodeId) ?? []) {
            const nextDegree = (indegree.get(target) ?? 0) - 1;
            indegree.set(target, nextDegree);
            if (nextDegree === 0) {
                queue.push(target);
            }
        }
    }
    for (const nodeId of orderedNodeIds) {
        if (!visited.has(nodeId)) {
            order.push(nodeId);
        }
    }
    return order;
}
function computeLongestLevels(startNodeId, topologicalOrder, forwardEdges) {
    const levels = new Map();
    const outgoing = new Map();
    levels.set(startNodeId, 0);
    for (const edge of forwardEdges) {
        outgoing.set(edge.source, [...(outgoing.get(edge.source) ?? []), edge.target]);
    }
    for (const nodeId of topologicalOrder) {
        const fromLevel = levels.get(nodeId);
        if (fromLevel == null) {
            continue;
        }
        for (const target of outgoing.get(nodeId) ?? []) {
            levels.set(target, Math.max(levels.get(target) ?? -1, fromLevel + 1));
        }
    }
    return levels;
}
function computeTailDepths(orderedNodeIds, forwardEdges, terminalNodeIds) {
    const outgoing = new Map();
    const memo = new Map();
    for (const edge of forwardEdges) {
        outgoing.set(edge.source, [...(outgoing.get(edge.source) ?? []), edge.target]);
    }
    function visit(nodeId) {
        if (memo.has(nodeId)) {
            return memo.get(nodeId);
        }
        if (terminalNodeIds.has(nodeId)) {
            memo.set(nodeId, 0);
            return 0;
        }
        const targets = outgoing.get(nodeId) ?? [];
        if (targets.length !== 1) {
            memo.set(nodeId, null);
            return null;
        }
        // A cycle of sole successors has no terminal tail.
        memo.set(nodeId, null);
        const childDepth = visit(targets[0]);
        const depth = childDepth == null ? null : childDepth + 1;
        memo.set(nodeId, depth);
        return depth;
    }
    for (const nodeId of orderedNodeIds) {
        visit(nodeId);
    }
    return new Map(Array.from(memo.entries()).filter((entry) => entry[1] != null));
}
function outgoingEdgeMap(expandedEdges) {
    const outgoing = new Map();
    for (const edge of expandedEdges) {
        const edges = outgoing.get(edge.source) ?? [];
        edges.push(edge);
        outgoing.set(edge.source, edges);
    }
    return outgoing;
}
function findFeedbackEdgeIds(flow, expandedEdges) {
    const outgoing = outgoingEdgeMap(expandedEdges);
    const state = new Map();
    const feedbackEdgeIds = new Set();
    // Definition order keeps cycle breaking independent of recorded attempt order.
    for (const root of [flow.startAt, ...Object.keys(flow.nodes).toSorted()]) {
        if (state.has(root)) {
            continue;
        }
        state.set(root, "active");
        const stack = [{ nodeId: root, nextEdge: 0 }];
        while (stack.length > 0) {
            const frame = stack[stack.length - 1];
            const edge = outgoing.get(frame.nodeId)?.[frame.nextEdge];
            if (!edge) {
                state.set(frame.nodeId, "done");
                stack.pop();
                continue;
            }
            frame.nextEdge += 1;
            if (state.get(edge.target) === "active") {
                feedbackEdgeIds.add(edge.edgeId);
            }
            else if (!state.has(edge.target)) {
                state.set(edge.target, "active");
                stack.push({ nodeId: edge.target, nextEdge: 0 });
            }
        }
    }
    return feedbackEdgeIds;
}
function isRenderedBackEdge(sourceId, targetId, positions) {
    if (sourceId === targetId) {
        return true;
    }
    const source = positions[sourceId];
    const target = positions[targetId];
    return Boolean(source && target && target.y < source.y);
}
function orderNodesWithinRanks(orderedNodeIds, expandedEdges, levelByNode, feedbackEdgeIds) {
    const forwardEdges = expandedEdges.filter((edge) => !feedbackEdgeIds.has(edge.edgeId));
    const ranks = new Map();
    const orderIndex = new Map(orderedNodeIds.map((nodeId, index) => [nodeId, index]));
    for (const nodeId of orderedNodeIds) {
        const level = levelByNode.get(nodeId) ?? 0;
        const existing = ranks.get(level) ?? [];
        existing.push(nodeId);
        ranks.set(level, existing);
    }
    const maxLevel = Math.max(...ranks.keys());
    let currentOrder = buildRankOrderIndex(ranks);
    for (let pass = 0; pass < 6; pass += 1) {
        for (let level = 1; level <= maxLevel; level += 1) {
            const nodes = ranks.get(level) ?? [];
            sortRankByNeighborBarycenter(nodes, {
                direction: "down",
                forwardEdges,
                levelByNode,
                currentOrder,
                fallbackOrder: orderIndex,
            });
            currentOrder = buildRankOrderIndex(ranks);
        }
        for (let level = maxLevel - 1; level >= 0; level -= 1) {
            const nodes = ranks.get(level) ?? [];
            sortRankByNeighborBarycenter(nodes, {
                direction: "up",
                forwardEdges,
                levelByNode,
                currentOrder,
                fallbackOrder: orderIndex,
            });
            currentOrder = buildRankOrderIndex(ranks);
        }
    }
    return ranks;
}
function buildRankOrderIndex(ranks) {
    const order = new Map();
    for (const [, nodes] of ranks) {
        nodes.forEach((nodeId, index) => {
            order.set(nodeId, index);
        });
    }
    return order;
}
function sortRankByNeighborBarycenter(nodes, options) {
    nodes.sort((left, right) => {
        const leftScore = computeNeighborBarycenter(left, options);
        const rightScore = computeNeighborBarycenter(right, options);
        if (leftScore !== rightScore) {
            return leftScore - rightScore;
        }
        return (options.fallbackOrder.get(left) ?? 0) - (options.fallbackOrder.get(right) ?? 0);
    });
}
function computeNeighborBarycenter(nodeId, options) {
    const nodeLevel = options.levelByNode.get(nodeId) ?? 0;
    const neighbors = options.direction === "down"
        ? options.forwardEdges
            .filter((edge) => edge.target === nodeId && (options.levelByNode.get(edge.source) ?? 0) < nodeLevel)
            .map((edge) => options.currentOrder.get(edge.source))
        : options.forwardEdges
            .filter((edge) => edge.source === nodeId && (options.levelByNode.get(edge.target) ?? 0) > nodeLevel)
            .map((edge) => options.currentOrder.get(edge.target));
    const orderedNeighbors = neighbors.filter((value) => typeof value === "number");
    if (orderedNeighbors.length === 0) {
        return Number.MAX_SAFE_INTEGER;
    }
    return (orderedNeighbors.reduce((sum, value) => sum + value, 0) / Math.max(orderedNeighbors.length, 1));
}
