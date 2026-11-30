"""Preserve the current user's Tern shell registrations during test launches."""
from contextlib import contextmanager
import os
from pathlib import Path
from tempfile import gettempdir
import winreg


APP_ID = "so.stencil.tern"
CLASSES = r"Software\Classes"
FOLDERS = (r"Directory\shell\so.stencil.tern", r"Directory\Background\shell\so.stencil.tern")


def names(key, enum, count):
    return [enum(key, index) for index in range(count)]


def registration(classes, owned_keys=None):
    values = {}

    def read_tree(path):
        try:
            key = winreg.OpenKey(classes, path)
        except FileNotFoundError:
            return
        with key:
            if owned_keys is not None:
                owned_keys.add(path)
            children, count, _ = winreg.QueryInfoKey(key)
            for name, value, kind in names(key, winreg.EnumValue, count):
                values[path, name] = value, kind
            for child in names(key, winreg.EnumKey, children):
                read_tree(path + "\\" + child)

    for path in (*FOLDERS, "tern", r"Applications\tern.exe"):
        read_tree(path)
    children, _, _ = winreg.QueryInfoKey(classes)
    for path in names(classes, winreg.EnumKey, children):
        if path == APP_ID or path.startswith(APP_ID + "."):
            read_tree(path)
        elif path.startswith("."):
            open_with = path + r"\OpenWithProgids"
            try:
                with winreg.OpenKey(classes, open_with) as key:
                    _, count, _ = winreg.QueryInfoKey(key)
                    for name, value, kind in names(key, winreg.EnumValue, count):
                        if name.startswith(APP_ID + "."):
                            values[open_with, name] = value, kind
            except FileNotFoundError:
                pass
    return values


def executable_in(value):
    if isinstance(value, str) and value.startswith('"'):
        return value.split('"', 2)[1]
    return ""


@contextmanager
def preserve_registration(executable):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLASSES) as classes:
        existing_keys = set()
        before = registration(classes, existing_keys)
        temp = os.path.normcase(str(executable))

        def restore():
            current_keys = set()
            after = registration(classes, current_keys)
            test_paths = {
                (path, name) for (path, name), (value, _) in after.items()
                if os.path.normcase(executable_in(value)) == temp
            }
            if not test_paths:
                return
            handlers = {path.split("\\", 1)[0] for path, _ in test_paths if path.startswith(APP_ID + ".")}
            roots = {
                root for root in (*FOLDERS, "tern", r"Applications\tern.exe", *handlers)
                if any(path == root or path.startswith(root + "\\") for path, _ in test_paths)
            }

            def under_test_root(path):
                return any(path == root or path.startswith(root + "\\") for root in roots)

            # Leave entries from any concurrent real launch in place.
            additions = {
                (path, name) for path, name in after.keys() - before.keys()
                if under_test_root(path)
                or (path.endswith(r"\OpenWithProgids") and name in handlers)
            }
            for path, name in test_paths | additions:
                try:
                    with winreg.OpenKey(classes, path, 0, winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
                        if winreg.QueryValueEx(key, name) != after[path, name]:
                            continue
                        if (path, name) in before:
                            value, kind = before[path, name]
                            winreg.SetValueEx(key, name, 0, kind, value)
                        else:
                            winreg.DeleteValue(key, name)
                except FileNotFoundError:
                    pass
            for path in sorted(current_keys - existing_keys, key=lambda item: item.count("\\"), reverse=True):
                if under_test_root(path):
                    try:
                        with winreg.OpenKey(classes, path) as key:
                            children, count, _ = winreg.QueryInfoKey(key)
                        if not (children or count):
                            winreg.DeleteKey(classes, path)
                    except FileNotFoundError:
                        pass

        try:
            yield restore
        finally:
            restore()


def repair_old_registration(executable):
    temporary = Path(gettempdir())
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLASSES) as classes:
        for (path, name), (value, kind) in registration(classes).items():
            launch = executable_in(value)
            if not launch:
                continue
            stale = Path(launch)
            if (stale.name.lower() != "tern.exe" or stale.parent.name.lower() != "app"
                    or not stale.parent.parent.name.startswith("tern-zh-")
                    or stale.parent.parent.parent != temporary or stale.exists()):
                continue
            with winreg.OpenKey(classes, path, 0, winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
                if winreg.QueryValueEx(key, name) == (value, kind):
                    winreg.SetValueEx(key, name, 0, kind, '"' + str(executable) + value[len(launch) + 1:])
