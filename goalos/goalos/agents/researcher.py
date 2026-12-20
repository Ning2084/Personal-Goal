from __future__ import annotations

from typing import Any


class ResearchAgent:
    """Local research agent with curated knowledge + query matching."""

    KNOWLEDGE = [
        {
            "title": "Agent Harness Control Plane",
            "url": "https://developers.openai.com/api/docs/guides/agents-api/architecture",
            "snippet": "Harness acts as control plane; sandbox is isolated execution for files, commands, deps, ports, recoverable state.",
            "tags": ["sandbox", "harness", "architecture"],
        },
        {
            "title": "Durable Agent Runtime",
            "url": "https://docs.langchain.com/langsmith/data-plane",
            "snippet": "PostgreSQL stores users/runs/memory; Redis handles worker communication, cancel, realtime events.",
            "tags": ["postgres", "redis", "durable", "recovery"],
        },
        {
            "title": "MCP Tools",
            "url": "https://modelcontextprotocol.io",
            "snippet": "MCP defines tools, resources, prompts and authorization; Tool Gateway still owns risk policy.",
            "tags": ["mcp", "tools", "governance"],
        },
        {
            "title": "Langfuse Agent Observability",
            "url": "https://langfuse.com/docs/observability/features/agent-graphs",
            "snippet": "Organize traces into sessions; show agent graphs, human and automated scores.",
            "tags": ["langfuse", "trace", "observability"],
        },
        {
            "title": "HITL Tool Approval",
            "url": "https://goalos.local/docs/hitl",
            "snippet": "High/critical risk tools pause the loop, persist approval, resume only if approved and not expired.",
            "tags": ["hitl", "approval", "policy"],
        },
    ]

    def search(self, query: str) -> dict[str, Any]:
        q = query.lower()
        hits = []
        for item in self.KNOWLEDGE:
            score = sum(1 for t in item["tags"] if t in q) + (1 if any(w in item["snippet"].lower() for w in q.split()) else 0)
            if score or any(w in item["title"].lower() for w in q.split() if len(w) > 3):
                hits.append({**item, "score": score})
        hits.sort(key=lambda x: x["score"], reverse=True)
        if not hits:
            hits = self.KNOWLEDGE[:2]
        return {
            "query": query,
            "results": hits[:5],
            "summary": "; ".join(h["snippet"] for h in hits[:3]),
            "citations": [{"title": h["title"], "url": h["url"]} for h in hits[:5]],
        }
