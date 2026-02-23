#!/usr/bin/env bash
# Terminal UI: tables, fzf selection, Kitty detection

#==============================================================================
# Table Rendering
#==============================================================================
display_table() {
    local header="$1"
    local data="$2"

    if [[ -z "$data" ]]; then
        echo -e "${DIM}No data to display${RESET}"
        return
    fi

    # Print header
    echo -e "${BOLD}${header}${RESET}"
    echo ""

    # Column headers
    printf "  ${DIM}%-12s %-10s %-14s %-8s %-55s${RESET}\n" \
        "KEY" "PRIORITY" "STATUS" "TYPE" "SUMMARY"
    printf "  ${DIM}%s${RESET}\n" "$(printf '%.0s─' $(seq 1 100))"

    # Data rows
    while IFS=$'\t' read -r key priority status type summary; do
        local priority_color="$RESET"
        case "$priority" in
            Highest|Critical) priority_color="$RED" ;;
            High)             priority_color="$YELLOW" ;;
            Medium)           priority_color="$CYAN" ;;
            Low|Lowest)       priority_color="$GREEN" ;;
        esac

        local status_color="$RESET"
        case "$status" in
            *Done*|*Closed*|*Resolved*)   status_color="$GREEN" ;;
            *Progress*|*Review*)          status_color="$YELLOW" ;;
            *Do*|*Open*|*Backlog*)        status_color="$BLUE" ;;
        esac

        printf "  %-12s ${priority_color}%-10s${RESET} ${status_color}%-14s${RESET} %-8s %-55s\n" \
            "$key" "$priority" "$status" "$type" "$summary"
    done <<< "$data"

    echo ""
}

#==============================================================================
# Issue Detail Display
#==============================================================================
display_issue_detail() {
    local issue_json="$1"

    local key summary status priority assignee issue_type
    key=$(echo "$issue_json" | jq -r '.key')
    summary=$(echo "$issue_json" | jq -r '.fields.summary // "No summary"')
    status=$(echo "$issue_json" | jq -r '.fields.status.name // "Unknown"')
    priority=$(echo "$issue_json" | jq -r '.fields.priority.name // "None"')
    assignee=$(echo "$issue_json" | jq -r '.fields.assignee.displayName // "Unassigned"')
    issue_type=$(echo "$issue_json" | jq -r '.fields.issuetype.name // "Task"')

    echo ""
    echo -e "  ${BOLD}${key}${RESET}: ${summary}"
    echo -e "  ${DIM}Type:${RESET} ${issue_type}  ${DIM}Priority:${RESET} ${priority}  ${DIM}Status:${RESET} ${status}  ${DIM}Assignee:${RESET} ${assignee}"
    echo ""
}

#==============================================================================
# Interactive Selection
#==============================================================================
select_issues_fzf() {
    local issues_tsv="$1"

    if ! command -v fzf &>/dev/null; then
        select_issues_basic "$issues_tsv"
        return $?
    fi

    local selected
    selected=$(echo "$issues_tsv" | \
        fzf --multi \
            --header="Select tickets (TAB to multi-select, ENTER to confirm)" \
            --preview-window=hidden \
            --delimiter=$'\t' \
            --with-nth=1,2,3,5 \
            --ansi \
            --height=40% \
            --border \
            --prompt="Tickets> " \
        2>/dev/null) || {
        # fzf failed or user cancelled - fall back to basic selection
        select_issues_basic "$issues_tsv"
        return $?
    }

    echo "$selected" | cut -f1
}

select_issues_basic() {
    local issues_tsv="$1"

    echo "" >&2
    echo -e "${BOLD}Select tickets to work on:${RESET}" >&2
    echo -e "${DIM}Enter ticket numbers separated by spaces, or 'all' for all, 'q' to quit${RESET}" >&2
    echo "" >&2

    local -a keys=()
    local -a summaries=()
    local idx=1

    while IFS=$'\t' read -r key priority status type summary; do
        keys+=("$key")
        summaries+=("$summary")
        printf "  ${CYAN}%2d)${RESET} %-12s %-10s %s\n" "$idx" "$key" "$priority" "$summary" >&2
        idx=$((idx + 1))
    done <<< "$issues_tsv"

    echo "" >&2
    read -r -p "$(echo -e "${YELLOW}Selection: ${RESET}")" selection

    if [[ "$selection" == "q" || "$selection" == "quit" ]]; then
        return 1
    fi

    if [[ "$selection" == "all" ]]; then
        printf '%s\n' "${keys[@]}"
        return 0
    fi

    for num in $selection; do
        if [[ "$num" =~ ^[0-9]+$ ]] && (( num >= 1 && num <= ${#keys[@]} )); then
            echo "${keys[$((num - 1))]}"
        fi
    done
}

#==============================================================================
# Progress Display
#==============================================================================
display_progress() {
    local current="$1"
    local total="$2"
    local label="${3:-Progress}"

    local pct=0
    if (( total > 0 )); then
        pct=$(( (current * 100) / total ))
    fi

    local bar_width=30
    local filled=$(( (pct * bar_width) / 100 ))
    local empty=$(( bar_width - filled ))

    printf "\r  ${label}: [${GREEN}%s${RESET}%s] %3d%% (%d/%d)" \
        "$(printf '%.0s█' $(seq 1 $filled 2>/dev/null) || true)" \
        "$(printf '%.0s░' $(seq 1 $empty 2>/dev/null) || true)" \
        "$pct" "$current" "$total"
}

display_spinner() {
    local pid="$1"
    local label="${2:-Working}"
    local chars='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
    local i=0

    while kill -0 "$pid" 2>/dev/null; do
        printf "\r  ${CYAN}${chars:$i:1}${RESET} ${label}..." >&2
        i=$(( (i + 1) % ${#chars} ))
        sleep 0.1
    done
    printf "\r  ${GREEN}✓${RESET} ${label}   \n" >&2
}

#==============================================================================
# Status Table
#==============================================================================
display_status_table() {
    local state_dir="$1"

    echo -e "${BOLD}In-Progress Work${RESET}"
    echo ""

    local found=false

    printf "  ${DIM}%-12s %-30s %-30s %-14s %-20s${RESET}\n" \
        "JIRA ID" "BRANCH" "WORKTREE" "STAGE" "STARTED"
    printf "  ${DIM}%s${RESET}\n" "$(printf '%.0s─' $(seq 1 110))"

    for state_file in "${state_dir}"/*.json; do
        [[ -f "$state_file" ]] || continue
        found=true

        local jira_id branch worktree stage started
        jira_id=$(jq -r '.jira_id // "?"' "$state_file")
        branch=$(jq -r '.branch // "?"' "$state_file" | sed 's/.*\///' | cut -c1-28)
        worktree=$(jq -r '.worktree_path // "?"' "$state_file" | sed "s|$HOME|~|" | rev | cut -d/ -f1-2 | rev)
        stage=$(jq -r '.stage // "?"' "$state_file")
        started=$(jq -r '.started_at // "?"' "$state_file" | cut -dT -f1,2 | tr T ' ' | cut -c1-19)

        local stage_color="$RESET"
        case "$stage" in
            implementing)  stage_color="$YELLOW" ;;
            verifying)     stage_color="$CYAN" ;;
            pr_created)    stage_color="$GREEN" ;;
            failed)        stage_color="$RED" ;;
        esac

        printf "  %-12s %-30s %-30s ${stage_color}%-14s${RESET} %-20s\n" \
            "$jira_id" "$branch" "$worktree" "$stage" "$started"
    done

    if [[ "$found" == "false" ]]; then
        echo -e "  ${DIM}No work in progress${RESET}"
    fi

    echo ""
}
