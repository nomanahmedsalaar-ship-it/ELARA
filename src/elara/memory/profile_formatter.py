from elara.memory.profile import MemoryProfile


class MemoryProfileFormatter:
    def format(self, profile: MemoryProfile) -> str:
        lines: list[str] = []

        if profile.name:
            lines.append(f"- Name: {profile.name}")

        if profile.preferences:
            lines.append(
                "- Preferences: "
                + ", ".join(profile.preferences)
            )

        if profile.projects:
            lines.append(
                "- Projects: "
                + ", ".join(profile.projects)
            )

        if profile.hobbies:
            lines.append(
                "- Hobbies: "
                + ", ".join(profile.hobbies)
            )

        if profile.locations:
            lines.append(
                "- Locations: "
                + ", ".join(profile.locations)
            )

        if profile.skills:
            lines.append(
                "- Skills: "
                + ", ".join(profile.skills)
            )

        if not lines:
            return "I don't have any stored information about you."

        return "\n".join(lines)
