"""Durable, manually controlled Development task queue."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
import re
import sqlite3
from pathlib import Path
from uuid import uuid4


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _reported_section(result: str, heading: str) -> str:
    match = re.search(
        rf'(?ims)^{re.escape(heading)}\s*:\s*(.*?)'
        r'(?=^(?:Investigated|Changes|Tests|Blockers|Next step)\s*:|\Z)', result,
    )
    return match.group(1).strip()[:6000] if match else ''


def development_task_prompt(task: dict, previous: dict | None) -> str:
    """Build one bounded run from the saved task and its latest checkpoint."""
    checkpoint = '(first session)'
    if previous:
        checkpoint = '\n'.join(
            f"{label}: {str(previous.get(field) or '(none)')[:1500]}"
            for label, field in (
                ('Investigated', 'investigated'), ('Changes', 'changes'),
                ('Tests', 'tests'), ('Blockers', 'blockers'),
                ('Next step', 'next_step'), ('Outcome', 'result'),
            )
        )
    return (
        'Implement this approved Development task in one bounded session. '
        'Inspect the project, make a focused change, run relevant tests, and check the diff. '
        'Before ending, report investigated files, changes, tests and results, blockers, '
        'and the precise next step under headings Investigated:, Changes:, Tests:, '
        'Blockers:, Next step:. Do not claim completion without verified criteria.\n'
        f"Selected Development project ID: {task['project_id']}. "
        'Keep changes within the selected project. When the request is to create a separate '
        'application, use a separately selected project root; do not nest it inside Genie. '
        'If the selected root or write access cannot support the requested location, report '
        'the placement blocker and next step instead of creating the app in the wrong project.\n'
        f"Goal: {task['goal']}\nCompletion criteria: {task['criteria']}\n"
        f"Source conversation: {task['source_conversation'][:6000]}\n"
        f"Previous session checkpoint:\n{checkpoint}"
    )


class DevelopmentTasks:
    """Queue state is separate from the legacy assistant chat-task worker."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        with closing(self._connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS development_tasks (
                id TEXT PRIMARY KEY, source_task_id TEXT UNIQUE, source_session_id TEXT,
                project_id TEXT NOT NULL, goal TEXT NOT NULL, source_conversation TEXT NOT NULL,
                criteria TEXT NOT NULL, priority INTEGER NOT NULL DEFAULT 3,
                necessity INTEGER NOT NULL DEFAULT 3,
                expected_value INTEGER NOT NULL DEFAULT 3, urgency INTEGER NOT NULL DEFAULT 3,
                effort INTEGER NOT NULL DEFAULT 3, estimated_tokens INTEGER NOT NULL DEFAULT 0,
                dependencies_json TEXT NOT NULL DEFAULT '[]', position INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'idea', next_step TEXT NOT NULL DEFAULT '',
                blockers TEXT NOT NULL DEFAULT '', verified_results TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL, archived_at TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS development_task_sessions (
                id TEXT PRIMARY KEY, task_id TEXT NOT NULL, started_at TEXT NOT NULL,
                ended_at TEXT, status TEXT NOT NULL, prompt TEXT NOT NULL,
                investigated TEXT NOT NULL DEFAULT '', changes TEXT NOT NULL DEFAULT '',
                tests TEXT NOT NULL DEFAULT '', blockers TEXT NOT NULL DEFAULT '',
                next_step TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '',
                development_session_id TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_dev_tasks_order ON development_tasks(position)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_dev_task_sessions ON development_task_sessions(task_id, started_at)")
            columns = {row['name'] for row in db.execute('PRAGMA table_info(development_tasks)')}
            if 'necessity' not in columns:
                db.execute('ALTER TABLE development_tasks ADD COLUMN necessity INTEGER NOT NULL DEFAULT 3')
            if 'archived_at' not in columns:
                db.execute('ALTER TABLE development_tasks ADD COLUMN archived_at TEXT')
            if 'title' not in columns:
                db.execute("ALTER TABLE development_tasks ADD COLUMN title TEXT NOT NULL DEFAULT ''")
            # A process exit leaves an auditable interruption, never an automatic restart.
            db.execute("UPDATE development_task_sessions SET status='interrupted', ended_at=? WHERE status='running'", (_now(),))
            db.execute("UPDATE development_tasks SET status='paused', next_step='Review interrupted session and resume explicitly' WHERE status='running'")
            db.commit()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.database_path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def create(self, *, goal: str, project_id: str, source_conversation: str = '',
               source_session_id: str = '', source_task_id: str | None = None,
               criteria: str = '') -> str:
        if not goal.strip():
            raise ValueError('A task goal is required.')
        task_id = str(uuid4())
        with closing(self._connect()) as db:
            position = db.execute('SELECT COALESCE(MAX(position), 0) + 1 FROM development_tasks').fetchone()[0]
            db.execute("""INSERT INTO development_tasks
                (id, source_task_id, source_session_id, project_id, goal, source_conversation,
                 criteria, position, next_step, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (task_id, source_task_id, source_session_id, project_id, goal.strip(),
                 source_conversation, criteria.strip() or 'Verify the requested result and relevant tests.',
                 position, 'Review scope and approve development', _now()))
            db.commit()
        return task_id

    def get(self, task_id: str) -> dict | None:
        with closing(self._connect()) as db:
            row = db.execute('SELECT * FROM development_tasks WHERE id=?', (task_id,)).fetchone()
        return self._task(row) if row else None

    def list(self, *, available_tokens: int = 0, include_archived: bool = False) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute('SELECT * FROM development_tasks ORDER BY position, updated_at').fetchall()
            running = {row['task_id']: dict(row) for row in db.execute(
                "SELECT task_id, id, started_at FROM development_task_sessions WHERE status='running'")}
        tasks = [self._task(row) for row in rows]
        completed = {task['id'] for task in tasks if task['status'] == 'complete'}
        for task in tasks:
            task['active_session'] = running.get(task['id'])
            missing = [item for item in task['dependencies'] if item not in completed]
            fit = not available_tokens or not task['estimated_tokens'] or task['estimated_tokens'] <= available_tokens
            eligible = task['status'] == 'approved' and not task['archived_at'] and not missing and fit
            task['eligible'] = eligible
            task['recommendation'] = (
                'Archived' if task['archived_at'] else
                f"Blocked by {len(missing)} unfinished dependency(s)" if missing else
                'Estimated tokens exceed available budget' if not fit else
                'Awaiting user approval' if task['status'] == 'idea' else
                (f"Ready: necessity {task['necessity']}, priority {task['priority']}, "
                 f"value {task['expected_value']}, urgency {task['urgency']}, effort {task['effort']}; "
                 'dependencies satisfied') if eligible else task['status'].replace('_', ' ').title()
            )
            task['score'] = (task['necessity'] * 4 + task['priority'] * 3
                             + task['expected_value'] * 2 + task['urgency'] * 2 - task['effort'])
        eligible_tasks = sorted((task for task in tasks if task['eligible']),
                                key=lambda task: (-task['priority'], task['position']))
        for rank, task in enumerate(eligible_tasks, 1):
            task['execution_rank'] = rank
        if eligible_tasks:
            best = eligible_tasks[0]
            best['recommendation'] = (
                f"Next in queue: priority {best['priority']}; dependencies satisfied"
            )
        return tasks if include_archived else [task for task in tasks if not task['archived_at']]

    def next_approved(self, *, available_tokens: int = 0) -> dict | None:
        """Return the next runnable task, stopping behind unresolved runs."""
        tasks = self.list(available_tokens=available_tokens)
        if any(task['status'] in {'running', 'paused', 'needs_review'} for task in tasks):
            return None
        ready = [task for task in tasks if task['eligible']]
        return min(ready, key=lambda task: (-task['priority'], task['position']), default=None)

    @staticmethod
    def _task(row: sqlite3.Row) -> dict:
        task = dict(row)
        task['title'] = task['title'] or task['goal']
        task['dependencies'] = json.loads(task.pop('dependencies_json'))
        return task

    def rename(self, task_id: str, title: str) -> None:
        title = title.strip()
        if not title:
            raise ValueError('Task title cannot be empty.')
        with closing(self._connect()) as db:
            cursor = db.execute(
                'UPDATE development_tasks SET title=?, updated_at=? '
                'WHERE id=? AND archived_at IS NULL', (title, _now(), task_id),
            )
            if cursor.rowcount != 1:
                raise ValueError('Task is archived or was not found.')
            db.commit()

    def update(self, task_id: str, *, criteria: str | None = None, priority: int | None = None,
               necessity: int | None = None,
               expected_value: int | None = None, urgency: int | None = None,
               effort: int | None = None, estimated_tokens: int | None = None,
               dependencies: list[str] | None = None) -> None:
        task = self.get(task_id)
        if task is None or task['archived_at'] or task['status'] not in {'idea', 'approved', 'deferred', 'paused'}:
            raise ValueError('Only inactive tasks can be edited.')
        fields = {'criteria': criteria, 'priority': priority, 'necessity': necessity, 'expected_value': expected_value,
                  'urgency': urgency, 'effort': effort, 'estimated_tokens': estimated_tokens}
        fields = {key: value for key, value in fields.items() if value is not None}
        for key in ('priority', 'necessity', 'expected_value', 'urgency', 'effort'):
            if key in fields and not 1 <= fields[key] <= 5:
                raise ValueError(f'{key} must be between 1 and 5.')
        if estimated_tokens is not None and estimated_tokens < 0:
            raise ValueError('Estimated tokens cannot be negative.')
        if criteria is not None and not criteria.strip():
            raise ValueError('Completion criteria are required.')
        if dependencies is not None:
            if task_id in dependencies or any(self.get(item) is None for item in dependencies):
                raise ValueError('Dependencies must refer to other existing tasks.')
            fields['dependencies_json'] = json.dumps(dependencies)
        fields['updated_at'] = _now()
        with closing(self._connect()) as db:
            db.execute('UPDATE development_tasks SET ' + ', '.join(f'{key}=?' for key in fields)
                       + ' WHERE id=?', (*fields.values(), task_id))
            db.commit()

    def transition(self, task_id: str, action: str, *, verified_results: str = '') -> None:
        if action in {'archive', 'restore'}:
            with closing(self._connect()) as db:
                if action == 'archive':
                    cursor = db.execute(
                        "UPDATE development_tasks SET archived_at=?, updated_at=? "
                        "WHERE id=? AND archived_at IS NULL AND status!='running' "
                        "AND NOT EXISTS (SELECT 1 FROM development_task_sessions "
                        "WHERE task_id=? AND status='running')",
                        (_now(), _now(), task_id, task_id),
                    )
                else:
                    cursor = db.execute(
                        "UPDATE development_tasks SET archived_at=NULL, updated_at=? "
                        "WHERE id=? AND archived_at IS NOT NULL",
                        (_now(), task_id),
                    )
                if cursor.rowcount != 1:
                    raise ValueError('Task action is not valid for its current state.')
                db.commit()
            return
        allowed = {
            'approve': ({'idea', 'deferred', 'paused', 'needs_review'}, 'approved'),
            'defer': ({'idea', 'approved', 'paused'}, 'deferred'),
            'pause': ({'approved', 'running'}, 'paused'),
            'resume': ({'paused'}, 'approved'),
            'cancel': ({'idea', 'approved', 'deferred', 'paused', 'needs_review'}, 'cancelled'),
            'verify': ({'needs_review'}, 'complete'),
        }
        if action not in allowed:
            raise ValueError('Unknown task action.')
        sources, target = allowed[action]
        if action == 'verify' and not verified_results.strip():
            raise ValueError('Record verified results before completing a task.')
        with closing(self._connect()) as db:
            cursor = db.execute('UPDATE development_tasks SET status=?, verified_results=?, updated_at=? '
                                f"WHERE id=? AND archived_at IS NULL AND status IN ({','.join('?' for _ in sources)})",
                                (target, verified_results.strip(), _now(), task_id, *sources))
            if cursor.rowcount != 1:
                raise ValueError('Task action is not valid for its current status.')
            db.commit()

    def move(self, task_id: str, direction: int) -> None:
        tasks = self.list()
        index = next((i for i, task in enumerate(tasks) if task['id'] == task_id), -1)
        other = index + direction
        if index < 0 or other < 0 or other >= len(tasks):
            return
        with closing(self._connect()) as db:
            db.execute('UPDATE development_tasks SET position=? WHERE id=?', (tasks[other]['position'], task_id))
            db.execute('UPDATE development_tasks SET position=? WHERE id=?', (tasks[index]['position'], tasks[other]['id']))
            db.commit()

    def start(self, task_id: str, prompt: str, *, available_tokens: int = 0) -> str:
        task = self.get(task_id)
        if task is None or not next((t for t in self.list(available_tokens=available_tokens)
                                     if t['id'] == task_id), {}).get('eligible'):
            raise ValueError('Task must be approved with satisfied dependencies and resources.')
        session_id = str(uuid4())
        with closing(self._connect()) as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT 1 FROM development_tasks WHERE status='running' LIMIT 1").fetchone():
                raise ValueError('Another Development task is running.')
            current = db.execute("SELECT status, archived_at FROM development_tasks WHERE id=?", (task_id,)).fetchone()
            if current['status'] != 'approved' or current['archived_at']:
                raise ValueError('Task is no longer approved.')
            db.execute("INSERT INTO development_task_sessions (id, task_id, started_at, status, prompt) VALUES (?, ?, ?, 'running', ?)",
                       (session_id, task_id, _now(), prompt))
            db.execute("UPDATE development_tasks SET status='running', next_step='Session in progress', updated_at=? WHERE id=?",
                       (_now(), task_id))
            db.commit()
        return session_id

    def finish(self, task_id: str, session_id: str, *, result: str, success: bool,
               interrupted: bool = False, development_session_id: str = '',
               auto_verify: bool = False) -> None:
        current = self.get(task_id)
        interrupted = interrupted or (current is not None and current['status'] == 'paused')
        tests = _reported_section(result, 'Tests')
        blockers = _reported_section(result, 'Blockers')
        has_blocker = blockers.lower() not in {'', 'none', '(none)', 'no blockers'}
        verified = bool(auto_verify and success and tests and not has_blocker)
        status = 'paused' if interrupted or not success else 'complete' if verified else 'needs_review'
        next_step = ('Review interruption and resume explicitly' if interrupted else
                     'Completed; results available' if verified else
                     'Verify completion criteria and record results' if success else
                     'Review blocker, adjust scope, and resume explicitly')
        reported_step = re.search(r'(?im)^next step\s*:\s*(.+)$', result)
        if reported_step and not interrupted:
            next_step = reported_step.group(1).strip()[:1000]
        with closing(self._connect()) as db:
            cursor = db.execute("""UPDATE development_task_sessions SET status=?, ended_at=?, result=?,
                investigated=CASE WHEN investigated='' THEN ? ELSE investigated END,
                changes=CASE WHEN changes='' THEN ? ELSE changes END,
                tests=CASE WHEN tests='' THEN ? ELSE tests END,
                blockers=CASE WHEN ? THEN '' WHEN blockers='' THEN ? ELSE blockers END,
                next_step=?, development_session_id=?
                WHERE id=? AND status='running'""",
                ('interrupted' if interrupted else 'finished', _now(), result,
                 _reported_section(result, 'Investigated'), _reported_section(result, 'Changes'),
                 _reported_section(result, 'Tests'), success and not has_blocker,
                 _reported_section(result, 'Blockers') or ('' if success else result[:1000]),
                 next_step, development_session_id, session_id))
            if cursor.rowcount == 1:
                db.execute("UPDATE development_tasks SET status=?, blockers=?, next_step=?, verified_results=?, updated_at=? WHERE id=? AND status IN ('running', 'paused')",
                           (status, blockers[:1000] if has_blocker else
                            ('' if success and not interrupted else result[:1000]), next_step,
                            tests if verified else '', _now(), task_id))
            db.commit()

    def note(self, session_id: str, kind: str, summary: str) -> None:
        column = {'inspection': 'investigated', 'command': 'investigated', 'files_changed': 'changes',
                  'validation': 'tests', 'test_result': 'tests', 'command_result': 'tests',
                  'error': 'blockers', 'plan': 'next_step'}.get(kind)
        if column is None:
            return
        with closing(self._connect()) as db:
            db.execute(f"UPDATE development_task_sessions SET {column}=substr({column} || ? || char(10), -6000) "
                       "WHERE id=? AND status='running'", (summary[:500], session_id))
            db.commit()

    def sessions(self, task_id: str) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute('SELECT * FROM development_task_sessions WHERE task_id=? ORDER BY started_at DESC',
                              (task_id,)).fetchall()
        return [dict(row) for row in rows]
