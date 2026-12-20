import { textPrompt } from "../../prompt-content.js";
import { AcpRuntimeError } from "../public/errors.js";
export function createDeferred() {
    let resolve;
    let reject;
    const promise = new Promise((res, rej) => {
        resolve = res;
        reject = rej;
    });
    return { promise, resolve, reject };
}
export class AsyncEventQueue {
    items = [];
    waits = [];
    closed = false;
    push(item) {
        if (this.closed) {
            return;
        }
        const waiter = this.waits.shift();
        if (waiter) {
            waiter.resolve(item);
            return;
        }
        this.items.push(item);
    }
    close() {
        if (this.closed) {
            return;
        }
        this.closed = true;
        for (const waiter of this.waits.splice(0)) {
            waiter.resolve(null);
        }
    }
    clear() {
        this.items.length = 0;
    }
    async next() {
        if (this.items.length > 0) {
            return this.items.shift() ?? null;
        }
        if (this.closed) {
            return null;
        }
        const waiter = createDeferred();
        this.waits.push(waiter);
        return await waiter.promise;
    }
    async *iterate() {
        try {
            while (true) {
                const next = await this.next();
                if (!next) {
                    return;
                }
                yield next;
            }
        }
        finally {
            // The turn can outlive its observer; stop retaining events after iteration ends.
            this.close();
            this.clear();
        }
    }
}
export function toPromptInput(text, attachments) {
    if (!attachments || attachments.length === 0) {
        return text;
    }
    const blocks = [];
    if (text) {
        blocks.push({ type: "text", text });
    }
    for (const attachment of attachments) {
        if (attachment.mediaType.startsWith("image/")) {
            blocks.push({
                type: "image",
                mimeType: attachment.mediaType,
                data: attachment.data,
            });
            continue;
        }
        if (attachment.mediaType.startsWith("audio/")) {
            blocks.push({
                type: "audio",
                mimeType: attachment.mediaType,
                data: attachment.data,
            });
            continue;
        }
        throw new AcpRuntimeError("ACP_TURN_FAILED", `Unsupported ACP runtime attachment media type: ${attachment.mediaType}`);
    }
    return blocks.length > 0 ? blocks : textPrompt(text);
}
export function legacyTerminalEventFromTurnResult(result) {
    if (result.status === "failed") {
        return {
            type: "error",
            message: result.error.message,
            ...(result.error.code ? { code: result.error.code } : {}),
            ...(result.error.detailCode ? { detailCode: result.error.detailCode } : {}),
            ...(result.error.retryable === undefined ? {} : { retryable: result.error.retryable }),
        };
    }
    return {
        type: "done",
        ...(result.stopReason ? { stopReason: result.stopReason } : {}),
        ...(result._meta === undefined ? {} : { _meta: result._meta }),
    };
}
