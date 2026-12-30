"""核对两次 schedule.auto 预览的所有分页。不会连接服务或执行排期。"""

import json
import sys
from datetime import date
from uuid import UUID


def integer(value):
    if type(value) is not int or value < 0:
        raise ValueError("分页或汇总数字无效")
    return value


def day(value):
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("日期需要 YYYY-MM-DD 格式")
    return value


def check_state(state):
    if state["status"] not in ("pending", "in_progress", "paused", "completed"):
        raise ValueError("未知的事项状态")
    if type(state["allocation_is_manual"]) is not bool:
        raise ValueError("缺少有效的手动排期标记")
    start, end = state["allocation_start_date"], state["allocation_end_date"]
    if (start is None) != (end is None):
        raise ValueError("日期范围不完整")
    if start is not None and day(start) > day(end):
        raise ValueError("日期范围颠倒")


def snapshot(pages):
    if not isinstance(pages, list) or not pages:
        raise ValueError("需要按顺序提供本轮所有预览页")
    records, summary = {}, None
    for number, page in enumerate(pages):
        if page["applied"] is not False or page["checked"] is not True:
            raise ValueError("只能比较未保存的有效预览")
        day(page["date"])
        if not isinstance(page["timezone"], str) or not page["timezone"].strip():
            raise ValueError("缺少账号时区")
        if type(page["auto_enabled"]) is not bool:
            raise ValueError("无法确认自动排期状态")
        for field in (
            "overdue_count",
            "invalid_count",
            "changed_task_count",
            "changed_habit_count",
            "event_count",
            "total",
        ):
            integer(page[field])
        header = {
            k: v for k, v in page.items() if k not in ("items", "limit", "offset", "has_more")
        }
        if number and header != summary:
            raise ValueError("翻页时汇总发生变化，请重新预览")
        summary = header
        offset, limit, total = integer(page["offset"]), integer(page["limit"]), page["total"]
        rows = page["items"]
        if (
            offset != len(records)
            or not 1 <= limit <= 200
            or not isinstance(rows, list)
            or len(rows) != min(limit, total - offset)
            or page["has_more"] is not (offset + len(rows) < total)
            or page["has_more"] is not (number < len(pages) - 1)
        ):
            raise ValueError("缺页、页序错误或总数不符")
        for row in rows:
            kind = row["item_type"]
            if (
                kind not in ("habit", "task")
                or not isinstance(row["name"], str)
                or not row["name"].strip()
            ):
                raise ValueError("缺少事项类型或名称")
            key = f"{kind}/{UUID(row['id'])}"
            if key in records:
                raise ValueError("同一事项在预览中重复出现")
            check_state(row["before"])
            check_state(row["after"])
            records[key] = row
    return summary, records


def compare(payload):
    first, before = snapshot(payload["preview"])
    last, after = snapshot(payload["latest"])
    return {
        "same": first == last and before == after,
        "total": len(after),
        "summary_changed": sorted(
            k
            for k in first.keys() | last.keys()
            if k not in first or k not in last or first[k] != last[k]
        ),
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(k for k in before.keys() & after.keys() if before[k] != after[k]),
    }


if __name__ == "__main__":
    try:
        diff = compare(json.load(sys.stdin))
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError) as error:
        print(f"不能核对预览，请停止保存。{error}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(diff, ensure_ascii=False))
    sys.exit(0 if diff["same"] else 1)
