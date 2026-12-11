"""مهام الشخصيات: لكل شخصية مهمة مكتوبة، ومعيار نجاح/فشل بيقيس ناتج حقيقي."""

from __future__ import annotations

from omni.personas.tasks import (
    Criterion,
    PersonaTask,
    TaskResult,
    run_all,
    run_task,
    tasks,
)

__all__ = ["Criterion", "PersonaTask", "TaskResult", "run_all", "run_task", "tasks"]
