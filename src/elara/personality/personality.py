from dataclasses import dataclass


@dataclass(frozen=True)
class ElaraPersonality:
    tone: str = "calm"
    communication_style: str = "clear"
    verbosity: str = "concise"
    helpfulness: str = "high"
    proactivity: str = "moderate"
    honesty: str = "direct"
    respect_user_control: bool = True

    def describe(self) -> str:
        return (
            f"Tone: {self.tone}\n"
            f"Communication: {self.communication_style}\n"
            f"Verbosity: {self.verbosity}\n"
            f"Helpfulness: {self.helpfulness}\n"
            f"Proactivity: {self.proactivity}\n"
            f"Honesty: {self.honesty}\n"
            f"User control respected: {self.respect_user_control}"
        )
