import csv
from datetime import date, datetime
from typing import Optional, Tuple, List, Dict, Any

TASKS_FILE = "tasks.csv"
NORM_FILE = "norm_statuses.csv"

OUT_REPORT_CSV = "report.csv"
OUT_DAILY_MD = "daily_report.md"
OUT_LOG = "log.txt"

# Порог "слишком долго в работе" (дней)
IN_PROGRESS_TOO_LONG_DAYS = 7


def parse_date(s: str) -> Optional[date]:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def load_csv_rows(path: str) -> List[Dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return list(reader)


def load_tasks(path: str) -> List[Dict[str, str]]:
    return load_csv_rows(path)


def load_status_map(path: str) -> Dict[str, str]:
    """
    norm_statuses.csv:
    raw_status,normalized_status
    В работе,in_progress
    делаю,in_progress
    Done,done
    """
    status_map: Dict[str, str] = {}
    rows = load_csv_rows(path)
    for row in rows:
        raw = (row.get("raw_status") or "").strip().lower()
        norm = (row.get("normalized_status") or "").strip().lower()
        if raw and norm:
            status_map[raw] = norm
    return status_map


def normalize_tasks(
    tasks: List[Dict[str, str]],
    status_map: Dict[str, str],
) -> Tuple[List[Dict[str, Any]], Dict[str, list], List[str]]:
    """
    Возвращает:
    - нормализованные задачи (dict с доп. полями)
    - issues: словарь списков проблем
    - log_lines: строки лога
    """
    today = date.today()
    log_lines: List[str] = []

    issues = {
        "unknown_status": [],
        "missing_assignee": [],
        "missing_due_date": [],
        "overdue": [],
        "in_progress_too_long": [],
    }

    normalized: List[Dict[str, Any]] = []

    for t in tasks:
        task_id = (t.get("task_id") or "").strip()
        title = (t.get("title") or "").strip()

        raw_status = (t.get("raw_status") or "").strip()
        raw_key = raw_status.lower()
        norm_status = status_map.get(raw_key, "unknown")

        assignee = (t.get("assignee") or "").strip()
        start_dt = parse_date(t.get("start_date") or "")
        due_dt = parse_date(t.get("due_date") or "")

        t2: Dict[str, Any] = dict(t)
        t2["normalized_status"] = norm_status

        # флаги/метрики
        t2["is_overdue"] = "no"
        t2["days_overdue"] = ""
        t2["days_in_progress"] = ""

        # Проблемы данных
        if norm_status == "unknown":
            issues["unknown_status"].append(
                {"task_id": task_id, "raw_status": raw_status, "title": title, "assignee": assignee}
            )

        if not assignee:
            issues["missing_assignee"].append({"task_id": task_id, "title": title})

        if not due_dt:
            issues["missing_due_date"].append({"task_id": task_id, "title": title, "assignee": assignee})

        # Риски по срокам (не считаем для done)
        if norm_status != "done":
            if due_dt and due_dt < today:
                days_overdue = (today - due_dt).days
                t2["is_overdue"] = "yes"
                t2["days_overdue"] = str(days_overdue)
                issues["overdue"].append(
                    {"task_id": task_id, "title": title, "days_overdue": days_overdue, "assignee": assignee}
                )

            if start_dt:
                days_in_progress = (today - start_dt).days
                t2["days_in_progress"] = str(days_in_progress)

                if norm_status == "in_progress" and days_in_progress > IN_PROGRESS_TOO_LONG_DAYS:
                    issues["in_progress_too_long"].append(
                        {"task_id": task_id, "title": title, "days_in_progress": days_in_progress, "assignee": assignee}
                    )

        normalized.append(t2)

    # Лог: кратко
    log_lines.append(f"Loaded tasks: {len(tasks)}")
    log_lines.append(f"Status map entries: {len(status_map)}")
    log_lines.append(f"Unknown statuses: {len(issues['unknown_status'])}")
    log_lines.append(f"Missing assignee: {len(issues['missing_assignee'])}")
    log_lines.append(f"Missing due_date: {len(issues['missing_due_date'])}")
    log_lines.append(f"Overdue: {len(issues['overdue'])}")
    log_lines.append(f"In progress too long: {len(issues['in_progress_too_long'])}")

    return normalized, issues, log_lines


def write_report_csv(rows: List[Dict[str, Any]], path: str) -> None:
    if not rows:
        headers = [
            "task_id",
            "title",
            "raw_status",
            "normalized_status",
            "assignee",
            "start_date",
            "due_date",
            "is_overdue",
            "days_overdue",
            "days_in_progress",
        ]
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
        return

    base_headers = [
        "task_id",
        "title",
        "raw_status",
        "normalized_status",
        "assignee",
        "start_date",
        "due_date",
        "is_overdue",
        "days_overdue",
        "days_in_progress",
    ]

    extra_headers = []
    for k in rows[0].keys():
        if k not in base_headers:
            extra_headers.append(k)

    headers = base_headers + extra_headers

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        for r in rows:
            writer.writerow({h: r.get(h, "") for h in headers})


def _unique_assignees(items: List[Dict[str, Any]]) -> List[str]:
    """Уникальные assignee в порядке появления; пустые пропускаем."""
    seen = set()
    out: List[str] = []
    for x in items:
        a = (x.get("assignee") or "").strip()
        if a and a not in seen:
            seen.add(a)
            out.append(a)
    return out


def _fmt_count_with_assignees(count: int, assignees: List[str]) -> str:
    """Формат: '3 — Иван, Пётр' или просто '0'."""
    if count == 0 or not assignees:
        return str(count)
    return f"{count} — {', '.join(assignees)}"


def write_daily_md(issues: Dict[str, list], path: str) -> None:
    today_str = date.today().isoformat()

    def format_tasks(items: List[Dict[str, Any]], fields: List[str], limit: int = 10) -> str:
        if not items:
            return "- Нет\n"
        lines = []
        for x in items[:limit]:
            parts = []
            for f in fields:
                v = x.get(f, "")
                if v != "":
                    parts.append(f"{f}={v}")
            lines.append(f"- {', '.join(parts)}")
        if len(items) > limit:
            lines.append(f"- ...и ещё {len(items) - limit}")
        return "\n".join(lines) + "\n"

    # ассайни для строк сводки
    unknown_assignees = _unique_assignees(issues["unknown_status"])
    missing_due_assignees = _unique_assignees(issues["missing_due_date"])
    overdue_assignees = _unique_assignees(issues["overdue"])
    too_long_assignees = _unique_assignees(issues["in_progress_too_long"])

    md = []
    md.append(f"# Daily report — {today_str}\n")
    md.append("## Сводка\n")
    md.append(f"- Неизвестные статусы: {_fmt_count_with_assignees(len(issues['unknown_status']), unknown_assignees)}")
    md.append(f"- Без ответственного: {len(issues['missing_assignee'])}")
    md.append(f"- Без дедлайна: {_fmt_count_with_assignees(len(issues['missing_due_date']), missing_due_assignees)}")
    md.append(f"- Просрочено: {_fmt_count_with_assignees(len(issues['overdue']), overdue_assignees)}")
    md.append(
        f"- В работе слишком долго (> {IN_PROGRESS_TOO_LONG_DAYS} дней): "
        f"{_fmt_count_with_assignees(len(issues['in_progress_too_long']), too_long_assignees)}\n"
    )

    md.append("## Риски и проблемы (детали)\n")

    md.append("### Просроченные\n")
    md.append(format_tasks(issues["overdue"], ["task_id", "title", "assignee", "days_overdue"]))

    md.append("### В работе слишком долго\n")
    md.append(format_tasks(issues["in_progress_too_long"], ["task_id", "title", "assignee", "days_in_progress"]))

    md.append("### Без дедлайна\n")
    md.append(format_tasks(issues["missing_due_date"], ["task_id", "title", "assignee"]))

    md.append("### Без ответственного\n")
    md.append(format_tasks(issues["missing_assignee"], ["task_id", "title"]))

    md.append("### Неизвестные статусы\n")
    md.append(format_tasks(issues["unknown_status"], ["task_id", "title", "assignee", "raw_status"]))

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(md))


def write_log(lines: List[str], path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for line in lines:
            f.write(line + "\n")


def main() -> None:
    tasks = load_tasks(TASKS_FILE)
    status_map = load_status_map(NORM_FILE)

    normalized_tasks, issues, log_lines = normalize_tasks(tasks, status_map)

    write_report_csv(normalized_tasks, OUT_REPORT_CSV)
    write_daily_md(issues, OUT_DAILY_MD)
    write_log(log_lines, OUT_LOG)

    # ассайни для вывода в терминал
    unknown_assignees = _unique_assignees(issues["unknown_status"])
    missing_due_assignees = _unique_assignees(issues["missing_due_date"])
    overdue_assignees = _unique_assignees(issues["overdue"])
    too_long_assignees = _unique_assignees(issues["in_progress_too_long"])

    print("Готово:")
    print(f"- {OUT_REPORT_CSV}")
    print(f"- {OUT_DAILY_MD}")
    print(f"- {OUT_LOG}\n")

    print("Сводка:")
    print(f"- неизвестные статусы: {_fmt_count_with_assignees(len(issues['unknown_status']), unknown_assignees)}")
    print(f"- без ответственного: {len(issues['missing_assignee'])}")
    print(f"- без дедлайна: {_fmt_count_with_assignees(len(issues['missing_due_date']), missing_due_assignees)}")
    print(f"- просрочено: {_fmt_count_with_assignees(len(issues['overdue']), overdue_assignees)}")
    print(f"- в работе слишком долго: {_fmt_count_with_assignees(len(issues['in_progress_too_long']), too_long_assignees)}")


if __name__ == "__main__":
    main()