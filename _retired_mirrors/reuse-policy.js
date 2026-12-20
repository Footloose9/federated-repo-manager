import path from "node:path";
export function shouldReuseExistingRecord(record, params) {
    if (record.acpx?.reset_on_next_ensure === true) {
        return false;
    }
    if (path.resolve(record.cwd) !== path.resolve(params.cwd)) {
        return false;
    }
    if (record.agentCommand !== params.agentCommand) {
        return false;
    }
    if (!sameArgv(record.agentArgv, params.agentArgv)) {
        return false;
    }
    if (params.resumeSessionId && record.acpSessionId !== params.resumeSessionId) {
        return false;
    }
    return true;
}
function sameArgv(left, right) {
    const leftValues = left ?? [];
    const rightValues = right ?? [];
    return (leftValues.length === rightValues.length &&
        leftValues.every((value, index) => value === rightValues[index]));
}
