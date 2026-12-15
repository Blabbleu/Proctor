"""Offline, syntactic dependency boundaries; never imports application code."""
import ast
from collections import deque
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_ROOTS = {'proctor.orch', 'proctor.cli', 'proctor.commands',
                    'proctor.workflow', 'proctor.supervisor', 'proctor.broker'}


def imports(source, module, known, *, eager=True, is_package=False):
    """Return local static imports; function bodies are deferred, classes aren't."""
    tree = ast.parse(source, filename=module)
    edges = set()

    class Visitor(ast.NodeVisitor):
        def visit_FunctionDef(self, node):
            if not eager:
                self.generic_visit(node)
            else:
                for item in (*node.decorator_list, *node.args.defaults,
                             *(x for x in node.args.kw_defaults if x is not None)):
                    self.visit(item)

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Import(self, node):
            for alias in node.names:
                add(alias.name)

        def visit_ImportFrom(self, node):
            if node.level:
                package = module.split('.') if is_package else module.split('.')[:-1]
                if node.level > len(package):
                    return
                base = '.'.join(package[:len(package) - node.level + 1] +
                                ([node.module] if node.module else []))
            else:
                base = node.module or ''
            add(base)
            for alias in node.names:
                add(base + '.' + alias.name)

    def add(name):
        # Importing a submodule also initializes any real parent packages.
        parts = name.split('.')
        for i in range(1, len(parts) + 1):
            candidate = '.'.join(parts[:i])
            if candidate in known:
                edges.add(candidate)

    Visitor().visit(tree)
    return edges


def graph_from_sources(sources, *, eager=True, packages=()):
    known = set(sources)
    graph = {}
    for name, text in sorted(sources.items()):
        edges = imports(text, name, known, eager=eager, is_package=name in packages)
        parts = name.split('.')
        edges.update('.'.join(parts[:i]) for i in range(1, len(parts))
                     if '.'.join(parts[:i]) in packages)
        graph[name] = edges
    return graph


def violation(graph, roots, forbidden):
    """Find a deterministic shortest path, including the forbidden endpoint."""
    queue = deque([(root,) for root in sorted(roots)])  # Paths, not source execution.
    seen = set()
    while queue:
        path = queue.popleft()
        node = path[-1]
        if node in seen:
            continue
        seen.add(node)
        if forbidden(node):
            return ' -> '.join(path)
        queue.extend(path + (child,) for child in sorted(graph.get(node, ())))
    return None


def executor(name):
    return (name in {'proctor.broker', 'proctor.supervisor', 'proctor.orch',
                     'proctor.running_pair', 'proctor.paired_lab',
                     'proctor.private_git_lab', 'proctor.mock_skill_worker'}
            or name.startswith('proctor.lab_'))


def experimental_execution(name):
    return name in {'proctor.running_pair', 'proctor.paired_lab',
                    'proctor.private_git_lab', 'proctor.mock_skill_worker',
                    'proctor.lab_supervisor', 'proctor.lab_sync', 'proctor.lab_join'}


def repository_sources(root=ROOT):
    result = {}
    packages = set()
    for path in sorted((root / 'proctor').rglob('*.py')):
        relative = path.relative_to(root).with_suffix('')
        parts = list(relative.parts)
        if parts[-1] == '__init__':
            parts.pop()
            packages.add('.'.join(parts))
        result['.'.join(parts)] = path.read_text(encoding='utf-8')
    result['scripts.update_runtime'] = (root / 'scripts/update_runtime.py').read_text(encoding='utf-8')
    return result, packages


class ArchitectureBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources, cls.packages = repository_sources()
        cls.eager = graph_from_sources(cls.sources, packages=cls.packages)

    def assert_boundary(self, graph, roots, forbidden):
        for root in roots:
            self.assertIn(root, graph, 'missing boundary root: ' + root)
        path = violation(graph, roots, forbidden)
        self.assertIsNone(path, 'forbidden dependency path: ' + str(path))

    def test_updater_eager_graph_excludes_executors(self):
        self.assert_boundary(self.eager, {'scripts.update_runtime', 'proctor.project_update'}, executor)

    def test_production_eager_graph_excludes_experimental_execution(self):
        self.assert_boundary(self.eager, PRODUCTION_ROOTS, experimental_execution)

    def test_check_evidence_never_statically_imports_executors(self):
        # Unlike entrypoint startup, this isolated validator is checked in all scopes.
        self.assert_boundary(graph_from_sources(self.sources, eager=False, packages=self.packages), {'proctor.check_evidence'}, executor)

    def test_forbidden_direct_and_transitive_paths_are_reported(self):
        sources = {'scripts.update_runtime': 'from proctor import project_update',
                   'proctor.project_update': 'from . import common',
                   'proctor.common': 'import proctor.broker',
                   'proctor.broker': ''}
        graph = graph_from_sources(sources)
        self.assertEqual(violation(graph, {'scripts.update_runtime'}, executor),
                         'scripts.update_runtime -> proctor.project_update -> proctor.common -> proctor.broker')
        graph['scripts.update_runtime'].add('proctor.broker')
        self.assertEqual(violation(graph, {'scripts.update_runtime'}, executor),
                         'scripts.update_runtime -> proctor.broker')
        with self.assertRaisesRegex(AssertionError, 'proctor.broker'):
            self.assert_boundary(graph, {'scripts.update_runtime'}, executor)

    def test_conditionals_and_class_bodies_are_eager(self):
        sources = {'proctor.cli': 'if False:\n import proctor.common\nclass C:\n from . import paired_lab\n',
                   'proctor.common': 'import proctor.lab_sync',
                   'proctor.lab_sync': '', 'proctor.paired_lab': ''}
        graph = graph_from_sources(sources)
        self.assertEqual(violation(graph, {'proctor.cli'}, experimental_execution),
                         'proctor.cli -> proctor.paired_lab')
        self.assertIn('proctor.lab_sync', graph['proctor.common'])

    def test_deferred_optional_readers_are_not_eager(self):
        sources = {'proctor.project_update': 'def check():\n from . import ledger_contract, portable_skills\n',
                   'proctor.ledger_contract': '', 'proctor.portable_skills': ''}
        self.assertEqual(graph_from_sources(sources)['proctor.project_update'], set())
        self.assertEqual(graph_from_sources(sources, eager=False)['proctor.project_update'],
                         {'proctor.ledger_contract', 'proctor.portable_skills'})
        self.assertIn('proctor.ledger_contract', graph_from_sources(self.sources, eager=False)['proctor.project_update'])
        self.assertIn('proctor.portable_skills', graph_from_sources(self.sources, eager=False)['proctor.project_update'])

    def test_function_defaults_and_decorators_are_eager(self):
        sources = {'proctor.cli': '@proctor.broker.decorate\ndef f(x=__import__("ignored")):\n import proctor.paired_lab\n',
                   'proctor.broker': '', 'proctor.paired_lab': ''}
        # Attribute references and dynamic imports are not static import statements.
        self.assertEqual(graph_from_sources(sources)['proctor.cli'], set())
        sources['proctor.cli'] = 'def f(x=(lambda: None)):\n import proctor.paired_lab\n'
        self.assertNotIn('proctor.paired_lab', graph_from_sources(sources)['proctor.cli'])

    def test_optional_read_only_lab_reader_is_not_an_executor(self):
        self.assertFalse(experimental_execution('proctor.lab_admission'))
        self.assertFalse(experimental_execution('proctor.pair_proof'))
        self.assertTrue(executor('proctor.lab_admission'))

    def test_supervisor_and_broker_transitive_experimental_paths_fail(self):
        for root in ('proctor.supervisor', 'proctor.broker'):
            with self.subTest(root=root):
                sources = {name: '' for name in PRODUCTION_ROOTS}
                sources[root] = 'from . import common'
                sources['proctor.common'] = 'from . import running_pair'
                sources['proctor.running_pair'] = ''
                graph = graph_from_sources(sources)
                path = root + ' -> proctor.common -> proctor.running_pair'
                self.assertEqual(violation(graph, PRODUCTION_ROOTS, experimental_execution), path)
                with self.assertRaisesRegex(AssertionError, 'running_pair'):
                    self.assert_boundary(graph, PRODUCTION_ROOTS, experimental_execution)

    def test_root_package_initializer_resolves_relative_import(self):
        sources = {'proctor.cli': '',
                   'proctor': 'from . import paired_lab',
                   'proctor.paired_lab': ''}
        graph = graph_from_sources(sources, packages={'proctor'})
        self.assertEqual(violation(graph, {'proctor.cli'}, experimental_execution),
                         'proctor.cli -> proctor -> proctor.paired_lab')

    def test_nested_package_initializer_resolves_relative_imports(self):
        sources = {'proctor.cli': 'import proctor.extension',
                   'proctor.extension': 'from . import helper\nfrom .. import paired_lab',
                   'proctor.extension.helper': 'import proctor.lab_sync',
                   'proctor.paired_lab': '', 'proctor.lab_sync': ''}
        graph = graph_from_sources(sources, packages={'proctor.extension'})
        self.assertIn('proctor.extension.helper', graph['proctor.extension'])
        self.assertIn('proctor.paired_lab', graph['proctor.extension'])
        self.assertEqual(violation(graph, {'proctor.cli'}, experimental_execution),
                         'proctor.cli -> proctor.extension -> proctor.paired_lab')

    def test_repository_discovery_tracks_package_initializers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for filename, source in {
                'proctor/__init__.py': 'from . import paired_lab',
                'proctor/nested/__init__.py': 'from .. import paired_lab',
                'proctor/cli.py': '',
                'proctor/paired_lab.py': '',
                'scripts/update_runtime.py': '',
            }.items():
                path = root / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding='utf-8')
            sources, packages = repository_sources(root)
            self.assertEqual(packages, {'proctor', 'proctor.nested'})
            graph = graph_from_sources(sources, packages=packages)
            self.assertEqual(violation(graph, {'proctor.cli'}, experimental_execution),
                             'proctor.cli -> proctor -> proctor.paired_lab')
            self.assertIn('proctor.paired_lab', graph['proctor.nested'])

    def test_validator_checks_deferred_imports_too(self):
        sources = {'proctor.check_evidence': 'def validate():\n from . import broker\n',
                   'proctor.broker': ''}
        self.assertEqual(violation(graph_from_sources(sources, eager=False),
                                   {'proctor.check_evidence'}, executor),
                         'proctor.check_evidence -> proctor.broker')


if __name__ == '__main__':
    unittest.main()
