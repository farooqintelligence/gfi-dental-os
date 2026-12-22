from threading import RLock
from typing import Any, Callable, Dict, Iterable, Optional


TaskHandler = Callable[..., Dict[str, Any]]


class TaskExecutionContext:
    def __init__(
        self,
        *,
        task_id: int,
        clinic_id: int,
        agent_id: int,
        delegate_callback: Callable[[int, str, Dict[str, Any]], int],
    ) -> None:
        self.task_id = task_id
        self.clinic_id = clinic_id
        self.agent_id = agent_id
        self._delegate_callback = delegate_callback

    def delegate(
        self,
        *,
        agent_id: int,
        handler_key: str,
        input_data: Dict[str, Any],
    ) -> int:
        return self._delegate_callback(agent_id, handler_key, input_data)


class HandlerSpec:
    def __init__(
        self,
        handler: TaskHandler,
        required_permission: Optional[str],
        accepts_context: bool,
    ) -> None:
        self.handler = handler
        self.required_permission = required_permission
        self.accepts_context = accepts_context


def _echo_handler(input_data: Dict[str, Any]) -> Dict[str, Any]:
    return {"echo": input_data}


def _delegate_handler(
    input_data: Dict[str, Any],
    context: TaskExecutionContext,
) -> Dict[str, Any]:
    child_agent_id = input_data.get("child_agent_id")
    handler_key = input_data.get("child_handler_key")
    child_input = input_data.get("child_input")
    if (
        not isinstance(child_agent_id, int)
        or isinstance(child_agent_id, bool)
        or not isinstance(handler_key, str)
        or not isinstance(child_input, dict)
    ):
        raise ValueError(
            "Delegation requires child_agent_id, child_handler_key and child_input"
        )
    child_task_id = context.delegate(
        agent_id=child_agent_id,
        handler_key=handler_key,
        input_data=child_input,
    )
    return {"delegated_task_id": child_task_id}


class HandlerRegistry:
    def __init__(self) -> None:
        self._handlers: Dict[str, HandlerSpec] = {}
        self._lock = RLock()

    def register(
        self,
        handler_key: str,
        handler: TaskHandler,
        *,
        required_permission: Optional[str] = None,
        accepts_context: bool = False,
        replace: bool = False,
    ) -> None:
        if not handler_key or len(handler_key) > 100:
            raise ValueError("Handler keys must contain 1 to 100 characters")
        if not callable(handler):
            raise TypeError("Task handlers must be callable")
        if required_permission is not None and (
            not required_permission or len(required_permission) > 100
        ):
            raise ValueError("Required permissions must contain 1 to 100 characters")
        with self._lock:
            if handler_key in self._handlers and not replace:
                raise ValueError(f"Handler is already registered: {handler_key}")
            self._handlers[handler_key] = HandlerSpec(
                handler=handler,
                required_permission=required_permission,
                accepts_context=accepts_context,
            )

    def get(self, handler_key: str) -> TaskHandler:
        with self._lock:
            spec = self._handlers.get(handler_key)
        if spec is None:
            raise ValueError(f"Unknown task handler: {handler_key}")
        return spec.handler

    def get_spec(self, handler_key: str) -> HandlerSpec:
        with self._lock:
            spec = self._handlers.get(handler_key)
        if spec is None:
            raise ValueError(f"Unknown task handler: {handler_key}")
        return spec

    def contains(self, handler_key: str) -> bool:
        with self._lock:
            return handler_key in self._handlers

    def keys(self) -> Iterable[str]:
        with self._lock:
            return tuple(sorted(self._handlers))

    def required_permission(self, handler_key: str) -> Optional[str]:
        return self.get_spec(handler_key).required_permission


handler_registry = HandlerRegistry()
handler_registry.register("local.echo", _echo_handler)
handler_registry.register(
    "local.delegate",
    _delegate_handler,
    required_permission="tasks.delegate",
    accepts_context=True,
)
