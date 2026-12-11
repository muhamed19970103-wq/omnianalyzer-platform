"""كل نداء Win32 لازم يكون بسيجنيتشر معلنة.

`ctypes` من غير `argtypes` و`restype` بيفترض `int` لكل وسيط ولكل قيمة راجعة.
على win64 ده بيقصّ الـHANDLE لـ32-بت، والنتيجة إما نداء بيفشل بصمت أو رقم غلط
بيبان صح. الحارس ده بيمشي على `src/` بالـAST ويلقط أي نداء على DLL من غير
سيجنيتشر، فأول واحد يضيف نداء جديد هيعرف قبل ما يوصله.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"

#: نداءات مسموح لها بلا سيجنيتشر. كل مدخل لازم يكون مكتوب جنبه السبب.
ALLOWED: dict[str, str] = {}

SIGNATURE_FIELDS = {"argtypes", "restype"}


def _last_name(node: ast.AST) -> str:
    """اسم آخر جزء في تعبير: ``kernel32.CloseHandle`` → ``CloseHandle``."""
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _is_windll_chain(node: ast.AST) -> bool:
    """``ctypes.windll.kernel32`` وأي سلسلة تنتهي عندها."""
    if isinstance(node, ast.Attribute):
        if node.attr == "windll":
            return True
        return _is_windll_chain(node.value)
    return False


def _is_dll_factory(node: ast.AST) -> bool:
    """``ctypes.WinDLL("crypt32")`` وأخواتها."""
    if isinstance(node, ast.Call):
        return _last_name(node.func) in {"WinDLL", "CDLL", "OleDLL", "LibraryLoader"}
    return False


def audit(path: Path) -> list[str]:
    """نداءات DLL في الملف من غير سيجنيتشر معلنة."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    dll_names: set[str] = set()
    declared: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and target.attr in SIGNATURE_FIELDS:
                    declared.add(_last_name(target.value))
                if isinstance(target, ast.Name) and (
                    _is_windll_chain(node.value) or _is_dll_factory(node.value)
                ):
                    dll_names.add(target.id)
    problems: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        holder = node.func.value
        is_dll = (
            _is_windll_chain(holder)
            or _is_dll_factory(holder)
            or (isinstance(holder, ast.Name) and holder.id in dll_names)
        )
        if not is_dll:
            continue
        name = node.func.attr
        if name in declared or name in ALLOWED:
            continue
        problems.append(f"{path.relative_to(SRC.parent)}:{node.lineno} {name}()")
    return problems


def test_every_win32_call_declares_its_signature() -> None:
    problems: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        problems.extend(audit(path))
    assert not problems, "Win32 calls without argtypes/restype:\n" + "\n".join(problems)


def test_every_allowed_entry_names_its_reason() -> None:
    for name, reason in ALLOWED.items():
        assert len(reason.strip()) >= 10, f"{name} has no written reason"
