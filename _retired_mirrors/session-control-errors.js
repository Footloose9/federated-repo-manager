import { extractAcpError } from "./error-shapes.js";
const SESSION_CONTROL_UNSUPPORTED_ACP_CODES = new Set([-32601, -32602]);
function asRecord(value) {
    if (!value || typeof value !== "object" || Array.isArray(value)) {
        return undefined;
    }
    return value;
}
function isLikelySessionControlUnsupportedError(acp) {
    if (SESSION_CONTROL_UNSUPPORTED_ACP_CODES.has(acp.code)) {
        return true;
    }
    if (acp.code !== -32603) {
        return false;
    }
    const details = asRecord(acp.data)?.details;
    return typeof details === "string" && details.toLowerCase().includes("invalid params");
}
export function formatSessionControlAcpSummary(acp) {
    const data = asRecord(acp.data);
    for (const value of [data?.details, data?.message]) {
        if (typeof value === "string" && value.trim().length > 0) {
            return `${value.trim()} (ACP ${acp.code}, adapter reported "${acp.message}")`;
        }
    }
    return `${acp.message} (ACP ${acp.code})`;
}
export function maybeWrapSessionControlError(method, error, context) {
    const acp = extractAcpError(error);
    if (!acp || !isLikelySessionControlUnsupportedError(acp)) {
        return error;
    }
    const acpSummary = formatSessionControlAcpSummary(acp);
    const contextSuffix = context ? ` ${context}` : "";
    const message = `Agent rejected ${method}${contextSuffix}: ${acpSummary}. ` +
        `The adapter may not implement ${method}, or the requested value is not supported.`;
    const wrapped = new Error(message, {
        cause: error instanceof Error ? error : undefined,
    });
    wrapped.acp = acp;
    return wrapped;
}
