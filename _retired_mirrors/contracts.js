export const DEFAULT_QUEUE_OWNER_TTL_MS = 300_000;
export function normalizeQueueOwnerTtlMs(ttlMs) {
    if (ttlMs == null) {
        return DEFAULT_QUEUE_OWNER_TTL_MS;
    }
    if (!Number.isFinite(ttlMs) || ttlMs < 0) {
        return DEFAULT_QUEUE_OWNER_TTL_MS;
    }
    // 0 means keep alive forever (no TTL)
    return Math.round(ttlMs);
}
