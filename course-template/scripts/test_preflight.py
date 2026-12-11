#!/usr/bin/env python3
"""Тесты входного контроля preflight.py: перед РП, не перед этапом 1."""

from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import yaml

GATE = Path(__file__).with_name("preflight.py")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_docx(path: Path, document: str = "<w:document/>") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", document)


def write_document(path: Path, text: str = "x" * 600) -> None:
    if path.suffix.lower() == ".docx":
        write_docx(path)
    elif path.suffix.lower() == ".pdf":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF-1.4\n" + text.encode("utf-8"))
    else:
        write(path, text)


class PreflightTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.materials = self.root / "materials"
        self.materials.mkdir()
        write(self.root / "course.yaml", yaml.safe_dump({
            "course": {
                "code": "МДК 01.03",
                "title": "Разработка мобильных приложений",
                "specialty": "09.02.07",
            }
        }, allow_unicode=True))
        write_docx(self.root / "templates" / "rp-pm.docx")
        self.write_normative([])

    def write_normative(self, documents: list[dict]) -> None:
        write(self.root / "syllabus" / "normative.yml", yaml.safe_dump(
            {"documents": documents}, allow_unicode=True
        ))

    def add_doc(self, doc_id: str, title: str, file: str, **extra) -> dict:
        write_document(self.root / file)
        doc = {
            "id": doc_id,
            "title": title,
            "file": file,
            "provenance": "repo",
            "checked": dt.date.today().isoformat(),
        }
        doc.update(extra)
        return doc

    def run_gate(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(GATE), "--root", str(self.root),
             "--materials-repo", str(self.materials), *args],
            text=True,
            capture_output=True,
        )

    def test_no_documents_blocks_rp_and_writes_report(self) -> None:
        result = self.run_gate("--write")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("РП не начинается", result.stdout)
        report = (self.root / "docs" / "preflight.md").read_text(encoding="utf-8")
        self.assertIn("РП **не начинается**", report)

    def test_full_set_passes(self) -> None:
        docs = [
            self.add_doc("fgos", "ФГОС 09.02.07", "syllabus/normative/fgos.txt"),
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
        ]
        self.write_normative(docs)
        result = self.run_gate("--write")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("к РП можно приступать", result.stdout)
        report = (self.root / "docs" / "preflight.md").read_text(encoding="utf-8")
        self.assertIn("К РП можно приступать", report)
        self.assertNotIn("Этап 1 можно начинать", report)

    def test_poop_is_found_by_kind_and_reported(self) -> None:
        docs = [
            self.add_doc("fgos", "ФГОС 09.02.07", "syllabus/normative/fgos.txt"),
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
            self.add_doc(
                "poop",
                "Примерная образовательная программа",
                "syllabus/normative/poop.txt",
                kind="poop",
            ),
        ]
        self.write_normative(docs)
        result = self.run_gate("--write")
        self.assertEqual(result.returncode, 0, result.stdout)
        report = (self.root / "docs" / "preflight.md").read_text(encoding="utf-8")
        self.assertIn("Примерная образовательная программа (ПООП)", report)
        self.assertIn("syllabus/normative/poop.txt", report)

    def test_missing_listed_file_blocks(self) -> None:
        docs = [
            self.add_doc("fgos", "ФГОС", "syllabus/normative/fgos.txt"),
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
        ]
        (self.root / "syllabus" / "normative" / "fgos.txt").unlink()
        self.write_normative(docs)
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("не читается", result.stdout)

    def test_internet_without_url_blocks(self) -> None:
        docs = [
            self.add_doc("fgos", "ФГОС", "syllabus/normative/fgos.txt",
                         provenance="internet"),
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
        ]
        self.write_normative(docs)
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("URL не записан", result.stdout)

    def test_missing_provenance_blocks(self) -> None:
        docs = [
            self.add_doc("fgos", "ФГОС", "syllabus/normative/fgos.txt",
                         provenance=None),
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
        ]
        self.write_normative(docs)
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("источник не помечен", result.stdout)

    def test_missing_checked_blocks(self) -> None:
        docs = [
            self.add_doc("fgos", "ФГОС", "syllabus/normative/fgos.txt",
                         checked=None),
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
        ]
        self.write_normative(docs)
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("дата сверки не указана", result.stdout)

    def test_missing_file_blocks(self) -> None:
        docs = [
            {
                "id": "fgos",
                "title": "ФГОС",
                "provenance": "repo",
                "checked": dt.date.today().isoformat(),
            },
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
        ]
        self.write_normative(docs)
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("нет file", result.stdout)

    def test_stale_date_warns(self) -> None:
        docs = [
            self.add_doc("fgos", "ФГОС", "syllabus/normative/fgos.txt",
                         checked="2020-01-01"),
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
        ]
        self.write_normative(docs)
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("дней назад", result.stdout)

    def test_materials_repo_hint(self) -> None:
        write(self.materials / "Учебные планы" / "plan.docx", "docx")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("есть планы", result.stdout)

    def test_explicit_kind_finds_document_without_keywords(self) -> None:
        docs = [
            self.add_doc("doc-1", "Документ", "syllabus/normative/secret.txt", kind="fgos"),
            self.add_doc("plan-1", "Учебный план", "syllabus/normative/plan.docx"),
        ]
        self.write_normative(docs)
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("нет документа: ФГОС", result.stdout)

    def test_broken_rp_template_blocks(self) -> None:
        (self.root / "templates" / "rp-pm.docx").write_bytes(b"not a zip")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("не читается", result.stdout)

    def test_default_materials_repo_is_sibling_college(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            course = base / "course"
            write(course / "course.yaml", yaml.safe_dump({
                "course": {"code": "МДК 01.03", "title": "Курс", "specialty": "09.02.07"}
            }, allow_unicode=True))
            write(course / "templates" / "rp-pm.docx", "docx")
            write(course / "syllabus" / "normative.yml", "documents: []\n")
            write(base / "college" / "Учебные планы" / "sibling-plan-xyz.docx", "docx")
            result = subprocess.run(
                [sys.executable, str(GATE), "--root", str(course)],
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("sibling-plan-xyz.docx", result.stdout)

    def test_materials_repo_can_come_from_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            course = base / "course"
            write(course / "course.yaml", yaml.safe_dump({
                "course": {"code": "МДК 01.03", "title": "Курс", "specialty": "09.02.07"}
            }, allow_unicode=True))
            write(course / "templates" / "rp-pm.docx", "docx")
            write(course / "syllabus" / "normative.yml", "documents: []\n")
            materials = base / "materials"
            write(materials / "Учебные планы" / "env-plan-xyz.docx", "docx")
            env = os.environ.copy()
            env["COLLEGE_REPO"] = str(materials)
            result = subprocess.run(
                [sys.executable, str(GATE), "--root", str(course)],
                text=True,
                capture_output=True,
                env=env,
            )
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("env-plan-xyz.docx", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
