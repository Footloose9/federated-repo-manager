import { createHash } from "node:crypto";
import os from "node:os";
import path from "node:path";
function shortHash(value, length) {
    return createHash("sha256").update(value).digest("hex").slice(0, length);
}
export function queueKeyForSession(sessionId) {
    return shortHash(sessionId, 24);
}
export function queueBaseDir(homeDir = os.homedir()) {
    return path.join(homeDir, ".acpx", "queues");
}
export function queueSocketBaseDir(homeDir = os.homedir()) {
    if (process.platform === "win32") {
        return undefined;
    }
    return path.join("/tmp", `acpx-${shortHash(homeDir, 10)}`);
}
export function queueLockFilePath(sessionId, homeDir = os.homedir()) {
    return path.join(queueBaseDir(homeDir), `${queueKeyForSession(sessionId)}.lock`);
}
export function queueSocketPath(sessionId, homeDir = os.homedir()) {
    const key = queueKeyForSession(sessionId);
    if (process.platform === "win32") {
        return `\\\\.\\pipe\\acpx-${key}`;
    }
    return path.join(queueSocketBaseDir(homeDir) ?? "/tmp", `${key}.sock`);
}
