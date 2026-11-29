import tempfile
import unittest
from zipfile import ZipFile
from pathlib import Path

from app.checker import check_output
from app.dataset import load_dataset
from app.sandbox import build


class ReleaseChecks(unittest.TestCase):
    def test_radio(self):
        data = "3\n0 0\n0 1\n0 2"
        self.assertTrue(check_output(data, "1 1 2 1", "0.9999999 2 1 2", "radio"))
        for answer in ("1 1 1 2", "1 1 2", "nan 1 2 1", "1.1 1 2 1"):
            self.assertFalse(check_output(data, "1 1 2 1", answer, "radio"))

    def test_roof(self):
        data = "3 2 1\n0 0 0 2 1 1\n0 0 1 2 1 2\n0 0 2 1 1 3"
        self.assertTrue(check_output(data, "YES 1 1", "YES 1 2", "roof"))
        self.assertFalse(check_output(data, "YES 1 1", "YES 1 3", "roof"))

    def test_python_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            prog = build("python", "import sys,os;print(sys.dont_write_bytecode, "
                         "sys.get_int_max_str_digits(),os.getenv('LANG'))", Path(tmp))
            self.assertEqual(prog.run("", 4).stdout.strip(), "True 0 C.UTF-8")

    def test_single_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp, "15")
            task.mkdir()
            for name in ("statement.md", "15-correct.py", "15-1.py"):
                (task / name).write_text("Sample task" if name == "statement.md" else "print(1)")
            self.assertEqual(load_dataset(task), load_dataset(task.parent))

    def test_flat_zip_infers_id_and_reports_empty_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp, "input.zip")
            for prefix in ("", "problems/"):
                with self.subTest(prefix=prefix):
                    names = ["statement.md", "1-correct.py", "1-1.py", "1-2.cpp", "1-3.cpp"]
                    with ZipFile(archive, "w") as z:
                        for name in names:
                            z.writestr(prefix + name, "")
                    with self.assertRaises(ValueError) as error:
                        load_dataset(archive)
                    for name in names:
                        self.assertIn(prefix + name, str(error.exception))
                    with ZipFile(archive, "w") as z:
                        for name in names:
                            z.writestr(prefix + name, "Contents")
                    task, = load_dataset(archive)
                    self.assertEqual((task.id, len(task.solutions)), ("1", 3))

    def test_ambiguous_flat_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("statement.md", "1-correct.py", "2-1.py"):
                Path(tmp, name).write_text("Contents")
            with self.assertRaisesRegex(ValueError, "expected one task ID"):
                load_dataset(Path(tmp))
