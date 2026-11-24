"""Platform adapter behavior shared by Linux, WSL, macOS and native Windows."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

import platform_support
from platform_support import file_lock, replace_file


class FileLockTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'state.lock'

    def test_exclusive_holder_blocks_a_non_blocking_second_holder(self):
        with file_lock(self.path):
            with self.assertRaises(BlockingIOError):
                with file_lock(self.path, blocking=False):
                    pass
        with file_lock(self.path, blocking=False):
            pass

    def test_shared_holders_coexist_and_exclude_writers(self):
        with file_lock(self.path, shared=True), file_lock(self.path, shared=True, blocking=False):
            with self.assertRaises(BlockingIOError):
                with file_lock(self.path, blocking=False):
                    pass

    def test_lock_file_content_is_preserved(self):
        self.path.write_text('owner note\n', encoding='utf-8')
        with file_lock(self.path):
            pass
        self.assertEqual(self.path.read_text(encoding='utf-8'), 'owner note\n')

    def test_blocking_holder_waits_for_release(self):
        acquired = threading.Event()
        def contender():
            with file_lock(self.path):
                acquired.set()
        with file_lock(self.path):
            thread = threading.Thread(target=contender)
            thread.start()
            self.assertFalse(acquired.wait(0.05))
        thread.join(5)
        self.assertTrue(acquired.is_set())


class ReplaceFileTests(unittest.TestCase):
    def test_replacement_succeeds_while_a_reader_briefly_holds_the_target(self):
        with tempfile.TemporaryDirectory() as temp:
            target, source = Path(temp) / 'board.json', Path(temp) / 'next.json'
            target.write_text('old', encoding='utf-8')
            source.write_text('new', encoding='utf-8')
            reader = target.open(encoding='utf-8')
            timer = threading.Timer(0.05, reader.close)
            self.addCleanup(reader.close)
            self.addCleanup(timer.cancel)
            timer.start()
            replace_file(source, target)
            timer.join(5)
            self.assertEqual(target.read_text(encoding='utf-8'), 'new')


class Utf8EntryTests(unittest.TestCase):
    def run_entry(self, body, *args):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp) / 'data.txt'
            data.write_text('任务台账', encoding='utf-8')
            script = Path(temp) / 'entry.py'
            script.write_text(
                f'import sys\nsys.path.insert(0, {str(Path(platform_support.__file__).parent)!r})\n'
                'from platform_support import utf8_entry\nutf8_entry()\n' + body, encoding='utf-8')
            env = {key: value for key, value in os.environ.items() if key != 'PYTHONUTF8'}
            return subprocess.run([sys.executable, str(script), str(data), *args],
                                  capture_output=True, encoding='utf-8', env=env)

    def test_default_text_io_reads_utf8_harness_files(self):
        result = self.run_entry('print(open(sys.argv[1]).read())\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '任务台账')

    def test_environment_for_member_commands_is_unchanged(self):
        result = self.run_entry('import os\nprint(os.environ.get("PYTHONUTF8", "unset"))\n')
        self.assertEqual(result.stdout.strip(), 'unset', result.stderr)

    def test_arguments_and_exit_status_pass_through(self):
        result = self.run_entry('raise SystemExit(int(sys.argv[2]))\n', '7')
        self.assertEqual(result.returncode, 7, result.stderr)


class InterpreterTests(unittest.TestCase):
    def test_python3_probe_reports_a_boolean_without_raising(self):
        self.assertIsInstance(platform_support.python3_usable(), bool)


if __name__ == '__main__':
    unittest.main()
