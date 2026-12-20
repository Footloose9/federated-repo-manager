export const SUPPRESSED_READ_OUTPUT = "[read output suppressed]";
function inferToolKindFromTitle(title) {
    const normalized = title?.trim().toLowerCase();
    if (!normalized) {
        return undefined;
    }
    const head = normalized.split(/[:\s]/, 1)[0];
    if (!head) {
        return undefined;
    }
    if (["read", "cat", "open", "view"].includes(head)) {
        return "read";
    }
    return undefined;
}
export function isReadLikeTool(tool) {
    return (tool.kind?.trim().toLowerCase() === "read" || inferToolKindFromTitle(tool.title) === "read");
}
