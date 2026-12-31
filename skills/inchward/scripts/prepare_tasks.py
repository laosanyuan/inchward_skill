"""离线预检整份计划。仅在归属、旧记录和上一批实际结果均可核实时生成下一批。"""

import hashlib
import json
import sys
from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from graphlib import CycleError, TopologicalSorter
from uuid import UUID, uuid4

QUADRANTS = {
    "important_urgent",
    "important_not_urgent",
    "not_important_urgent",
    "not_important_not_urgent",
}
DATE_FIELDS = {"allocation_start_date", "allocation_end_date"}
OPTIONS = {"kind", "note", "quadrant", "scheduled_at", "due_date"} | DATE_FIELDS


def identifier(value):
    if not isinstance(value, str) or str(UUID(value)) != value.lower():
        raise ValueError("需要服务返回的 UUID")
    return value.lower()


def label(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("任务名和阶段名不能为空")
    return value.strip()


def unique(mapping, name):
    rows = mapping.get(name, [])
    if len(rows) != 1:
        raise ValueError(f"「{name}」找不到或有重名，请按 ID 核对归属")
    return rows[0]


def full_list(current):
    tasks = current["tasks"]
    if (
        not isinstance(tasks, list)
        or type(current["count"]) is not int
        or current["count"] != len(tasks)
        or current.get("total", len(tasks)) != len(tasks)
        or current.get("offset", 0) != 0
        or current.get("limit", 200) != 200
        or len(tasks) >= 200
        or current.get("has_more", False) is not False
    ):
        raise ValueError("任务清单可能不完整，请按阶段分别核对后手动处理")
    return tasks


def check_current(project, current, query):
    project_id = identifier(project["id"])
    if project.get("archived_at") or project.get("completed_at"):
        raise ValueError("目标已完成或归档")
    if query != {"project_id": project_id, "limit": 200}:
        raise ValueError(
            "请附上实际使用的 tasks.list 参数，须仅按目标 ID 和 limit=200 查询"
        )
    stages, by_name = {}, defaultdict(list)
    for stage in project["stages"]:
        key = identifier(stage["id"])
        if key in stages or identifier(stage["project_id"]) != project_id:
            raise ValueError("阶段标识重复或属于其他目标")
        if type(stage["sort_order"]) is not int:
            raise ValueError("需要阶段排序值")
        stages[key] = stage["sort_order"]
        by_name[label(stage["name"])].append(key)

    tasks = full_list(current)
    existing, seen = defaultdict(dict), set()
    for task in tasks:
        key = identifier(task["id"])
        if (
            key in seen
            or identifier(task["project_id"]) != project_id
            or identifier(task["stage_id"]) not in stages
            or task.get("deleted_at")
        ):
            raise ValueError("已有任务标识重复或归属不符")
        seen.add(key)
        existing[label(task["name"])][key] = task
    return stages, by_name, existing


def instant(value):
    result = datetime.fromisoformat(
        value.removesuffix("Z") + ("+00:00" if value.endswith("Z") else "")
    )
    if result.tzinfo is None or "T" not in value:
        raise ValueError("时间须包含时分及账号时区偏移")
    return result


def parse_plan(plan, by_name):
    if not isinstance(plan, list) or not plan:
        raise ValueError("需要非空任务计划")
    items, dependencies, missing = {}, {}, []
    for row in plan:
        if not isinstance(row, dict) or row.keys() - OPTIONS - {
            "name",
            "stage",
            "minutes",
            "after",
        }:
            raise ValueError("计划里含有不支持的字段，请单独核实")
        name = label(row["name"])
        if len(name) > 200 or name in items:
            raise ValueError(f"任务名重复或过长「{name}」")
        stage_id = unique(by_name, label(row["stage"]))
        item = {
            "stage_id": stage_id,
            "name": name,
            **{k: row[k] for k in row if k in OPTIONS},
        }
        kind = row.get("kind", "normal")
        if kind not in (
            "normal",
            "manual_check",
            "scheduled_start",
            "scheduled_complete",
        ):
            raise ValueError(f"「{name}」任务类型不支持")
        if ("note" in row and not isinstance(row["note"], str)) or (
            "quadrant" in row and row["quadrant"] not in QUADRANTS
        ):
            raise ValueError(f"「{name}」备注或四象限无效")
        if "due_date" in row:
            instant(row["due_date"])
        if ("scheduled_at" in row) != kind.startswith("scheduled_"):
            raise ValueError(f"「{name}」定时类型与时间不匹配")
        scheduled = (
            instant(row["scheduled_at"]).date() if "scheduled_at" in row else None
        )
        if row.keys() & DATE_FIELDS:
            start = date.fromisoformat(row["allocation_start_date"])
            end = date.fromisoformat(row["allocation_end_date"])
            if (
                start > end
                or start.isoformat() != row["allocation_start_date"]
                or end.isoformat() != row["allocation_end_date"]
                or (kind == "scheduled_start" and start < scheduled)
                or (kind == "scheduled_complete" and end > scheduled)
            ):
                raise ValueError(f"「{name}」日期范围无效")
            item["allocation_is_manual"] = True
        minutes = row.get("minutes")
        if minutes is not None:
            if kind in ("manual_check", "scheduled_complete"):
                raise ValueError(f"「{name}」不计时，请核实估时")
            if type(minutes) is not int or not 1 <= minutes < 60_000_000:
                raise ValueError(f"「{name}」的估时需要有效的正整数分钟")
            item["estimate_m"] = float(
                (Decimal(minutes) / 60).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
            )
        elif kind in ("normal", "scheduled_start"):
            missing.append(name)
        items[name] = item
        after = row.get("after", [])
        if not isinstance(after, list):
            raise TypeError("after 必须是任务名数组")
        parents = [label(value) for value in after]
        if len(set(parents)) != len(parents) or name in parents:
            raise ValueError(f"「{name}」有重复前置或依赖自己")
        dependencies[name] = parents
    try:
        TopologicalSorter(dependencies).prepare()
    except CycleError as error:
        raise ValueError("前置关系成环，" + " → ".join(error.args[1])) from error
    return items, dependencies, missing


def check_fields(item, row, unverified):
    name = item["name"]
    expected = {"kind": "normal", "estimate_m": None, **item}
    for field, value in expected.items():
        if field in {"allocation_is_manual", "scheduled_at"} and field not in row:
            unverified.append({"name": name, "field": field})
            continue
        actual = row[field]
        if field in {"scheduled_at", "due_date"}:
            actual, value = instant(actual), instant(value)
        if actual != value or (field == "estimate_m" and isinstance(actual, bool)):
            raise ValueError(f"「{name}」的 {field} 与计划不一致，请重新核对")


def prepare(payload):
    if payload.keys() - {
        "current",
        "query",
        "project",
        "plan",
        "reuse",
        "distinct",
        "checkpoint",
        "per_stage_limit",
        "quadrant_mode",
    }:
        raise ValueError("导入参数有未识别的字段")
    quadrant_mode = payload.get("quadrant_mode", False)
    if not isinstance(quadrant_mode, bool):
        raise TypeError("四象限开关须为布尔值")
    stages, by_name, existing = check_current(
        payload["project"], payload["current"], payload.get("query")
    )
    items, dependencies, missing = parse_plan(payload["plan"], by_name)
    reuse, distinct = payload.get("reuse", {}), payload.get("distinct", {})
    names = list(
        dict.fromkeys(
            [*items, *(p for parents in dependencies.values() for p in parents)]
        )
    )
    if (
        reuse.keys() - set(names)
        or distinct.keys() - items.keys()
        or reuse.keys() & distinct.keys()
    ):
        raise ValueError("复用或另建的决定与计划不符")
    # 只记录本次已给出参数的编号。查不到时无法排除撤销、删改、迟到写入，绝不重发。
    scope = [payload["query"], payload["plan"], reuse, distinct]
    fingerprint = hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
    checkpoint = payload.get("checkpoint")
    if checkpoint is None:
        checkpoint = {"batch_id": str(uuid4()), "plan_hash": fingerprint, "issued": {}}
    issued = checkpoint["issued"]
    if (
        checkpoint["plan_hash"] != fingerprint
        or not identifier(checkpoint["batch_id"])
        or issued.keys() - items.keys()
        or issued.keys() & reuse.keys()
    ):
        raise ValueError("批次与目标或计划不一致")
    matched, review, unverified = {}, [], []
    for name in names:
        rows = existing[name]
        excluded = distinct.get(name, [])
        if not isinstance(excluded, list) or (name in distinct and not excluded):
            raise ValueError("另建时必须列明已区分的旧 ID")
        excluded_ids = {identifier(x) for x in excluded}
        if name in distinct and excluded_ids != rows.keys() - {issued.get(name)}:
            raise ValueError(f"「{name}」同名范围有变，请重新核对")
        if name in issued or name in reuse:
            key = identifier(issued.get(name, reuse.get(name)))
            if key not in rows or (
                name in issued and rows.keys() - excluded_ids != {key}
            ):
                raise ValueError(f"「{name}」未能按原编号核实，停止续建")
            row = rows[key]
            if row.get("status") not in {
                "pending",
                "paused",
                "in_progress",
                "completed",
            }:
                raise ValueError(f"「{name}」状态不明")
            if name in issued and row["status"] != "pending":
                raise ValueError(f"「{name}」已被处理，停止续建")
            if name in items:
                check_fields(items[name], row, unverified)
            matched[name] = key
        elif rows and name not in distinct:
            if len(rows) > 1:
                raise ValueError(f"「{name}」有重名，请核实要复用或区分的 ID")
            review.append(
                {
                    "name": name,
                    "ids": list(rows),
                    "status": next(iter(rows.values())).get("status"),
                }
            )
        elif name not in items:
            raise ValueError(f"找不到前置「{name}」")

    if payload["current"]["count"] + len(items.keys() - matched.keys()) >= 200:
        raise ValueError("创建后会触及目标查询上限，请按阶段核对，勿整批执行")
    limit = payload.get("per_stage_limit")
    if limit is not None:
        if type(limit) is not int or limit < 1:
            raise ValueError("每阶段上限须为已核实的正整数")
        sizes = defaultdict(int)
        for row in payload["current"]["tasks"]:
            sizes[identifier(row["stage_id"])] += 1
        for name in items.keys() - matched.keys():
            stage_id = items[name]["stage_id"]
            sizes[stage_id] += 1
            if sizes[stage_id] > limit:
                raise ValueError(f"本次导入会超过每阶段 {limit} 项的上限，请先调整范围")
    ready, waiting = [], []
    for name, parents in dependencies.items():
        target = items[name]["stage_id"]
        known = []
        for parent in parents:
            if parent in items:
                source = items[parent]["stage_id"]
            else:
                row = (
                    existing[parent][matched[parent]]
                    if parent in matched
                    else next(iter(existing[parent].values()))
                )
                source = identifier(row["stage_id"])
            if source != target and stages[source] >= stages[target]:
                raise ValueError(f"「{parent}」未能确认处于「{name}」之前的阶段")
            if parent in matched:
                known.append(matched[parent])
        if name in matched:
            old = existing[name][matched[name]]["depends_on_task_id"]
            old = [] if old is None else old
            if (
                not isinstance(old, list)
                or len(known) != len(parents)
                or len(old) != len(known)
                or set(map(identifier, old)) != set(known)
            ):
                raise ValueError(f"「{name}」的已有前置与计划不一致，请单独核对")
        elif len(known) != len(parents):
            waiting.append(name)
        else:
            if known:
                items[name]["depends_on"] = known
            ready.append(items[name])
    # 在首批写入前也要核对尚在等待前置的任务，已核实的旧记录无需补填。
    missing = [name for name in missing if name not in matched]
    needs_quadrant = [
        name
        for name, item in items.items()
        if quadrant_mode and name not in matched and "quadrant" not in item
    ]
    result = {
        "matched": matched,
        "waiting": waiting,
        "review": review,
        "needs_estimate": missing,
        "needs_quadrant": needs_quadrant,
        "unverified": unverified,
        "next": None,
    }
    if (
        missing
        or needs_quadrant
        or review
        or any(entry["field"] == "scheduled_at" for entry in unverified)
    ):
        return result
    if ready:
        for item in ready:
            item["id"] = issued[item["name"]] = str(uuid4())
        result["next"] = {"items": ready}
    result["checkpoint"] = checkpoint
    return result


def prepare_groups(payload):
    """仅在已有全量查询权限时，按目标隔离校验，再把同一层的待创建项合并。"""
    if payload.keys() - {
        "query",
        "current",
        "groups",
        "checkpoint",
        "per_stage_limit",
        "quadrant_mode",
    }:
        raise ValueError("多目标导入参数有未识别的字段")
    groups = payload["groups"]
    if (
        not isinstance(groups, list)
        or len(groups) < 2
        or payload["query"] != {"limit": 200}
    ):
        raise ValueError("需要至少两个目标和完整的账号任务查询")
    tasks = full_list(payload["current"])
    partition = defaultdict(list)
    seen = set()
    for task in tasks:
        key = identifier(task["id"])
        if key in seen:
            raise ValueError("账号清单出现重复任务 ID")
        seen.add(key)
        partition[identifier(task["project_id"])].append(task)
    ids = [identifier(g["project"]["id"]) for g in groups]
    stage_ids = [identifier(s["id"]) for g in groups for s in g["project"]["stages"]]
    if len(set(ids)) != len(ids) or len(set(stage_ids)) != len(stage_ids):
        raise ValueError("所选目标或阶段 ID 有重复")
    checkpoint = payload.get("checkpoint")
    if checkpoint is not None and set(checkpoint.keys()) != set(ids):
        raise ValueError("本次续建的目标范围发生变化")
    reports, updated, ready = {}, {}, []
    final_count = len(tasks)
    for pid, group in zip(ids, groups):
        if group.keys() - {"project", "plan", "reuse", "distinct"}:
            raise ValueError("每个目标只接受 project、plan、reuse 和 distinct")
        rows = partition[pid]
        scoped = dict(
            group,
            query={"project_id": pid, "limit": 200},
            current={"count": len(rows), "tasks": rows},
            per_stage_limit=payload.get("per_stage_limit"),
            quadrant_mode=payload.get("quadrant_mode", False),
        )
        if checkpoint is not None:
            scoped["checkpoint"] = checkpoint[pid]
            if not isinstance(scoped["checkpoint"], dict):
                raise ValueError("缺少目标的续建记录")
        result = prepare(scoped)
        if "checkpoint" in result:
            updated[pid] = result.pop("checkpoint")
        batch = result.pop("next")
        if batch:
            ready.extend(batch["items"])
        final_count += sum(
            label(row["name"]) not in result["matched"] for row in group["plan"]
        )
        reports[pid] = result
    if final_count >= 200:
        raise ValueError("写入后账号清单会触顶，请改用逐目标查询")
    if len(updated) != len(groups):
        return {"reports": reports, "next": None}
    return {
        "reports": reports,
        "checkpoint": updated,
        "next": {"items": ready} if ready else None,
    }


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
        result = prepare_groups(data) if "groups" in data else prepare(data)
    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
    ) as error:
        print(f"无法生成参数，请检查输入。{error}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    sys.exit(0 if "checkpoint" in result else 1)
