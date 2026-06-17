"""Tool Agent node.

Handles queries that require live tool calls:
- SearchTool: targeted document search
- GraphTool: direct Cypher queries
- IncidentTool: look up incident records
- CalculatorTool: numeric computation

LLM is resolved at runtime from environment via get_llm().
"""

from __future__ import annotations

import structlog
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent

from agents.state import AgentState
from core.llm_factory import get_llm

log = structlog.get_logger(__name__)


@tool
def search_tool(query: str) -> str:
    """Search the enterprise knowledge base for relevant documents."""
    import asyncio
    from rag.retrieval.dense import dense_search

    try:
        loop = asyncio.get_event_loop()
        hits = loop.run_until_complete(dense_search(query, top_k=5))
    except RuntimeError:
        # Already inside a running event loop (e.g. LangGraph async context)
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as pool:
            future = pool.submit(asyncio.run, dense_search(query, top_k=5))
            hits = future.result()

    if not hits:
        return f"No documents found for: {query}"
    snippets = []
    for i, h in enumerate(hits, 1):
        content = h.get("content", "")[:400]
        doc_id = h.get("doc_id", "?")
        snippets.append(f"[{i}] (doc_id={doc_id}) {content}")
    return "\n\n".join(snippets)


@tool
def incident_tool(incident_id: str) -> str:
    """Retrieve details of a specific incident by ID from the knowledge base."""
    import asyncio
    from rag.retrieval.dense import dense_search

    query = f"incident {incident_id} root cause impact resolution"
    try:
        loop = asyncio.get_event_loop()
        hits = loop.run_until_complete(dense_search(query, top_k=3, filters={"source": "incident"}))
    except RuntimeError:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as pool:
            future = pool.submit(asyncio.run, dense_search(query, top_k=3, filters={"source": "incident"}))
            hits = future.result()

    if not hits:
        return f"No incident record found for ID: {incident_id}"
    snippets = []
    for i, h in enumerate(hits, 1):
        content = h.get("content", "")[:400]
        snippets.append(f"[{i}] {content}")
    return f"Incident {incident_id}:\n" + "\n\n".join(snippets)


@tool
def calculator_tool(expression: str) -> str:
    """Evaluate a safe mathematical expression."""
    import ast
    import operator

    allowed = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Pow: operator.pow,
        ast.USub: operator.neg,
    }

    def _eval(node: ast.AST):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.BinOp):
            op = allowed.get(type(node.op))
            if op is None:
                raise ValueError("Unsupported operator")
            return op(_eval(node.left), _eval(node.right))
        if isinstance(node, ast.UnaryOp):
            op = allowed.get(type(node.op))
            if op is None:
                raise ValueError("Unsupported operator")
            return op(_eval(node.operand))
        raise ValueError(f"Unsupported node: {type(node)}")

    try:
        tree = ast.parse(expression, mode="eval")
        return str(_eval(tree.body))
    except Exception as exc:
        return f"Error: {exc}"


TOOLS = [search_tool, incident_tool, calculator_tool]


async def tool_agent_node(state: AgentState) -> dict:
    """Run the ReAct tool-use agent for tool-required queries."""
    query = state["query"]
    log.info("tool_agent.start", query=query[:100])

    llm = get_llm(temperature=0, fast=True)
    agent = create_react_agent(llm, TOOLS)

    tool_calls_log = []
    answer = ""

    try:
        result = await agent.ainvoke({"messages": [("human", query)]})
        messages = result.get("messages", [])
        for msg in messages:
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                for tc in msg.tool_calls:
                    tool_calls_log.append({
                        "tool_name": tc["name"],
                        "tool_input": tc["args"],
                        "tool_output": None,
                        "success": True,
                    })
        if messages:
            answer = messages[-1].content if hasattr(messages[-1], "content") else str(messages[-1])
    except Exception as exc:
        log.warning("tool_agent.failed", error=str(exc))
        answer = f"Tool execution failed: {exc}"

    log.info("tool_agent.done", tool_calls=len(tool_calls_log))
    return {"answer": answer, "tool_calls": tool_calls_log, "confidence": 0.75}
