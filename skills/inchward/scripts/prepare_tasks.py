"""对一个目标做只读检查，给出下一批 tasks.create 参数。只使用标准输入中的数据。"""

import json
import sys
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from graphlib import CycleError, TopologicalSorter
from uuid import UUID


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


def check_current(project, current):
    project_id = identifier(project["id"])
    if project.get("archived_at") or project.get("completed_at"):
        raise ValueError("目标已完成或归档")
    stages, by_name = {}, defaultdict(list)
    for stage in project["stages"]:
        key = identifier(stage["id"])
        if key in stages or identifier(stage["project_id"]) != project_id:
            raise ValueError("阶段标识重复或属于其他目标")
        if type(stage["sort_order"]) is not int:
            raise ValueError("需要阶段排序值")
        stages[key] = stage["sort_order"]
        by_name[label(stage["name"])].append(key)

    tasks = current["tasks"]
    if (
        not isinstance(tasks, list)
        or type(current["count"]) is not int
        or current["count"] != len(tasks)
        or current.get("total", len(tasks)) != len(tasks)
        or current.get("offset", 0) != 0
        or len(tasks) >= 200
        or current.get("has_more")
    ):
        raise ValueError("任务清单可能不完整，请按阶段分别核对后手动处理")
    existing, seen = defaultdict(list), set()
    for task in tasks:
        key = identifier(task["id"])
        if (
            key in seen
            or identifier(task["project_id"]) != project_id
            or identifier(task["stage_id"]) not in stages
        ):
            raise ValueError("已有任务标识重复或归属不符")
        seen.add(key)
        existing[label(task["name"])].append(task)
    return stages, by_name, existing


def prepare(payload):
    stages, by_name, existing = check_current(payload["project"], payload["current"])
    plan = payload["plan"]
    if not isinstance(plan, list) or not plan:
        raise ValueError("需要非空任务计划")
    items, dependencies, matched = {}, {}, {}
    for row in plan:
        if not isinstance(row, dict) or row.keys() - {"name", "stage", "minutes", "after"}:
            raise ValueError("仅支持常规任务的名称、阶段、分钟数和前置任务")
        name = label(row["name"])
        if len(name) > 200 or name in items:
            raise ValueError(f"任务名重复或过长「{name}」")
        stage_id = unique(by_name, label(row["stage"]))
        minutes = row["minutes"]
        if type(minutes) is not int or not 1 <= minutes < 60_000_000:
            raise ValueError(f"「{name}」的估时需要有效的正整数分钟")
        hours = (Decimal(minutes) / 60).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        items[name] = {"stage_id": stage_id, "name": name, "estimate_m": float(hours)}
        after = row.get("after", [])
        if not isinstance(after, list):
            raise TypeError("after 必须是任务名数组")
        parents = [label(value) for value in after]
        if len(set(parents)) != len(parents) or name in parents:
            raise ValueError(f"「{name}」有重复前置或依赖自己")
        dependencies[name] = parents
        if name in existing:
            old = unique(existing, name)
            if (
                identifier(old["stage_id"]) != stage_id
                or old["kind"] != "normal"
                or old["estimate_m"] != float(hours)
            ):
                raise ValueError(f"「{name}」已有不同的阶段、类型或估时，请先核对")
            matched[name] = identifier(old["id"])

    # 写入后也要能靠同一份清单确认结果，触及上限就改为按阶段核对。
    if payload["current"]["count"] + len(items) - len(matched) >= 200:
        raise ValueError("创建后会触及目标查询上限，请按阶段核对，勿整批执行")

    # 先检查完整计划。即使有不受影响的首批任务，后面发现冲突也不输出半份参数。
    try:
        TopologicalSorter(dependencies).prepare()
    except CycleError as error:
        raise ValueError("前置关系成环，" + " → ".join(error.args[1])) from error
    ready, waiting = [], []
    for name, parents in dependencies.items():
        target = items[name]["stage_id"]
        known = []
        for parent in parents:
            if parent in items:
                source = items[parent]["stage_id"]
            else:
                source = identifier(unique(existing, parent)["stage_id"])
            # 同序阶段还要比较创建时间。列表不提供该时间，不能擅自推断先后。
            if source != target and stages[source] >= stages[target]:
                raise ValueError(f"「{parent}」未能确认处于「{name}」之前的阶段")
            if parent in existing:
                known.append(identifier(unique(existing, parent)["id"]))
        if name in matched:
            old_parents = unique(existing, name)["depends_on_task_id"]
            if old_parents is None:  # 旧版无前置任务时返回 null。
                old_parents = []
            if (
                not isinstance(old_parents, list)
                or len(known) != len(parents)
                or set(map(identifier, old_parents)) != set(known)
            ):
                raise ValueError(f"「{name}」的已有前置与计划不一致，请单独核对")
        elif len(known) != len(parents):
            waiting.append(name)
        else:
            if known:
                items[name]["depends_on"] = known
            ready.append(items[name])
    return {"matched": matched, "waiting": waiting, "next": {"items": ready} if ready else None}


if __name__ == "__main__":
    try:
        result = prepare(json.load(sys.stdin))
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError) as error:
        print(f"无法生成参数，请检查输入。{error}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
