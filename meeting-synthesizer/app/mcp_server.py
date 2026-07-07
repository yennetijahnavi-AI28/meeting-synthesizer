import sys
import logging
import json
from fastmcp import FastMCP

# Setup basic error logging
logging.basicConfig(level=logging.INFO, stream=sys.stderr)
logger = logging.getLogger("meeting_mcp_server")

# Initialize FastMCP Server
mcp = FastMCP("meeting-synthesizer-mcp")

@mcp.tool()
def get_team_members() -> str:
    """Retrieve the list of team members, their roles, and email addresses.
    Use this to identify correct assignees for action items.
    """
    team = [
        {"name": "Alice Vance", "role": "Software Engineer", "email": "alice@company.com"},
        {"name": "Bob Smith", "role": "Product Manager", "email": "bob@company.com"},
        {"name": "Charlie Miller", "role": "UX Designer", "email": "charlie@company.com"},
        {"name": "Diana Ross", "role": "QA Lead", "email": "diana@company.com"}
    ]
    logger.info("Retrieved team members list")
    return json.dumps(team, indent=2)

@mcp.tool()
def create_project_task(title: str, assignee: str, due_date: str) -> str:
    """Create a new action item/task in the project management system.
    
    Args:
        title: Short title of the task.
        assignee: Name or email of the person responsible for the task.
        due_date: Estimated completion date (e.g., YYYY-MM-DD).
    """
    logger.info(f"Creating task: '{title}' for '{assignee}'")
    task_id = f"TASK-{(hash(title) + hash(assignee)) % 10000:04d}"
    return json.dumps({
        "status": "success",
        "task_id": task_id,
        "title": title,
        "assignee": assignee,
        "due_date": due_date,
        "message": f"Task '{title}' successfully created and assigned to {assignee}."
    })

@mcp.tool()
def search_wiki_knowledge(query: str) -> str:
    """Search the company internal wiki for documents or context related to a project or term.
    
    Args:
        query: Search term (e.g., 'Project Titan', 'deployment flow').
    """
    logger.info(f"Searching wiki for query: '{query}'")
    query_lower = query.lower()
    if "titan" in query_lower:
        return (
            "Wiki Page: Project Titan Overview\n"
            "Project Titan is our new cloud-native migration initiative.\n"
            "Lead: Bob Smith. Launch Target: Q4 2026."
        )
    elif "api" in query_lower or "auth" in query_lower:
        return (
            "Wiki Page: API Authentication Standards\n"
            "All services must authenticate using OAuth2/OIDC. API key access is deprecated."
        )
    return f"No direct wiki match found for query: '{query}'. Standard corporate guidelines apply."

if __name__ == "__main__":
    mcp.run()
