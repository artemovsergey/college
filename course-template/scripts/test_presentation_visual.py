#!/usr/bin/env python3
"""Тесты сверки PDF с слайдами: пустая страница и потерянный заголовок — ошибка."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_presentation_visual as visual


class PdfTextTest(unittest.TestCase):
    def test_matching_pages_pass(self) -> None:
        slides = [{"index": 1, "title": "Первый слайд"}, {"index": 2, "title": "Второй"}]
        self.assertEqual(visual.pdf_text_problems(["Первый слайд", "Второй"], slides), [])

    def test_blank_page_fails(self) -> None:
        slides = [{"index": 1, "title": "Первый слайд"}]
        problems = visual.pdf_text_problems([""], slides)
        self.assertTrue(any("пуст" in p for p in problems))

    def test_lost_title_fails(self) -> None:
        slides = [{"index": 1, "title": "Заголовок"}]
        problems = visual.pdf_text_problems(["другой текст"], slides)
        self.assertTrue(any("заголов" in p for p in problems))

    def test_page_count_mismatch_fails(self) -> None:
        slides = [{"index": 1, "title": "Один"}, {"index": 2, "title": "Два"}]
        problems = visual.pdf_text_problems(["Один"], slides)
        self.assertTrue(any("страниц" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
