"""Jira REST API client (httpx async) with retry and ADF parsing."""

from __future__ import annotations

import asyncio
from base64 import b64encode

import httpx

from emons_runners.core.log import log_debug, log_error, log_warn
from emons_runners.core.types import JiraIssue


class JiraClient:
    """Async Jira REST API v3 client."""

    def __init__(self, base_url: str, email: str, api_token: str) -> None:
        self.base_url = base_url.rstrip("/")
        creds = b64encode(f"{email}:{api_token}".encode()).decode()
        self._headers = {
            "Authorization": f"Basic {creds}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers=self._headers,
                timeout=30.0,
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def _request(
        self,
        method: str,
        endpoint: str,
        json_data: dict | None = None,
        max_retries: int = 3,
    ) -> dict:
        """HTTP request with exponential backoff for 429/5xx."""
        client = await self._get_client()
        url = f"{self.base_url}{endpoint}"
        wait_time = 1.0

        for attempt in range(max_retries):
            try:
                resp = await client.request(method, url, json=json_data)
                if resp.status_code >= 200 and resp.status_code < 300:
                    return resp.json() if resp.content else {}
                if resp.status_code in (429,) or resp.status_code >= 500:
                    if attempt < max_retries - 1:
                        log_warn(f"HTTP {resp.status_code} — retrying in {wait_time}s (attempt {attempt + 2}/{max_retries})")
                        await asyncio.sleep(wait_time)
                        wait_time *= 2
                        continue
                log_error(f"HTTP {resp.status_code} from {method} {url}")
                log_debug(f"Response: {resp.text[:500]}")
                raise httpx.HTTPStatusError(
                    f"HTTP {resp.status_code}",
                    request=resp.request,
                    response=resp,
                )
            except httpx.RequestError as exc:
                if attempt < max_retries - 1:
                    log_warn(f"Request error: {exc} — retrying in {wait_time}s")
                    await asyncio.sleep(wait_time)
                    wait_time *= 2
                    continue
                raise

        raise RuntimeError(f"Max retries ({max_retries}) exceeded for {method} {url}")

    # -- search -------------------------------------------------------------

    async def search(self, jql: str, limit: int = 20) -> list[JiraIssue]:
        """Search for issues using JQL. Returns parsed JiraIssue list."""
        body = {
            "jql": jql,
            "maxResults": limit,
            "fields": [
                "summary", "status", "priority", "assignee",
                "issuetype", "created", "description",
            ],
        }
        log_debug(f"POST /rest/api/3/search/jql body: {body}")
        data = await self._request("POST", "/rest/api/3/search/jql", json_data=body)
        issues: list[JiraIssue] = []
        for raw in data.get("issues", []):
            fields = raw.get("fields", {})
            issues.append(JiraIssue(
                key=raw["key"],
                summary=fields.get("summary") or "No summary",
                description=self._parse_adf(fields.get("description")),
                status=(fields.get("status") or {}).get("name", "Unknown"),
                priority=(fields.get("priority") or {}).get("name", "None"),
                issue_type=(fields.get("issuetype") or {}).get("name", "Task"),
                assignee=(fields.get("assignee") or {}).get("displayName", "Unassigned"),
            ))
        return issues

    async def search_raw(self, jql: str, limit: int = 20) -> dict:
        """Return raw Jira search response."""
        body = {
            "jql": jql,
            "maxResults": limit,
            "fields": [
                "summary", "status", "priority", "assignee",
                "issuetype", "created", "description",
            ],
        }
        return await self._request("POST", "/rest/api/3/search/jql", json_data=body)

    # -- single issue -------------------------------------------------------

    async def get_issue(self, key: str) -> JiraIssue:
        """Fetch a single issue by key."""
        data = await self._request(
            "GET",
            f"/rest/api/3/issue/{key}?fields=summary,status,priority,assignee,issuetype,description,comment,subtasks,parent,labels",
        )
        fields = data.get("fields", {})
        return JiraIssue(
            key=data["key"],
            summary=fields.get("summary") or "No summary",
            description=self._parse_adf(fields.get("description")),
            status=(fields.get("status") or {}).get("name", "Unknown"),
            priority=(fields.get("priority") or {}).get("name", "None"),
            issue_type=(fields.get("issuetype") or {}).get("name", "Task"),
            assignee=(fields.get("assignee") or {}).get("displayName", "Unassigned"),
        )

    # -- transitions --------------------------------------------------------

    async def transition(self, key: str, target_status: str) -> bool:
        """Transition an issue to a new status."""
        data = await self._request("GET", f"/rest/api/3/issue/{key}/transitions")
        transitions = data.get("transitions", [])

        # Exact match first, then partial
        tid: str | None = None
        for t in transitions:
            if t["name"].lower() == target_status.lower():
                tid = t["id"]
                break
        if tid is None:
            for t in transitions:
                if target_status.lower() in t["name"].lower():
                    tid = t["id"]
                    break

        if tid is None:
            names = [t["name"] for t in transitions]
            log_warn(f"No transition for '{target_status}' on {key}. Available: {names}")
            return False

        await self._request("POST", f"/rest/api/3/issue/{key}/transitions", json_data={"transition": {"id": tid}})
        return True

    # -- comments -----------------------------------------------------------

    async def add_comment(self, key: str, text: str) -> None:
        """Add an ADF comment to an issue."""
        body = {
            "body": {
                "version": 1,
                "type": "doc",
                "content": [{
                    "type": "paragraph",
                    "content": [{"type": "text", "text": text}],
                }],
            },
        }
        await self._request("POST", f"/rest/api/3/issue/{key}/comment", json_data=body)

    # -- ADF parsing --------------------------------------------------------

    @staticmethod
    def _parse_adf(desc: dict | str | None) -> str:
        """Extract plain text from Atlassian Document Format."""
        if desc is None:
            return "No description"
        if isinstance(desc, str):
            return desc

        texts: list[str] = []

        def _walk(node: dict | list) -> None:
            if isinstance(node, dict):
                if "text" in node:
                    texts.append(node["text"])
                for v in node.values():
                    if isinstance(v, (dict, list)):
                        _walk(v)
            elif isinstance(node, list):
                for item in node:
                    if isinstance(item, (dict, list)):
                        _walk(item)

        _walk(desc)
        return "\n".join(texts) if texts else "No description"
