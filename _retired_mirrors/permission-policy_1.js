import fs from "node:fs/promises";
import path from "node:path";
import { PERMISSION_POLICY_ACTIONS, } from "./types.js";
function asRecord(value) {
    if (!value || typeof value !== "object" || Array.isArray(value)) {
        return undefined;
    }
    return value;
}
function parseRuleList(value, key, source) {
    if (value == null) {
        return undefined;
    }
    if (!Array.isArray(value)) {
        throw new Error(`${source}: permission policy ${key} must be an array of strings`);
    }
    const parsed = value.map((entry) => {
        if (typeof entry !== "string" || entry.trim().length === 0) {
            throw new Error(`${source}: permission policy ${key} must contain only non-empty strings`);
        }
        return entry.trim();
    });
    return parsed;
}
function isPermissionPolicyAction(value) {
    return (typeof value === "string" && PERMISSION_POLICY_ACTIONS.includes(value));
}
function parseDefaultAction(value, source) {
    if (value == null) {
        return undefined;
    }
    if (!isPermissionPolicyAction(value)) {
        throw new Error(`${source}: permission policy defaultAction must be one of ${PERMISSION_POLICY_ACTIONS.join(", ")}`);
    }
    return value;
}
function assignRuleList(policy, key, value) {
    if (value) {
        policy[key] = value;
    }
}
export function parsePermissionPolicy(value, source = "permission policy") {
    const record = asRecord(value);
    if (!record) {
        throw new Error(`${source}: permission policy must be a JSON object`);
    }
    const policy = {};
    assignRuleList(policy, "autoApprove", parseRuleList(record.autoApprove, "autoApprove", source));
    assignRuleList(policy, "autoDeny", parseRuleList(record.autoDeny, "autoDeny", source));
    assignRuleList(policy, "escalate", parseRuleList(record.escalate, "escalate", source));
    const defaultAction = parseDefaultAction(record.defaultAction, source);
    if (defaultAction) {
        policy.defaultAction = defaultAction;
    }
    return policy;
}
export async function loadPermissionPolicySpec(spec, cwd) {
    const trimmed = spec?.trim();
    if (!trimmed) {
        return undefined;
    }
    if (trimmed.startsWith("{")) {
        return parsePermissionPolicy(JSON.parse(trimmed), "--permission-policy");
    }
    const policyPath = path.resolve(cwd, trimmed);
    const raw = await fs.readFile(policyPath, "utf8");
    return parsePermissionPolicy(JSON.parse(raw), policyPath);
}
