#!/usr/bin/env bash
# Jira REST API integration (curl + jq)

#==============================================================================
# Auth Header
#==============================================================================
_jira_auth_header() {
    local email
    email=$(config_get "jira.email")
    local token
    token=$(config_get "jira.api_token")
    local encoded
    encoded=$(echo -n "${email}:${token}" | base64 -w0 2>/dev/null || echo -n "${email}:${token}" | base64)
    echo "Basic ${encoded}"
}

_jira_base_url() {
    local url
    url=$(config_get "jira.base_url")
    # Strip trailing slash
    echo "${url%/}"
}

#==============================================================================
# API Calls
#==============================================================================
jira_api_get() {
    local endpoint="$1"
    local base_url
    base_url=$(_jira_base_url)
    local auth
    auth=$(_jira_auth_header)

    http_request "GET" "${base_url}${endpoint}" "" "$auth"
}

jira_api_post() {
    local endpoint="$1"
    local data="$2"
    local base_url
    base_url=$(_jira_base_url)
    local auth
    auth=$(_jira_auth_header)

    http_request "POST" "${base_url}${endpoint}" "$data" "$auth"
}

#==============================================================================
# Search
#==============================================================================
jira_search_issues() {
    local jql="${1:-}"
    local limit="${2:-20}"
    local project_key

    if [[ -z "$jql" ]]; then
        project_key=$(config_get "jira.project_key")
        local default_jql
        default_jql=$(config_get "jira.default_jql" 2>/dev/null || echo "")
        if [[ -n "$default_jql" ]]; then
            jql="$default_jql"
        else
            jql="project = ${project_key} AND assignee is EMPTY AND status = 'Open' AND sprint in openSprints() ORDER BY priority DESC"
        fi
    fi

    local body
    body=$(jq -n \
        --arg jql "$jql" \
        --argjson max "$limit" \
        '{jql: $jql, maxResults: $max, fields: ["summary","status","priority","assignee","issuetype","created","description"]}')

    log_debug "POST /rest/api/3/search/jql body: $body"

    local response
    response=$(jira_api_post "/rest/api/3/search/jql" "$body") || return 1

    log_debug "Search response: $(echo "$response" | head -c 500)"

    echo "$response"
}

#==============================================================================
# Issue Details
#==============================================================================
jira_get_issue() {
    local issue_key="$1"

    local response
    response=$(jira_api_get "/rest/api/3/issue/${issue_key}?fields=summary,status,priority,assignee,issuetype,description,comment,subtasks,parent,labels") || return 1

    echo "$response"
}

jira_get_issue_summary() {
    local issue_key="$1"
    local issue_data
    issue_data=$(jira_get_issue "$issue_key") || return 1

    echo "$issue_data" | jq -r '.fields.summary // "No summary"'
}

jira_get_issue_description() {
    local issue_key="$1"
    local issue_data="${2:-}"

    if [[ -z "$issue_data" ]]; then
        issue_data=$(jira_get_issue "$issue_key") || return 1
    fi

    # Jira API v3 uses ADF (Atlassian Document Format) for description
    # Extract text content from the ADF structure
    echo "$issue_data" | jq -r '
        .fields.description // {} |
        if type == "object" then
            [.. | .text? // empty] | join("\n")
        elif type == "string" then
            .
        else
            "No description"
        end
    '
}

#==============================================================================
# Transitions
#==============================================================================
jira_get_transitions() {
    local issue_key="$1"
    jira_api_get "/rest/api/3/issue/${issue_key}/transitions" | jq -r '.transitions'
}

jira_transition_issue() {
    local issue_key="$1"
    local target_status="$2"

    # Get available transitions
    local transitions
    transitions=$(jira_get_transitions "$issue_key") || return 1

    # Find the transition ID for the target status
    local transition_id
    transition_id=$(echo "$transitions" | jq -r --arg status "$target_status" '
        .[] | select(.name | ascii_downcase == ($status | ascii_downcase)) | .id
    ' | head -1)

    if [[ -z "$transition_id" || "$transition_id" == "null" ]]; then
        # Try partial match
        transition_id=$(echo "$transitions" | jq -r --arg status "$target_status" '
            .[] | select(.name | ascii_downcase | contains($status | ascii_downcase)) | .id
        ' | head -1)
    fi

    if [[ -z "$transition_id" || "$transition_id" == "null" ]]; then
        log_warn "No transition found for status '$target_status' on $issue_key"
        log_debug "Available transitions: $(echo "$transitions" | jq -r '.[].name')"
        return 1
    fi

    jira_api_post "/rest/api/3/issue/${issue_key}/transitions" \
        "{\"transition\":{\"id\":\"${transition_id}\"}}"
}

#==============================================================================
# Comments
#==============================================================================
jira_add_comment() {
    local issue_key="$1"
    local comment_text="$2"

    # Jira API v3 uses ADF for comments
    local body
    body=$(jq -n --arg text "$comment_text" '{
        body: {
            version: 1,
            type: "doc",
            content: [{
                type: "paragraph",
                content: [{
                    type: "text",
                    text: $text
                }]
            }]
        }
    }')

    jira_api_post "/rest/api/3/issue/${issue_key}/comment" "$body"
}

#==============================================================================
# Parsing Helpers
#==============================================================================
jira_parse_issues_table() {
    local json_data="$1"

    echo "$json_data" | jq -r '
        .issues[]? |
        [
            .key,
            (.fields.priority.name // "None"),
            (.fields.status.name // "Unknown"),
            (.fields.issuetype.name // "Task"),
            (.fields.summary // "No summary" | if length > 60 then .[:57] + "..." else . end)
        ] | @tsv
    '
}

jira_parse_issue_keys() {
    local json_data="$1"
    echo "$json_data" | jq -r '.issues[]?.key'
}

jira_issue_count() {
    local json_data="$1"
    echo "$json_data" | jq -r '.total // (.issues | length) // 0'
}
