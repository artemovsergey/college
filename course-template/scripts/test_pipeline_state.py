#!/usr/bin/env python3
"""Тесты ворот pipeline.py: статус занятия считается по отчёту, а не по слову.

Проверяется главное свойство: материал нельзя назвать проверенным, если отчёт
не привязан к версии текста, написан не методистом или содержит вердикт «нет».
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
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
        (self.root / "docs" / "plan-review.md").write_text("# План\n\nПроверен.\n", encoding="utf-8")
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
            f"object_sha: {sha(PRACTICE)}\nreviewer: student-agent\n---\n\nПрошёл.\n",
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
            f"object_sha: {sha(PRACTICE + 'старое')}\nreviewer: student-agent\n---\n",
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
        self.assertIn("lecturer-agent", result.stdout)

    def test_next_without_plan_starts_at_repository(self) -> None:
        (self.repo.root / "plan.yml").unlink()
        (self.repo.root / "docs" / "plan-review.md").unlink()
        result = self.repo.run("next")
        self.assertIn("этап 0", result.stdout.lower())
        self.assertIn("course-architect-agent", result.stdout)

    def test_next_requires_plan_review(self) -> None:
        (self.repo.root / "docs" / "plan-review.md").unlink()
        result = self.repo.run("next")
        self.assertIn("этап 3", result.stdout.lower())
        self.assertIn("plan-review", result.stdout)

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
        self.assertIn("lecturer-agent", result.stdout)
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
            f"object_sha: {sha(PRACTICE)}\nreviewer: student-agent\n---\n",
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
        self.assertIn("Следующий шаг: этап 4", nxt.stdout)
        self.assertEqual(data["current"]["stage"], 4)
        self.assertEqual(data["current"]["key"], "1-l1")
        self.assertEqual(data["current"]["agent"], "lecturer-agent")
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
                "после исправлений",
                "course/chapter-01/lecture-01.md",
                sha(LESSON),
                return_to="1-l1",
            ),
        )
        data = json.loads(self.repo.run("state", "--json").stdout)
        stage3 = data["stages"][3]
        self.assertTrue(any(a["path"] == "plan.yml" and a["exists"] for a in stage3["artifacts"]))
        self.assertTrue(
            any(a["path"] == "docs/plan-review.md" and a["exists"] for a in stage3["artifacts"])
        )
        stage4 = data["stages"][4]
        self.assertEqual(stage4["report"]["path"], "docs/lecture-01-review-1.md")
        self.assertEqual(stage4["report"]["verdict"], "после исправлений")
        self.assertEqual(stage4["report"]["return_to"], "1-l1")
        stage5 = data["stages"][5]
        self.assertTrue(
            any(a["path"] == "dist/umk/umk.md" and not a["exists"] for a in stage5["artifacts"])
        )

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
