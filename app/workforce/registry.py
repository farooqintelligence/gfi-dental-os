import re
from typing import Iterable, List, Optional

from sqlalchemy.orm import Session

from app.workforce.models import WorkforceAgent


_AGENT_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9._-]{0,99}$")
_MAX_INSTRUCTIONS_LENGTH = 4000
_MAX_CAPABILITIES = 20
_MAX_RETRIES = 5


def create_agent(
    database: Session,
    *,
    clinic_id: int,
    agent_key: str,
    display_name: str,
    role: str,
    instructions: str,
    capabilities: Optional[Iterable[str]] = None,
    max_retries: int = 0,
) -> WorkforceAgent:
    if not isinstance(clinic_id, int) or clinic_id <= 0:
        raise ValueError("A valid clinic_id is required")
    normalized_key = agent_key.strip().lower()
    if not _AGENT_KEY_PATTERN.fullmatch(normalized_key):
        raise ValueError("Agent keys must use lowercase letters, digits, '.', '_' or '-'")
    if not display_name.strip() or len(display_name) > 200:
        raise ValueError("Agent display names must contain 1 to 200 characters")
    if not role.strip() or len(role) > 100:
        raise ValueError("Agent roles must contain 1 to 100 characters")
    if not instructions.strip() or len(instructions) > _MAX_INSTRUCTIONS_LENGTH:
        raise ValueError(
            f"Agent instructions must contain 1 to {_MAX_INSTRUCTIONS_LENGTH} characters"
        )
    if not isinstance(max_retries, int) or not 0 <= max_retries <= _MAX_RETRIES:
        raise ValueError(f"Agent max_retries must be between 0 and {_MAX_RETRIES}")

    capability_list = list(capabilities or [])
    if len(capability_list) > _MAX_CAPABILITIES or any(
        not isinstance(capability, str)
        or not capability.strip()
        or len(capability) > 100
        for capability in capability_list
    ):
        raise ValueError("Agent capabilities must be up to 20 non-empty strings")

    if (
        database.query(WorkforceAgent)
        .filter_by(clinic_id=clinic_id, agent_key=normalized_key)
        .first()
    ):
        raise ValueError("An agent with that key already exists")

    agent = WorkforceAgent(
        clinic_id=clinic_id,
        agent_key=normalized_key,
        display_name=display_name.strip(),
        role=role.strip(),
        instructions=instructions.strip(),
        capabilities=capability_list,
        max_retries=max_retries,
    )
    database.add(agent)
    database.flush()
    return agent


def get_agent(
    database: Session,
    *,
    agent_id: int,
    clinic_id: int,
) -> Optional[WorkforceAgent]:
    return (
        database.query(WorkforceAgent)
        .filter_by(id=agent_id, clinic_id=clinic_id)
        .first()
    )


def list_agents(
    database: Session,
    *,
    clinic_id: int,
    include_disabled: bool = False,
) -> List[WorkforceAgent]:
    query = database.query(WorkforceAgent).filter_by(clinic_id=clinic_id)
    if not include_disabled:
        query = query.filter_by(is_enabled=True)
    return query.order_by(WorkforceAgent.agent_key).all()


def set_agent_enabled(
    database: Session,
    *,
    agent_id: int,
    clinic_id: int,
    enabled: bool,
) -> WorkforceAgent:
    agent = get_agent(database, agent_id=agent_id, clinic_id=clinic_id)
    if agent is None:
        raise LookupError("Agent not found")
    agent.is_enabled = enabled
    database.flush()
    return agent
