import { spawn } from "node:child_process";
import { InterruptedError, TimeoutError } from "../../async-control.js";
import { describeSpawnEnoent } from "../../errors.js";
import { resolveFlowTimeoutMs } from "../timeout.js";
import { createShellOutputCapture, validateShellActionMaxBufferBytes } from "./shell-output.js";
import { hasShellProcesses, stopShellProcess } from "./shell-process.js";
function writeShellStdin(child, stdin) {
    const stream = child.stdin;
    if (!stream) {
        return;
    }
    stream.on("error", () => {
        // A child may close its input early; its exit status remains authoritative.
    });
    if (stdin != null && stream.writable && !stream.writableEnded) {
        stream.write(stdin);
    }
    if (stream.writable && !stream.writableEnded) {
        stream.end();
    }
}
export function formatShellActionSummary(spec) {
    return `shell: ${renderShellCommand(spec.command, spec.args ?? [])}`;
}
export function renderShellCommand(command, args) {
    const renderedArgs = args.map((arg) => JSON.stringify(arg)).join(" ");
    return renderedArgs.length > 0 ? `${command} ${renderedArgs}` : command;
}
function createShellFailureError(spec, args, exitCode, signal, stderr) {
    const status = signal ? `signal ${signal}` : `exit ${String(exitCode)}`;
    const details = stderr.length > 0 ? `\n${stderr.trim()}` : "";
    return new Error(`Shell action failed (${renderShellCommand(spec.command, args)}): ${status}${details}`);
}
/**
 * Resolve a shell-action timeout.
 * Non-positive values match withTimeout: no deadline (undefined).
 * Positive values arm SIGTERM/SIGKILL after that many ms.
 */
export function resolveShellActionTimeoutMs(timeoutMs) {
    return resolveFlowTimeoutMs(timeoutMs);
}
function rejectIfShellFailed(spec, args, result, timedOut, timeoutMs) {
    if (timedOut) {
        return new TimeoutError(timeoutMs ?? spec.timeoutMs ?? 0);
    }
    if (((result.exitCode ?? 0) !== 0 || result.signal != null) && spec.allowNonZeroExit !== true) {
        return createShellFailureError(spec, args, result.exitCode, result.signal, result.stderr);
    }
    return undefined;
}
function waitForShellResult(child, spec, args, cwd, startMs, termination, mode) {
    const stdoutStream = child.stdout;
    const stderrStream = child.stderr;
    if (!stdoutStream || !stderrStream) {
        throw new Error("Shell action child is missing stdio pipes");
    }
    return new Promise((resolve, reject) => {
        let settled = false;
        let drainDeadline;
        const fail = (error) => {
            clearTimeout(drainDeadline);
            settled = true;
            reject(error);
        };
        const capture = createShellOutputCapture(spec.maxBufferBytes, () => settled || (mode === "node" && termination.cancelled()), (error) => {
            if (termination.cancelled()) {
                return;
            }
            fail(error);
            void termination.cancel("SIGTERM").catch(fail);
        });
        stdoutStream.setEncoding("utf8");
        stderrStream.setEncoding("utf8");
        stdoutStream.on("data", (chunk) => {
            capture.append("stdout", chunk);
        });
        stderrStream.on("data", (chunk) => {
            capture.append("stderr", chunk);
        });
        child.once("error", fail);
        const finish = (exitCode, signal) => {
            clearTimeout(drainDeadline);
            if (settled) {
                return;
            }
            settled = true;
            if (mode === "node" && !termination.cancelled()) {
                // Keep inherited pipes draining without holding a completed host alive.
                stdoutStream.unref();
                stderrStream.unref();
            }
            const { stdout, stderr } = capture.output;
            const result = {
                command: spec.command,
                args,
                cwd,
                stdout,
                stderr,
                combinedOutput: `${stdout}${stderr}`,
                exitCode,
                signal,
                durationMs: Date.now() - startMs,
                timedOut: mode === "node" ? termination.cancelled() : termination.timedOut(),
            };
            resolve(result);
        };
        child.once("close", finish);
        if (mode === "node") {
            child.once("exit", (exitCode, signal) => {
                if (settled) {
                    return;
                }
                // Drain the wrapper's last writes, but bound inherited descendant pipes.
                drainDeadline = setTimeout(() => finish(exitCode, signal), 100);
            });
        }
    });
}
function createShellTermination(child, timeoutMs, options) {
    const closed = new Promise((resolve) => child.once("close", () => resolve()));
    let rejectCleanup = () => { };
    const cleanupFailure = new Promise((_resolve, reject) => {
        rejectCleanup = reject;
    });
    let termination;
    let timedOut = false;
    let cancelled = false;
    let released = false;
    let deadline;
    let monitor;
    let unregister;
    const clearDeadline = () => {
        if (deadline) {
            clearTimeout(deadline);
        }
    };
    const release = () => {
        if (released) {
            return;
        }
        released = true;
        clearDeadline();
        if (monitor) {
            clearInterval(monitor);
        }
        options.signal?.removeEventListener("abort", onAbort);
        unregister?.();
    };
    const cancel = (signal) => {
        if (termination) {
            return termination;
        }
        if (released) {
            return Promise.resolve();
        }
        clearDeadline();
        cancelled = true;
        termination = stopShellProcess(child, closed, signal).finally(release);
        void termination.catch(rejectCleanup);
        return termination;
    };
    const onAbort = () => {
        void cancel(options.terminationSignal ?? "SIGTERM");
    };
    options.signal?.addEventListener("abort", onAbort, { once: true });
    if (timeoutMs != null) {
        deadline = setTimeout(() => {
            timedOut = true;
            void cancel("SIGTERM");
        }, timeoutMs);
    }
    unregister = options.registerOwner?.({ cancel, release });
    if (unregister) {
        child.once("close", () => {
            if (released || termination) {
                return;
            }
            const prune = () => {
                if (!termination && !hasShellProcesses(child)) {
                    release();
                }
            };
            monitor = setInterval(prune, 100);
            monitor.unref();
            prune();
        });
    }
    return {
        cancel,
        timedOut: () => timedOut,
        cancelled: () => cancelled,
        cleanupFailure,
        async dispose() {
            clearDeadline();
            try {
                await termination;
            }
            finally {
                if (!unregister) {
                    release();
                }
            }
        },
    };
}
export async function runShellAction(spec, options = {}) {
    const { timedOut, ...result } = await runShellProcess(spec, options, "node");
    const failure = rejectIfShellFailed(spec, result.args, result, timedOut, resolveShellActionTimeoutMs(spec.timeoutMs));
    if (failure) {
        throw failure;
    }
    return result;
}
export async function runShellCommand(spec, options) {
    return await runShellProcess(spec, options, "command");
}
async function runShellProcess(spec, options, mode) {
    options.signal?.throwIfAborted();
    const cwd = spec.cwd ?? process.cwd();
    const args = spec.args ?? [];
    const startMs = Date.now();
    const timeoutMs = resolveShellActionTimeoutMs(spec.timeoutMs);
    validateShellActionMaxBufferBytes(spec.maxBufferBytes);
    if (spec.stdin !== undefined && typeof spec.stdin !== "string") {
        throw new TypeError("stdin must be a string");
    }
    const env = {
        ...process.env,
        ...spec.env,
    };
    const child = spawn(spec.command, args, {
        cwd,
        env,
        shell: spec.shell,
        stdio: ["pipe", "pipe", "pipe"],
        windowsHide: true,
        detached: process.platform !== "win32",
    });
    const termination = createShellTermination(child, timeoutMs, options);
    const finish = waitForShellResult(child, spec, args, cwd, startMs, termination, mode);
    try {
        writeShellStdin(child, spec.stdin);
        const result = await Promise.race([finish, termination.cleanupFailure]);
        throwIfShellCancelled(options.signal, mode);
        return result;
    }
    catch (error) {
        await termination.cancel("SIGTERM");
        throw describeSpawnEnoent(error, `Shell action failed (${renderShellCommand(spec.command, args)}): `, { command: spec.command, cwd, env });
    }
    finally {
        await termination.dispose();
    }
}
function throwIfShellCancelled(signal, mode) {
    if (!signal?.aborted) {
        return;
    }
    const reason = signal.reason;
    if (mode === "command" || reason instanceof TimeoutError || reason instanceof InterruptedError) {
        throw reason;
    }
}
