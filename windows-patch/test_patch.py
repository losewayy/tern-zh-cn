import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from uuid import uuid4
import winreg

import explorer
from patch import compare
import transactions


class VerificationTests(unittest.TestCase):
    def test_missing_or_changed_page_prevents_installation(self):
        before = {"general": {"title": "General"}, "sessions": {"title": "Sessions", "lead": "Manage"}}
        expected = {("general", "title"): "常规"}
        for candidate in (
            {"general": {"title": "常规"}},
            {"general": {"title": "常规"}, "sessions": {"title": "Unexpected"}},
        ):
            with self.subTest(candidate=candidate), self.assertRaises(RuntimeError):
                compare(before, candidate, expected)


class ExplorerTests(unittest.TestCase):
    def test_test_launch_restores_existing_and_disabled_handlers(self):
        sandbox = r"Software\TernZhPatchTest-" + uuid4().hex
        command = r"Directory\shell\so.stencil.tern\command"
        disabled = r"Directory\Background\shell\so.stencil.tern\command"
        temp = Path(r"C:\Temporary\Tern Test\tern.exe")
        real = r'"C:\Installed\Tern\tern.exe" --open-file "%1"'
        test = f'"{temp}" --open-file "%1"'

        def remove_tree(path):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                children = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
            for child in children:
                remove_tree(path + "\\" + child)
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sandbox) as root:
            self.addCleanup(remove_tree, sandbox)

            def set_command(path, value):
                with winreg.CreateKey(root, path) as key:
                    winreg.SetValueEx(key, "", 0, winreg.REG_SZ, value)

            set_command(command, real)
            original = explorer.registration(root)
            with patch.object(explorer, "CLASSES", sandbox), self.assertRaises(InterruptedError):
                with explorer.preserve_registration(temp) as restore:
                    set_command(command, test)
                    set_command(disabled, test)
                    restore()
                    self.assertEqual(explorer.registration(root), original)
                    with self.assertRaises(FileNotFoundError):
                        winreg.OpenKey(root, disabled.removesuffix(r"\command"))
                    set_command(command, test)
                    raise InterruptedError
            self.assertEqual(explorer.registration(root), original)


class TransactionTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.target = self.root / "tern.exe"
        self.candidate = self.root / "candidate.exe"
        self.target.write_bytes(b"original executable")
        self.candidate.write_bytes(b"localized executable")
        self.original = transactions.digest(self.target)
        self.translated = transactions.digest(self.candidate)

    def test_concurrent_operation_cannot_enter_same_installation(self):
        outcomes = []

        def start_second_operation():
            try:
                with transactions.operation_lock(self.root):
                    outcomes.append("entered")
            except RuntimeError as error:
                outcomes.append(str(error))

        with transactions.operation_lock(self.root):
            worker = Thread(target=start_second_operation)
            worker.start()
            worker.join(timeout=5)
        self.assertEqual(len(outcomes), 1)
        self.assertIn("正在汉化或还原", outcomes[0])

    def test_running_executable_blocks_both_preflight_and_replacement(self):
        shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe", self.target)
        original = transactions.digest(self.target)
        transactions.check_replacement_available(self.target)
        with subprocess.Popen(
            [str(self.target), "/d", "/k"], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
        ) as process:
            try:
                self.assertIsNone(process.poll())
                with self.assertRaises(transactions.TernInUseError):
                    transactions.check_replacement_available(self.target)
                with self.assertRaises(transactions.TernInUseError):
                    transactions.replace_verified(self.candidate, self.target, original, self.translated)
            finally:
                process.terminate()
                process.wait(timeout=5)
        self.assertEqual(transactions.digest(self.target), original)
        transactions.check_replacement_available(self.target)

    def test_update_between_renames_is_preserved(self):
        update = self.root / "update.exe"
        update.write_bytes(b"new official executable")
        rename = transactions.rename_pinned

        def publish_update(handle, destination):
            with self.assertRaises(PermissionError):
                os.replace(update, self.target)
            rename(handle, destination)
            os.rename(update, self.target)

        with patch.object(transactions, "rename_pinned", publish_update):
            with self.assertRaisesRegex(RuntimeError, "已保留新版本"):
                transactions.replace_verified(self.candidate, self.target, self.original, self.translated)
        self.assertEqual(self.target.read_bytes(), b"new official executable")
        self.assertFalse(transactions.swap_journal(self.target).exists())

    def test_interrupted_replacement_restores_displaced_file(self):
        with patch.object(transactions, "recover_swap"):
            real_rename = os.rename

            def stop_before_publish(source, destination):
                if Path(destination) == self.target:
                    raise InterruptedError
                return real_rename(source, destination)

            with patch.object(transactions.os, "rename", stop_before_publish), self.assertRaises(InterruptedError):
                transactions.replace_verified(self.candidate, self.target, self.original, self.translated)
        self.assertFalse(self.target.exists())
        transactions.recover_swap(self.target)
        self.assertEqual(transactions.digest(self.target), self.original)
        self.assertFalse(transactions.swap_journal(self.target).exists())


if __name__ == "__main__":
    unittest.main()
