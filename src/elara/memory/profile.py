from dataclasses import dataclass, field


@dataclass
class MemoryProfile:
    name: str | None = None
    preferences: list[str] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)
    hobbies: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)

    def add(self, category: str, content: str) -> None:
        normalized = content.strip()

        if not normalized:
            return

        if category == "name":
            self.name = normalized
            return

        collections = {
            "preference": self.preferences,
            "project": self.projects,
            "hobby": self.hobbies,
            "location": self.locations,
            "skill": self.skills,
        }

        target = collections.get(category)

        if target is None:
            return

        if normalized not in target:
            target.append(normalized)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "preferences": list(self.preferences),
            "projects": list(self.projects),
            "hobbies": list(self.hobbies),
            "locations": list(self.locations),
            "skills": list(self.skills),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MemoryProfile":
        return cls(
            name=data.get("name"),
            preferences=list(data.get("preferences", [])),
            projects=list(data.get("projects", [])),
            hobbies=list(data.get("hobbies", [])),
            locations=list(data.get("locations", [])),
            skills=list(data.get("skills", [])),
        )

    @classmethod
    def from_memories(cls, memories) -> "MemoryProfile":
        profile = cls()

        for memory in memories:
            content = memory.content
            category = memory.category

            lowered = content.strip().lower()

            if lowered.startswith("my name is "):
                content = content.strip()[len("my name is "):].strip()
                content = content.rstrip(".!?")
                category = "name"

            profile.add(
                category,
                content,
            )

        return profile
