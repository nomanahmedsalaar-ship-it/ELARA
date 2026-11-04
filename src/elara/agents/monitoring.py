from dataclasses import dataclass

from elara.agents.health_monitor import AgentHealthMonitor
from elara.agents.server_monitor import ServerHealthMonitor


@dataclass
class ElaraMonitoring:
    agent: AgentHealthMonitor
    server: ServerHealthMonitor

    @property
    def healthy(self) -> bool:
        return self.agent.healthy and self.server.healthy

    @property
    def alerts(self) -> list[str]:
        alerts = list(self.agent.alerts)

        if self.server.latest_failure:
            alerts.append(
                f"SERVER FAILURE: {self.server.latest_failure}"
            )

        return alerts

    @property
    def latest_alert(self) -> str | None:
        if self.agent.latest_alert:
            return self.agent.latest_alert
        if self.server.latest_failure:
            return f"SERVER FAILURE: {self.server.latest_failure}"
        return None
