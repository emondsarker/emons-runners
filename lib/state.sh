#!/usr/bin/env bash
# State tracking for in-progress work
# State files stored at ~/.emons-runners/state/<JIRA-ID>.json

#==============================================================================
# State File Operations
#==============================================================================
state_file_path() {
    local jira_id="$1"
    echo "${STATE_DIR}/${jira_id}.json"
}

state_exists() {
    local jira_id="$1"
    [[ -f "$(state_file_path "$jira_id")" ]]
}

state_create() {
    local jira_id="$1"
    local branch="$2"
    local worktree_path="$3"

    ensure_dir "$STATE_DIR"

    local state_file
    state_file=$(state_file_path "$jira_id")

    jq -n \
        --arg jira_id "$jira_id" \
        --arg branch "$branch" \
        --arg worktree_path "$worktree_path" \
        --arg stage "initialized" \
        --arg started_at "$(timestamp)" \
        '{
            jira_id: $jira_id,
            branch: $branch,
            worktree_path: $worktree_path,
            stage: $stage,
            started_at: $started_at,
            updated_at: $started_at,
            retries: 0,
            pr_url: null,
            error: null
        }' > "$state_file"

    log_debug "State created for $jira_id"
}

state_update() {
    local jira_id="$1"
    local field="$2"
    local value="$3"

    local state_file
    state_file=$(state_file_path "$jira_id")

    if [[ ! -f "$state_file" ]]; then
        log_warn "No state file for $jira_id"
        return 1
    fi

    local tmp
    tmp=$(mktemp)

    jq --arg field "$field" \
       --arg value "$value" \
       --arg now "$(timestamp)" \
       '.[$field] = $value | .updated_at = $now' "$state_file" > "$tmp" && mv "$tmp" "$state_file"
}

state_update_stage() {
    local jira_id="$1"
    local stage="$2"

    state_update "$jira_id" "stage" "$stage"
    log_debug "State $jira_id -> $stage"
}

state_increment_retries() {
    local jira_id="$1"

    local state_file
    state_file=$(state_file_path "$jira_id")

    if [[ ! -f "$state_file" ]]; then
        return 1
    fi

    local tmp
    tmp=$(mktemp)

    jq '.retries += 1 | .updated_at = now | todate' "$state_file" > "$tmp" && mv "$tmp" "$state_file"
}

state_get() {
    local jira_id="$1"
    local field="${2:-}"

    local state_file
    state_file=$(state_file_path "$jira_id")

    if [[ ! -f "$state_file" ]]; then
        return 1
    fi

    if [[ -n "$field" ]]; then
        jq -r --arg field "$field" '.[$field] // ""' "$state_file"
    else
        cat "$state_file"
    fi
}

state_get_stage() {
    local jira_id="$1"
    state_get "$jira_id" "stage"
}

state_remove() {
    local jira_id="$1"
    local state_file
    state_file=$(state_file_path "$jira_id")
    rm -f "$state_file"
    log_debug "State removed for $jira_id"
}

state_list_all() {
    ensure_dir "$STATE_DIR"

    for state_file in "${STATE_DIR}"/*.json; do
        [[ -f "$state_file" ]] || continue
        cat "$state_file"
        echo ""
    done
}

#==============================================================================
# Queue Operations
#==============================================================================
queue_add() {
    local jira_id="$1"
    local summary="${2:-}"

    local tmp
    tmp=$(mktemp)

    if [[ ! -f "$QUEUE_FILE" ]]; then
        echo '[]' > "$QUEUE_FILE"
    fi

    jq --arg id "$jira_id" \
       --arg summary "$summary" \
       --arg added_at "$(timestamp)" \
       '. + [{"jira_id": $id, "summary": $summary, "added_at": $added_at, "status": "pending"}]' \
       "$QUEUE_FILE" > "$tmp" && mv "$tmp" "$QUEUE_FILE"

    log_debug "Queued: $jira_id"
}

queue_next() {
    if [[ ! -f "$QUEUE_FILE" ]]; then
        return 1
    fi

    local next
    next=$(jq -r '[.[] | select(.status == "pending")][0].jira_id // empty' "$QUEUE_FILE")

    if [[ -z "$next" ]]; then
        return 1
    fi

    echo "$next"
}

queue_mark_processing() {
    local jira_id="$1"

    local tmp
    tmp=$(mktemp)

    jq --arg id "$jira_id" \
       '(.[] | select(.jira_id == $id)).status = "processing"' \
       "$QUEUE_FILE" > "$tmp" && mv "$tmp" "$QUEUE_FILE"
}

queue_mark_done() {
    local jira_id="$1"

    local tmp
    tmp=$(mktemp)

    jq --arg id "$jira_id" \
       '(.[] | select(.jira_id == $id)).status = "done"' \
       "$QUEUE_FILE" > "$tmp" && mv "$tmp" "$QUEUE_FILE"
}

queue_list() {
    if [[ ! -f "$QUEUE_FILE" ]]; then
        echo "[]"
        return
    fi
    cat "$QUEUE_FILE"
}

#==============================================================================
# Seen Tickets
#==============================================================================
seen_tickets_mark() {
    local jira_id="$1"

    ensure_dir "$STATE_DIR"

    if [[ ! -f "$SEEN_TICKETS_FILE" ]]; then
        echo '{}' > "$SEEN_TICKETS_FILE"
    fi

    local tmp
    tmp=$(mktemp)

    jq --arg id "$jira_id" --arg ts "$(timestamp)" \
       '.[$id] = $ts' "$SEEN_TICKETS_FILE" > "$tmp" && mv "$tmp" "$SEEN_TICKETS_FILE"
}

seen_tickets_is_new() {
    local jira_id="$1"

    if [[ ! -f "$SEEN_TICKETS_FILE" ]]; then
        return 0
    fi

    local seen
    seen=$(jq -r --arg id "$jira_id" '.[$id] // empty' "$SEEN_TICKETS_FILE")

    [[ -z "$seen" ]]
}
