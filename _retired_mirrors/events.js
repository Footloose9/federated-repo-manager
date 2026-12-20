import fs from "node:fs/promises";
import { appendRegularFile } from "@openclaw/fs-safe/advanced";
import { isAcpJsonRpcMessage } from "../acp/jsonrpc.js";
import { incrementPerfCounter, measurePerf } from "../perf-metrics.js";
import { DEFAULT_EVENT_MAX_SEGMENTS, DEFAULT_EVENT_SEGMENT_MAX_BYTES, existingEventSegmentIndices, retainedEventMaxSegments, sessionBaseDir, sessionEventActivePath as activeEventPath, sessionEventSegmentPath as segmentEventPath, } from "./event-log.js";
import { SESSION_JOURNAL_SCHEMA, SessionJournalReader, } from "./journal.js";
import { resolveSessionRecord, writeSessionRecord } from "./persistence.js";
async function ensureSessionDir() {
    await fs.mkdir(sessionBaseDir(), { recursive: true, mode: 0o700 });
}
async function pathExists(filePath) {
    try {
        await fs.access(filePath);
        return true;
    }
    catch {
        return false;
    }
}
async function countExistingSegments(sessionId, maxSegments) {
    const limit = retainedEventMaxSegments(maxSegments);
    const existing = await existingEventSegmentIndices(sessionId);
    let count = existing.filter((index) => index <= limit).length;
    if (await pathExists(activeEventPath(sessionId))) {
        count += 1;
    }
    return count;
}
async function resolveInitialSegmentCount(record, maxSegments) {
    if (Number.isInteger(record.eventLog.segment_count) && record.eventLog.segment_count > 0) {
        return record.eventLog.segment_count;
    }
    return (await countExistingSegments(record.acpxRecordId, maxSegments)) || 1;
}
async function resolveSessionMaxSegments(sessionId) {
    try {
        const record = await resolveSessionRecord(sessionId);
        const configured = record.eventLog.max_segments;
        const retained = retainedEventMaxSegments(configured);
        if (retained > 0) {
            return retained;
        }
    }
    catch {
        // Fall back to defaults when metadata is unavailable.
    }
    return DEFAULT_EVENT_MAX_SEGMENTS;
}
async function rotateSegments(sessionId, maxSegments) {
    const limit = retainedEventMaxSegments(maxSegments);
    if (limit < 1) {
        return;
    }
    await discardOverflowSegment(sessionId, limit);
    await shiftRetainedSegments(sessionId, limit);
    await promoteActiveSegment(sessionId);
}
async function discardOverflowSegment(sessionId, limit) {
    const existing = await existingEventSegmentIndices(sessionId);
    if (!existing.includes(limit)) {
        return;
    }
    await fs.unlink(segmentEventPath(sessionId, limit)).catch((error) => {
        if (error.code !== "ENOENT") {
            throw error;
        }
    });
}
async function shiftRetainedSegments(sessionId, limit) {
    const existing = await existingEventSegmentIndices(sessionId);
    const movable = existing.filter((index) => index < limit).toSorted((left, right) => right - left);
    for (const segment of movable) {
        const from = segmentEventPath(sessionId, segment);
        if (!(await pathExists(from))) {
            continue;
        }
        const next = segment + 1;
        if (!Number.isSafeInteger(next)) {
            throw new Error("Session journal segment index exceeds its supported range");
        }
        await fs.rename(from, segmentEventPath(sessionId, next));
    }
}
async function promoteActiveSegment(sessionId) {
    const active = activeEventPath(sessionId);
    if (await pathExists(active)) {
        await fs.rename(active, segmentEventPath(sessionId, 1));
    }
}
export class SessionEventWriter {
    record;
    maxSegmentBytes;
    maxSegments;
    activePath;
    activeSizeBytes;
    segmentCount;
    closed = false;
    pending = Promise.resolve();
    appendFailure;
    sequence;
    requestId;
    recoveryPending;
    needsAnchor;
    needsRotation;
    activeEntries;
    constructor(record, options, state) {
        this.record = record;
        this.maxSegmentBytes = options.maxSegmentBytes;
        this.maxSegments = options.maxSegments;
        this.activePath = state.activePath;
        this.activeSizeBytes = state.activeSizeBytes;
        this.segmentCount = state.segmentCount;
        this.sequence = state.sequence;
        this.requestId = state.requestId;
        this.recoveryPending = state.requestId !== null;
        this.needsAnchor = !state.anchored;
        this.needsRotation = state.activeSizeBytes > 0 && (!state.anchored || state.partial);
        this.activeEntries = state.anchored ? 1 : 0;
    }
    static async open(record, options = {}) {
        const maxSegmentBytes = options.maxSegmentBytes ??
            record.eventLog.max_segment_bytes ??
            DEFAULT_EVENT_SEGMENT_MAX_BYTES;
        const maxSegments = retainedEventMaxSegments(options.maxSegments ?? record.eventLog.max_segments ?? DEFAULT_EVENT_MAX_SEGMENTS);
        const activePath = activeEventPath(record.acpxRecordId);
        const tail = await new SessionJournalReader({
            ...record,
            eventLog: { ...record.eventLog, max_segments: maxSegments },
        }).readTail();
        if (tail.messageSequence !== undefined) {
            record.lastSeq = tail.messageSequence;
        }
        const segmentCount = await resolveInitialSegmentCount(record, maxSegments);
        return new SessionEventWriter(record, {
            maxSegmentBytes,
            maxSegments,
        }, {
            activePath,
            activeSizeBytes: tail.activeSize,
            segmentCount,
            sequence: tail.sequence,
            requestId: tail.requestId,
            anchored: tail.activeAnchored,
            partial: tail.activePartial,
        });
    }
    getRecord() {
        return this.record;
    }
    enqueue(run) {
        if (this.closed) {
            return Promise.reject(new Error("SessionEventWriter is closed"));
        }
        const operation = this.pending.then(run);
        this.pending = operation.catch(() => { });
        return operation;
    }
    async beginTurn(requestId) {
        if (!requestId) {
            throw new Error("Session journal request ID must not be empty");
        }
        await this.enqueue(async () => {
            if (this.requestId !== null) {
                if (!this.recoveryPending) {
                    throw new Error("A session journal turn is already active");
                }
                await this.appendEntry({
                    schema: SESSION_JOURNAL_SCHEMA,
                    type: "turn_result",
                    request_id: this.requestId,
                    result: {
                        status: "failed",
                        error: {
                            message: "The previous owner ended without recording a settled result; the turn outcome is unknown.",
                            detailCode: "WATCH_OUTCOME_UNKNOWN",
                            retryable: false,
                        },
                    },
                });
                this.requestId = null;
            }
            this.recoveryPending = false;
            await this.appendEntry({
                schema: SESSION_JOURNAL_SCHEMA,
                type: "turn_started",
                request_id: requestId,
            });
            this.requestId = requestId;
        });
    }
    async finishTurn(requestId, result) {
        await this.enqueue(async () => {
            if (requestId !== this.requestId) {
                throw new Error("Session journal result does not match the active request");
            }
            await this.appendEntry({
                schema: SESSION_JOURNAL_SCHEMA,
                type: "turn_result",
                request_id: requestId,
                result,
            });
            this.requestId = null;
        });
    }
    async appendMessage(message, options = {}) {
        await this.appendMessages([message], options);
    }
    async appendMessages(messages, options = {}) {
        await this.enqueue(async () => {
            await measurePerf("session.events.append_batch", async () => {
                for (const message of messages) {
                    if (!isAcpJsonRpcMessage(message)) {
                        throw new Error("Attempted to persist invalid ACP JSON-RPC payload");
                    }
                    await this.appendEntry(message);
                    this.record.lastSeq += 1;
                    if (Object.hasOwn(message, "id")) {
                        const id = message.id;
                        if (typeof id === "string" || typeof id === "number") {
                            this.record.lastRequestId = String(id);
                        }
                    }
                }
            });
            if (options.checkpoint === true) {
                await writeSessionRecord(this.record);
            }
        });
    }
    async appendEntry(entry) {
        if (this.appendFailure) {
            throw this.appendFailure.error;
        }
        try {
            await this.writeEntry(entry);
        }
        catch (error) {
            // A checkpoint can recover; an incomplete append needs a newly recovered writer.
            this.appendFailure = { error };
            throw error;
        }
    }
    async writeEntry(entry) {
        if (!Number.isSafeInteger(this.sequence + 1)) {
            throw new Error("Session journal sequence exceeds its supported range");
        }
        await ensureSessionDir();
        const line = `${JSON.stringify(entry)}\n`;
        const lineBytes = Buffer.byteLength(line);
        if (this.needsRotation ||
            (this.activeEntries > 0 && this.activeSizeBytes + lineBytes > this.maxSegmentBytes)) {
            await rotateSegments(this.record.acpxRecordId, this.maxSegments);
            this.activeSizeBytes = 0;
            this.activeEntries = 0;
            this.needsAnchor = true;
            this.needsRotation = false;
            this.segmentCount = Math.min(this.segmentCount + 1, this.maxSegments);
            incrementPerfCounter("session.events.rotate");
        }
        if (this.needsAnchor) {
            const anchor = {
                schema: SESSION_JOURNAL_SCHEMA,
                type: "segment",
                record_id: this.record.acpxRecordId,
                sequence: this.sequence,
                message_sequence: this.record.lastSeq,
                request_id: this.requestId,
            };
            const header = `${JSON.stringify(anchor)}\n`;
            await appendRegularFile({ filePath: this.activePath, content: header, mode: 0o600 });
            this.activeSizeBytes += Buffer.byteLength(header);
            this.needsAnchor = false;
        }
        await appendRegularFile({ filePath: this.activePath, content: line, mode: 0o600 });
        this.activeSizeBytes += lineBytes;
        this.activeEntries += 1;
        this.sequence += 1;
        const writeTs = new Date().toISOString();
        this.record.lastUsedAt = writeTs;
        this.record.eventLog = {
            active_path: this.activePath,
            segment_count: this.segmentCount,
            max_segment_bytes: this.maxSegmentBytes,
            max_segments: this.maxSegments,
            last_write_at: writeTs,
            last_write_error: null,
        };
    }
    async checkpoint() {
        await this.enqueue(async () => await writeSessionRecord(this.record));
    }
    async close(options = {}) {
        if (this.closed) {
            return;
        }
        this.closed = true;
        await this.pending;
        if (this.appendFailure) {
            throw this.appendFailure.error;
        }
        if (options.checkpoint !== false) {
            await writeSessionRecord(this.record);
        }
    }
}
export async function listSessionEvents(sessionId, maxSegments) {
    maxSegments = retainedEventMaxSegments(maxSegments ?? (await resolveSessionMaxSegments(sessionId)));
    return await new SessionJournalReader({
        acpxRecordId: sessionId,
        eventLog: { max_segments: maxSegments },
    }).readAcpMessages();
}
