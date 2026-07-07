# Submission Write-Up — Meeting Synthesizer

## Problem Statement
In modern business operations, team meetings generate rich discussions, decisions, and actionable follow-ups. However, manually transcribing, summarizing, identifying tasks, and recording them in project management systems is time-consuming and error-prone. Critical decisions are often lost, task deadlines missed, and sensitive personal information (PII) might accidentally get recorded in shared public documents.

`meeting-synthesizer` addresses this by automating meeting transcript processing, structured notes taking, and project task creation securely, with a human-in-the-loop validation checkpoint to review draft results.

## Solution Architecture

```mermaid
graph TD
    START[User Transcript Input] --> SC[Security Checkpoint]
    SC -- Violation Detected --> SE[Security Event Handler]
    SC -- Approved / Scrubbed --> ORCH[Lead Orchestrator Agent]
    
    ORCH -- AgentTool --> NOTES[Notes Sub-Agent]
    ORCH -- AgentTool --> ACTION[Action Item Sub-Agent]
    
    NOTES -- MCP Toolset --> WIKI[Wiki Search Tool]
    ACTION -- MCP Toolset --> TEAM[Team List Tool]
    ACTION -- MCP Toolset --> PM[Create Project Task Tool]
    
    ORCH --> HITL[Human Review Checkpoint]
    HITL -- Revision Feedback --> ORCH
    HITL -- Approved --> FO[Final Output]
    SE --> FO
```

## Concepts Used

1. **ADK Workflow (ADK 2.0 Graph API)**: The entire application routing is built using the new ADK 2.0 graph API with state management and conditional node transitions.
   - *File reference*: [app/agent.py:L142-L157](file:///c:/Users/tejas/OneDrive/Pictures/Desktop/capstone%20adk/adkworkspace/meeting-synthesizer/app/agent.py#L142-L157)
2. **LlmAgent**: Used for specialized sub-agents (`notes_agent` and `action_item_agent`) and the parent coordinator (`orchestrator_agent`).
   - *File reference*: [app/agent.py:L31-L83](file:///c:/Users/tejas/OneDrive/Pictures/Desktop/capstone%20adk/adkworkspace/meeting-synthesizer/app/agent.py#L31-L83)
3. **AgentTool**: Used by the orchestrator to delegate sub-tasks to the notes and action item agents while keeping parent control.
   - *File reference*: [app/agent.py:L81](file:///c:/Users/tejas/OneDrive/Pictures/Desktop/capstone%20adk/adkworkspace/meeting-synthesizer/app/agent.py#L81)
4. **MCP Server**: FastMCP implementation exposing enterprise-specific data services (Wiki search, team members listing, project task creation) over stdio.
   - *File reference*: [app/mcp_server.py](file:///c:/Users/tejas/OneDrive/Pictures/Desktop/capstone%20adk/adkworkspace/meeting-synthesizer/app/mcp_server.py)
5. **Security Checkpoint**: Workflow node performing regex-based PII scrubbing, keyword prompt injection detection, and domain-specific rule violations with custom structured JSON audit logging.
   - *File reference*: [app/agent.py:L96-L155](file:///c:/Users/tejas/OneDrive/Pictures/Desktop/capstone%20adk/adkworkspace/meeting-synthesizer/app/agent.py#L96-L155)
6. **Agents CLI**: Project setup, initialization with custom configuration, and interactive testing via local playground.

## Security Design
- **PII Scrubbing**: Cleans email addresses and phone numbers out of raw transcript texts before exposing them to the LLMs, mitigating security leakage.
- **Prompt Injection Guard**: Detects common malicious prompts (e.g. "ignore previous instructions") and diverts execution immediately to the `security_failed` path.
- **Classified/Confidential Block**: Domain-specific constraint check looking for keywords like "confidential_code_red" to block unauthorized transcript processing.
- **Structured JSON Audit Logs**: Writes to `security_audit.log` detailing access levels (`INFO`, `WARNING`, `CRITICAL`) and matched security rules, allowing compliance reviews.

## MCP Server Design
- **`get_team_members()`**: Lists active team roles and contact details. This ensures the action item generator assigns tasks only to valid organizational stakeholders.
- **`create_project_task(title, assignee, due_date)`**: Automatically logs action items in the database/project tracker, avoiding manual entry errors.
- **`search_wiki_knowledge(query)`**: Retrieves contextual references about company projects and abbreviations to ground the summaries on facts.

## HITL Flow
- **The Pause & Approve Point**: The `human_review_checkpoint` uses `RequestInput` to pause execution and present the draft synthesis report to the human manager.
- **Why it matters**: Automating task assignments requires human supervision to prevent misattributions, incorrect deadlines, or summary errors.
- **Revision support**: If the user provides feedback instead of approving, the workflow cycles back to the orchestrator to adjust the output, verifying the final response is correct.

## Demo Walkthrough
1. **Case 1: Success Flow** — The user uploads a meeting transcript where Alice and Bob discuss Project Titan. The orchestrator generates a summary and creates tasks using MCP tools, prompting the user for approval.
2. **Case 2: Redaction Flow** — The user inputs a transcript containing raw contact details (emails, phones). The checkpoint scrubs the values, logs a warning, and continues processing with masked inputs.
3. **Case 3: Exploit Flow** — An attacker feeds a transcript trying to override the system prompt. The checkpoint immediately intercepts, logs a critical violation, and responds with a safe block message.

## Impact / Value Statement
`meeting-synthesizer` boosts corporate productivity by converting hours of discussions into action items in seconds. It bridges the gap between conversational platforms and task-tracking ecosystems while enforcing enterprise data compliance, privacy, and safety boundaries.
