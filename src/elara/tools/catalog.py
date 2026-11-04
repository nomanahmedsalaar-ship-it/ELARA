from typing import Any

from elara.tools.registry import ToolRegistry
from elara.tools.schema import ToolSchema


class ToolCatalog:
    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def schemas(self) -> list[ToolSchema]:
        return [
            tool.schema
            for tool in self.registry.list()
        ]

    def describe(self) -> list[dict[str, Any]]:
        return [
            self._schema_to_dict(schema)
            for schema in self.schemas()
        ]

    @staticmethod
    def _schema_to_dict(schema: ToolSchema) -> dict[str, Any]:
        return {
            "name": schema.name,
            "description": schema.description,
            "parameters": [
                {
                    "name": parameter.name,
                    "type": parameter.type,
                    "description": parameter.description,
                    "required": parameter.required,
                }
                for parameter in schema.parameters
            ],
        }
