import { TimeoutError } from "../../async-control.js";
import { QueueConnectionError } from "../../errors.js";
export class QueueControlDeadline {
    controller = new AbortController();
    admissionSignal;
    expiresAt;
    expired;
    timeoutError;
    rejectExpiry;
    timer;
    nativeSettled = false;
    admitted = false;
    constructor(timeoutMs, ownerSignal) {
        this.admissionSignal = ownerSignal
            ? AbortSignal.any([this.controller.signal, ownerSignal])
            : this.controller.signal;
        this.expiresAt = timeoutMs != null && timeoutMs > 0 ? performance.now() + timeoutMs : undefined;
        this.timeoutError = this.expiresAt === undefined ? undefined : new TimeoutError(timeoutMs);
        this.expired = new Promise((_resolve, reject) => {
            this.rejectExpiry = reject;
            if (this.expiresAt !== undefined) {
                this.timer = setTimeout(() => this.expire(), timeoutMs);
            }
        });
        void this.expired.catch(() => { });
    }
    get signal() {
        return this.admissionSignal;
    }
    get timeoutSignal() {
        return this.controller.signal;
    }
    get remainingMs() {
        this.assertActive();
        return this.expiresAt === undefined || this.nativeSettled
            ? undefined
            : Math.max(1, this.expiresAt - performance.now());
    }
    get nativeAdmitted() {
        return this.admitted;
    }
    get authority() {
        return {
            signal: this.signal,
            assertActive: () => {
                this.assertActive();
                this.admitted = true;
            },
        };
    }
    assertActive() {
        if (this.expiresAt !== undefined && performance.now() >= this.expiresAt) {
            this.expire();
        }
        this.signal.throwIfAborted();
    }
    expire() {
        if (this.nativeSettled || this.timeoutSignal.aborted || !this.timeoutError) {
            return;
        }
        this.controller.abort(this.timeoutError);
        this.rejectExpiry(this.timeoutError);
    }
    responseSettled() {
        this.nativeSettled = true;
        clearTimeout(this.timer);
        this.timer = undefined;
    }
    isExpired(error) {
        return this.timeoutSignal.aborted && error === this.timeoutSignal.reason;
    }
    async wait(operation) {
        return await Promise.race([operation, this.expired]);
    }
}
function deferred() {
    let resolve;
    let reject;
    const promise = new Promise((accept, fail) => {
        resolve = accept;
        reject = fail;
    });
    void promise.catch(() => { });
    return { promise, resolve, reject };
}
function drained(operation) {
    return operation.then(() => { }, () => { });
}
export class QueueOwnerControlAdmission {
    options;
    idleTail = Promise.resolve();
    ticket;
    stopped = new AbortController();
    pending = 0;
    constructor(options) {
        this.options = options;
    }
    get hasPending() {
        return this.pending > 0;
    }
    beginPrompt() {
        const ticket = {
            ready: deferred(),
            released: deferred(),
            rawTail: Promise.resolve(),
            sealed: false,
        };
        this.ticket = ticket;
        return { ticket, priorIdle: this.idleTail };
    }
    publish(ticket, controls) {
        if (!ticket.sealed) {
            ticket.ready.resolve(controls);
        }
    }
    seal(ticket) {
        ticket.sealed = true;
        ticket.ready.reject(new QueueConnectionError("Prompt ended before controls became ready", {
            detailCode: "QUEUE_CONTROL_REQUEST_FAILED",
            origin: "queue",
            retryable: true,
        }));
        return ticket.rawTail;
    }
    release(ticket) {
        if (this.ticket === ticket) {
            this.ticket = undefined;
        }
        ticket.released.resolve();
    }
    stopAdmission() {
        this.stopped.abort(new QueueConnectionError("Queue owner is closing", {
            detailCode: "QUEUE_OWNER_SHUTTING_DOWN",
            origin: "queue",
            retryable: true,
        }));
    }
    async drainAdmitted() {
        await Promise.all([this.idleTail, this.ticket?.rawTail]);
    }
    async run(invoke, timeoutMs, replacingConfigOption) {
        const deadline = new QueueControlDeadline(timeoutMs, this.stopped.signal);
        this.pending += 1;
        const operation = this.enqueue(invoke, { deadline, replacingConfigOption });
        void operation
            .finally(() => {
            this.pending -= 1;
            deadline.responseSettled();
        })
            .catch(() => { });
        return await deadline.wait(operation);
    }
    async enqueue(invoke, options) {
        options.deadline.assertActive();
        const ticket = this.ticket;
        if (ticket?.sealed) {
            return ticket.released.promise.then(() => this.enqueue(invoke, options));
        }
        if (ticket) {
            const operation = ticket.rawTail.then(async () => {
                const controls = await ticket.ready.promise.catch((error) => {
                    options.deadline.assertActive();
                    throw error;
                });
                options.deadline.assertActive();
                return await invoke(controls, options.deadline);
            });
            ticket.rawTail = drained(operation);
            return operation;
        }
        const operation = this.idleTail.then(async () => {
            options.deadline.assertActive();
            return await this.options.runIdle(invoke, options);
        });
        this.idleTail = drained(operation);
        return operation;
    }
}
