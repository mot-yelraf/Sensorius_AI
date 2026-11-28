"""Represent daily summary messages independently of their display language.

Render the same messages as English text for existing consumers or expose them
as structured values for localized display.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SummaryValue:
    """A typed display value with optional legacy English wording."""

    kind: str
    value: str | int | float
    english: str | None = None

    def __str__(self) -> str:
        return self.english if self.english is not None else str(self.value)


@dataclass(frozen=True, init=False)
class SummaryMessage:
    """A complete translatable sentence and its named values."""

    text: str
    values: dict[str, object]

    def __init__(self, text: str, **values: object):
        object.__setattr__(self, "text", text)
        object.__setattr__(self, "values", values)

    def __str__(self) -> str:
        return self.text.format_map({
            key: " | ".join(map(str, value)) if isinstance(value, list) else value
            for key, value in self.values.items()
        })


def render_summary(sections: list[list[str | SummaryMessage]]) -> str:
    """Render a summary in its original English text format."""
    return "\n\n".join("\n".join(map(str, section)) for section in sections if section)
