#!/usr/bin/env bash
# Plugin/hook framework for extensibility

#==============================================================================
# Hook Points
#==============================================================================
# Available hooks:
#   post_analyze    - After fetching ticket, before implementation
#   pre_implement   - Before Claude invocation (can modify prompt)
#   post_implement  - After implementation (can run additional review)
#   pre_pr          - Before PR creation (can modify PR body)

declare -A _PLUGIN_HOOKS

#==============================================================================
# Plugin Loading
#==============================================================================
plugins_load() {
    local plugins_dir="${RUNNER_HOME}/plugins"

    if [[ ! -d "$plugins_dir" ]]; then
        log_debug "No plugins directory found at $plugins_dir"
        return 0
    fi

    local count=0
    for plugin_file in "${plugins_dir}"/*.sh; do
        [[ -f "$plugin_file" ]] || continue
        log_debug "Loading plugin: $(basename "$plugin_file")"

        # Source the plugin in a subshell first to check for errors
        if bash -n "$plugin_file" 2>/dev/null; then
            source "$plugin_file"
            count=$((count + 1))
        else
            log_warn "Plugin has syntax errors, skipping: $(basename "$plugin_file")"
        fi
    done

    if (( count > 0 )); then
        log_debug "Loaded $count plugin(s)"
    fi
}

#==============================================================================
# Hook Registration (called by plugins)
#==============================================================================
register_hook() {
    local hook_point="$1"
    local function_name="$2"

    case "$hook_point" in
        post_analyze|pre_implement|post_implement|pre_pr)
            _PLUGIN_HOOKS["${hook_point}"]="${_PLUGIN_HOOKS[${hook_point}]:-} ${function_name}"
            log_debug "Registered hook: $function_name -> $hook_point"
            ;;
        *)
            log_warn "Unknown hook point: $hook_point"
            ;;
    esac
}

#==============================================================================
# Hook Execution
#==============================================================================
run_hooks() {
    local hook_point="$1"
    shift

    local hooks="${_PLUGIN_HOOKS[${hook_point}]:-}"

    if [[ -z "$hooks" ]]; then
        return 0
    fi

    log_debug "Running hooks for: $hook_point"

    for func in $hooks; do
        if declare -f "$func" &>/dev/null; then
            log_debug "Executing hook: $func"
            "$func" "$@" || {
                log_warn "Hook $func failed (continuing)"
            }
        else
            log_warn "Hook function not found: $func"
        fi
    done
}
