from elara.agents.context import AgentExecutionContext


def test_agent_execution_context_stores_agent_metadata():
    context = AgentExecutionContext(
        agent_name="researcher",
        agent_role="Research agent",
        capabilities=("research", "web_search"),
    )

    assert context.agent_name == "researcher"
    assert context.agent_role == "Research agent"
    assert context.capabilities == ("research", "web_search")
