import ast
import operator
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


class CalculatorTool(Tool):
    name = "calculator"
    description = "Performs basic arithmetic calculations."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="expression",
                    type="string",
                    description="Arithmetic expression to calculate.",
                    required=True,
                ),
            ),
        )

    _operators = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
        ast.USub: operator.neg,
        ast.UAdd: operator.pos,
    }

    def execute(self, expression: str = "", **arguments: Any) -> ToolResult:
        if not expression.strip():
            return ToolResult(
                success=False,
                output="",
                error="Expression cannot be empty",
            )

        try:
            tree = ast.parse(expression, mode="eval")
            result = self._evaluate(tree.body)

            return ToolResult(
                success=True,
                output=str(result),
            )

        except (ValueError, TypeError, ZeroDivisionError, SyntaxError) as exc:
            return ToolResult(
                success=False,
                output="",
                error=str(exc),
            )

    def _evaluate(self, node: ast.AST) -> float | int:
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)):
                return node.value
            raise ValueError("Only numbers are allowed")

        if isinstance(node, ast.BinOp):
            operation = self._operators.get(type(node.op))

            if operation is None:
                raise ValueError("Unsupported operator")

            left = self._evaluate(node.left)
            right = self._evaluate(node.right)

            return operation(left, right)

        if isinstance(node, ast.UnaryOp):
            operation = self._operators.get(type(node.op))

            if operation is None:
                raise ValueError("Unsupported operator")

            return operation(self._evaluate(node.operand))

        raise ValueError("Invalid expression")
