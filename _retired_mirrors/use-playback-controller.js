import { useEffect, useMemo, useRef, useState } from "react";
import { buildPlaybackTimeline, derivePlaybackPreview, playbackSelectionMs, } from "../lib/view-model.js";
export const PLAYBACK_SPEED_OPTIONS = [1, 2, 5, 10];
const DEFAULT_PLAYBACK_RATE = 1;
export function usePlaybackController(bundle) {
    const [selectedStepIndex, setSelectedStepIndex] = useState(0);
    const [playbackMode, setPlaybackMode] = useState(null);
    const [playheadMs, setPlayheadMs] = useState(null);
    const [playbackRate, setPlaybackRate] = useState(DEFAULT_PLAYBACK_RATE);
    const previousBundleRef = useRef(null);
    const lastTimestampRef = useRef(null);
    useEffect(() => {
        const previousBundle = previousBundleRef.current;
        const nextSelection = resolveSelectedStepIndexAfterBundleUpdate(previousBundle, bundle, selectedStepIndex, playbackMode);
        previousBundleRef.current = bundle;
        if (previousBundle?.run.runId !== bundle?.run.runId) {
            setPlaybackMode(null);
            setPlayheadMs(null);
        }
        if (nextSelection !== selectedStepIndex) {
            setSelectedStepIndex(nextSelection);
        }
    }, [bundle, playbackMode, selectedStepIndex]);
    const playbackTimeline = useMemo(() => (bundle ? buildPlaybackTimeline(bundle) : null), [bundle]);
    const playbackPreview = useMemo(() => playbackTimeline && playheadMs != null
        ? derivePlaybackPreview(playbackTimeline, playheadMs)
        : null, [playbackTimeline, playheadMs]);
    useEffect(() => {
        lastTimestampRef.current = null;
    }, [bundle?.run.runId, playbackMode, playbackRate]);
    useEffect(() => {
        if (playbackMode !== "playing" || !playbackTimeline) {
            return undefined;
        }
        if (playbackTimeline.segments.length === 0) {
            return undefined;
        }
        let frameId = 0;
        const tick = (timestamp) => {
            const previousTimestamp = lastTimestampRef.current;
            const deltaMs = previousTimestamp == null ? 0 : timestamp - previousTimestamp;
            lastTimestampRef.current = timestamp;
            setPlayheadMs((current) => {
                if (current == null) {
                    return current;
                }
                return Math.min(advancePlaybackPlayhead(current, deltaMs, playbackRate, playbackTimeline.totalDurationMs), playbackTimeline.totalDurationMs);
            });
            frameId = window.requestAnimationFrame(tick);
        };
        frameId = window.requestAnimationFrame(tick);
        return () => window.cancelAnimationFrame(frameId);
    }, [playbackMode, playbackRate, playbackTimeline]);
    useEffect(() => {
        if (playbackMode === "playing" &&
            playbackTimeline &&
            playbackPreview &&
            playbackPreview.playheadMs >= playbackTimeline.totalDurationMs) {
            setSelectedStepIndex(Math.max(bundle?.steps.length ?? 1, 1) - 1);
            setPlaybackMode(null);
            setPlayheadMs(null);
        }
    }, [bundle?.steps.length, playbackMode, playbackPreview, playbackTimeline]);
    const effectiveStepIndex = playbackPreview?.activeStepIndex ?? selectedStepIndex;
    function clearPlayback() {
        setPlaybackMode(null);
        setPlayheadMs(null);
    }
    function selectStep(index) {
        clearPlayback();
        setSelectedStepIndex(index);
    }
    function play() {
        if (!playbackTimeline) {
            return;
        }
        const resumeMs = resolvePlaybackResumeMs(playbackTimeline, playheadMs, selectedStepIndex, bundle?.steps.length ?? 0);
        setPlayheadMs(resumeMs);
        setPlaybackMode("playing");
    }
    function pause() {
        if (!playbackPreview) {
            clearPlayback();
            return;
        }
        setSelectedStepIndex(playbackPreview.nearestStepIndex);
        clearPlayback();
    }
    function reset() {
        clearPlayback();
        setSelectedStepIndex(0);
    }
    function jumpToEnd() {
        clearPlayback();
        setSelectedStepIndex(Math.max((bundle?.steps.length ?? 1) - 1, 0));
    }
    function startSeek() {
        setPlaybackMode("seeking");
        setPlayheadMs(playbackPreview?.playheadMs ??
            (playbackTimeline
                ? playbackSelectionMs(playbackTimeline, selectedStepIndex, bundle?.steps.length ?? 0)
                : 0));
    }
    function seek(value) {
        setPlayheadMs(value);
    }
    function commitSeek(value) {
        if (!playbackTimeline) {
            return;
        }
        const preview = derivePlaybackPreview(playbackTimeline, value);
        setSelectedStepIndex(preview?.nearestStepIndex ?? selectedStepIndex);
        clearPlayback();
    }
    return {
        selectedStepIndex,
        effectiveStepIndex,
        playbackMode,
        playbackRate,
        playbackTimeline,
        playbackPreview,
        isPlaying: playbackMode === "playing",
        setPlaybackRate,
        clearPlayback,
        selectStep,
        play,
        pause,
        reset,
        jumpToEnd,
        startSeek,
        seek,
        commitSeek,
    };
}
export function resolvePlaybackResumeMs(timeline, playheadMs, selectedStepIndex, stepCount) {
    if (playheadMs != null) {
        return playheadMs;
    }
    const isTerminalSelection = selectedStepIndex >= Math.max(stepCount - 1, 0) && timeline.segments.length > 0;
    if (isTerminalSelection) {
        return 0;
    }
    return playbackSelectionMs(timeline, selectedStepIndex, stepCount);
}
export function advancePlaybackPlayhead(currentMs, deltaMs, playbackRate, totalDurationMs) {
    const safeDeltaMs = Math.max(0, deltaMs);
    const safeRate = PLAYBACK_SPEED_OPTIONS.includes(playbackRate)
        ? playbackRate
        : DEFAULT_PLAYBACK_RATE;
    return Math.min(currentMs + safeDeltaMs * safeRate, totalDurationMs);
}
function defaultSelectedStepIndex(bundle) {
    return bundle ? Math.max(bundle.steps.length - 1, 0) : 0;
}
export function resolveSelectedStepIndexAfterBundleUpdate(previousBundle, nextBundle, selectedStepIndex, playbackMode) {
    if (nextBundle == null) {
        return 0;
    }
    if (previousBundle == null || previousBundle.run.runId !== nextBundle.run.runId) {
        return defaultSelectedStepIndex(nextBundle);
    }
    const maxNextIndex = Math.max(nextBundle.steps.length - 1, 0);
    const clampedSelection = Math.min(Math.max(selectedStepIndex, 0), maxNextIndex);
    if (playbackMode != null) {
        return clampedSelection;
    }
    const wasFollowingLiveEdge = selectedStepIndex >= Math.max(previousBundle.steps.length - 1, 0);
    if (wasFollowingLiveEdge) {
        return maxNextIndex;
    }
    return clampedSelection;
}
