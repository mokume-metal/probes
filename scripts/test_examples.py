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
         example("Topics/Cellular Automata/Spore1"), example("Topics/Cellular Automata/Spore2")]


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
        with self.assertRaisesRegex(SystemExit, "Topics/Cellular Automata/Spore"):
            self.names("Topics/Cellular Automata/Spore")

    def test_one_typo_among_hits_stops(self):
        with self.assertRaisesRegex(SystemExit, "Basics/Inputt"):
            self.names("Basics/Arrays", "Basics/Inputt")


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
        self.broken["Clock"] = "note: x\nClock.swift:3: error: ambiguous use of 'lerp'\n"
        code, out = self.build(lanes=2)
        self.assertEqual((code, len(self.rooms)), (1, 4))
        self.assertIn("Basics/Input/Clock\n  Clock.swift:3: error: ambiguous use of 'lerp'", out)
        self.assertIn("建った 3 / 4  失敗 1", out)

    def test_success_without_an_executable_is_a_failure(self):
        self.unwritten.add("Clock")
        code, out = self.build(lanes=1)
        self.assertEqual(code, 1)
        self.assertIn("実行ファイルが無い", out)


if __name__ == "__main__":
    unittest.main()
