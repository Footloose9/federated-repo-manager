import { setTimeout as delay } from "node:timers/promises";
import { compareProcessBirthIdentity, readLinuxExitClock, readProcessTable, } from "../process-identity.js";
import { isChildProcessRunning, PROCESS_HELPER_TIMEOUT_MS } from "./client-process.js";
export function hasStaleWindowsParent(identity, parent) {
    // Windows keeps the creator PID after it exits. A later process with that
    // PID cannot own an older child; UTC roundtrip timestamps sort by birth.
    return (identity.birth.kind === "windows-creation" &&
        (parent?.birth.kind !== "windows-creation" || parent.birth.value > identity.birth.value));
}
export function includeProcessDescendants(table, owned) {
    let expanded;
    do {
        expanded = false;
        for (const identity of table.values()) {
            const parent = table.get(identity.parentPid);
            if (hasStaleWindowsParent(identity, parent)) {
                continue;
            }
            if (owned.has(identity.parentPid) && !owned.has(identity.pid)) {
                owned.add(identity.pid);
                expanded = true;
            }
        }
    } while (expanded);
}
/** Best-effort cleanup for descendants witnessed during this child launch. */
export class ProcessDescendants {
    child;
    identities = new Map();
    rootBirth;
    pending;
    retired = false;
    failedRootObservation = false;
    unresolvedOwnership = false;
    ownProcessGroup;
    captureGroupAfterExit;
    groupExitedAt;
    onRootExit = () => {
        this.groupExitedAt = process.platform === "linux" ? (readLinuxExitClock() ?? null) : Date.now();
    };
    constructor(child, options = {}) {
        this.child = child;
        this.ownProcessGroup = process.platform !== "win32" && Boolean(options.ownProcessGroup);
        this.captureGroupAfterExit = this.ownProcessGroup && isChildProcessRunning(child);
        if (this.ownProcessGroup) {
            child.once("exit", this.onRootExit);
        }
    }
    capture(timeoutMs = PROCESS_HELPER_TIMEOUT_MS) {
        if (this.retired) {
            return Promise.resolve(true);
        }
        this.pending ??= this.readSnapshot(timeoutMs).finally(() => {
            this.pending = undefined;
        });
        return this.pending;
    }
    async readSnapshot(timeoutMs) {
        const deadline = performance.now() + timeoutMs;
        const rootWasRunning = isChildProcessRunning(this.child);
        const captureRootGroup = rootWasRunning || this.captureGroupAfterExit;
        if (!rootWasRunning) {
            this.captureGroupAfterExit = false;
        }
        try {
            const table = await readProcessTable(timeoutMs, undefined, this.requiredSnapshotPids(rootWasRunning));
            if (!this.retired) {
                // Identity probes include self and PID 1; descendant custody never does.
                table.delete(1);
                table.delete(process.pid);
                this.refresh(table, captureRootGroup);
                // An in-flight snapshot can precede the shell's last fork. Join one fresh
                // exit snapshot before retiring its group ownership or resolving terminal exit.
                if (this.captureGroupAfterExit && !isChildProcessRunning(this.child)) {
                    return await this.readSnapshot(Math.max(1, deadline - performance.now()));
                }
            }
            return true;
        }
        catch {
            this.recordSnapshotFailure(captureRootGroup);
            return false;
        }
    }
    recordSnapshotFailure(captureRootGroup) {
        if (isChildProcessRunning(this.child)) {
            this.failedRootObservation = true;
            return;
        }
        if (captureRootGroup) {
            this.unresolvedOwnership = true;
        }
        this.captureGroupAfterExit = false;
    }
    requiredSnapshotPids(rootWasRunning) {
        // An exited root PID may already belong to an inaccessible foreign process.
        // Only the live root and witnessed descendants still require observation.
        return [
            ...this.identities.keys(),
            ...(rootWasRunning && this.child.pid ? [this.child.pid] : []),
        ];
    }
    refresh(table, rootWasRunning) {
        this.verifyScope(table);
        const owned = new Set();
        for (const [pid, identity] of this.identities) {
            const observed = table.get(pid);
            if (observed && compareProcessBirthIdentity(identity.birth, observed.birth) === "matching") {
                owned.add(pid);
            }
        }
        this.includeRoot(table, owned);
        if (owned.has(this.child.pid ?? 0)) {
            this.failedRootObservation = false;
            this.unresolvedOwnership = false;
        }
        if (this.ownProcessGroup) {
            this.includeProcessGroup(table, owned, rootWasRunning);
        }
        includeProcessDescendants(table, owned);
        owned.delete(this.child.pid ?? 0);
        this.identities = new Map([...table].filter(([pid]) => owned.has(pid)));
    }
    verifyScope(table) {
        const expected = this.rootBirth ?? this.identities.values().next().value?.birth;
        const observation = table.values().next().value?.birth;
        if (expected &&
            observation &&
            compareProcessBirthIdentity(expected, observation) === "unknown") {
            throw new Error("Descendant process scope changed");
        }
    }
    includeRoot(table, owned) {
        const root = this.child.pid;
        const rootIdentity = root && table.get(root);
        if (rootIdentity && isChildProcessRunning(this.child)) {
            this.rootBirth ??= rootIdentity.birth;
            if (compareProcessBirthIdentity(this.rootBirth, rootIdentity.birth) === "matching") {
                owned.add(rootIdentity.pid);
            }
        }
    }
    includeProcessGroup(table, owned, rootWasRunning) {
        const root = this.child.pid;
        // A shell can exit while its first snapshot is in flight. Its recorded exit
        // bounds the final snapshot; subsequent discovery requires a witnessed member.
        if (!root || !(rootWasRunning || [...owned].some((pid) => table.get(pid)?.groupPid === root))) {
            return;
        }
        this.unresolvedOwnership = !this.admitGroupMembers(table, owned, root);
        if (!this.unresolvedOwnership) {
            this.failedRootObservation = false;
        }
    }
    admitGroupMembers(table, owned, groupPid) {
        let verified = true;
        for (const identity of table.values()) {
            if (identity.groupPid !== groupPid) {
                continue;
            }
            const beforeExit = this.startedBeforeRootExit(identity);
            if (beforeExit === undefined) {
                verified = false;
            }
            else if (beforeExit) {
                owned.add(identity.pid);
            }
        }
        return verified;
    }
    startedBeforeRootExit(identity) {
        const cutoff = this.groupExitedAt;
        if (cutoff === undefined) {
            return true;
        }
        if (cutoff === null) {
            return undefined;
        }
        if (identity.birth.kind !== "linux-proc") {
            return typeof cutoff === "number" ? Date.parse(identity.birth.value) <= cutoff : undefined;
        }
        if (typeof cutoff === "number" ||
            identity.birth.timeNamespace !== cutoff.timeNamespace ||
            !identity.clockTicksPerSecond) {
            return undefined;
        }
        // /proc/uptime floors to centiseconds and stat floors to USER_HZ ticks.
        // Compare the recorded exit's 10ms interval, without wall-clock conversion.
        return (BigInt(identity.birth.startTicks) * 100n <
            (cutoff.centiseconds + 1n) * identity.clockTicksPerSecond);
    }
    async signal(signal, timeoutMs) {
        if (!(await this.capture(timeoutMs)) || this.retired) {
            return;
        }
        // Never signal a saved PID without a fresh matching birth identity.
        for (const pid of this.identities.keys()) {
            try {
                process.kill(pid, signal);
            }
            catch {
                // A denied signal is not an exit receipt; only a fresh snapshot can retire custody.
            }
        }
    }
    hasTrackedProcesses() {
        return this.identities.size > 0;
    }
    hasUnresolvedOwnership() {
        return (this.unresolvedOwnership ||
            (!this.ownProcessGroup && this.failedRootObservation && !isChildProcessRunning(this.child)));
    }
    async waitForExit(timeoutMs) {
        const deadline = performance.now() + timeoutMs;
        do {
            if (!(await this.capture(Math.max(1, deadline - performance.now())))) {
                return false;
            }
            if (this.identities.size === 0) {
                return true;
            }
            await delay(Math.min(100, Math.max(0, deadline - performance.now())));
        } while (performance.now() < deadline);
        return false;
    }
    retire() {
        this.retired = true;
        this.child.off("exit", this.onRootExit);
        this.identities.clear();
    }
}
