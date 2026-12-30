"""从用户约束和 MCP 读回值算工时、候选组合、依赖和估时偏差。仅处理标准输入。"""

import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from graphlib import TopologicalSorter
from math import ceil
from statistics import median


def integer(value, maximum=None):
    if type(value) is not int or value < 0 or (maximum is not None and value > maximum):
        raise ValueError("需要范围内的非负整数")
    return value


def local_day(value):
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("日期请用 YYYY-MM-DD")
    return day


def timestamp(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("时间需要时区偏移")
    return dt


def minutes(row):
    # 任务只存两位小数小时，反算回输入时的整分钟。今日工具已换算为分钟。
    amount = row.get("estimate_minutes")
    if "estimate_minutes" not in row and row.get("estimate_m") is not None:
        amount = Decimal(str(row["estimate_m"])) * 60
    if amount is None:
        return None
    value = Decimal(str(amount))
    if not value.is_finite() or value < 0:
        raise ValueError("估时无效")
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP)) or None


def capacity(data):
    start, end = local_day(data["start"]), local_day(data["end"])
    if not 0 <= (end - start).days <= 3660:
        raise ValueError("核实起止日期，超过十年请分段")
    weekdays = set(data.get("weekdays", range(1, 8)))
    if not weekdays or not weekdays <= set(range(1, 8)):
        raise ValueError("星期一至日用 1 到 7")
    daily = integer(data["daily"], 1440)
    reserve = integer(data.get("reserve", 0), 1440)
    overrides = {
        local_day(k): integer(v, 1440) for k, v in data.get("overrides", {}).items()
    }
    if any(not start <= d <= end for d in overrides):
        raise ValueError("特殊日期不在计划内")
    ledger = {}
    for n in range((end - start).days + 1):
        day = start + timedelta(days=n)
        gross = overrides.get(day, daily if day.isoweekday() in weekdays else 0)
        ledger[day.isoformat()] = max(0, gross - reserve)
    effort, missing, proposed, graph = 0, [], 0, {}
    for row in data["plan"]:
        name = row["name"].strip()
        if not name or name in graph or not isinstance(row.get("after", []), list):
            raise ValueError("核对任务名称、重名和前置格式")
        graph[name] = row.get("after", [])
        if row.get("minutes") is None:
            missing.append(name)
        else:
            cost = integer(row["minutes"])
            effort += cost
            if row.get("suggested"):
                proposed += cost
    if not graph or any(set(parents) - graph.keys() for parents in graph.values()):
        raise ValueError("缺任务或前置未列全")
    TopologicalSorter(graph).prepare()
    free = sum(ledger.values())
    gap = max(0, effort - free)
    regular = daily - reserve
    return {
        "workdays": sum(x > 0 for x in ledger.values()),
        "available": free,
        "known_work": effort,
        "suggested_work": proposed,
        "missing": missing,
        "gap_at_least": gap,
        "spare": None if missing else max(0, free - effort),
        "extra_workdays_at_least": ceil(gap / regular)
        if regular > 0
        else (None if gap else 0),
        "first_steps": [n for n in graph if not graph[n]],
        "assessment": "工时不足"
        if gap
        else "估时不全"
        if missing
        else "总量装得下，仍需核对日期和等待",
    }


def records(data):
    seen = set()
    for kind in ("task", "habit"):
        for row in data.get(kind + "s", []):
            key = (kind, row["id"])
            if not row["id"] or key in seen or row.get("item_type", kind) != kind:
                raise ValueError("事项编号缺失、重复或类型不符")
            seen.add(key)
            yield kind, row


def network(data):
    tasks = {r["id"]: r for k, r in records(data) if k == "task"}
    graph = {}
    for key, row in tasks.items():
        links = row["depends_on_task_id"]
        if links is not None and not isinstance(links, list):
            raise ValueError("前置必须是编号数组或空值")
        graph[key] = set(links or [])
        if any(
            p in tasks and tasks[p]["project_id"] != row["project_id"]
            for p in graph[key]
        ):
            raise ValueError("发现跨目标前置，请核实清单")
    TopologicalSorter(graph).prepare()
    waiting = {
        key: {p for p in parents if p not in tasks or tasks[p]["status"] != "completed"}
        for key, parents in graph.items()
    }
    unlock = defaultdict(list)
    for key, parents in waiting.items():
        if len(parents) == 1 and tasks[key]["status"] != "completed":
            unlock[next(iter(parents))].append(key)
    return tasks, waiting, unlock


def blockers(data):
    tasks, waiting, unlock = network(data)
    target = data["id"]
    if target not in tasks:
        raise ValueError("查不到目标任务")
    roots, missing, visited = set(), set(), set()
    pending = list(waiting[target])
    while pending:
        key = pending.pop()
        if key in visited:
            continue
        visited.add(key)
        if key not in tasks:
            missing.add(key)
        elif not waiting[key]:
            roots.add(key)
        else:
            pending.extend(waiting[key])
    return {
        "direct": sorted(waiting[target]),
        "unknown": sorted(missing),
        "roots": [
            {
                "id": k,
                "name": tasks[k]["name"],
                "status": tasks[k]["status"],
                "unlocks": sorted(unlock[k]),
            }
            for k in sorted(roots, key=lambda k: (-len(unlock[k]), k))
        ],
    }


def exclusion(row, today, planned, paused, slots, waiting):
    if row["status"] != "pending" and not (paused and row["status"] == "paused"):
        return "状态不符"
    if row.get("blocked_reason") or row.get("unavailable") or waiting:
        return "受阻或缺少前置记录"
    if not slots or ("next_action" in row and not row["next_action"]):
        return "无计时名额或动作不可用"
    if row["kind"] not in ("normal", "scheduled_start"):
        return "需另核对类型或不计时"
    if row["kind"] == "scheduled_start" and (
        not row.get("scheduled_at")
        or timestamp(row["scheduled_at"]).astimezone(today.tzinfo).date() > today.date()
    ):
        return "未到开始日或日期不明"
    start, end = row.get("allocation_start_date"), row.get("allocation_end_date")
    if bool(start) != bool(end) or (start and local_day(start) > today.date()):
        return "日期不全或尚未开始"
    if planned and (not end or local_day(end) < today.date()):
        return "不在今天的安排中"
    return None


def combinations(options, limit, count_first=False):
    # 每个候选只能选择一次。保留每个耗时下优先级最高的组合。
    states = {0: ((0, 0, 0, 0, 0), ())}
    for alternatives in options:
        previous = list(states.items())
        for cost, (score, choices) in alternatives.items():
            for spent, (prior, selected) in previous:
                total = spent + cost
                if not cost or total > limit:
                    continue
                rank = tuple(a + b for a, b in zip(score, prior))
                picks = selected + choices
                if total in states:
                    old, prior_picks = states[total]
                    if count_first and len(picks) != len(prior_picks):
                        if len(picks) < len(prior_picks):
                            continue
                    elif (rank, len(picks)) <= (old, len(prior_picks)):
                        continue
                states[total] = rank, picks
    return states


def day(data):
    now = timestamp(data["now"])
    budget = integer(data["minutes"], 1440) - integer(data.get("reserve", 0), 1440)
    mode = data.get("mode", "priority")
    if budget < 0 or mode not in ("priority", "fill", "count", "one"):
        raise ValueError("可用时间或选择方式无效")
    caps = {
        k: integer(v, 1440) for k, v in data.get("remaining_by_project", {}).items()
    }
    slots = data.get("available_slots")
    if slots is not None:
        integer(slots)
    _, waiting, unlock = network(data)
    groups, dropped, candidates = defaultdict(list), [], []
    for kind, row in records(data):
        key = row["id"]
        reason = exclusion(
            row,
            now,
            data.get("planned_only", True),
            data.get("resume", False),
            True if slots is None else slots,
            kind == "task" and waiting[key],
        )
        if not reason:
            cost = minutes(row)
            elapsed = integer(row.get("accumulated_seconds", 0))
            if not cost or elapsed >= cost * 60:
                reason = "缺少估时或已超时"
            else:
                cost = ceil((cost * 60 - elapsed) / 60)
                if cost > min(budget, caps.get(row.get("project_id"), budget)):
                    reason = "超过可用时间或目标余额"
        if reason:
            dropped.append({"type": kind, "id": key, "reason": reason})
            continue
        due = (
            timestamp(row["due_date"]).astimezone(now.tzinfo)
            if row.get("due_date")
            else None
        )
        urgent = bool(due and due.date() <= now.date())
        children = unlock[key] if kind == "task" else []
        q = row["quadrant"]
        priority = (
            int(q == "important_urgent"),
            int(urgent),
            int(q == "important_not_urgent"),
            int(q == "not_important_urgent"),
            len(children),
        )
        item = {
            "type": kind,
            "id": key,
            "name": row["name"],
            "minutes": cost,
            "unlocks": children,
            "quadrant": q,
            "due_today_or_earlier": urgent,
            "estimated_remaining": bool(elapsed),
        }
        candidates.append(
            (
                priority,
                due or datetime.max.replace(tzinfo=now.tzinfo),
                item,
                row.get("project_id"),
            )
        )
    candidates.sort(
        key=lambda x: (tuple(-v for v in x[0]), x[1], x[2]["minutes"], x[2]["id"])
    )
    for i, (rank, _, item, project) in enumerate(candidates):
        groups[project if project in caps else None].append(
            {item["minutes"]: (rank, (i,))}
        )
    if mode == "one":
        chosen = (0,) if candidates else ()
    else:
        buckets = [
            combinations(options, min(caps.get(k, budget), budget), mode == "count")
            for k, options in groups.items()
        ]
        states = combinations(buckets, budget, mode == "count")

        def score(pair):
            used, (priority, picks) = pair
            if mode == "count":
                return len(picks), used, priority
            if mode == "fill":
                return used, priority, len(picks)
            return priority, used, len(picks)

        chosen = max(states.items(), key=score)[1][1]
    selected = [candidates[i][2] for i in sorted(chosen)]
    used = sum(item["minutes"] for item in selected)
    return {
        "selected": selected,
        "used": used,
        "unused": budget - used,
        "excluded": dropped,
        "slots_unknown": slots is None,
    }


def review(data):
    pairs, skipped = [], []
    for kind, row in records(data):
        actual = row.get("actual_seconds")
        if actual is None:
            actual = row.get("accumulated_seconds")
        estimate = minutes(row)
        if (
            row["status"] != "completed"
            or row["kind"] not in ("normal", "scheduled_start")
            or not estimate
            or actual is None
            or integer(actual) == 0
        ):
            skipped.append(row["id"])
            continue
        pairs.append((estimate * 60, actual))
    total = sum(x for x, _ in pairs)
    actual = sum(y for _, y in pairs)
    ratio = median(y / x for x, y in pairs) if pairs else None
    base = integer(data.get("base_minutes", 0))
    return {
        "count": len(pairs),
        "skipped": skipped,
        "estimated_seconds": total,
        "actual_seconds": actual,
        "overruns": sum(y > x for x, y in pairs),
        "weighted_ratio": round(actual / total, 4) if total else None,
        "median_ratio": round(ratio, 4) if ratio is not None else None,
        "suggested_minutes": ceil(base * ratio) if base and len(pairs) >= 3 else None,
    }


if __name__ == "__main__":
    try:
        payload = json.load(sys.stdin)
        action = {
            "day": day,
            "capacity": capacity,
            "blockers": blockers,
            "review": review,
        }[payload["action"]]
        print(json.dumps(action(payload), ensure_ascii=False, allow_nan=False))
    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        OverflowError,
        InvalidOperation,
    ) as error:
        print(f"无法核算，请检查输入。{error}", file=sys.stderr)
        sys.exit(2)
