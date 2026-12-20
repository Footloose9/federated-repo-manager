import { resolveRequestedConfigOption } from "../acp/model-support.js";
import { assertControlAuthority, withTimeout } from "../async-control.js";
import { applyConfigOptionSelection } from "./config-options.js";
import { advertisedModelState } from "./model-state.js";
export async function applySessionConfigOptions(params) {
    let state = params.getState();
    const selections = [];
    for (const selection of params.configOptions ?? []) {
        assertControlAuthority(params.authority);
        const models = advertisedModelState(params.getState());
        const { modelConfigId, resolvedValue } = resolveRequestedConfigOption({
            ...selection,
            models,
            agentCommand: params.agentCommand,
        });
        const response = await withTimeout(params.client.setSessionConfigOption(params.sessionId, selection.configId, selection.value, models, params.authority), params.timeoutMs);
        assertControlAuthority(params.authority);
        state = applyConfigOptionSelection(params.getState(), selection.configId, selection.value, response, modelConfigId, resolvedValue);
        params.setState(state);
        const acceptedValue = Array.isArray(response?.configOptions)
            ? response.configOptions.find((option) => option.id === selection.configId)?.currentValue
            : undefined;
        selections.push({
            ...selection,
            acceptedValue: typeof acceptedValue === "string" ? acceptedValue : resolvedValue,
            reported: typeof acceptedValue === "string",
        });
    }
    return { state, selections };
}
export function describeSessionConfiguration(params) {
    return {
        ...(params.requestedModel === undefined
            ? {}
            : {
                model: {
                    requested: params.requestedModel,
                    applied: params.modelApplied,
                    ...(params.state?.current_model_id === undefined
                        ? {}
                        : { accepted: params.state.current_model_id }),
                },
            }),
        configOptions: params.selections,
    };
}
