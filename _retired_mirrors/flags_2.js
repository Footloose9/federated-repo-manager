import path from "node:path";
import { InvalidArgumentError } from "commander";
import { splitCommandLine } from "../acp/client-process.js";
import { DEFAULT_AGENT_NAME, normalizeAgentName, resolveCanonicalAgentName, resolveAgentArgv, resolveAgentCommand as resolveAgentCommandFromRegistry, } from "../agent-registry.js";
import { DEFAULT_QUEUE_OWNER_TTL_MS } from "../session/session.js";
import { AUTH_POLICIES, NON_INTERACTIVE_PERMISSION_POLICIES, OUTPUT_FORMATS, } from "../types.js";
import { toTimerMilliseconds } from "./timer-duration.js";
export function hasExplicitPermissionModeFlag(flags) {
    return flags.approveAll === true || flags.approveReads === true || flags.denyAll === true;
}
function stringOption(value) {
    return typeof value === "string" ? value : undefined;
}
function numberOption(value) {
    return typeof value === "number" ? value : undefined;
}
function stringArrayOption(value) {
    return Array.isArray(value) && value.every((entry) => typeof entry === "string")
        ? value
        : undefined;
}
function nonEmptyStringOption(value) {
    return typeof value === "string" && value.length > 0 ? value : undefined;
}
export function parseOutputFormat(value) {
    if (!OUTPUT_FORMATS.includes(value)) {
        throw new InvalidArgumentError(`Invalid format "${value}". Expected one of: ${OUTPUT_FORMATS.join(", ")}`);
    }
    return value;
}
export function parseAuthPolicy(value) {
    if (!AUTH_POLICIES.includes(value)) {
        throw new InvalidArgumentError(`Invalid auth policy "${value}". Expected one of: ${AUTH_POLICIES.join(", ")}`);
    }
    return value;
}
export function parseNonInteractivePermissionPolicy(value) {
    if (!NON_INTERACTIVE_PERMISSION_POLICIES.includes(value)) {
        throw new InvalidArgumentError(`Invalid non-interactive permission policy "${value}". Expected one of: ${NON_INTERACTIVE_PERMISSION_POLICIES.join(", ")}`);
    }
    return value;
}
export function parseTimeoutSeconds(value) {
    const parsed = Number(value);
    if (!Number.isFinite(parsed) || parsed <= 0) {
        throw new InvalidArgumentError("Timeout must be a positive number of seconds");
    }
    const milliseconds = toTimerMilliseconds(parsed, false);
    if (milliseconds === undefined) {
        throw new InvalidArgumentError("Timeout exceeds the maximum supported timer delay");
    }
    return milliseconds;
}
export function parseTtlSeconds(value) {
    const parsed = Number(value);
    if (!Number.isFinite(parsed) || parsed < 0) {
        throw new InvalidArgumentError("TTL must be a non-negative number of seconds");
    }
    const milliseconds = toTimerMilliseconds(parsed, true);
    if (milliseconds === undefined) {
        throw new InvalidArgumentError("TTL exceeds the maximum supported timer delay");
    }
    return milliseconds;
}
export function parseSessionName(value) {
    const trimmed = value.trim();
    if (trimmed.length === 0) {
        throw new InvalidArgumentError("Session name must not be empty");
    }
    return trimmed;
}
export function parseNonEmptyValue(label, value) {
    const trimmed = value.trim();
    if (trimmed.length === 0) {
        throw new InvalidArgumentError(`${label} must not be empty`);
    }
    return trimmed;
}
export function parseSessionConfigOptionAssignment(value) {
    const separator = value.indexOf("=");
    if (separator <= 0 || separator === value.length - 1) {
        throw new InvalidArgumentError('Session config option must use "<key>=<value>" with non-empty parts');
    }
    const configId = value.slice(0, separator).trim();
    const configValue = value.slice(separator + 1).trim();
    if (configId.length === 0 || configValue.length === 0) {
        throw new InvalidArgumentError('Session config option must use "<key>=<value>" with non-empty parts');
    }
    return { configId, value: configValue };
}
function collectSessionConfigOptionAssignment(value, previous = []) {
    return [...previous, parseSessionConfigOptionAssignment(value)];
}
export function parseHistoryLimit(value) {
    const parsed = Number(value);
    if (!Number.isInteger(parsed) || parsed <= 0) {
        throw new InvalidArgumentError("Limit must be a positive integer");
    }
    return parsed;
}
export function parseDaysOlderThan(value) {
    const parsed = Number(value);
    if (!Number.isInteger(parsed) || parsed <= 0) {
        throw new InvalidArgumentError("--older-than must be a positive integer number of days");
    }
    return parsed;
}
export function parsePruneBeforeDate(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) {
        throw new InvalidArgumentError(`--before must be a valid date (e.g. 2026-01-01 or 2026-01-01T00:00:00Z)`);
    }
    return date;
}
export function parseAllowedTools(value) {
    const trimmed = value.trim();
    if (trimmed.length === 0) {
        return [];
    }
    const items = trimmed.split(",").map((item) => item.trim());
    if (items.some((item) => item.length === 0)) {
        throw new InvalidArgumentError("Allowed tools must be a comma-separated list without empty entries");
    }
    return items;
}
export function parseMaxTurns(value) {
    const parsed = Number(value);
    if (!Number.isInteger(parsed) || parsed <= 0) {
        throw new InvalidArgumentError("Max turns must be a positive integer");
    }
    return parsed;
}
export function resolveSystemPromptFlag(opts) {
    const replace = nonEmptyStringOption(opts.systemPrompt);
    const append = nonEmptyStringOption(opts.appendSystemPrompt);
    if (replace !== undefined && append !== undefined) {
        throw new InvalidArgumentError("Use only one of --system-prompt or --append-system-prompt");
    }
    if (replace !== undefined) {
        return replace;
    }
    if (append !== undefined) {
        return { append };
    }
    return undefined;
}
export function parsePromptRetries(value) {
    const parsed = Number(value);
    if (!Number.isInteger(parsed) || parsed < 0) {
        throw new InvalidArgumentError("Prompt retries must be a non-negative integer");
    }
    return parsed;
}
export function resolvePermissionMode(flags, defaultMode) {
    const selected = [flags.approveAll, flags.approveReads, flags.denyAll].filter(Boolean).length;
    if (selected > 1) {
        throw new InvalidArgumentError("Use only one permission mode: --approve-all, --approve-reads, or --deny-all");
    }
    if (flags.approveAll) {
        return "approve-all";
    }
    if (flags.approveReads) {
        return "approve-reads";
    }
    if (flags.denyAll) {
        return "deny-all";
    }
    return defaultMode;
}
export function addGlobalFlags(command) {
    return command
        .option("--agent <command>", "Raw ACP agent command (escape hatch)")
        .option("--cwd <dir>", "Working directory", process.cwd())
        .option("--auth-policy <policy>", "Authentication policy: skip or fail when auth is required", parseAuthPolicy)
        .option("--approve-all", "Auto-approve all permission requests")
        .option("--approve-reads", "Auto-approve read/search requests and prompt for writes")
        .option("--deny-all", "Deny all permission requests")
        .option("--non-interactive-permissions <policy>", "When prompting is unavailable: deny or fail", parseNonInteractivePermissionPolicy)
        .option("--permission-policy <json-or-file>", "Permission policy JSON or path (autoApprove, autoDeny, escalate, defaultAction)")
        .option("--policy <json-or-file>", "Alias for --permission-policy")
        .option("--format <fmt>", "Output format: text, json, quiet", parseOutputFormat)
        .option("--suppress-reads", "Suppress raw read-file contents in output")
        .option("--model <id>", "Agent model id")
        .option("--allowed-tools <list>", 'Allowed tool names as a comma-separated list (use "" for no tools)', parseAllowedTools)
        .option("--max-turns <count>", "Maximum turns for the session", parseMaxTurns)
        .option("--system-prompt <text>", "Replace the agent system prompt (claude-agent-acp via ACP _meta.systemPrompt)", (value) => parseNonEmptyValue("System prompt", value))
        .option("--append-system-prompt <text>", "Append text to the agent system prompt (claude-agent-acp via ACP _meta.systemPrompt.append)", (value) => parseNonEmptyValue("Append system prompt", value))
        .option("--prompt-retries <count>", "Retry failed prompt turns on transient errors (default: 0)", parsePromptRetries)
        .option("--json-strict", "Strict JSON mode: requires --format json and suppresses non-JSON stderr output")
        .option("--no-fs", "Do not advertise ACP filesystem capabilities")
        .option("--no-terminal", "Do not advertise ACP terminal capability")
        .option("--timeout <seconds>", "Maximum time to wait for agent response", parseTimeoutSeconds)
        .option("--ttl <seconds>", "Queue owner idle TTL before shutdown (0 = keep alive forever) (default: 300)", parseTtlSeconds)
        .option("--mcp-config <path>", "Load MCP servers from a JSON config file instead of project/global mcpServers")
        .option("--verbose", "Enable verbose debug logs");
}
export function addSessionOption(command) {
    return command
        .option("-s, --session <name>", "Use named session instead of cwd default", parseSessionName)
        .option("--no-wait", "Queue prompt and return immediately when another prompt is already running");
}
export function addSessionNameOption(command) {
    return command.option("-s, --session <name>", "Use named session instead of cwd default", parseSessionName);
}
export function resolveSessionNameFromFlags(flags, command) {
    const directSession = parseOptionalSessionName(flags.session);
    if (directSession !== undefined) {
        return directSession;
    }
    // Commander parses options on the parent command when flags appear before the
    // subcommand (e.g. `acpx codex -s foo cancel`). Use optsWithGlobals() so
    // subcommands can still access those values.
    const allOpts = command.optsWithGlobals();
    return parseOptionalSessionName(allOpts.session);
}
function parseOptionalSessionName(value) {
    const session = stringOption(value);
    return session === undefined ? undefined : parseSessionName(session);
}
function resolveCommandOption(command, key, fallback) {
    // Explicit child values win; a child's --no-wait default must not hide a parent flag.
    for (let current = command; current; current = current.parent) {
        if (current.getOptionValueSource(key) === "cli") {
            return current.opts()[key];
        }
    }
    return fallback;
}
export function resolvePromptFlags(flags, command) {
    return {
        ...flags,
        file: stringOption(resolveCommandOption(command, "file", flags.file)),
        wait: resolveCommandOption(command, "wait", flags.wait) !== false,
    };
}
export function resolveSessionsListFlags(flags, command) {
    return {
        cursor: stringOption(resolveCommandOption(command, "cursor", flags.cursor)),
        filterCwd: stringOption(resolveCommandOption(command, "filterCwd", flags.filterCwd)),
        local: resolveCommandOption(command, "local", flags.local) === true,
    };
}
export function addPromptInputOption(command) {
    return command.option("-f, --file <path>", "Read prompt text from file path (use - for stdin)");
}
export function addExecConfigOption(command, description = "Set an ACP session config option before the one-shot prompt (repeatable)") {
    return command.option("--config-option <key=value>", description, collectSessionConfigOptionAssignment);
}
export function resolveGlobalFlags(command, config) {
    const opts = command.optsWithGlobals();
    const format = parseOutputFormat(opts.json === true ? "json" : (stringOption(opts.format) ?? config.format ?? "text"));
    const jsonStrict = opts.jsonStrict === true;
    const verbose = opts.verbose === true;
    assertOutputFlagCompatibility(format, jsonStrict, verbose);
    return {
        agent: resolveAgentOverride(stringOption(opts.agent)),
        cwd: resolveCwdOption(opts.cwd),
        authPolicy: resolveAuthPolicy(opts.authPolicy, config),
        nonInteractivePermissions: resolveNonInteractivePermissions(opts.nonInteractivePermissions, config),
        permissionPolicy: resolvePermissionPolicyOption(opts),
        jsonStrict,
        suppressReads: opts.suppressReads === true,
        fs: resolveCapabilityOption(opts.fs),
        terminal: resolveCapabilityOption(opts.terminal),
        timeout: resolveTimeoutOption(opts.timeout, config),
        ttl: resolveTtlOption(opts.ttl, config),
        verbose,
        format,
        model: resolveModelOption(opts.model),
        allowedTools: stringArrayOption(opts.allowedTools),
        maxTurns: numberOption(opts.maxTurns),
        systemPrompt: resolveSystemPromptFlag(opts),
        promptRetries: numberOption(opts.promptRetries),
        approveAll: opts.approveAll ? true : undefined,
        approveReads: opts.approveReads ? true : undefined,
        denyAll: opts.denyAll ? true : undefined,
    };
}
function resolveCwdOption(value) {
    return stringOption(value) ?? process.cwd();
}
function resolveAuthPolicy(optsValue, config) {
    const value = stringOption(optsValue);
    return value === undefined ? config.authPolicy : parseAuthPolicy(value);
}
function resolveNonInteractivePermissions(optsValue, config) {
    const value = stringOption(optsValue);
    return value === undefined
        ? config.nonInteractivePermissions
        : parseNonInteractivePermissionPolicy(value);
}
function resolvePermissionPolicyOption(opts) {
    const primary = stringOption(opts.permissionPolicy);
    const alias = stringOption(opts.policy);
    if (primary !== undefined && alias !== undefined && primary !== alias) {
        throw new InvalidArgumentError("Use only one permission policy flag: --permission-policy or --policy");
    }
    return primary ?? alias;
}
function resolveCapabilityOption(value) {
    return value === false ? false : undefined;
}
function resolveTimeoutOption(value, config) {
    return numberOption(value) ?? config.timeoutMs;
}
function resolveTtlOption(value, config) {
    return numberOption(value) ?? config.ttlMs ?? DEFAULT_QUEUE_OWNER_TTL_MS;
}
function assertOutputFlagCompatibility(format, jsonStrict, verbose) {
    if (jsonStrict && format !== "json") {
        throw new InvalidArgumentError("--json-strict requires --format json");
    }
    if (jsonStrict && verbose) {
        throw new InvalidArgumentError("--json-strict cannot be combined with --verbose");
    }
}
function resolveModelOption(value) {
    const model = stringOption(value);
    return model === undefined ? undefined : parseNonEmptyValue("Model", model);
}
function resolveAgentOverride(value) {
    if (value === undefined) {
        return undefined;
    }
    const command = parseNonEmptyValue("Agent command", value);
    // Parse now so a malformed command fails as a usage error instead of at spawn time.
    try {
        splitCommandLine(command);
    }
    catch (error) {
        throw new InvalidArgumentError(error instanceof Error ? error.message : String(error));
    }
    return command;
}
export function resolveOutputPolicy(format, jsonStrict) {
    return {
        format,
        jsonStrict,
        suppressReads: false,
        suppressNonJsonStderr: jsonStrict,
        queueErrorAlreadyEmitted: format !== "quiet",
        suppressSdkConsoleErrors: jsonStrict || format === "quiet",
    };
}
export function resolveAgentInvocation(explicitAgentName, globalFlags, config) {
    const override = resolveAgentOverride(globalFlags.agent);
    if (override !== undefined && explicitAgentName !== undefined) {
        throw new InvalidArgumentError("Do not combine positional agent with --agent override");
    }
    const agentName = explicitAgentName ?? config.defaultAgent ?? DEFAULT_AGENT_NAME;
    const command = resolveInvocationCommand(agentName, override, config);
    return {
        agentName,
        ...command,
        cwd: path.resolve(globalFlags.cwd),
    };
}
function resolveInvocationCommand(agentName, override, config) {
    if (override !== undefined) {
        return { agentCommand: override };
    }
    const normalizedAgentName = normalizeAgentName(agentName);
    const canonicalAgentName = resolveCanonicalAgentName(agentName);
    const configuredAgent = Object.hasOwn(config.agents, normalizedAgentName)
        ? config.agents[normalizedAgentName]
        : Object.hasOwn(config.agents, canonicalAgentName)
            ? config.agents[canonicalAgentName]
            : undefined;
    if (configuredAgent) {
        return {
            agentCommand: configuredAgent.command,
            ...(configuredAgent.argv ? { agentArgv: [...configuredAgent.argv] } : {}),
        };
    }
    const agentArgv = resolveAgentArgv(agentName);
    return {
        agentCommand: resolveAgentCommandFromRegistry(agentName),
        ...(agentArgv ? { agentArgv } : {}),
    };
}
