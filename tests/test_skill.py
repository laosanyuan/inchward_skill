"""用合成数据运行随包脚本，无需网络、数据库或账号。"""

import json
import re
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from uuid import UUID

SKILL = Path(__file__).resolve().parents[1] / "skills" / "inchward"


def uid(index):
    return str(UUID(int=index))


class CommandTest(unittest.TestCase):
    def command(self, script, payload, expected=0):
        proc = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", str(SKILL / "scripts" / script)],
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        self.assertEqual(proc.returncode, expected, proc.stderr or proc.stdout)
        if expected == 2:
            self.assertFalse(proc.stdout, "拒绝时不能输出可被误用的参数")
            self.assertNotIn("Traceback", proc.stderr)
            return None
        return json.loads(proc.stdout)


class PrepareTasksTest(CommandTest):
    def setUp(self):
        example = (SKILL / "references" / "projects.md").read_text(encoding="utf-8")
        self.payload = json.loads(re.search(r"```json\s*(.*?)\s*```", example, re.DOTALL)[1])
        self.project = self.payload["project"]
        self.stage = self.project["stages"][0]
        self.plan = self.payload["plan"]

    def prepare(self, expected=0):
        return self.command("prepare_tasks.py", self.payload, expected)

    def reload(self, rows):
        self.payload["current"] = {"tasks": rows, "count": len(rows)}

    def task(self, index, **fields):
        return {
            "id": uid(index + 10),
            "project_id": self.project["id"],
            "stage_id": self.stage["id"],
            "name": self.plan[index]["name"],
            "kind": "normal",
            "estimate_m": self.plan[index]["minutes"] / 60,
            "depends_on_task_id": [],
            **fields,
        }

    def test_resume_after_lost_receipt(self):
        result = self.prepare()
        self.assertEqual(
            result["next"]["items"],
            [
                {"name": "录音", "estimate_m": 0.75, "stage_id": self.stage["id"]},
                {"name": "封面", "estimate_m": 0.5, "stage_id": self.stage["id"]},
            ],
        )
        self.assertEqual(result["waiting"], ["发布"])
        first = self.task(0, depends_on_task_id=None)
        second = self.task(1)
        self.reload([first])
        self.assertEqual(self.prepare()["next"]["items"], result["next"]["items"][1:])
        self.reload([second, first])
        self.assertEqual(
            self.prepare()["next"],
            {
                "items": [
                    {
                        "name": "发布",
                        "stage_id": self.stage["id"],
                        "estimate_m": 0.25,
                        "depends_on": [first["id"], second["id"]],
                    },
                ]
            },
        )
        self.reload([first, second, self.task(2, depends_on_task_id=[second["id"], first["id"]])])
        self.assertIsNone(self.prepare()["next"])

    def test_existing_external_prerequisite_and_rounding(self):
        self.reload([self.task(0, name="约嘉宾")])
        self.payload["plan"] = [dict(self.plan[0], minutes=20, after=["约嘉宾"])]
        row = self.prepare()["next"]["items"][0]
        self.assertEqual((row["estimate_m"], row["depends_on"]), (0.33, [uid(10)]))

    def test_cycle_in_later_part_prevents_partial_creation(self):
        self.plan[1]["after"] = ["发布"]
        self.prepare(2)

    def test_missing_repeated_and_self_edges(self):
        for after in [["不存在"], ["封面", "封面"], ["发布"], "录音"]:
            with self.subTest(after=after):
                self.plan[2]["after"] = after
                self.prepare(2)

    def test_duplicate_and_ambiguous_names(self):
        self.reload([self.task(0), self.task(0, id=uid(20))])
        self.prepare(2)
        self.reload([])
        self.plan.append(deepcopy(self.plan[0]))
        self.prepare(2)

    def test_unexpected_estimate_or_dependencies(self):
        for patch in [
            {"estimate_m": 1},
            {"depends_on_task_id": [uid(44)]},
            {"kind": "manual_check"},
        ]:
            with self.subTest(patch=patch):
                self.reload([self.task(0, **patch)])
                self.prepare(2)

    def test_reverse_or_unknown_stage_order(self):
        second = dict(self.stage, id=uid(25), name="收尾", sort_order=1)
        self.project["stages"].append(second)
        self.plan[0]["stage"] = "收尾"
        self.prepare(2)
        second["sort_order"] = self.stage["sort_order"]
        self.prepare(2)
        second["sort_order"] = -1
        self.assertEqual(self.prepare()["next"]["items"][0]["stage_id"], second["id"])

    def test_cross_project_or_inactive(self):
        self.reload([self.task(0, project_id=uid(88))])
        self.prepare(2)
        self.reload([])
        self.project["archived_at"] = "2026-04-06T10:00:00Z"
        self.prepare(2)

    def test_incomplete_or_capped_listing(self):
        self.payload["current"]["count"] = 1
        self.prepare(2)
        self.reload([self.task(0, name=str(i), id=uid(1000 + i)) for i in range(200)])
        self.prepare(2)

    def test_partial_page_or_overflow_after_creation(self):
        self.payload["current"]["offset"] = 20
        self.prepare(2)
        self.reload([self.task(0, name=str(i), id=uid(1000 + i)) for i in range(197)])
        self.prepare(2)
        self.reload(self.payload["current"]["tasks"][:-1])
        self.assertEqual(len(self.prepare()["next"]["items"]), 2)

    def test_does_not_pass_unknown_fields_to_mcp(self):
        self.plan[0]["status"] = "completed"
        self.prepare(2)
        del self.plan[0]["status"]
        for value in [0, -1, True, "30"]:
            self.plan[0]["minutes"] = value
            self.prepare(2)


def preview(total=2, limit=200):
    old = {
        "status": "pending",
        "allocation_start_date": None,
        "allocation_end_date": None,
        "allocation_is_manual": False,
    }
    new = dict(old, allocation_start_date="2026-06-19", allocation_end_date="2026-06-19")
    items = [
        {
            "item_type": "task",
            "id": uid(i + 1),
            "name": f"事项{i}",
            "before": old.copy(),
            "after": new.copy(),
        }
        for i in range(total)
    ]
    return [
        {
            "applied": False,
            "checked": True,
            "date": "2026-06-18",
            "timezone": "Asia/Shanghai",
            "auto_enabled": True,
            "event_count": total,
            "overdue_count": 0,
            "invalid_count": 0,
            "changed_task_count": total,
            "changed_habit_count": 0,
            "offset": i,
            "limit": limit,
            "total": total,
            "has_more": i + limit < total,
            "items": items[i : i + limit],
        }
        for i in range(0, max(total, 1), limit)
    ]


class ScheduleTest(CommandTest):
    def compare(self, a, b, expected=0):
        return self.command("compare_schedule.py", {"preview": a, "latest": b}, expected)

    def test_one_or_more_pages(self):
        self.assertTrue(self.compare(preview(51, 50), preview(51))["same"])
        self.assertEqual(self.compare(preview(0), preview(0))["total"], 0)
        self.assertTrue(self.compare(preview(201, 200), preview(201, 50))["same"])

    def test_item_added_after_preview(self):
        diff = self.compare(preview(1), preview(2), 1)
        self.assertEqual(diff["added"], ["task/" + uid(2)])
        self.assertFalse(diff["same"])

    def test_same_count_but_different_target(self):
        new = preview()
        new[0]["items"][0]["item_type"] = "habit"
        result = self.compare(preview(), new, 1)
        self.assertEqual(result["added"], ["habit/" + uid(1)])
        self.assertEqual(result["removed"], ["task/" + uid(1)])

    def test_hidden_state_changes(self):
        for side, field, value in [
            ("after", "allocation_end_date", "2026-06-20"),
            ("before", "allocation_is_manual", True),
            ("after", "status", "completed"),
        ]:
            latest = preview()
            latest[0]["items"][1][side][field] = value
            self.assertEqual(self.compare(preview(), latest, 1)["changed"], ["task/" + uid(2)])

    def test_summary_changes(self):
        for key, value in [("date", "2026-06-19"), ("timezone", "UTC"), ("auto_enabled", False)]:
            new = preview()
            new[0][key] = value
            self.assertEqual(self.compare(preview(), new, 1)["summary_changed"], [key])

    def test_missing_or_mixed_pages(self):
        pages = preview(51, 50)
        for partial in [[], pages[1:], pages[:1], pages[::-1], pages + pages[-1:]]:
            self.compare(pages, partial, 2)
        pages[1]["event_count"] += 1
        self.compare(pages, pages, 2)

    def test_duplicate_ids_or_missing_state(self):
        for field in ["id", "name", "before", "after"]:
            pages = preview()
            del pages[0]["items"][0][field]
            self.compare(pages, pages, 2)
        pages = preview()
        pages[0]["items"][0]["id"] = uid(2)
        self.compare(pages, pages, 2)

    def test_applied_or_malformed_is_never_a_preview(self):
        for key, value in [
            ("applied", True),
            ("applied", "false"),
            ("checked", False),
            ("has_more", 0),
            ("offset", False),
            ("limit", 201),
            ("total", 9),
        ]:
            rows = preview()
            rows[0][key] = value
            self.compare(rows, rows, 2)


if __name__ == "__main__":
    unittest.main()
