import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_repo_contracts import documented_commands, issues


class RepositoryContracts(unittest.TestCase):
    def test_archive_examples_use_the_nested_help_without_passing_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            guide = Path(directory) / 'guide.md'
            guide.write_text('''```sh
python scripts/production.py archive --root /tmp/example init sample --output a.json
python scripts/production.py archive plan a.json --output b.json
python scripts/production.py archive run b.json
```
''')
            self.assertEqual(list(documented_commands(guide)), [
                ('archive', {'--root'}), ('archive init', {'--output'}),
                ('archive plan', {'--output'}), ('archive run', set())])

    def test_skill_navigation_needs_a_path_from_the_entry_even_when_guides_link_each_other(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            common = root / 'references/common'
            common.mkdir(parents=True)
            (common / 'workflow.md').write_text('[stage](stage.md#body)')
            (common / 'stage.md').write_text('[back](workflow.md)')
            (root / 'SKILL.md').write_text('---\nname: example\n---\n')
            self.assertEqual(len(list(issues(root))), 2)
            (root / 'SKILL.md').write_text('[start](references/common/workflow.md)')
            self.assertEqual(list(issues(root)), [])

    def test_routes_need_direct_entry_links_but_common_guides_can_be_reached_via_routes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            routes = root / 'references/routes'
            common = root / 'references/common'
            routes.mkdir(parents=True)
            common.mkdir()
            (routes / 'first.md').write_text('[other](second.md)')
            (routes / 'second.md').write_text('[workflow](../common/workflow.md)')
            (common / 'workflow.md').write_text('[voice](voice.md)')
            (common / 'voice.md').touch()
            entry = root / 'SKILL.md'
            entry.write_text('[one](references/routes/first.md)')
            self.assertEqual(list(issues(root)), [
                f"{routes / 'second.md'}: route must be linked directly from SKILL.md"])
            entry.write_text('[one](references/routes/first.md) [two](references/routes/second.md#start)')
            self.assertEqual(list(issues(root)), [])

    def test_cli_examples_join_continuations_and_ignore_comments(self):
        with tempfile.TemporaryDirectory() as directory:
            guide = Path(directory) / "guide.md"
            guide.write_text('```sh\npython "$SKILL_DIR/scripts/production.py" render p.json ' +
                             chr(92) + '\n  --output-dir outputs/demo --preview # --not-an-option\n```\n')
            self.assertEqual(list(documented_commands(guide)), [('render', {'--output-dir', '--preview'})])

    def test_dead_links_and_flat_delivery_examples(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            guide = root / "AGENTS.md"
            guide.write_text("[missing](gone.md)\n```sh\nrender outputs/a.mp4\n```\n")
            self.assertEqual(len(list(issues(root))), 2)
            guide.write_text("[self](AGENTS.md#section)\n```sh\nrender outputs/demo/a.mp4\n```\n")
            self.assertEqual(list(issues(root)), [])

    def test_loose_delivery_and_version_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "outputs/demo").mkdir(parents=True)
            (root / "outputs/demo/film.mp4").touch()
            (root / "outputs/.DS_Store").touch()
            module = root / "assets/demo"
            module.mkdir(parents=True)
            deps = {"remotion": "4.0.1", "@remotion/player": "4.0.1"}
            packages = {"": {"dependencies": deps}, **{
                "node_modules/" + name: {"version": version} for name, version in deps.items()}}
            (module / "package.json").write_text(json.dumps({"dependencies": deps}))
            lock = module / "package-lock.json"
            self.assertEqual(list(issues(root)), [f"{module / 'package.json'}: missing package-lock.json"])
            lock.write_text(json.dumps({"packages": packages}))
            self.assertEqual(list(issues(root)), [])
            (root / "outputs/film.mp4").touch()
            packages["node_modules/@remotion/player"]["version"] = "4.0.2"
            lock.write_text(json.dumps({"packages": packages}))
            self.assertEqual(len(list(issues(root))), 2)
