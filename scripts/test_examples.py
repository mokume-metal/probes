"""Atlas/scripts/examples.py の、例を組む口を確かめる (swift は要らない)。

    python3 -m unittest discover -s scripts -p 'test_*.py'
"""

import contextlib
import io
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "Atlas" / "scripts"))
import examples  # noqa: E402


def example(name, kind=None):
    category, group, title = name.split("/")
    return name, kind or title + "Sketch", examples.EXAMPLES / category / examples.squeeze(group) / title


FOUND = [example("Basics/Arrays/Array"), example("Basics/Input/Clock"),
         example("Topics/Cellular Automata/GameOfLife"), example("Topics/Cellular Automata/Wolfram")]


class RejectClashes(unittest.TestCase):
    def test_the_real_examples_can_share_a_room(self):
        examples.reject_clashes(examples.collect())

    def test_same_product_in_another_group(self):
        with self.assertRaisesRegex(SystemExit, "Basics/Input/Clock と Topics/Time/Clock"):
            examples.reject_clashes(FOUND + [example("Topics/Time/Clock", "Other")])

    def test_names_that_differ_only_in_case(self):
        with self.assertRaisesRegex(SystemExit, "例の名前が重なる"):
            examples.reject_clashes(FOUND + [example("Topics/Time/clock", "Other")])

    def test_same_module(self):
        with self.assertRaisesRegex(SystemExit, "型の名前が重なる"):
            examples.reject_clashes(FOUND + [example("Topics/Time/Watch", "ClockSketch")])


class Select(unittest.TestCase):
    def names(self, *wanted):
        return [item[0] for item in examples.select(FOUND, list(wanted))]

    def test_everything_by_default(self):
        self.assertEqual(len(self.names()), 4)

    def test_ledger_name_and_path_spelling(self):
        self.assertEqual(self.names("Topics/Cellular Automata"), self.names("Topics/CellularAutomata/"))
        self.assertEqual(len(self.names("Topics/CellularAutomata")), 2)

    def test_does_not_match_the_middle_of_a_name(self):
        with self.assertRaisesRegex(SystemExit, "Topics/Cellular Automata/Game"):
            self.names("Topics/Cellular Automata/Game")

    def test_one_typo_among_hits_stops(self):
        with self.assertRaisesRegex(SystemExit, "Basics/Inputt"):
            self.names("Basics/Arrays", "Basics/Inputt")


class Stage(unittest.TestCase):
    def test_every_example_gets_the_same_parent(self):
        with tempfile.TemporaryDirectory() as temporary, \
             mock.patch.object(examples, "SCRATCH", pathlib.Path(temporary)):
            for _ in range(2):  # 2 度目も同じ場所へ並べ直せる
                staged = [examples.stage(item[2]) for item in FOUND]
            self.assertEqual(len({path.parent for path in staged}), 1)
            for path, (_, _, directory) in zip(staged, FOUND):
                self.assertFalse(path.is_symlink())  # 解かれて元の親に戻る
                self.assertEqual((path / "Package.swift").read_text(), (directory / "Package.swift").read_text())
                self.assertEqual((path / "Sources").resolve(), directory / "Sources")

    def test_the_relative_path_to_support_still_reaches(self):
        staged = examples.SCRATCH / "packages" / "Array"
        for _, _, directory in FOUND:
            to_support = examples.os.path.relpath(examples.ROOT, directory)
            self.assertEqual(pathlib.Path(examples.os.path.normpath(staged / to_support)), examples.ROOT)


class Errors(unittest.TestCase):
    def test_prefers_the_line_that_points_at_the_source(self):
        output = ("error: SwiftCompile normal arm64 failed with a nonzero exit code.\n"
                  "/x/Clock.swift:68:19: \x1b[1;31merror: \x1b[1;39mcannot convert\x1b[0;0m\n"
                  "     \x1b[0;36m|\x1b[0;0m   `- \x1b[1;31merror: \x1b[1;39mcannot convert\x1b[0;0m\n")
        self.assertEqual(examples.errors(output), "/x/Clock.swift:68:19: error: cannot convert")

    def test_an_error_without_a_place(self):
        self.assertEqual(examples.errors("Fetching\nerror: no such module\n"), "error: no such module")

    def test_falls_back_to_the_tail(self):
        self.assertEqual(examples.errors("a\nb\n"), "a\nb")


class Build(unittest.TestCase):
    """`swift build` を差し替えて、置き場の渡し方と結果の読み方を見る。"""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.scratch = pathlib.Path(temporary.name)
        self.rooms = []
        self.broken = {}      # 例の題 -> swift build の出力
        self.unwritten = set()  # 0 で終わるのに実行ファイルを作らない例の題

    def swift(self, command, **_):
        title = pathlib.Path(command[command.index("--package-path") + 1]).name
        room = pathlib.Path(command[command.index("--scratch-path") + 1])
        self.rooms.append(room)
        if title in self.broken:
            return subprocess.CompletedProcess(command, 1, self.broken[title])
        if title not in self.unwritten:
            (room / "debug").mkdir(parents=True, exist_ok=True)
            (room / "debug" / title).touch()
        return subprocess.CompletedProcess(command, 0, "Build complete!")

    def build(self, lanes):
        out = io.StringIO()
        with mock.patch.object(examples, "SCRATCH", self.scratch), \
             mock.patch.object(examples.subprocess, "run", self.swift), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            return examples.build(FOUND, lanes), out.getvalue()

    def test_one_lane_shares_one_room(self):
        code, out = self.build(lanes=1)
        self.assertEqual((code, len(self.rooms), set(self.rooms)), (0, 4, {self.scratch / "0"}))
        self.assertIn("建った 4 / 4  失敗 0", out)

    def test_never_more_rooms_than_lanes(self):
        self.build(lanes=2)
        self.assertLessEqual(set(self.rooms), {self.scratch / "0", self.scratch / "1"})

    def test_failure_is_named_and_the_rest_still_build(self):
        self.broken["Clock"] = "note: x\nClock.swift:3:1: error: ambiguous use of 'lerp'\n"
        code, out = self.build(lanes=2)
        self.assertEqual((code, len(self.rooms)), (1, 4))
        self.assertIn("Basics/Input/Clock\n  Clock.swift:3:1: error: ambiguous use of 'lerp'", out)
        self.assertIn("建った 3 / 4  失敗 1", out)

    def test_success_without_an_executable_is_a_failure(self):
        self.unwritten.add("Clock")
        code, out = self.build(lanes=1)
        self.assertEqual(code, 1)
        self.assertIn("実行ファイルが無い", out)


if __name__ == "__main__":
    unittest.main()
