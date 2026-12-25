#!/usr/bin/env python3
"""check_docs.py 的影片網址測試：複製整個 repo 到暫存夾，加一行內容再檢查。"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from check_docs import check

ROOT = Path(__file__).resolve().parents[2]
DOC = "how-to/invite-booking-companions.md"
OK = "abcDEF123_-"  # 假編號
ROW = {"id": OK, "title": "測試影片", "date": "2026-12-25"}
LIVE = json.loads((ROOT / ".github/approved-videos.json").read_text(encoding="utf-8"))  # 文章已在用的影片
GOOD = f"https://www.youtube.com/watch?v={OK}"


class VideoLinks(unittest.TestCase):
    def run_check(self, line, rows=(ROW,), raw=None):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve() / "r"
            shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            (root / ".github/approved-videos.json").write_text(raw if raw is not None else json.dumps([*LIVE, *rows]), encoding="utf-8")
            with (root / DOC).open("a", encoding="utf-8") as f:
                f.write(f"\n{line}\n")
            return check(root)

    def test_clean_repo_passes(self):
        self.assertEqual(self.run_check(""), [])

    def test_approved_video_passes(self):
        self.assertEqual(self.run_check(f"[看影片]({GOOD})"), [])

    def test_wrong_urls_are_blocked(self):
        for u in (
            GOOD.replace("https", "http"),
            GOOD.replace("https", "HTTPS"),
            f"https://youtu.be/{OK}",
            f"https://youtube.com/watch?v={OK}",
            f"https://m.youtube.com/watch?v={OK}",
            f"https://www.youtube-nocookie.com/embed/{OK}",
            f"https://www.youtube.com/shorts/{OK}",
            f"https://www.youtube.com/@someone",
            GOOD[:-1],
            GOOD + "x",
            GOOD + "&t=10",
            GOOD + "&list=PL1",
            GOOD + "#t=10",
            GOOD + "/",
            GOOD + "，",
            f"https://www.youtube.com@evil.example/watch?v={OK}",
            f"https://evil.example/{GOOD}",
            f"https://www.youtube.com.evil.example/watch?v={OK}",
            f"https://WWW.youtube.com/watch?v={OK}",
            f"https://www.YouTube.com/watch?v={OK}",
            f"https://www.youtube.com/watch?V={OK}",
        ):
            for line in (f"[看影片]({u})", f"看 {u}"):
                with self.subTest(line=line):
                    self.assertTrue(any("不在允許清單" in b for b in self.run_check(line)))

    def test_unlisted_or_wrong_case_id_is_blocked(self):
        for vid in ("zzzzzzzzzzz", OK.swapcase()):
            with self.subTest(vid=vid):
                self.assertTrue(any("不在核可清單" in b for b in self.run_check(f"[看影片](https://www.youtube.com/watch?v={vid})")))

    def test_image_syntax_and_html_are_blocked(self):
        self.assertTrue(any("圖片語法" in b for b in self.run_check(f"![看影片]({GOOD})")))
        self.assertTrue(any("HTML" in b for b in self.run_check(f'<iframe src="{GOOD}"></iframe>')))

    def test_bad_list_is_blocked(self):
        for raw in ("", "{}x", '{"id": 1}', "[1]", json.dumps([ROW, ROW]), json.dumps([{**ROW, "id": "short"}]),
                    json.dumps([{**ROW, "date": "2026-13-01"}]), json.dumps([{**ROW, "title": " "}]), json.dumps([{**ROW, "url": "x"}])):
            with self.subTest(raw=raw):
                self.assertTrue(any("缺少清單或格式不對" in b for b in self.run_check("", raw=raw)))


if __name__ == "__main__":
    unittest.main()
