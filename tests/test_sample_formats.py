import unittest
from app.dataset import samples


class SampleFormatTests(unittest.TestCase):
    def test_plain_labels_and_indentation(self):
        self.assertEqual(samples("Input:\n\n    4\n    1 2\n\nOutput:\n\n    5\n"), [("4\n1 2\n", "5\n")])

    def test_prose_and_numbered_examples(self):
        statement = "# Input\nThe input is an integer.\n# Output\nPrint it.\n"
        statement += "### Sample Input 1\n~~~txt\n1\n~~~\n### Sample Output 1\n~~~\n1\n~~~\n"
        self.assertEqual(samples(statement), [("1\n", "1\n")])

    def test_original_and_empty_output(self):
        self.assertEqual(samples("**Ввод**\n```\n0\n```\n**Вывод**\n```\n```\n"), [("0\n", "")])

    def test_unclosed_fence(self):
        self.assertEqual(samples("Input:\n    4\nOutput:\n```\n4"), [])
