"""A kill while project.json or written.json is being saved leaves the old file whole. Invented data only."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import unittest

from scorekit import keep

ROOT = str(pathlib.Path(__file__).resolve().parent.parent)
CHILD = textwrap.dedent('''
    import argparse, builtins, io, os, pathlib, sys
    import p2m
    from scorekit import keep
    w, what = pathlib.Path(sys.argv[1]), sys.argv[2]
    real = io.open

    def half_then_die(file, mode='r', *a, **k):
        f = real(file, mode, *a, **k)
        if 'w' in mode and what in os.path.basename(str(file)):
            write = f.write

            def die(data):
                write(data[:len(data) // 2])
                f.flush()
                os._exit(9)
            f.write = die
        return f
    io.open = builtins.open = half_then_die
    if what == 'project.json':
        p2m.apply_facts(argparse.Namespace(key='F', time=None, pickup=None), w)
    else:
        keep.note(w, w / 'score.mscz')
''')


class KilledWhileSaving(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.w = pathlib.Path(t.name)
        (self.w / 'score.mscz').write_bytes(b'invented')

    def kill_during(self, name, old):
        (self.w / name).write_text(old, encoding='utf-8')
        r = subprocess.run([sys.executable, '-c', CHILD, str(self.w), name], capture_output=True, text=True,
                           env={**os.environ, 'PYTHONPATH': ROOT, 'PYTHONDONTWRITEBYTECODE': '1'})
        self.assertEqual(r.returncode, 9, r.stdout + r.stderr)
        self.assertEqual((self.w / name).read_text(encoding='utf-8'), old)

    def test_project_json_with_hand_corrections_survives(self):
        self.kill_during('project.json', json.dumps({'title': 'Invented', 'marks': [{'m': 3, 'text': 'by hand'}]}))

    def test_written_json_survives(self):
        self.kill_during('written.json', json.dumps({'earlier.mscz': {'sha': 'abc'}}))


class Save(unittest.TestCase):
    def test_a_linked_file_stays_a_link_and_keeps_its_mode(self):
        with tempfile.TemporaryDirectory() as t:
            real, link = pathlib.Path(t, 'real.json'), pathlib.Path(t, 'project.json')
            real.write_text('old', encoding='utf-8')
            real.chmod(0o640)
            link.symlink_to(real)
            keep.save(link, 'new')
            self.assertTrue(link.is_symlink())
            self.assertEqual(real.read_text(encoding='utf-8'), 'new')
            self.assertEqual(real.stat().st_mode & 0o777, 0o640)
            self.assertEqual(sorted(p.name for p in pathlib.Path(t).iterdir()), ['project.json', 'real.json'])


if __name__ == '__main__':
    unittest.main()
