"""Material interpretation agent for IFC material evidence."""

from __future__ import annotations

import json

from carbonmatch.ifc.evidence import ElementRecord

from .loop import AgentRunResult, AgentSystem, load_prompt, run_agent
from .schemas import InterpretedElement


def interpret_element(record: ElementRecord) -> AgentRunResult:
    prompt, prompt_version = load_prompt("interpret")
    payload = record.evidence.model_dump(mode="json")
    payload["declared_material"] = record.declared_material
    payload["material_basis"] = record.material_basis
    if record.warnings:
        payload["warnings"] = list(record.warnings)
    return run_agent(
        AgentSystem("interpret", prompt, prompt_version),
        [
            {
                "role": "user",
                "content": json.dumps(payload),
            }
        ],
        tools=[],
        tool_fns={},
        response_model=InterpretedElement,
    )
