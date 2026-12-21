"""Optional, read-only stdio server. Install requirements-mcp.txt separately."""
from mcp.server.fastmcp import FastMCP
import store
import study
from workspace_store import ACTIVE, ROOT, WorkspaceContext

mcp = FastMCP("StudyPrism")


@mcp.tool()
def list_papers(query: str = "") -> list[dict]:
    """Find local papers by filename without exposing absolute paths."""
    token = ACTIVE.set(WorkspaceContext("literature", ROOT))
    try:
        return [{k: row.get(k) for k in ("sha", "file", "pages", "claims")}
                for row in store.library() if query.casefold() in str(row.get("file")).casefold()][:100]
    finally:
        ACTIVE.reset(token)


@mcp.tool()
def paper_summary(sha: str) -> dict:
    """Retrieve a saved summary by the SHA returned by list_papers."""
    if len(sha)!=64 or any(c not in "0123456789abcdef" for c in sha):
        raise ValueError("Invalid paper ID")
    context = WorkspaceContext("literature", ROOT)
    if context.lookup(sha) is None:
        return {}
    token = ACTIVE.set(context)
    try:
        return (store.load(sha) or {}).get("summary") or {}
    finally:
        ACTIVE.reset(token)


@mcp.tool()
def tutor_courses() -> dict:
    """Read course checkpoints. Browser practice history is private."""
    return study.courses()


if __name__ == "__main__":
    mcp.run(transport="stdio")
