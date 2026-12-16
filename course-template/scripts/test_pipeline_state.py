#!/usr/bin/env python3
"""Тесты ворот pipeline.py: статус занятия считается по отчёту, а не по слову.

Проверяется главное свойство: материал нельзя назвать проверенным, если отчёт
не привязан к версии текста, написан не методистом или содержит вердикт «нет».
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime as dt
from pathlib import Path

PIPELINE = Path(__file__).with_name("pipeline.py")

PLAN = """\
schema: 1
hours:
  total: 4
sections:
  - number: 1
    hours: 4
    lessons:
      - id: 1-l1
        number: 1
        kind: lecture
        hours: 2
        title: Лекция о памяти
        file: course/chapter-01/lecture-01.md
      - id: 1-p1
        number: 2
        kind: practice
        hours: 2
        title: Практика о памяти
        file: course/chapter-01/practice-01.md
        prerequisites: [1-l1]
"""

LESSON = "# Лекция\n\nУчебный текст про память и типы.\n"
PRACTICE = "# Практика\n\nШаги практики.\n"


def sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def report(
    verdict: str,
    object_path: str,
    object_sha: str,
    reviewer: str = "methodist-agent",
    return_to: str = "",
) -> str:
    tail = f"return_to: {return_to}\n" if return_to else ""
    return (
        "---\n"
        f"object: {object_path}\n"
        f"verdict: {verdict}\n"
        "rubric: material-lecture@1\n"
        f"object_sha: {object_sha}\n"
        "reviewed_at: 2026-12-01\n"
        f"reviewer: {reviewer}\n"
        f"{tail}"
        "---\n\nРубрика: material-lecture@1\n"
    )


class Repo:
    """Минимальный репозиторий курса во временном каталоге."""

    def __init__(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "course" / "chapter-01").mkdir(parents=True)
        (self.root / "docs").mkdir()
        (self.root / "plan.yml").write_text(PLAN, encoding="utf-8")
        (self.root / "docs" / "reviews" / "plan").mkdir(parents=True)
        (self.root / "docs/reviews/plan/review.md").write_text(
            report("да", "plan.yml", sha(PLAN)), encoding="utf-8"
        )
        (self.root / "docs/approvals.yml").write_text(
            "schema: 1\napprovals:\n  plan:\n"
            "    approved_by: \"Тестовый преподаватель\"\n"
            "    approved_at: \"2026-12-01\"\n"
            f"    object_sha: {sha(PLAN)}\n",
            encoding="utf-8",
        )
        (self.root / "course/chapter-01/lecture-01.md").write_text(LESSON, encoding="utf-8")
        (self.root / "course/chapter-01/practice-01.md").write_text(PRACTICE, encoding="utf-8")

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(PIPELINE), *args],
            cwd=self.root,
            text=True,
            capture_output=True,
        )

    def states(self) -> dict[str, str]:
        result = self.run("status", "--json")
        rows = json.loads(result.stdout)
        return {row["id"]: row["state"] for row in rows}

    def cleanup(self) -> None:
        self.tmp.cleanup()


class PipelineStateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)

    def test_without_review_is_draft(self) -> None:
        self.assertEqual(self.repo.states()["1-l1"], "draft")

    def test_methodist_report_with_matching_sha_is_reviewed(self) -> None:
        self.repo.write(
            "docs/lecture-01-review.md",
            report("да", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        self.assertEqual(self.repo.states()["1-l1"], "reviewed")

    def test_changed_material_makes_report_stale(self) -> None:
        self.repo.write(
            "docs/lecture-01-review.md",
            report("да", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        self.repo.write("course/chapter-01/lecture-01.md", LESSON + "\nНовый абзац.\n")
        self.assertEqual(self.repo.states()["1-l1"], "stale")

    def test_negative_verdict_is_rejected(self) -> None:
        self.repo.write(
            "docs/lecture-01-review.md",
            report("нет", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        self.assertEqual(self.repo.states()["1-l1"], "rejected")

    def test_executor_report_is_not_reviewed(self) -> None:
        self.repo.write(
            "docs/lecture-01-review.md",
            report("после исправлений", "course/chapter-01/lecture-01.md", sha(LESSON), "orchestrator"),
        )
        self.assertEqual(self.repo.states()["1-l1"], "unverified")

    def test_legacy_report_without_frontmatter_is_unverified(self) -> None:
        self.repo.write(
            "docs/lecture-01-review.md",
            "# Проверка\n\n**Можно ли отдавать преподавателю:** да\n",
        )
        self.assertEqual(self.repo.states()["1-l1"], "unverified")

    def test_practice_waits_for_student_run(self) -> None:
        self.repo.write(
            "docs/practice-01-review.md",
            report("да", "course/chapter-01/practice-01.md", sha(PRACTICE)),
        )
        self.assertEqual(self.repo.states()["1-p1"], "awaiting-student")

    def test_practice_with_student_run_is_reviewed(self) -> None:
        self.repo.write(
            "docs/practice-01-review.md",
            report("да", "course/chapter-01/practice-01.md", sha(PRACTICE)),
        )
        self.repo.write(
            "docs/student-run-1-p1.md",
            "---\nobject: course/chapter-01/practice-01.md\nverdict: да\n"
            f"object_sha: {sha(PRACTICE)}\nreviewer: methodist-agent\n---\n\nПрошёл.\n",
        )
        self.assertEqual(self.repo.states()["1-p1"], "reviewed")

    def test_student_run_on_other_version_does_not_count(self) -> None:
        self.repo.write(
            "docs/practice-01-review.md",
            report("да", "course/chapter-01/practice-01.md", sha(PRACTICE)),
        )
        self.repo.write(
            "docs/student-run-1-p1.md",
            "---\nobject: course/chapter-01/practice-01.md\nverdict: да\n"
            f"object_sha: {sha(PRACTICE + 'старое')}\nreviewer: methodist-agent\n---\n",
        )
        self.assertEqual(self.repo.states()["1-p1"], "awaiting-student")

    def test_student_run_from_wrong_reviewer_does_not_count(self) -> None:
        self.repo.write(
            "docs/practice-01-review.md",
            report("да", "course/chapter-01/practice-01.md", sha(PRACTICE)),
        )
        self.repo.write(
            "docs/student-run-1-p1.md",
            "---\nobject: course/chapter-01/practice-01.md\nverdict: да\n"
            f"object_sha: {sha(PRACTICE)}\nreviewer: student-agent\n---\n",
        )
        self.assertEqual(self.repo.states()["1-p1"], "awaiting-student")

    def test_student_run_without_sha_does_not_count(self) -> None:
        self.repo.write(
            "docs/practice-01-review.md",
            report("да", "course/chapter-01/practice-01.md", sha(PRACTICE)),
        )
        self.repo.write(
            "docs/student-run-1-p1.md",
            "---\nobject: course/chapter-01/practice-01.md\nverdict: да\n"
            "reviewer: methodist-agent\n---\n",
        )
        self.assertEqual(self.repo.states()["1-p1"], "awaiting-student")

    def test_rework_counter_counts_rechecks(self) -> None:
        self.repo.write(
            "docs/lecture-01-review.md",
            report("после исправлений", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        self.repo.write(
            "docs/lecture-01-recheck-1.md",
            report("да", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        result = self.repo.run("status", "--json")
        rows = {row["id"]: row for row in json.loads(result.stdout)}
        self.assertEqual(rows["1-l1"]["rework"], 1)

    def test_audit_strict_fails_and_soft_passes(self) -> None:
        self.repo.write(
            "docs/lecture-01-review.md",
            report("да", "course/chapter-01/lecture-01.md", sha(LESSON), "orchestrator"),
        )
        strict = self.repo.run("audit")
        self.assertEqual(strict.returncode, 1)
        soft = self.repo.run("audit", "--no-strict")
        self.assertEqual(soft.returncode, 0)

    def test_next_points_to_unfinished_lesson(self) -> None:
        result = self.repo.run("next")
        self.assertIn("1-l1", result.stdout)
        self.assertIn("content-agent", result.stdout)

    def test_next_without_plan_starts_at_repository(self) -> None:
        (self.repo.root / "plan.yml").unlink()
        (self.repo.root / "docs" / "reviews" / "plan" / "review.md").unlink()
        result = self.repo.run("next")
        self.assertIn("этап 1", result.stdout.lower())
        self.assertIn("course-architect-agent", result.stdout)

    def test_next_requires_plan_review(self) -> None:
        (self.repo.root / "docs" / "reviews" / "plan" / "review.md").unlink()
        result = self.repo.run("next")
        self.assertIn("этап 4", result.stdout.lower())
        self.assertIn("reviews/plan", result.stdout)

    def test_return_to_is_visible_in_status(self) -> None:
        self.repo.write(
            "docs/lecture-01-review.md",
            report(
                "нет",
                "course/chapter-01/lecture-01.md",
                sha(LESSON),
                return_to="1-l1",
            ),
        )
        result = self.repo.run("status")
        self.assertIn("возврат: 1-l1", result.stdout)

    def test_sha_command_prints_fingerprint(self) -> None:
        result = self.repo.run("sha", "course/chapter-01/lecture-01.md")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), sha(LESSON))

    def test_run_without_yes_does_not_start_agent(self) -> None:
        result = self.repo.run("run", "--agent-cmd", "/bin/false")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("--yes", result.stdout)

    def test_run_dry_run_shows_agent(self) -> None:
        result = self.repo.run("run", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("content-agent", result.stdout)
        self.assertIn("--yes", result.stdout)

    def test_run_blocks_after_three_failed_attempts(self) -> None:
        result = self.repo.run("run", "--yes", "--agent-cmd", "/bin/true")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("Пайплайн остановлен", result.stdout)
        blocked = self.repo.root / "docs" / "pipeline-blocked.md"
        self.assertTrue(blocked.exists())
        attempts = [
            line
            for line in blocked.read_text(encoding="utf-8").splitlines()
            if line.startswith("- Попыток:")
        ]
        self.assertEqual(attempts, ["- Попыток: 3"])

    def test_audit_passes_when_everything_reviewed(self) -> None:
        self.repo.write(
            "docs/lecture-01-review.md",
            report("да", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        self.repo.write(
            "docs/practice-01-review.md",
            report("да", "course/chapter-01/practice-01.md", sha(PRACTICE)),
        )
        self.repo.write(
            "docs/student-run-1-p1.md",
            "---\nobject: course/chapter-01/practice-01.md\nverdict: да\n"
            f"object_sha: {sha(PRACTICE)}\nreviewer: methodist-agent\n---\n",
        )
        result = self.repo.run("audit")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_state_json_without_plan_is_valid(self) -> None:
        repo = Repo()
        self.addCleanup(repo.cleanup)
        (repo.root / "plan.yml").unlink()
        result = repo.run("state", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["schema"], 1)
        self.assertEqual(data["stages_total"], 7)
        self.assertEqual(data["stages_done"], 0)
        self.assertEqual(data["current"]["stage"], 0)
        self.assertEqual(data["current"]["key"], "repo")
        self.assertEqual([stage["stage"] for stage in data["stages"]], list(range(7)))

    def test_state_matches_next_target(self) -> None:
        nxt = self.repo.run("next")
        data = json.loads(self.repo.run("state", "--json").stdout)
        self.assertIn("Следующий шаг: этап 5", nxt.stdout)
        self.assertEqual(data["current"]["stage"], 4)
        self.assertEqual(data["current"]["key"], "1-l1")
        self.assertEqual(data["current"]["agent"], "content-agent")
        self.assertEqual(data["current"]["skill"], "write-deep-lecture")

    def test_state_lessons_and_stage_statuses(self) -> None:
        (self.repo.root / "course" / "chapter-01" / "practice-01.md").unlink()
        data = json.loads(self.repo.run("state", "--json").stdout)
        self.assertEqual(data["stages"][3]["status"], "done")
        self.assertEqual(data["stages"][4]["status"], "current")
        self.assertEqual(data["stages"][5]["status"], "pending")
        self.assertEqual(data["lessons_summary"]["total"], 2)
        self.assertEqual(data["lessons_summary"]["by_state"]["draft"], 1)
        self.assertEqual(data["lessons_summary"]["by_state"]["planned"], 1)
        self.assertEqual(len(data["stages"][4]["lessons"]), 2)
        self.assertEqual(data["stages"][4]["lessons"][0]["file"], "course/chapter-01/lecture-01.md")

    def test_state_artifacts_report_and_rework(self) -> None:
        self.repo.write(
            "docs/lecture-01-review-1.md",
            report(
                "нет",
                "course/chapter-01/lecture-01.md",
                sha(LESSON),
                return_to="1-l1",
            ),
        )
        data = json.loads(self.repo.run("state", "--json").stdout)
        stage3 = data["stages"][3]
        self.assertTrue(any(a["path"] == "plan.yml" and a["exists"] for a in stage3["artifacts"]))
        self.assertEqual("docs/reviews/plan/review.md", stage3["report"]["path"])
        stage4 = data["stages"][4]
        self.assertEqual(stage4["report"]["path"], "docs/lecture-01-review-1.md")
        self.assertEqual(stage4["report"]["verdict"], "нет")
        self.assertEqual(stage4["report"]["return_to"], "1-l1")
        stage5 = data["stages"][5]
        self.assertTrue(
            any(a["path"] == "dist/umk/umk.md" and not a["exists"] for a in stage5["artifacts"])
        )

    def test_state_stage4_report_is_none_for_other_lesson(self) -> None:
        self.repo.write(
            "docs/practice-01-review-1.md",
            report(
                "да",
                "course/chapter-01/practice-01.md",
                sha(PRACTICE),
                return_to="1-p1",
            ),
        )
        data = json.loads(self.repo.run("state", "--json").stdout)
        self.assertIsNone(data["stages"][4]["report"])

    def test_state_is_read_only(self) -> None:
        def snapshot() -> list[str]:
            return sorted(str(path.relative_to(self.repo.root)) for path in self.repo.root.rglob("*"))

        before = snapshot()
        result = self.repo.run("state", "--json")
        after = snapshot()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, after)

    def test_state_tolerates_broken_course_yaml(self) -> None:
        self.repo.write("course.yaml", "code: [unclosed\n")
        result = self.repo.run("state", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["course"]["code"], "")
        self.assertEqual(data["course"]["slug"], self.repo.root.name)

    def test_state_shows_live_run(self) -> None:
        self.repo.write(
            "docs/pipeline-run.json",
            json.dumps(
                {
                    "schema": 1,
                    "pid": os.getpid(),
                    "started_at": "2026-12-08T10:00:00",
                    "updated_at": dt.now().isoformat(timespec="seconds"),
                    "stage": 4,
                    "key": "1-l1",
                    "attempt": 2,
                    "max_attempts": 3,
                    "phase": "agent",
                    "agent": "content-agent",
                    "skill": "write-deep-lecture",
                }
            ),
        )
        data = json.loads(self.repo.run("state", "--json").stdout)
        self.assertTrue(data["run"]["active"])
        self.assertFalse(data["run"]["stale"])
        self.assertEqual(data["run"]["phase"], "agent")
        self.assertEqual(data["stages"][4]["status"], "running")

    def test_state_stale_run_after_dead_pid(self) -> None:
        process = subprocess.Popen([sys.executable, "-c", "pass"])
        process.wait()
        self.repo.write(
            "docs/pipeline-run.json",
            json.dumps(
                {
                    "schema": 1,
                    "pid": process.pid,
                    "started_at": "2026-12-08T10:00:00",
                    "updated_at": "2026-12-08T10:00:01",
                    "stage": 4,
                    "key": "1-l1",
                    "attempt": 1,
                    "max_attempts": 3,
                    "phase": "gates",
                }
            ),
        )
        data = json.loads(self.repo.run("state", "--json").stdout)
        self.assertFalse(data["run"]["active"])
        self.assertTrue(data["run"]["stale"])

    def test_state_history_from_journal(self) -> None:
        records = [
            {
                "at": "2026-12-08T10:00:00",
                "event": "agent",
                "target": "1-l1",
                "stage": 4,
                "attempt": 1,
                "agent": "content-agent",
                "skill": "write-deep-lecture",
                "code": 0,
                "duration_s": 12.5,
            },
            {
                "at": "2026-12-08T10:00:13",
                "event": "gate",
                "target": "1-l1",
                "stage": 4,
                "attempt": 1,
                "command": "python3 scripts/check_materials.py .",
                "code": 1,
                "duration_s": 2.0,
            },
            {
                "at": "2026-12-08T10:00:15",
                "event": "gates",
                "target": "1-l1",
                "stage": 4,
                "attempt": 1,
                "ok": False,
            },
            {
                "at": "2026-12-08T10:00:15",
                "event": "result",
                "target": "1-l1",
                "stage": 4,
                "attempt": 1,
                "ok": False,
                "reason": "ворота этапа не пройдены",
                "return_to": "1-l1",
            },
        ]
        self.repo.write(
            "docs/pipeline-runs.jsonl",
            "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
        )
        data = json.loads(self.repo.run("state", "--json").stdout)
        attempt = data["history"]["attempts"][0]
        self.assertEqual(attempt["stage"], 4)
        self.assertEqual(attempt["attempt"], 1)
        self.assertEqual(attempt["agent"], "content-agent")
        self.assertEqual(attempt["gates"][0]["code"], 1)
        self.assertFalse(attempt["gates_ok"])
        self.assertEqual(attempt["return_to"], "1-l1")

    def test_blocked_active_until_successful_result(self) -> None:
        self.repo.write(
            "docs/pipeline-blocked.md",
            "## 2026-12-08 10:00 — 1-l1\n\n- Этап: 4\n"
            "- Артефакт: `course/chapter-01/lecture-01.md`\n"
            "- Попыток: 3\n- Причина: ворота не пройдены\n",
        )
        self.repo.write(
            "docs/pipeline-runs.jsonl",
            json.dumps(
                {
                    "at": "2026-12-08T10:00:00",
                    "event": "blocked",
                    "target": "1-l1",
                    "stage": 4,
                    "attempts": 3,
                    "reason": "ворота не пройдены",
                    "return_to": "1-l1",
                }
            )
            + "\n",
        )
        data = json.loads(self.repo.run("state", "--json").stdout)
        self.assertTrue(data["blocked"]["active"])
        self.assertEqual(data["blocked"]["stage"], 4)
        self.assertEqual(data["stages"][4]["status"], "blocked")

        with open(self.repo.root / "docs/pipeline-runs.jsonl", "a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "at": "2026-12-08T11:00:00",
                        "event": "result",
                        "target": "1-l1",
                        "stage": 4,
                        "attempt": 1,
                        "ok": True,
                        "reason": "",
                    }
                )
                + "\n"
            )
        data = json.loads(self.repo.run("state", "--json").stdout)
        self.assertFalse(data["blocked"]["active"])

    def test_state_reads_only_journal_tail(self) -> None:
        noise = "\n".join(json.dumps({"event": "noise", "pad": "x" * 200}) for _ in range(2000))
        last = json.dumps(
            {
                "at": "2026-12-08T10:00:00",
                "event": "agent",
                "target": "1-l1",
                "stage": 4,
                "attempt": 1,
                "agent": "content-agent",
                "code": 0,
                "duration_s": 1.0,
            }
        )
        self.repo.write("docs/pipeline-runs.jsonl", noise + "\n" + last + "\n")
        data = json.loads(self.repo.run("state", "--json").stdout)
        self.assertEqual(len(data["history"]["attempts"]), 1)
        self.assertEqual(data["history"]["attempts"][0]["target"], "1-l1")

    def test_run_refuses_when_live_run_exists(self) -> None:
        self.repo.write(
            "docs/pipeline-run.json",
            json.dumps(
                {
                    "schema": 1,
                    "pid": os.getpid(),
                    "started_at": "2026-12-08T10:00:00",
                    "updated_at": dt.now().isoformat(timespec="seconds"),
                    "stage": 4,
                    "key": "1-l1",
                    "attempt": 1,
                    "max_attempts": 3,
                    "phase": "agent",
                }
            ),
        )
        result = self.repo.run("run", "--yes")
        self.assertEqual(result.returncode, 2)
        self.assertIn("уже идёт", result.stdout + result.stderr)


class PresentationBuiltTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        spec = importlib.util.spec_from_file_location("pipeline_under_test", PIPELINE)
        self.pipeline = importlib.util.module_from_spec(spec)
        sys.modules["pipeline_under_test"] = self.pipeline
        spec.loader.exec_module(self.pipeline)
        self.pipeline.ROOT = self.root

    def test_stage_keys_has_materials(self) -> None:
        self.assertEqual("materials", self.pipeline.STAGE_KEYS[4])

    def test_target_for_stage_materials(self) -> None:
        target = self.pipeline.target_for_stage(4)
        self.assertEqual(4, target.stage)

    def test_board_is_enough(self) -> None:
        built = self.root / "presentations" / "built" / "1-l1"
        built.mkdir(parents=True)
        (built / "board.excalidraw").write_text("{}", encoding="utf-8")
        self.assertTrue(self.pipeline.presentation_built_ok("1-l1"))

    def test_legacy_html_pdf_without_board_fails(self) -> None:
        built = self.root / "presentations" / "built" / "1-l1"
        built.mkdir(parents=True)
        (built / "index.html").write_text("<html></html>", encoding="utf-8")
        (built / "course.pdf").write_bytes(b"%PDF-" + b"x" * 20000)
        self.assertFalse(self.pipeline.presentation_built_ok("1-l1"))


class ReportIdentityTest(unittest.TestCase):
    """Отчёт привязан к id занятия, а не к имени файла или времени копирования."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pipeline = self.load_module(PIPELINE, "pipeline_identity")
        self.pipeline.ROOT = self.root
        self.write("course/chapter-01/lecture-01.md", LESSON)
        self.write("course/chapter-01/practice-01.md", PRACTICE)

    def load_module(self, path: Path, name: str):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_report_directory_is_scoped_by_lesson_id(self) -> None:
        self.write(
            "docs/reviews/1-l1/review.md",
            report("да", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        self.write(
            "docs/reviews/2-l1/review.md",
            report("да", "course/chapter-02/lecture-01.md", sha(LESSON)),
        )
        reports = self.pipeline.find_reports("lecture-01", "1-l1")
        self.assertEqual(["review.md"], [p.name for p in reports])
        state, _ = self.pipeline.lesson_state(
            "1-l1", "course/chapter-01/lecture-01.md", "lecture", False, True, ""
        )
        self.assertEqual("reviewed", state)

    def test_legacy_report_survives_when_new_directory_is_absent(self) -> None:
        self.write(
            "docs/lecture-01-review.md",
            report("да", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        reports = self.pipeline.find_reports("lecture-01", "1-l1")
        self.assertEqual(["lecture-01-review.md"], [p.name for p in reports])

    def test_latest_report_is_chosen_by_recheck_number_not_mtime(self) -> None:
        self.write(
            "docs/lecture-01-review.md",
            report("да", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        self.write(
            "docs/lecture-01-recheck-1.md",
            report("нет", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        for rel in ("docs/lecture-01-review.md", "docs/lecture-01-recheck-1.md"):
            os.utime(self.root / rel, (1_700_000_000, 1_700_000_000))
        reports = self.pipeline.find_reports("lecture-01")
        self.assertEqual("lecture-01-recheck-1.md", reports[-1].name)
        state, _ = self.pipeline.lesson_state(
            "1-l1", "course/chapter-01/lecture-01.md", "lecture", False, True, ""
        )
        self.assertEqual("rejected", state)

    def test_reviewer_substring_does_not_count(self) -> None:
        self.write(
            "docs/practice-01-review.md",
            report(
                "да",
                "course/chapter-01/practice-01.md",
                sha(PRACTICE),
                reviewer="не methodist",
            ),
        )
        state, _ = self.pipeline.lesson_state(
            "1-p1",
            "course/chapter-01/practice-01.md",
            "practice",
            False,
            True,
            "",
        )
        self.assertEqual("unverified", state)

    def test_after_fixes_verdict_requires_rework(self) -> None:
        self.write(
            "docs/reviews/1-l1/review.md",
            report("после исправлений", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        state, reason = self.pipeline.lesson_state(
            "1-l1", "course/chapter-01/lecture-01.md", "lecture", False, True, ""
        )
        self.assertEqual("unverified", state)
        self.assertIn("исправ", reason)

    def test_student_run_id_is_exact(self) -> None:
        self.write(
            "docs/practice-01-review.md",
            report("да", "course/chapter-01/practice-01.md", sha(PRACTICE)),
        )
        for name in ("student-run-11-p1.md", "student-run-1-p10.md"):
            self.write(
                f"docs/{name}",
                "---\nobject: course/chapter-01/practice-01.md\nverdict: да\n"
                f"object_sha: {sha(PRACTICE)}\nreviewer: methodist-agent\n---\n",
            )
        self.assertEqual([], self.pipeline.student_reports("1-p1"))
        state, _ = self.pipeline.lesson_state(
            "1-p1", "course/chapter-01/practice-01.md", "practice", False, True, ""
        )
        self.assertEqual("awaiting-student", state)

    def test_umk_id_is_exact(self) -> None:
        self.write(
            "docs/lecture-01-review.md",
            report("да", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        state, _ = self.pipeline.lesson_state(
            "1-l1", "course/chapter-01/lecture-01.md", "lecture", False, True, "11-l1"
        )
        self.assertEqual("reviewed", state)

    def test_next_report_path_does_not_overwrite_gap(self) -> None:
        self.write(
            "docs/lecture-01-review.md",
            report("да", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        self.write(
            "docs/lecture-01-recheck-2.md",
            report("нет", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        self.assertEqual(
            "docs/lecture-01-recheck-3.md",
            self.pipeline.next_report_path("lecture-01"),
        )

    def test_new_report_path_uses_id_directory(self) -> None:
        self.write(
            "docs/reviews/1-l1/recheck-1.md",
            report("нет", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        self.assertEqual(
            "docs/reviews/1-l1/recheck-2.md",
            self.pipeline.next_report_path("lecture-01", "1-l1"),
        )

    def test_rp_review_is_methodist_report_not_author_notes(self) -> None:
        self.write("syllabus/rp.md", "# РП\n")
        self.write("syllabus/rp.yml", "schema: 1\n")
        self.write("docs/rp-review.md", "# Заметки автора\n")
        self.assertFalse(self.pipeline.stage1_ready()[0])
        self.write(
            "docs/reviews/rp/review.md",
            report("да", "syllabus/rp.md", sha("# РП\n")),
        )
        self.assertTrue(self.pipeline.stage1_ready()[0])

    def test_plan_requires_methodist_report(self) -> None:
        self.write("plan.yml", PLAN)
        self.write("docs/plan-review.md", "# Заметки автора\n")
        self.assertFalse(self.pipeline.stage3_ready()[0])
        self.write(
            "docs/reviews/plan/review.md",
            report("да", "plan.yml", sha(PLAN)),
        )
        self.assertTrue(self.pipeline.stage3_ready()[0])

    def test_plan_requires_teacher_approval(self) -> None:
        self.write("plan.yml", PLAN)
        self.write(
            "docs/reviews/plan/review.md",
            report("да", "plan.yml", sha(PLAN)),
        )
        self.assertFalse(self.pipeline.stage_done(3))
        target = self.pipeline.locate_target()
        self.assertIsNotNone(target)
        self.assertEqual(3, target.stage)
        self.assertTrue(target.awaiting_approval)
        self.assertEqual("plan", target.approval_key)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, self.pipeline.approve_command("plan", "Иванов И.И."))
        self.assertTrue(self.pipeline.stage_done(3))

    def test_approval_is_stale_after_plan_changes(self) -> None:
        self.write("plan.yml", PLAN)
        self.write("docs/reviews/plan/review.md", report("да", "plan.yml", sha(PLAN)))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, self.pipeline.approve_command("plan", "Иванов И.И."))
        changed = PLAN + "\n# изменение\n"
        self.write("plan.yml", changed)
        self.write("docs/reviews/plan/review.md", report("да", "plan.yml", sha(changed)))
        self.assertTrue(self.pipeline.stage3_ready()[0])
        self.assertFalse(self.pipeline.stage_done(3))
        ok, reason = self.pipeline.approval_ready("plan")
        self.assertFalse(ok)
        self.assertIn("устарело", reason)

    def test_approve_requires_methodist_report(self) -> None:
        self.write("plan.yml", PLAN)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(1, self.pipeline.approve_command("plan", "Иванов И.И."))
        self.assertFalse((self.root / "docs/approvals.yml").exists())

    def test_approve_cli_writes_approval_with_current_sha(self) -> None:
        self.write("plan.yml", PLAN)
        self.write("docs/reviews/plan/review.md", report("да", "plan.yml", sha(PLAN)))
        missing = subprocess.run(
            [sys.executable, str(PIPELINE), "approve", "plan"],
            cwd=self.root, text=True, capture_output=True,
        )
        self.assertEqual(2, missing.returncode)
        result = subprocess.run(
            [sys.executable, str(PIPELINE), "approve", "plan", "--by", "Иванов И.И."],
            cwd=self.root, text=True, capture_output=True,
        )
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        text = (self.root / "docs/approvals.yml").read_text(encoding="utf-8")
        self.assertIn("plan:", text)
        self.assertIn("Иванов И.И.", text)
        self.assertIn(sha(PLAN), text)

    def test_thematic_plan_target_before_rp(self) -> None:
        target = self.pipeline.target_for_stage(1)
        self.assertEqual("thematic-plan", target.key)
        self.assertEqual("План курса", target.title)
        self.assertEqual("draft-course-plan", target.skill)
        self.assertEqual("syllabus/thematic-plan.md", target.object)
        self.assertEqual("thematic-plan", target.approval_key)
        self.assertIn("python3 scripts/check_thematic_plan.py", target.gates)
        self.assertLess(
            self.pipeline.target_rank("thematic-plan"),
            self.pipeline.target_rank("rp"),
        )

    def test_thematic_plan_not_required_when_rp_started(self) -> None:
        self.write("syllabus/rp.md", "# РП\n")
        self.write("syllabus/rp.yml", "schema: 1\n")
        self.assertFalse(self.pipeline.thematic_plan_required())
        self.assertEqual("rp", self.pipeline.target_for_stage(1).key)

    def test_thematic_plan_required_when_file_exists(self) -> None:
        self.write("syllabus/rp.md", "# РП\n")
        self.write("syllabus/rp.yml", "schema: 1\n")
        self.write("syllabus/thematic-plan.yml", "schema: 1\nsections: []\n")
        self.assertTrue(self.pipeline.thematic_plan_required())
        self.assertEqual("thematic-plan", self.pipeline.target_for_stage(1).key)

    def test_approve_thematic_plan_writes_approval(self) -> None:
        self.write("syllabus/thematic-plan.yml", "schema: 1\nsections: []\n")
        self.write("syllabus/thematic-plan.md", "# План курса\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                0, self.pipeline.approve_command("thematic-plan", "Иванов И.И.")
            )
        ok, _ = self.pipeline.approval_ready("thematic-plan")
        self.assertTrue(ok)
        text = (self.root / "docs/approvals.yml").read_text(encoding="utf-8")
        self.assertIn("thematic-plan:", text)

    def test_thematic_plan_approval_is_stale_after_change(self) -> None:
        self.write("syllabus/thematic-plan.yml", "schema: 1\nsections: []\n")
        self.write("syllabus/thematic-plan.md", "# План курса\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                0, self.pipeline.approve_command("thematic-plan", "Иванов И.И.")
            )
        self.write("syllabus/thematic-plan.yml", "schema: 1\nsections:\n  - number: 1\n")
        ok, reason = self.pipeline.approval_ready("thematic-plan")
        self.assertFalse(ok)
        self.assertIn("устарело", reason)

    def test_approve_rp_requires_thematic_plan_approval(self) -> None:
        self.write("syllabus/rp.md", "# РП\n")
        self.write("syllabus/rp.yml", "schema: 1\n")
        self.write("syllabus/thematic-plan.yml", "schema: 1\nsections: []\n")
        original = self.pipeline.stage1_ready
        self.pipeline.stage1_ready = lambda: (True, "")
        self.addCleanup(setattr, self.pipeline, "stage1_ready", original)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(1, self.pipeline.approve_command("rp", "Иванов И.И."))
        self.assertIn("thematic-plan", out.getvalue())

    def test_umk_requires_methodist_report(self) -> None:
        self.write("dist/umk/umk.md", "# УМК\n")
        self.assertFalse(self.pipeline.stage5_ready()[0])
        self.write(
            "docs/reviews/umk/review.md",
            report("да", "dist/umk/umk.md", sha("# УМК\n")),
        )
        self.assertTrue(self.pipeline.stage5_ready()[0])

    def test_stage_targets_have_report_keys(self) -> None:
        expected = {1: "thematic-plan", 2: "ktp", 3: "plan", 5: "umk"}
        for stage, key in expected.items():
            target = self.pipeline.target_for_stage(stage)
            self.assertEqual(key, getattr(target, "report_key", ""))
        self.write("syllabus/thematic-plan.yml", "schema: 1\nsections: []\n")
        self.write("syllabus/thematic-plan.md", "# План курса\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                0, self.pipeline.approve_command("thematic-plan", "Иванов И.И.")
            )
        self.assertEqual("rp", self.pipeline.target_for_stage(1).report_key)

    def test_publication_requires_strict_audit(self) -> None:
        target = self.pipeline.target_for_stage(6)
        self.assertIn("python3 scripts/pipeline.py audit", target.gates)

    def test_refresh_plan_rebuilds_stale_plan(self) -> None:
        self.write("course.yaml", """course:
  code: "МДК 01.03"
  title: "Курс"
  specialty: "09.02.07"
  group: "ИБ-243"
  year: "2026/2027"
  teacher: "Иванов И.И."
hours:
  total: 2
  theory: 2
  practice: 0
""")
        self.write("syllabus/ktp.yml", """schema: 1
scope:
  mdk: "МДК 01.03"
  semester: 5
  mdk_total: 2
  semester_total: 2
hours:
  total: 2
  theory: 2
  practice: 0
  selfstudy: 0
sections:
  - number: 1
    title: "Основы"
    hours: 2
    lessons:
      - number: 1
        id: "1-l1"
        topic: "Введение"
        hours: 2
        kind: lecture
        file: "course/chapter-01/lecture-01.md"
        outcomes: []
""")
        self.write("syllabus/outcomes.yml", "schema: 1\noutcomes: []\n")
        self.write("plan.yml", "stale: true\n")
        ok, reason = self.pipeline.refresh_plan()
        self.assertTrue(ok, reason)
        self.assertIn("1-l1", (self.root / "plan.yml").read_text(encoding="utf-8"))

    def test_repo_ready_uses_check_repo_gate(self) -> None:
        self.write("course.yaml", """course:
  code: "МДК 01.03"
  title: "Курс"
  specialty: "09.02.07"
  module: "ПМ.01"
  repo_slug: "mdk0103"
hours:
  total: 4
  theory: 2
  practice: 2
""")
        self.write("syllabus/normative.yml", "documents:\n  - id: fgos\n    file: syllabus/normative/fgos.txt\n")
        self.write("syllabus/normative/fgos.txt", "ФГОС")
        self.write("templates/rp-pm.docx", "docx")
        # Старые проверки repo_ready проходят, но check_repo.py требует структуру.
        self.assertFalse(self.pipeline.repo_ready()[0])

    def test_site_uses_rejected_status(self) -> None:
        self.write(
            "docs/lecture-01-review.md",
            report("нет", "course/chapter-01/lecture-01.md", sha(LESSON)),
        )
        site = self.load_module(Path(__file__).with_name("build_site.py"), "build_site_identity")
        site.ROOT = self.root
        self.assertEqual(
            "rejected",
            site.lesson_state("1-l1", "course/chapter-01/lecture-01.md", "lecture", False),
        )

    def test_site_uses_stale_status(self) -> None:
        self.write(
            "docs/lecture-01-review.md",
            report("да", "course/chapter-01/lecture-01.md", sha(LESSON + "старое")),
        )
        site = self.load_module(Path(__file__).with_name("build_site.py"), "build_site_stale")
        site.ROOT = self.root
        self.assertEqual(
            "stale",
            site.lesson_state("1-l1", "course/chapter-01/lecture-01.md", "lecture", False),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
