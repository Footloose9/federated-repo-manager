import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import fs from "node:fs/promises";
import net from "node:net";
import path from "node:path";
import { probeProcessIdentity } from "../src/process-identity.js";
import { queueLockFilePath, queueSocketPath } from "../src/session/queue/paths.js";
import { withTempHome as withTempHomeFixture } from "./runtime-test-helpers.js";
export function queuePaths(homeDir, sessionId) {
    return {
        lockPath: queueLockFilePath(sessionId, homeDir),
        socketPath: queueSocketPath(sessionId, homeDir),
    };
}
export function withTempHome(run) {
    return withTempHomeFixture("acpx-test-home-", run);
}
export async function startKeeperProcess() {
    const keeper = spawn(process.execPath, ["-e", "setInterval(() => {}, 1000);"], {
        stdio: "ignore",
    });
    await once(keeper, "spawn");
    return keeper;
}
export function stopProcess(child) {
    if (child.pid && child.exitCode == null && child.signalCode == null) {
        child.kill("SIGKILL");
    }
}
export async function verifiedProcessIdentity(pid) {
    assert(pid);
    const probe = await probeProcessIdentity(pid);
    assert.equal(probe.state, "alive", "fixture process must have a verified birth identity");
    assert(probe.state === "alive");
    return probe.identity;
}
export async function writeQueueOwnerLock(options) {
    const now = new Date().toISOString();
    const createdAt = options.createdAt ?? now;
    const heartbeatAt = options.heartbeatAt ?? createdAt;
    await fs.mkdir(path.dirname(options.lockPath), { recursive: true });
    await fs.writeFile(options.lockPath, `${JSON.stringify({
        pid: options.pid,
        sessionId: options.sessionId,
        socketPath: options.socketPath,
        createdAt,
        heartbeatAt,
        ownerGeneration: options.ownerGeneration ?? Date.now() * 1_000 + Math.floor(Math.random() * 1_000),
        queueDepth: options.queueDepth ?? 0,
        ...(options.processIdentity ? { processIdentity: options.processIdentity } : {}),
        ...(options.mcpConfigPath ? { mcpConfigPath: options.mcpConfigPath } : {}),
        ...(options.mcpConfigFingerprint
            ? { mcpConfigFingerprint: options.mcpConfigFingerprint }
            : {}),
    })}\n`, "utf8");
}
export async function cleanupOwnerArtifacts(options) {
    if (process.platform !== "win32") {
        await fs.rm(options.socketPath, { force: true });
    }
    await fs.rm(options.lockPath, { force: true });
}
export async function listenServer(server, socketPath) {
    if (process.platform !== "win32") {
        await fs.mkdir(path.dirname(socketPath), { recursive: true });
    }
    await new Promise((resolve, reject) => {
        const onError = (error) => {
            reject(error);
        };
        server.once("error", onError);
        server.listen(socketPath, () => {
            server.off("error", onError);
            resolve();
        });
    });
}
export async function closeServer(server) {
    await new Promise((resolve) => {
        server.close(() => resolve());
    });
}
export function createSingleRequestServer(onRequest) {
    return net.createServer((socket) => {
        socket.setEncoding("utf8");
        let buffer = "";
        socket.on("data", (chunk) => {
            buffer += chunk;
            const newlineIndex = buffer.indexOf("\n");
            if (newlineIndex < 0) {
                return;
            }
            const line = buffer.slice(0, newlineIndex).trim();
            if (!line) {
                return;
            }
            onRequest(socket, JSON.parse(line));
        });
    });
}
export async function connectSocket(socketPath) {
    return await new Promise((resolve, reject) => {
        const socket = net.createConnection(socketPath);
        socket.setEncoding("utf8");
        const onConnect = () => {
            socket.off("error", onError);
            resolve(socket);
        };
        const onError = (error) => {
            socket.off("connect", onConnect);
            reject(error);
        };
        socket.once("connect", onConnect);
        socket.once("error", onError);
    });
}
export async function nextJsonLine(iterator, timeoutMs = 2_000) {
    let timer;
    const timeout = new Promise((_resolve, reject) => {
        timer = setTimeout(() => reject(new Error("Timed out waiting for queue line")), timeoutMs);
    });
    const next = (async () => {
        const result = await iterator.next();
        if (result.done || !result.value) {
            throw new Error("Queue socket closed before receiving expected line");
        }
        return JSON.parse(result.value);
    })();
    try {
        return await Promise.race([next, timeout]);
    }
    finally {
        clearTimeout(timer);
    }
}
