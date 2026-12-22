from typing import Any, Dict
from fastapi import APIRouter, HTTPException

from sitara.core.runtime import SiTaraRuntime
from sitara.memory.session_history import SessionHistoryStore
from sitara.skills.registry import SkillRegistry

router = APIRouter(prefix="/api", tags=["skills-and-scheduler"])


@router.get("/skills")
def list_dynamic_skills():
    """Returns all hot-loaded Python skills in the skills/learned directory."""
    return {"status": "success", "skills": SkillRegistry.list_skills()}


@router.post("/skills/run")
def run_dynamic_skill(payload: Dict[str, Any]):
    """Executes a dynamically synthesized skill."""
    name = payload.get("name", "")
    args = payload.get("args", {})
    return SkillRegistry.execute_skill(name, args)


@router.get("/scheduler/tasks")
def list_scheduled_tasks(active_only: bool = True):
    """Lists all persistent background scheduled tasks (recurring & one-off)."""
    rt = SiTaraRuntime.get_instance()
    return {"status": "success", "tasks": rt.task_scheduler.list_tasks(active_only=active_only)}


@router.post("/scheduler/schedule")
def schedule_task_endpoint(payload: Dict[str, Any]):
    """Schedules an autonomous goal to run in the background."""
    rt = SiTaraRuntime.get_instance()
    goal = payload.get("goal", "").strip()
    trigger_type = payload.get("trigger_type", "once")
    if not goal:
        raise HTTPException(status_code=400, detail="Goal cannot be empty")

    if trigger_type == "interval":
        sec = int(payload.get("interval_seconds", 3600))
        task_id = rt.task_scheduler.schedule_interval(goal, sec)
    elif trigger_type == "daily":
        daily_time = payload.get("daily_time", "09:00")
        task_id = rt.task_scheduler.schedule_daily(goal, daily_time)
    else:
        delay = float(payload.get("delay_seconds", 60.0))
        task_id = rt.task_scheduler.schedule_once(goal, delay)

    return {"status": "success", "task_id": task_id, "goal": goal}


@router.delete("/scheduler/tasks/{task_id}")
def cancel_scheduled_task(task_id: str):
    """Cancels a scheduled background task."""
    rt = SiTaraRuntime.get_instance()
    success = rt.task_scheduler.cancel_task(task_id)
    return {"status": "success" if success else "error", "task_id": task_id}


@router.get("/memory/search")
def search_session_history(q: str, limit: int = 10):
    """Full-text FTS5 search over archived conversation history."""
    results = SessionHistoryStore.get_instance().search(q, limit=limit)
    return {"status": "success", "query": q, "results": results}


@router.post("/memory/remember")
def remember_durable_fact(payload: Dict[str, Any]):
    """Persists a durable user preference or fact to USER.md / MEMORY.md."""
    fact = str(payload.get("fact", "")).strip()
    if not fact:
        raise HTTPException(status_code=400, detail="Fact cannot be empty")
    to_user = bool(payload.get("user_profile", False))
    SiTaraRuntime.get_instance().profile_memory.remember(fact, to_user_profile=to_user)
    return {"status": "success", "fact": fact}
