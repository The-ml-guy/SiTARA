import os
import time
import sqlite3
import uuid
import logging
import threading
from typing import Dict, Any, List, Optional, Callable

from sitara.core.paths import DB_DIR

logger = logging.getLogger("TaskScheduler")

DB_PATH = str(DB_DIR / "scheduler.db")


class TaskScheduler:
    """
    Persistent, autonomous background task scheduler.
    Enables SiTara to schedule recurring tasks ('every morning at 9am check emails')
    or delayed reminders ('in 2 hours summarize logs').
    Backed by SQLite for persistence across reboots.
    """
    _instance: Optional["TaskScheduler"] = None

    def __init__(self, db_path: str = DB_PATH, on_task_due: Optional[Callable[[str], Optional[str]]] = None):
        self.db_path = db_path
        self.on_task_due = on_task_due
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._init_db()

    @classmethod
    def get_instance(cls) -> "TaskScheduler":
        if cls._instance is None:
            cls._instance = TaskScheduler()
        return cls._instance

    def _get_connection(self) -> sqlite3.Connection:
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._lock:
            conn = self._get_connection()
            try:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS scheduled_tasks (
                        id TEXT PRIMARY KEY,
                        goal TEXT NOT NULL,
                        trigger_type TEXT NOT NULL,  -- 'once', 'interval', 'daily'
                        interval_seconds INTEGER,
                        daily_time TEXT,             -- 'HH:MM'
                        next_run REAL NOT NULL,      -- Unix epoch timestamp
                        last_run REAL,
                        is_active INTEGER DEFAULT 1,
                        created_at REAL NOT NULL
                    )
                """)
                conn.commit()
            finally:
                conn.close()

    def schedule_once(self, goal: str, delay_seconds: float) -> str:
        """Schedules a one-off goal after delay_seconds."""
        task_id = f"once_{uuid.uuid4().hex[:8]}"
        now = time.time()
        next_run = now + delay_seconds

        with self._lock:
            conn = self._get_connection()
            try:
                conn.execute("""
                    INSERT INTO scheduled_tasks (id, goal, trigger_type, interval_seconds, daily_time, next_run, created_at)
                    VALUES (?, ?, 'once', NULL, NULL, ?, ?)
                """, (task_id, goal, next_run, now))
                conn.commit()
            finally:
                conn.close()

        logger.info(f"Scheduled one-off task '{task_id}' for goal: '{goal}' in {delay_seconds:.0f}s")
        return task_id

    def schedule_interval(self, goal: str, interval_seconds: int) -> str:
        """Schedules a recurring task that runs every interval_seconds."""
        task_id = f"interval_{uuid.uuid4().hex[:8]}"
        now = time.time()
        next_run = now + interval_seconds

        with self._lock:
            conn = self._get_connection()
            try:
                conn.execute("""
                    INSERT INTO scheduled_tasks (id, goal, trigger_type, interval_seconds, daily_time, next_run, created_at)
                    VALUES (?, ?, 'interval', ?, NULL, ?, ?)
                """, (task_id, goal, interval_seconds, next_run, now))
                conn.commit()
            finally:
                conn.close()

        logger.info(f"Scheduled recurring task '{task_id}' every {interval_seconds}s for goal: '{goal}'")
        return task_id

    def schedule_daily(self, goal: str, daily_time: str) -> str:
        """Schedules a task to run daily at specified HH:MM."""
        task_id = f"daily_{uuid.uuid4().hex[:8]}"
        now = time.time()

        # Compute next occurrence of HH:MM
        try:
            hour, minute = [int(p) for p in daily_time.split(":")]
        except Exception:
            hour, minute = 9, 0
            daily_time = "09:00"

        now_struct = time.localtime(now)
        target_today = time.mktime((
            now_struct.tm_year, now_struct.tm_mon, now_struct.tm_mday,
            hour, minute, 0,
            now_struct.tm_wday, now_struct.tm_yday, now_struct.tm_isdst
        ))

        next_run = target_today if target_today > now else target_today + 86400

        with self._lock:
            conn = self._get_connection()
            try:
                conn.execute("""
                    INSERT INTO scheduled_tasks (id, goal, trigger_type, interval_seconds, daily_time, next_run, created_at)
                    VALUES (?, ?, 'daily', 86400, ?, ?, ?)
                """, (task_id, goal, daily_time, next_run, now))
                conn.commit()
            finally:
                conn.close()

        logger.info(f"Scheduled daily task '{task_id}' at {daily_time} for goal: '{goal}'")
        return task_id

    def cancel_task(self, task_id: str) -> bool:
        """Cancels a scheduled task."""
        with self._lock:
            conn = self._get_connection()
            try:
                cur = conn.execute("UPDATE scheduled_tasks SET is_active = 0 WHERE id = ?", (task_id,))
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    def list_tasks(self, active_only: bool = True) -> List[Dict[str, Any]]:
        """Returns all scheduled tasks."""
        with self._lock:
            conn = self._get_connection()
            try:
                query = "SELECT * FROM scheduled_tasks"
                if active_only:
                    query += " WHERE is_active = 1"
                query += " ORDER BY next_run ASC"
                rows = conn.execute(query).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def start(self):
        """Starts the background worker thread that monitors due tasks."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._worker_loop, daemon=True, name="SchedulerThread")
        self._thread.start()
        logger.info("TaskScheduler background worker started.")

    def stop(self):
        """Stops the scheduler loop."""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        logger.info("TaskScheduler stopped.")

    def _worker_loop(self):
        """Continuous polling loop checking for due tasks every second."""
        while self._running:
            try:
                now = time.time()
                due_tasks = []

                with self._lock:
                    conn = self._get_connection()
                    try:
                        cur = conn.execute("""
                            SELECT * FROM scheduled_tasks
                            WHERE is_active = 1 AND next_run <= ?
                        """, (now,))
                        due_tasks = [dict(r) for r in cur.fetchall()]
                    finally:
                        conn.close()

                for task in due_tasks:
                    logger.info(f"⏰ Task '{task['id']}' is due! Triggering goal: '{task['goal']}'")

                    # Update task state in database
                    with self._lock:
                        conn = self._get_connection()
                        try:
                            current = conn.execute(
                                "SELECT 1 FROM scheduled_tasks WHERE id=? AND is_active=1 AND next_run=?",
                                (task["id"], task["next_run"]),
                            ).fetchone()
                            if not current or not self.on_task_due or not self._running:
                                continue
                            # The runtime returns the active goal when busy. Leave this row due.
                            if self.on_task_due(task["goal"]):
                                continue
                            if task["trigger_type"] == "once":
                                conn.execute("UPDATE scheduled_tasks SET is_active = 0, last_run = ? WHERE id = ?", (now, task["id"]))
                            elif task["trigger_type"] == "interval":
                                next_time = now + (task["interval_seconds"] or 3600)
                                conn.execute("UPDATE scheduled_tasks SET last_run = ?, next_run = ? WHERE id = ?", (now, next_time, task["id"]))
                            elif task["trigger_type"] == "daily":
                                days = int((now - task["next_run"]) // 86400) + 1
                                next_time = task["next_run"] + days * 86400
                                conn.execute("UPDATE scheduled_tasks SET last_run = ?, next_run = ? WHERE id = ?", (now, next_time, task["id"]))
                            conn.commit()
                        finally:
                            conn.close()


            except Exception as e:
                logger.error(f"Error in scheduler worker loop: {e}")

            time.sleep(1.0)
