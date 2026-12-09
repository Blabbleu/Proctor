import unittest

from proctor.workflow import WorkflowError, validate_definition


class WorkflowDefinitionTests(unittest.TestCase):
    def test_diamond_reports_all_initially_eligible_nodes(self):
        task = lambda name, deps: {"id": name, "role": "backend", "title": name,
                                   "goal": "Implement the scoped task", "accept": ["Tests pass for this task"],
                                   "depends_on": deps}
        definition = {"project": "example", "nodes": [task("a", []), task("b", ["a"]),
                      task("c", ["a"]), task("d", ["b", "c"])]}
        result = validate_definition(definition, "example", {"backend": {}})
        self.assertEqual(result["eligible"], ["a"])
        self.assertEqual(result["blocked"], {"b": ["a"], "c": ["a"], "d": ["b", "c"]})

    def test_independent_nodes_are_eligible_not_running(self):
        task = lambda ident: {"id": ident, "role": "backend", "title": ident,
                              "goal": "Implement the scoped task", "accept": ["Tests pass for this task"],
                              "depends_on": []}
        result = validate_definition({"project": "example", "nodes": [task("a"), task("b")]},
                                     "example", {"backend": {}})
        self.assertEqual(result, {"eligible": ["a", "b"], "blocked": {}})

    def test_rejects_cycles_and_unknown_roles(self):
        node = {"id": "a", "role": "backend", "title": "A", "goal": "Implement the scoped task",
                "accept": ["Tests pass for this task"], "depends_on": ["a"]}
        with self.assertRaises(WorkflowError):
            validate_definition({"project": "example", "nodes": [node]}, "example", {"backend": {}})
        node["depends_on"] = []
        with self.assertRaises(WorkflowError):
            validate_definition({"project": "example", "nodes": [node]}, "example", {})
