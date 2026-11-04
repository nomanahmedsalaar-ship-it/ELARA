from elara.core.task_router import TaskRoute, TaskRouter


def test_task_router_routes_execution():
    router = TaskRouter()

    route = router.route(
        "Calculate 6 * 7",
        "execution",
    )

    assert route.task_type == "execution"
    assert route.goal is not None
    assert route.goal.description == "Calculate 6 * 7"


def test_task_router_preserves_normal_chat():
    router = TaskRouter()

    route = router.route(
        "Hello ELARA",
        "normal_chat",
    )

    assert route.task_type == "normal_chat"
    assert route.goal is None


def test_task_router_accepts_agent_execution():
    router = TaskRouter()

    route = router.route(
        "Calculate 10 + 20",
        "agent_execution",
    )

    assert route.task_type == "execution"
    assert route.goal is not None
