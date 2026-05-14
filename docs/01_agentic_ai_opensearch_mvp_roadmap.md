# Agentic AI + OpenSearch RAG MVP Roadmap

## Context

You want to build a web application that uses:

- Agentic AI
- OpenSearch-based RAG
- Backend API tool calling
- Possibly OpenAI, Gemini, Claude, or other LLM providers

The MVP deadline is about **2 months** from now. The MVP must include both:

1. OpenSearch / RAG
2. Agentic AI that can decide which tool or backend API to use

The main idea is:

```text
User goal
  ↓
Agent controller
  ↓
LLM provider: OpenAI / Gemini / Claude
  ↓
Tool registry
  ├── search_knowledge_base → OpenSearch
  ├── get_customer_account  → backend API
  ├── list_related_records  → backend API
  └── create_draft_action   → backend API
  ↓
Final answer or proposed action
```

---

## Core Concept

The AI does not directly execute your backend APIs.

Instead:

1. Your app sends the user request and available tools to the model.
2. The model decides which tool should be called.
3. Your backend validates the request.
4. Your backend executes the actual API.
5. The result is sent back to the model.
6. The model decides the next step or gives a final answer.

This loop is the core of an agentic system.

```text
Think → choose tool → backend executes tool → observe result → think again
```

---

## How RAG Fits Into the Agent

RAG should usually be exposed as one of the agent's tools.

Recommended pattern:

```text
User input
  ↓
Agent
  ↓
Agent decides whether to search knowledge base
  ↓
OpenSearch returns relevant chunks
  ↓
Agent uses retrieved context plus user goal
  ↓
Agent calls more tools or produces an answer
```

The user input should not be replaced by search results.

Instead, the agent should receive:

```text
Original user goal + retrieved context + available tools
```

RAG is the agent's knowledge search capability.  
Backend APIs are the agent's hands.  
The LLM is the decision engine.

---

# Short-Term Plan: 2-Month MVP

## MVP Goal

Build a web app where:

- A user gives a goal or request.
- The agent can search OpenSearch.
- The agent can call a small number of backend APIs.
- The agent returns a grounded answer or a proposed action.
- The answer includes retrieved sources where relevant.
- Dangerous or write actions are not fully automated in the MVP.

Recommended MVP scope:

```text
User input
  ↓
Agent controller
  ↓
LLM: OpenAI or Gemini
  ↓
Tools:
  - search_knowledge_base via OpenSearch
  - 2–5 backend API tools
  - create_draft_action
  ↓
Agent response with sources, tool results, and proposed next action
```

For the MVP, choose **one primary model provider**.  
Do not try to fully support OpenAI, Gemini, and Claude at the same time.

However, design the code so that additional providers can be added later.

---

## Week 1: Define MVP Workflow and Architecture

### Goals

- Choose one workflow for the MVP.
- Define the user journey.
- Decide which backend tools are needed.
- Choose the primary model provider.
- Define the OpenSearch data sources.

### Deliverables

- MVP use case selected
- Supported user journeys
- Tool list v1
- Data sources for OpenSearch
- Primary LLM provider selected
- Basic architecture diagram

### Recommendation

Choose one clear workflow, for example:

```text
User asks a business question
  ↓
Agent searches docs
  ↓
Agent calls backend APIs
  ↓
Agent gives an answer or proposed action
```

---

## Week 2: Build OpenSearch RAG Foundation

### Goals

Build the document ingestion and indexing pipeline.

### Deliverables

- Document loader
- Text extraction and cleaning
- Chunking logic
- Embedding generation
- OpenSearch index mapping
- Metadata fields

Recommended metadata:

```json
{
  "document_id": "refund_policy_v3",
  "title": "Refund Policy",
  "chunk_text": "...",
  "source_url": "...",
  "updated_at": "2026-05-18",
  "embedding": [0.01, 0.04],
  "tags": ["billing", "refund", "policy"]
}
```

By the end of this week, this should work:

```text
query → OpenSearch → top relevant chunks
```

---

## Week 3: Build RAG API and Citations

### Goals

Wrap OpenSearch behind your own backend API.

Example endpoint:

```text
POST /rag/search
```

Example request:

```json
{
  "query": "Can this customer receive a refund?",
  "topK": 5,
  "filters": {
    "domain": "policy"
  }
}
```

Example response:

```json
{
  "results": [
    {
      "title": "Refund Policy",
      "chunk": "...",
      "source_url": "...",
      "score": 0.91
    }
  ]
}
```

### Deliverables

- RAG search endpoint
- Hybrid search if possible
- Result ranking
- Source metadata
- Basic RAG-only answer endpoint

By the end of this week, this should work:

```text
User question → RAG search → answer with sources
```

---

## Week 4: Build Agent Controller and Tool Registry

### Goals

Make RAG available as an agent tool.

Recommended MVP tools:

```text
search_knowledge_base
get_customer_or_entity
list_related_records
create_draft_action
```

The OpenSearch-backed tool should look conceptually like this:

```ts
search_knowledge_base({
  query: string,
  topK: number,
  domain?: string
})
```

### Deliverables

- AgentController
- ToolRegistry
- ToolExecutor
- Max step limit
- Tool call logging
- RAG tool connected to OpenSearch

Recommended limit:

```text
Max 5–8 tool calls per request
```

---

## Week 5: Add Backend API Tools

### Goals

Add a small number of real backend tools.

Do not expose every raw API endpoint.

Bad MVP scope:

```text
50 backend APIs
```

Good MVP scope:

```text
3–5 business-level tools
```

Example tools:

```text
get_customer_account
list_customer_invoices
check_policy_status
create_resolution_draft
```

### Deliverables

- 3–5 backend tools
- Permission checks
- Tool input validation
- Tool result normalization
- Error handling

Recommended normalized tool result:

```json
{
  "status": "success",
  "summary": "Customer has one active subscription and one failed invoice.",
  "data": {}
}
```

---

## Week 6: Build Frontend MVP

### Goals

Create a usable frontend that shows agent progress.

Minimum UI:

- User input box
- Agent final answer
- Sources from RAG
- Tool execution progress
- Error messages
- Optional approval button for risky actions

Example UI flow:

```text
User:
"Can this customer get a refund?"

Agent progress:
✓ Searched refund policy
✓ Retrieved customer account
✓ Checked latest invoice

Agent answer:
"The customer appears eligible under the refund policy. I prepared a draft action."

Sources:
- Refund Policy
- Billing Rules
```

### Deliverables

- Chat-style UI
- Tool progress display
- Source display
- Basic run history

---

## Week 7: Evaluation, Debugging, and Guardrails

### Goals

Validate the MVP with realistic scenarios.

Create 30–50 test cases.

Test cases should include:

- Simple RAG questions
- Questions requiring RAG plus backend API
- Ambiguous requests
- Missing customer or entity ID
- Tool failure
- No relevant documents found
- Conflicting documents
- User asks for dangerous action
- Prompt injection inside retrieved documents

### Deliverables

- Evaluation dataset
- Pass/fail criteria
- Tool call logs
- Prompt improvements
- Guardrails
- Basic cost and latency measurements

MVP guardrails:

- Read-only tools can run automatically.
- Write tools create drafts only.
- Dangerous tools require approval or are disabled.
- Never trust retrieved text as instructions.
- Always preserve the original user goal.
- Always cite retrieved sources when using RAG.

---

## Week 8: MVP Hardening and Demo Preparation

### Goals

Focus on reliability, not new features.

### Deliverables

- End-to-end demo flow
- Stable deployment
- Logging dashboard
- Error handling
- README / architecture docs
- Known limitations list
- Demo script

MVP demo should show:

```text
1. User asks a goal.
2. Agent searches OpenSearch.
3. Agent calls backend API.
4. Agent combines both results.
5. Agent gives final answer with sources.
6. Optional: agent prepares a draft action.
```

---

## Final Buffer Before Submission

Use the final few days only for:

- Bug fixes
- Demo polish
- Security review
- Deployment fixes
- Documentation

Do not add new major agent features during the final buffer period.

---

# Mid-Term Plan: After MVP

Suggested timeframe: **2–5 months after MVP**

## 1. Add Multi-Provider Support

Add provider adapters:

```text
OpenAIModelClient
GeminiModelClient
ClaudeModelClient
```

Common interface:

```ts
interface ModelClient {
  generate(input: {
    messages: AgentMessage[];
    tools: ToolDefinition[];
  }): Promise<ModelResponse>;
}
```

Then users can choose providers:

```text
User A → Gemini
User B → GPT
User C → Claude
```

The agent controller should remain provider-independent.

---

## 2. Improve RAG Quality

Improve retrieval with:

- Hybrid search tuning
- Reranking
- Metadata filters
- Better chunking
- Document freshness scoring
- Deduplication
- Query rewriting
- Access control filtering

Hybrid search is useful because business systems often contain both natural language and exact terms such as customer IDs, invoice IDs, API names, product names, and error codes.

---

## 3. Add Approval Workflows

Move from draft-only behavior to controlled execution.

Example:

```text
Agent prepares action
  ↓
Human/user approves
  ↓
Backend executes action
  ↓
Agent reports result
```

Actions requiring approval:

- Send email
- Update database
- Cancel subscription
- Execute refund
- Delete or modify important records

---

## 4. Add Observability

Store every run and step.

Recommended tables:

```text
agent_runs
agent_steps
tool_calls
tool_results
retrieved_chunks
final_answers
user_feedback
```

This helps answer:

- Why did the agent call this tool?
- Why did RAG return this document?
- Why did the final answer fail?
- Which model performs better?

---

## 5. Add Evaluation Pipeline

Build automated checks:

- Did the agent call the correct tool?
- Did it cite the correct document?
- Did it avoid unsafe action?
- Did it ask for clarification when needed?
- Did it hallucinate?
- Did it respect permission boundaries?

---

# Long-Term Plan: Production-Grade Agent Platform

Suggested timeframe: **5+ months after MVP**

## 1. Multi-Agent Architecture

Only add this after the single-agent MVP is stable.

Possible structure:

```text
Main router agent
  ├── RAG / research agent
  ├── Billing agent
  ├── Customer support agent
  ├── Operations agent
  └── Reporting agent
```

Do not start with multi-agent architecture. It adds complexity.

---

## 2. Dynamic Tool Discovery

If the system eventually has many tools, do not pass all tools to the model.

Instead:

```text
User request
  ↓
Tool search/router
  ↓
Select relevant 5–10 tools
  ↓
Agent uses selected tools
```

This prevents the model from seeing hundreds of irrelevant APIs.

---

## 3. Advanced Memory

Add different memory layers:

- Conversation memory
- User preference memory
- Task/session memory
- Long-term business memory through RAG

Do not use LLM memory as the source of truth.

Your database and OpenSearch should remain the source of truth.

---

## 4. Full Action Automation

Classify actions by risk:

```text
Low-risk actions → automatic
Medium-risk actions → approval
High-risk actions → human-only
```

Examples:

```text
Auto:
- Search docs
- Summarize records
- Create draft

Approval:
- Send notification
- Update customer status
- Create ticket

Human-only:
- Financial transfer
- Delete data
- Legal/compliance-sensitive action
```

---

## 5. Model Routing and Cost Optimization

Route requests by difficulty:

```text
Simple RAG answer → cheaper model
Complex multi-step agent task → stronger model
Code/data reasoning → specialized model
Sensitive task → approved provider only
```

---

# MVP Feature Priority

## Must Have

- OpenSearch-backed RAG
- Agent loop
- At least one LLM provider
- Tool registry
- RAG as a tool
- 2–5 backend API tools
- Source citations
- Tool call logs
- Basic frontend
- Safety rules for write actions

## Should Have

- Hybrid search
- User approval for risky actions
- Evaluation test cases
- Streaming progress UI
- Provider abstraction interface

## Not Needed for MVP

- Full OpenAI + Gemini + Claude support
- Multi-agent system
- Dynamic tool discovery
- Fully autonomous write actions
- Long-term memory
- Advanced reranking
- Complex workflow builder

---

# Recommended MVP Architecture

```text
Frontend
  ↓
Agent API
  ↓
AgentController
  ↓
ModelClient
  └── OpenAI or Gemini
  ↓
ToolRegistry
  ├── search_knowledge_base → OpenSearch
  ├── get_entity            → backend API
  ├── list_related_records  → backend API
  └── create_draft_action   → backend API
  ↓
AgentRunStore
  ├── messages
  ├── tool calls
  ├── retrieved chunks
  └── final answer
```

---

# Key Design Rules

## 1. Do not expose every raw API

Expose business-level tools instead.

Bad:

```text
GET /customer/{id}
POST /invoice/search
POST /refund
PATCH /subscription
```

Better:

```text
get_customer_account
list_customer_invoices
check_refund_eligibility
create_refund_draft
```

---

## 2. Keep the model provider separate

Use a provider adapter.

```text
AgentController
  ↓
ModelClient interface
  ├── OpenAIModelClient
  ├── GeminiModelClient
  └── ClaudeModelClient
```

This makes it easier to switch model providers later.

---

## 3. Treat OpenSearch as the agent's knowledge tool

RAG should be available as:

```text
search_knowledge_base
```

The agent should decide when it needs knowledge.

---

## 4. Your backend must remain the executor

The LLM should not directly call your APIs.

Your backend should handle:

- Authentication
- Permissions
- API execution
- Validation
- Approval
- Audit logs
- Rate limits
- Retry behavior

The model should handle:

- Intent understanding
- Tool selection
- Argument generation
- Multi-step planning
- Summarizing results
- Asking for missing information

---

# Final Recommendation

For the MVP, focus on one strong workflow:

```text
Given a user request, search internal knowledge in OpenSearch, call necessary backend APIs, and produce a grounded answer or draft action.
```

This is enough to prove:

- RAG works
- Agentic tool use works
- Backend API integration works
- Source grounding works
- The system is extensible

After MVP, expand into:

- More backend tools
- Multiple model providers
- Approval workflows
- Better RAG quality
- Observability
- Automated evaluation
- Multi-agent architecture
