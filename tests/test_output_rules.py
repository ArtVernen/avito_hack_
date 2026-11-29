import unittest

from app.checker import check_output
from app.output_rules import scalar_tolerance


def sample(rule, answer="0.1234", section="Output"):
    return f"### {section}\n{rule}\n### Sample Input 1\n    1\n### Sample Output 1\n    {answer}\n"


class OutputRules(unittest.TestCase):
    def test_english_precision(self):
        for kind, mode in [("absolute", "float_abs"), ("relative", "float_rel"),
                           ("absolute or relative", "float")]:
            result = scalar_tolerance(sample(f"The {kind} error must be at most 1e-7."))
            self.assertEqual(result, {"checker": mode, "float_eps": 1e-7})

    def test_explicit_russian_precision(self):
        task = sample("Абсолютная погрешность не должна превышать $10^{-8}$.", section="Формат вывода")
        self.assertEqual(scalar_tolerance(task), {"checker": "float_abs", "float_eps": 1e-8})

    def test_ambiguous_or_mixed_output(self):
        for text in [sample("The absolute error must be at most 0.1%."),
                     sample("The absolute error must be at most 1e-6.", "2 0.1"),
                     sample("The absolute error must be at most 1e-6.", section="Input"),
                     sample("The relative or absolute error must be at most 1e-6.")]:
            self.assertEqual(scalar_tolerance(text), {})

    def test_tolerance_semantics(self):
        self.assertFalse(check_output("", "1000000", "1000000.1", "float_abs"))
        self.assertTrue(check_output("", "1000000", "1000000.1", "float_rel"))
        self.assertFalse(check_output("", "0", "0.00000001", "float_rel"))
        self.assertTrue(check_output("", "0", "0.00000001", "float_abs"))
        for mode in ("float_abs", "float_rel"):
            self.assertFalse(check_output("", "1", "nan", mode))

    def test_constructive_outputs(self):
        mode = "beautiful_permutation"
        for ans in ("2 4 1 3 5", "5 3 1 4 2"):
            self.assertTrue(check_output("5", "", ans, mode))
        for ans in ("1 2 3 4 5", "1 3 5 3 2", "0 2 4 1 3", "2 4 1 3", "NO SOLUTION"):
            self.assertFalse(check_output("5", "", ans, mode))
        self.assertTrue(check_output("3", "", "NO SOLUTION", mode))
        self.assertTrue(check_output("1", "", "1", mode))
