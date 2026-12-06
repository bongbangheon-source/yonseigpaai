"""An optional, in-process planning contract. BASIC performs no external calls."""

import os
from time import perf_counter

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apps.api.agent_workflow import MAX_TASKS, Task, ordered_layers


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tasks: tuple[Task, ...] = Field(max_length=MAX_TASKS)


def availability():
    if not os.getenv("LLM_API_KEY") or not os.getenv("LLM_MODEL"):
        return "PROVIDER_NOT_CONFIGURED"
    if os.getenv("ENABLE_EXTERNAL_AI_PROCESSING", "").lower() != "true":
        return "EXTERNAL_PROCESSING_NOT_APPROVED"
    return "EXTERNAL_TRANSPORT_DISABLED"


def select_plan(basic, registry, *, provider=None, intent, term):
    metadata = {"status": availability(), "external_calls": 0, "input_tokens": None, "output_tokens": None,
                "cost": None, "duration_ms": None}
    if provider is None:
        return basic, metadata
    started = perf_counter()
    # The adapter receives no chat text, academic records, IDs, tokens or policy evidence.
    contract = {"intent": intent, "term": term,
                "tools": sorted({task.tool for task in basic}),
                "required_tasks": [task.model_dump(mode="json") for task in basic]}
    try:
        proposal = Proposal.model_validate(provider(contract))
        ordered_layers(proposal.tasks)
        if (any(task.tool not in registry for task in proposal.tasks) or
                {task.id: task for task in proposal.tasks} != {task.id: task for task in basic}):
            raise ValueError("proposal_changed_required_work")
        selected, status = proposal.tasks, "MOCK_PLAN_VALIDATED"
    except TimeoutError:
        selected, status = basic, "BASIC_AFTER_PROVIDER_TIMEOUT"
    except (ValidationError, ValueError, TypeError, KeyError):
        selected, status = basic, "BASIC_AFTER_INVALID_PROPOSAL"
    except (OSError, RuntimeError):
        selected, status = basic, "BASIC_AFTER_PROVIDER_ERROR"
    return selected, metadata | {"status": status, "duration_ms": round((perf_counter() - started) * 1000, 2)}
