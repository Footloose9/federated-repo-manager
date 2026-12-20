import { revealConversationTranscript } from "./view-model.js";
export function resolveSessionRenderState(options) {
    const { sessionSlice, isStreamingSource, sessionRevealProgress, liveStreaming } = options;
    if (isStreamingSource && liveStreaming) {
        return {
            renderedSessionSlice: sessionSlice,
            animateConversation: false,
            autoFollowConversation: true,
        };
    }
    if (isStreamingSource && typeof sessionRevealProgress === "number") {
        return {
            renderedSessionSlice: revealConversationTranscript(sessionSlice, sessionRevealProgress),
            animateConversation: true,
            autoFollowConversation: true,
        };
    }
    return {
        renderedSessionSlice: sessionSlice,
        animateConversation: false,
        autoFollowConversation: false,
    };
}
