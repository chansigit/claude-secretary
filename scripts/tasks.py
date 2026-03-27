"""
Local task manager — stores tasks as JSON in data/tasks.json.

Usage:
  python tasks.py list [--status STATUS]
  python tasks.py add "task title" [--due DATE] [--from-email ID] [--priority high|medium|low]
  python tasks.py done TASK_ID
  python tasks.py delete TASK_ID
  python tasks.py edit TASK_ID [--title TITLE] [--due DATE] [--priority PRIORITY] [--status STATUS]
"""

import argparse
import json
import os
import sys
from datetime import datetime

TASKS_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "tasks.json")


def _load():
    if not os.path.exists(TASKS_PATH):
        return {"next_id": 1, "tasks": []}
    with open(TASKS_PATH) as f:
        return json.load(f)


def _save(data):
    os.makedirs(os.path.dirname(TASKS_PATH), exist_ok=True)
    with open(TASKS_PATH, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def list_tasks(status=None):
    data = _load()
    tasks = data["tasks"]
    if status:
        tasks = [t for t in tasks if t["status"] == status]
    return tasks


def add_task(title, due=None, priority="medium", from_email=None, notes=None):
    data = _load()
    task = {
        "id": data["next_id"],
        "title": title,
        "status": "todo",
        "priority": priority,
        "due": due,
        "from_email": from_email,
        "notes": notes,
        "created_at": datetime.now().isoformat(),
    }
    data["tasks"].append(task)
    data["next_id"] += 1
    _save(data)
    return task


def update_task(task_id, **kwargs):
    data = _load()
    for t in data["tasks"]:
        if t["id"] == task_id:
            for k, v in kwargs.items():
                if v is not None:
                    t[k] = v
            t["updated_at"] = datetime.now().isoformat()
            _save(data)
            return t
    return None


def done_task(task_id):
    return update_task(task_id, status="done")


def delete_task(task_id):
    data = _load()
    data["tasks"] = [t for t in data["tasks"] if t["id"] != task_id]
    _save(data)
    return {"deleted": task_id}


def main():
    parser = argparse.ArgumentParser(description="Local Task Manager")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="List tasks")
    p_list.add_argument("--status", choices=["todo", "done"], help="Filter by status")

    p_add = sub.add_parser("add", help="Add a task")
    p_add.add_argument("title", help="Task title")
    p_add.add_argument("--due", help="Due date (YYYY-MM-DD)")
    p_add.add_argument("--priority", choices=["high", "medium", "low"], default="medium")
    p_add.add_argument("--from-email", help="Source email ID")
    p_add.add_argument("--notes", help="Additional notes")

    p_done = sub.add_parser("done", help="Mark task as done")
    p_done.add_argument("task_id", type=int)

    p_del = sub.add_parser("delete", help="Delete a task")
    p_del.add_argument("task_id", type=int)

    p_edit = sub.add_parser("edit", help="Edit a task")
    p_edit.add_argument("task_id", type=int)
    p_edit.add_argument("--title", help="New title")
    p_edit.add_argument("--due", help="New due date")
    p_edit.add_argument("--priority", choices=["high", "medium", "low"])
    p_edit.add_argument("--status", choices=["todo", "done"])

    args = parser.parse_args()

    if args.command == "list":
        result = list_tasks(status=args.status)
    elif args.command == "add":
        result = add_task(args.title, due=args.due, priority=args.priority,
                          from_email=args.from_email, notes=args.notes)
    elif args.command == "done":
        result = done_task(args.task_id)
    elif args.command == "delete":
        result = delete_task(args.task_id)
    elif args.command == "edit":
        result = update_task(args.task_id, title=args.title, due=args.due,
                             priority=args.priority, status=args.status)

    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
