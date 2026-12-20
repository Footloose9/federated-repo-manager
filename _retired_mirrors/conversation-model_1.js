import { randomUUID } from "node:crypto";
import { cloneConversation, createConversation, reducePromptResponseUsage, reducePromptSubmission, reduceSessionUpdate, } from "./conversation-reducer.js";
import { trimConversationForRuntime } from "./conversation-retention.js";
export { cloneSessionAcpxState } from "./conversation-reducer.js";
export { trimConversationForRuntime } from "./conversation-retention.js";
function isoNow() {
    return new Date().toISOString();
}
export function createSessionConversation(timestamp = isoNow()) {
    return createConversation(timestamp);
}
export function cloneSessionConversation(conversation) {
    return conversation ? cloneConversation(conversation) : createSessionConversation();
}
export function recordPromptSubmission(conversation, prompt, timestamp = isoNow(), messageId) {
    let promptMessageId = messageId;
    const mutation = reducePromptSubmission(conversation, prompt, timestamp, () => (promptMessageId ??= randomUUID()));
    if (mutation.messageIndex === undefined) {
        return undefined;
    }
    trimConversationForRuntime(conversation);
    return promptMessageId;
}
export function recordSessionUpdate(conversation, state, notification, timestamp = isoNow(), userMessageId) {
    const { acpx } = reduceSessionUpdate(conversation, state, notification, timestamp, userMessageId ?? randomUUID);
    trimConversationForRuntime(conversation);
    return acpx;
}
export function recordPromptResponseUsage(conversation, usage, promptMessageId, timestamp = isoNow()) {
    if (!reducePromptResponseUsage(conversation, usage, promptMessageId, timestamp)) {
        return false;
    }
    trimConversationForRuntime(conversation);
    return true;
}
export function recordClientOperation(conversation, state, _operation, timestamp = isoNow()) {
    const acpx = state ?? {};
    conversation.updated_at = timestamp;
    trimConversationForRuntime(conversation);
    return acpx;
}
