"""Validated loader for versioned prompt YAML files (Guide Section 7)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

PromptAgentName = Literal["ideator", "gap_analyst", "skeptic"]
ALL_IDEATION_AGENTS: tuple[PromptAgentName, ...] = ("ideator", "gap_analyst", "skeptic")
_PROMPT_FILENAME_RE = re.compile(r"^(?P<agent>[a-z_]+)\.v(?P<version>[1-9]\d*)\.yaml$")


class PromptSpec(BaseModel):
    """Schema for a versioned agent prompt YAML file."""

    model_config = ConfigDict(extra="forbid")

    agent: PromptAgentName
    version: int = Field(ge=1)
    system_prompt: str = Field(min_length=1)
    user_template: str = Field(min_length=1)
    output_schema: str = Field(min_length=1)

    @property
    def version_string(self) -> str:
        """Canonical version identifier recorded in every TraceRecord."""
        return f"{self.agent}@v{self.version}"


class PromptLoader:
    """Discovers, validates, and loads versioned agent prompts from disk."""

    def __init__(self, prompts_dir: Path | None = None) -> None:
        self._prompts_dir = prompts_dir or Path(__file__).resolve().parent

    @property
    def prompts_dir(self) -> Path:
        return self._prompts_dir

    def load_file(self, path: Path) -> PromptSpec:
        if not path.exists():
            raise FileNotFoundError(f"Prompt file not found: {path}")
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Prompt file must be a YAML mapping: {path}")
        spec = PromptSpec.model_validate(raw)

        match = _PROMPT_FILENAME_RE.match(path.name)
        if match:
            if match.group("agent") != spec.agent or int(match.group("version")) != spec.version:
                raise ValueError(
                    f"Filename '{path.name}' does not match prompt metadata '{spec.version_string}'"
                )
        return spec

    def load(self, agent: PromptAgentName, version: int | None = None) -> PromptSpec:
        if version is not None:
            return self.load_file(self._prompts_dir / f"{agent}.v{version}.yaml")

        matching: list[tuple[int, Path]] = []
        for path in self._prompts_dir.glob(f"{agent}.v*.yaml"):
            match = _PROMPT_FILENAME_RE.match(path.name)
            if match and match.group("agent") == agent:
                matching.append((int(match.group("version")), path))
        if not matching:
            raise FileNotFoundError(
                f"No versioned prompt YAML files found for '{agent}' in {self._prompts_dir}"
            )
        matching.sort(key=lambda item: item[0])
        return self.load_file(matching[-1][1])

    def load_all(
        self, versions: dict[PromptAgentName, int] | None = None
    ) -> dict[PromptAgentName, PromptSpec]:
        ver_map = versions or {}
        return {
            agent: self.load(agent, version=ver_map.get(agent))
            for agent in ALL_IDEATION_AGENTS
        }


def load_prompt(
    agent: PromptAgentName,
    version: int | None = None,
    prompts_dir: Path | None = None,
) -> PromptSpec:
    return PromptLoader(prompts_dir=prompts_dir).load(agent, version=version)


def load_all_prompts(
    versions: dict[PromptAgentName, int] | None = None,
    prompts_dir: Path | None = None,
) -> dict[PromptAgentName, PromptSpec]:
    return PromptLoader(prompts_dir=prompts_dir).load_all(versions=versions)
