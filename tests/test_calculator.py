from elara.tools.calculator import CalculatorTool


def test_calculator_addition():
    result = CalculatorTool().execute(expression="2 + 3")

    assert result.success is True
    assert result.output == "5"


def test_calculator_complex_expression():
    result = CalculatorTool().execute(expression="10 * (5 + 2)")

    assert result.success is True
    assert result.output == "70"


def test_calculator_division():
    result = CalculatorTool().execute(expression="10 / 4")

    assert result.success is True
    assert result.output == "2.5"


def test_calculator_rejects_invalid_expression():
    result = CalculatorTool().execute(expression="hello")

    assert result.success is False


def test_calculator_rejects_empty_expression():
    result = CalculatorTool().execute()

    assert result.success is False


def test_calculator_rejects_python_code():
    result = CalculatorTool().execute(
        expression="__import__('os').system('whoami')"
    )

    assert result.success is False

def test_calculator_rejects_function_calls():
    result = CalculatorTool().execute(
        expression="abs(-5)"
    )

    assert result.success is False
    assert result.error == "Invalid expression"


def test_calculator_rejects_attribute_access():
    result = CalculatorTool().execute(
        expression="__import__('os').getcwd()"
    )

    assert result.success is False
    assert result.error == "Invalid expression"


def test_calculator_rejects_string_literals():
    result = CalculatorTool().execute(
        expression="'hello'"
    )

    assert result.success is False
    assert result.error == "Only numbers are allowed"
