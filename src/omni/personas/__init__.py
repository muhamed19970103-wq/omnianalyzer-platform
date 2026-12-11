"""مهام الشخصيات: لكل شخصية مهمة مكتوبة، ومعيار نجاح/فشل بيقيس ناتج حقيقي."""

from __future__ import annotations

from omni.personas.tasks import (
    Criterion,
    PersonaTask,
    TaskResult,
    run,
    run_all,
    tasks,
)

__all__ = ["Criterion", "PersonaTask", "TaskResult", "run", "run_all", "tasks"]
