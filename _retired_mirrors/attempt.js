import { performance } from "node:perf_hooks";
import { TimeoutError } from "../async-control.js";
import { resolveFlowTimeoutMs } from "./timeout.js";
/** One node attempt owns admission and completion of its managed operations. */
export class FlowAttempt {
    signal;
    nodeId;
    attemptId;
    startedAt;
    terminationSignal = "SIGTERM";
    controller = new AbortController();
    pending = new Set();
    cancellations = new Set();
    cleanupFailures = [];
    deadlineAt;
    timeoutMs;
    timer;
    accepting = true;
    finished = false;
    constructor(options) {
        this.nodeId = options.nodeId;
        this.attemptId = options.attemptId;
        this.startedAt = options.startedAt;
        this.signal = this.controller.signal;
        const timeoutMs = resolveFlowTimeoutMs(options.timeoutMs);
        if (timeoutMs !== undefined) {
            this.timeoutMs = timeoutMs;
            this.deadlineAt = performance.now() + timeoutMs;
            this.timer = setTimeout(() => this.cancel(new TimeoutError(timeoutMs)), timeoutMs);
        }
    }
    get active() {
        return this.accepting && !this.signal.aborted;
    }
    assertActive() {
        this.checkDeadline();
        this.signal.throwIfAborted();
        if (!this.accepting) {
            throw new Error("Flow attempt has finished accepting work");
        }
    }
    remainingTimeoutMs() {
        this.assertActive();
        return this.deadlineAt === undefined
            ? undefined
            : Math.max(1, Math.ceil(this.deadlineAt - performance.now()));
    }
    cancel(reason, signal = "SIGTERM") {
        if (this.finished || this.signal.aborted) {
            return;
        }
        this.accepting = false;
        this.terminationSignal = signal;
        this.controller.abort(reason);
        for (const cancel of this.cancellations) {
            this.trackCancellation(cancel);
        }
    }
    registerCancellation(cancel) {
        if (!this.active) {
            this.trackCancellation(cancel);
            return () => { };
        }
        this.cancellations.add(cancel);
        return () => {
            this.cancellations.delete(cancel);
        };
    }
    /** Track runtime work, never an arbitrary user callback that may ignore cancellation. */
    own(run, options = {}) {
        this.assertActive();
        const operation = run().then((value) => {
            this.checkDeadline();
            if (this.signal.aborted) {
                this.signal.throwIfAborted();
            }
            return value;
        });
        const outcome = operation.then(() => ({ ok: true }), (error) => (options.bestEffort ? { ok: true } : { ok: false, error }));
        this.pending.add(outcome);
        void outcome.then(() => this.pending.delete(outcome));
        return operation;
    }
    async run(run) {
        let rejectAbort = () => { };
        const aborted = new Promise((_resolve, reject) => {
            rejectAbort = reject;
        });
        const onAbort = () => rejectAbort(this.signal.reason);
        this.signal.addEventListener("abort", onAbort, { once: true });
        try {
            this.assertActive();
            const value = await Promise.race([run(), aborted]);
            this.accepting = false;
            const errors = await this.drain();
            if (errors.length > 0) {
                throw this.cleanupError(errors);
            }
            this.checkDeadline();
            this.signal.throwIfAborted();
            return value;
        }
        catch (error) {
            this.cancel(error);
            const errors = await this.drain();
            if (errors.length > 0) {
                throw this.cleanupError([error, ...errors]);
            }
            throw error;
        }
        finally {
            this.accepting = false;
            this.finished = true;
            clearTimeout(this.timer);
            this.signal.removeEventListener("abort", onAbort);
        }
    }
    checkDeadline() {
        if (this.deadlineAt !== undefined && performance.now() >= this.deadlineAt) {
            this.cancel(new TimeoutError(this.timeoutMs));
        }
    }
    async drain() {
        const errors = [];
        while (this.pending.size > 0) {
            for (const outcome of await Promise.all(this.pending)) {
                if (!outcome.ok && outcome.error !== this.signal.reason) {
                    errors.push(outcome.error);
                }
            }
        }
        return [...new Set([...errors, ...this.cleanupFailures.splice(0)])];
    }
    trackCancellation(cancel) {
        const outcome = Promise.resolve()
            .then(() => cancel(this.terminationSignal))
            .then(() => ({ ok: true }), (error) => {
            this.cleanupFailures.push(error);
            return { ok: true };
        });
        this.pending.add(outcome);
        void outcome.then(() => this.pending.delete(outcome));
    }
    cleanupError(errors) {
        const reason = this.signal.reason;
        const failures = [...new Set([...(this.signal.aborted ? [reason] : []), ...errors])];
        return new AggregateError(failures, "Flow attempt cleanup failed", { cause: failures[0] });
    }
}
