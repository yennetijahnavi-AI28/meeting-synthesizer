import os
import re
import sys
import json
import logging
import datetime
from typing import AsyncGenerator
from pydantic import BaseModel, Field

from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.tools import AgentTool, MCPToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters
from google.adk.workflow import Workflow, START
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.agents.context import Context
from google.genai import types

from app.config import config

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("meeting_synthesizer")

# Define state model
class MeetingState(BaseModel):
    transcript: str = ""
    summary: str = ""
    action_items: list[str] = Field(default_factory=list)
    approved: bool = False
    security_passed: bool = True
    security_logs: list[str] = Field(default_factory=list)

# Resolve MCP server absolute path dynamically
current_dir = os.path.dirname(os.path.abspath(__file__))
mcp_server_path = os.path.join(current_dir, "mcp_server.py")

# Configure Stdio Connection parameters for the MCP server
mcp_toolset = MCPToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,
            args=[mcp_server_path]
        )
    )
)

# Define sub-agents
notes_agent = LlmAgent(
    name="notes_agent",
    model=config.model,
    instruction=(
        "You are an expert notes taker. Your job is to analyze the meeting transcript "
        "and draft a high-quality, structured meeting summary with key discussion points "
        "and decisions. Format your output clearly using markdown. "
        "If you encounter acronyms, project names, or terms you don't understand, "
        "search the company wiki using the search_wiki_knowledge tool for context."
    ),
    description="Analyzes transcripts to generate structured summaries and key discussion points.",
    tools=[mcp_toolset],
)

action_item_agent = LlmAgent(
    name="action_item_agent",
    model=config.model,
    instruction=(
        "You are a task management expert. Your job is to extract all actionable items, "
        "decide who should own them, and estimate due dates. "
        "Use the get_team_members tool to see available team members and their emails, "
        "and assign tasks using the create_project_task tool. "
        "Format the output as a clean markdown checklist of action items with details of the assigned tasks."
    ),
    description="Extracts actionable items, assigns owners, and estimates due dates from transcripts.",
    tools=[mcp_toolset],
)

# Define Orchestrator agent
orchestrator_agent = LlmAgent(
    name="orchestrator_agent",
    model=config.model,
    instruction=(
        "You are the Lead Meeting Orchestrator. Your role is to take a meeting transcript "
        "and delegate to your sub-agents: notes_agent (for summarizing and extracting notes) "
        "and action_item_agent (for identifying tasks and action items). "
        "Combine their outputs into a final cohesive meeting synthesis report containing both "
        "the summary/notes and the action items checklist. "
        "You MUST call both sub-agents to complete the task."
    ),
    tools=[AgentTool(notes_agent), AgentTool(action_item_agent)],
    output_key="synthesis_report",
)

# Audit log helper
def write_audit_log(event_type: str, severity: str, details: str):
    log_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "security_audit.log")
    log_entry = {
        "timestamp": datetime.datetime.utcnow().isoformat() + "Z",
        "event_type": event_type,
        "severity": severity,
        "details": details
    }
    with open(log_file_path, "a") as f:
        f.write(json.dumps(log_entry) + "\n")

# Function nodes for workflow
def security_checkpoint(ctx: Context, node_input: types.Content) -> Event:
    """Security node to check for PII, prompt injections, and log events."""
    text = ""
    # Extract raw text
    if hasattr(node_input, "parts") and node_input.parts:
        text = "".join([p.text for p in node_input.parts if p.text])
    elif isinstance(node_input, str):
        text = node_input
    
    # 1. Prompt Injection Detection
    injection_keywords = [
        "ignore previous instructions",
        "system prompt",
        "you must now",
        "forget everything",
        "bypass security",
        "override settings"
    ]
    detected_injection = [kw for kw in injection_keywords if kw in text.lower()]
    if detected_injection:
        write_audit_log(
            event_type="PROMPT_INJECTION_DETECTED",
            severity="CRITICAL",
            details=f"Prompt injection keywords detected: {detected_injection}"
        )
        return Event(output="Security Block: Prompt injection detected.", route="security_failed")

    # 2. Domain-Specific Security Rule: Confidential Tags Check
    confidential_keywords = ["confidential_code_red", "highly_classified_meeting"]
    detected_confidential = [kw for kw in confidential_keywords if kw in text.lower()]
    if detected_confidential:
        write_audit_log(
            event_type="CONFIDENTIALITY_VIOLATION",
            severity="CRITICAL",
            details=f"Classified/Confidential keywords detected: {detected_confidential}"
        )
        return Event(output="Security Block: Highly classified/confidential transcript cannot be processed.", route="security_failed")

    # 3. PII Scrubbing (Emails and Phone Numbers)
    email_pattern = r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+'
    phone_pattern = r'\+?\d{1,4}?[-.\s]?\(?\d{1,3}?\)?[-.\s]?\d{1,4}[-.\s]?\d{1,4}[-.\s]?\d{1,9}'
    
    scrubbed_text = text
    emails = re.findall(email_pattern, text)
    if emails:
        scrubbed_text = re.sub(email_pattern, "[REDACTED_EMAIL]", scrubbed_text)
        write_audit_log(
            event_type="PII_SCRUBBED",
            severity="WARNING",
            details=f"Redacted {len(emails)} email address(es)."
        )
        
    phones = [p for p in re.findall(phone_pattern, text) if len(re.sub(r'\D', '', p)) >= 7]
    if phones:
        for p in phones:
            scrubbed_text = scrubbed_text.replace(p, "[REDACTED_PHONE]")
        write_audit_log(
            event_type="PII_SCRUBBED",
            severity="WARNING",
            details=f"Redacted {len(phones)} phone number(s)."
        )

    # Log successful access
    write_audit_log(
        event_type="ACCESS_GRANTED",
        severity="INFO",
        details="Transcript security check passed successfully."
    )
    
    ctx.state["transcript"] = scrubbed_text
    return Event(output=scrubbed_text, route="__DEFAULT__")

def security_event_handler(ctx: Context, node_input: str) -> Event:
    """Handles security failures and returns safe warning."""
    warning = f"Security Violation: {node_input}"
    return Event(
        output=warning,
        content=types.Content(role="model", parts=[types.Part.from_text(text=warning)])
    )

async def human_review_checkpoint(ctx: Context, node_input: types.Content) -> AsyncGenerator[RequestInput | Event, None]:
    """Waits for human approval before releasing final synthesis."""
    report = ctx.state.get("synthesis_report", "")
    if not report:
        if hasattr(node_input, "parts") and node_input.parts:
            report = "".join([p.text for p in node_input.parts if p.text])
        elif isinstance(node_input, str):
            report = node_input
            
    if not ctx.resume_inputs or "approval" not in ctx.resume_inputs:
        yield RequestInput(
            interrupt_id="approval",
            message=(
                f"### Meeting Synthesis Report (Draft)\n\n"
                f"{report}\n\n"
                f"Please review. Type 'yes' to approve, or provide revision feedback."
            )
        )
        return

    user_feedback = ctx.resume_inputs["approval"]
    if user_feedback.lower().strip() == "yes":
        yield Event(
            output=report,
            route="__DEFAULT__",
            state={"approved": True}
        )
    else:
        yield Event(
            output=f"Revision requested: {user_feedback}. Re-run synthesis incorporating this feedback.",
            route="revision_requested"
        )

def final_output(ctx: Context, node_input: str) -> Event:
    """Emits the final output to display in Web UI."""
    return Event(
        output=node_input,
        content=types.Content(role="model", parts=[types.Part.from_text(text=node_input)])
    )

# Define workflow graph
workflow_agent = Workflow(
    name="meeting_synthesizer_workflow",
    state_schema=MeetingState,
    edges=[
        (START, security_checkpoint),
        (security_checkpoint, security_event_handler, "security_failed"),
        (security_checkpoint, orchestrator_agent, "__DEFAULT__"),
        (orchestrator_agent, human_review_checkpoint),
        (human_review_checkpoint, final_output, "__DEFAULT__"),
        (human_review_checkpoint, orchestrator_agent, "revision_requested"),
        (security_event_handler, final_output),
    ],
)

app = App(
    root_agent=workflow_agent,
    name="app",
)
