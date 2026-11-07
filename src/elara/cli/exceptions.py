"""CLI-specific exceptions."""

from __future__ import annotations


class CLIError(Exception):
    """Base exception for CLI errors."""

    def __init__(self, message: str, exit_code: int = 1):
        super().__init__(message)
        self.exit_code = exit_code


class ConfigurationError(CLIError):
    """Configuration-related error."""

    def __init__(self, message: str):
        super().__init__(message, exit_code=2)


class ServiceError(CLIError):
    """Service-related error."""

    def __init__(self, message: str):
        super().__init__(message, exit_code=3)


class UpdateError(CLIError):
    """Update-related error."""

    def __init__(self, message: str):
        super().__init__(message, exit_code=4)


class ValidationError(CLIError):
    """Input validation error."""

    def __init__(self, message: str):
        super().__init__(message, exit_code=5)