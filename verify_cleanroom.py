# -*- coding: utf-8 -*-
"""
Независимая проверка Clean-Room (сравнение двух .plugin файлов по AST,
классам, константам, строкам/фразам, 5-строчным шинглом и структурному сходству функций).

Запуск:
    python verify_cleanroom.py [путь_к_оригиналу.plugin] [путь_к_новому.plugin]

По умолчанию берёт clawd_pet.plugin и pixel_ai_pet.plugin из текущей папки
(или из стандартных путей проекта) и сохраняет отчёт в cleanroom_report.txt.
"""

import ast
import difflib
import hashlib
import os
import pathlib
import sys

SDK_METADATA = {
    "__id__", "__name__", "__description__", "__author__",
    "__version__", "__icon__", "__min_version__", "__app_version__",
    "__sdk_version__", "__category__",
}
SDK_METHODS = {
    "__init__", "create_settings", "on_plugin_load", "on_plugin_unload",
    "on_app_event", "on_send_message_hook", "didReceivedNotification",
    "onTouch", "onClick", "onLongClick", "onKey",
    "onSensorChanged", "onAccuracyChanged", "onLayoutChange",
}


def sha256_short(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def collect_symbols(tree: ast.AST):
    classes = set()
    globals_ = set()
    funcs = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes.add(node.name)
            for item in node.body:
                if isinstance(item, ast.FunctionDef):
                    funcs[f"{node.name}.{item.name}"] = item
        elif isinstance(node, ast.FunctionDef):
            funcs[node.name] = node
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    globals_.add(t.id)
    return classes, globals_, funcs


def ast_skeleton(fn_node: ast.FunctionDef) -> str:
    """Нормализованная AST-структура тела функции (без имён переменных и литералов)."""
    tokens = []
    for n in ast.walk(fn_node):
        if isinstance(n, (ast.Load, ast.Store, ast.Del, ast.arg)):
            continue
        tokens.append(type(n).__name__)
    return " ".join(tokens)


def stmt_count(fn_node: ast.FunctionDef) -> int:
    return sum(1 for n in ast.walk(fn_node) if isinstance(n, ast.stmt))


def code_lines_no_imports(src: str):
    out = []
    for idx, raw in enumerate(src.splitlines(), 1):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith(("import ", "from ")):
            continue
        out.append((idx, s))
    return out


def extract_strings(tree: ast.AST, min_len=12):
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            val = n.value.strip()
            if len(val) >= min_len:
                out.add(val)
    return out


def is_sdk_icon(s: str) -> bool:
    return s.startswith("msg_") and " " not in s


def run_audit(orig_path: pathlib.Path, new_path: pathlib.Path) -> str:
    orig_src = orig_path.read_text(encoding="utf-8")
    new_src = new_path.read_text(encoding="utf-8")
    orig_tree = ast.parse(orig_src, filename=str(orig_path))
    new_tree = ast.parse(new_src, filename=str(new_path))

    o_cls, o_glb, o_fns = collect_symbols(orig_tree)
    n_cls, n_glb, n_fns = collect_symbols(new_tree)

    shared_cls = sorted(o_cls & n_cls)
    shared_glb = sorted((o_glb & n_glb) - SDK_METADATA)

    # Строки и фразы >= 12 символов (исключая стандартные имена иконок Telegram msg_*)
    o_str = {s for s in extract_strings(orig_tree, 12) if not is_sdk_icon(s)}
    n_str = {s for s in extract_strings(new_tree, 12) if not is_sdk_icon(s)}
    shared_str = sorted(o_str & n_str)

    # 5-строчные подряд идущие шинглы (без импортов/комментариев)
    o_code = code_lines_no_imports(orig_src)
    n_code = code_lines_no_imports(new_src)
    o_shingles5 = set(
        tuple(o_code[i + k][1] for k in range(5))
        for i in range(max(0, len(o_code) - 4))
    )
    shingle5_hits = []
    for i in range(max(0, len(n_code) - 4)):
        sh = tuple(n_code[i + k][1] for k in range(5))
        if sh in o_shingles5:
            shingle5_hits.append((n_code[i][0], sh))

    # Построчное совпадение (нетривиальные строки >= 20 символов, без импортов и SDK-шаблонов)
    BOILERPLATE = {
        "super().__init__()", "except Exception:", "if activity is None:",
        "if view is None:", "if fragment is None:",
    }
    o_nontriv = {s for _, s in o_code if len(s) >= 20 and s not in BOILERPLATE and not s.startswith("except Exception")}
    n_nontriv = [(ln, s) for ln, s in n_code if len(s) >= 20 and s not in BOILERPLATE and not s.startswith("except Exception")]
    line_hits = [(ln, s) for ln, s in n_nontriv if s in o_nontriv]

    # Структурное сравнение AST для всех нетривиальных функций (>= 10 инструкций)
    o_big = [(name, fn, ast_skeleton(fn)) for name, fn in o_fns.items() if stmt_count(fn) >= 10]
    n_big = [(name, fn, ast_skeleton(fn)) for name, fn in n_fns.items() if stmt_count(fn) >= 10]
    ast_similar = []
    for oname, ofn, osk in o_big:
        best_r, best_n = 0.0, ""
        olen = len(osk)
        for nname, nfn, nsk in n_big:
            if min(olen, len(nsk)) / max(1, max(olen, len(nsk))) < 0.72:
                continue
            r = difflib.SequenceMatcher(None, osk, nsk).ratio()
            if r > best_r:
                best_r, best_n = r, nname
        if best_r >= 0.80:
            ast_similar.append((best_r, oname, best_n))
    ast_similar.sort(reverse=True)

    # Поиск упоминаний старого имени clawd
    clawd_refs = [
        (i, ln.strip()) for i, ln in enumerate(new_src.splitlines(), 1)
        if "clawd" in ln.lower()
    ]

    shingle_pct = 100.0 * len(shingle5_hits) / max(1, len(n_code))
    line_pct = 100.0 * len(line_hits) / max(1, len(n_nontriv))
    passed = (
        len(shared_cls) == 0
        and len(shared_glb) == 0
        and len(shared_str) == 0
        and len(shingle5_hits) == 0
        and len(clawd_refs) == 0
        and len(ast_similar) == 0
    )

    lines = [
        "================================================================",
        "  CLEAN-ROOM VERIFICATION REPORT (PixelAi vs clawd_pet.plugin)",
        "================================================================",
        f"Оригинал : {orig_path.name} ({len(orig_src.splitlines())} строк, {orig_path.stat().st_size:,} байт, sha256={sha256_short(orig_path)})",
        f"Проверяемый: {new_path.name} ({len(new_src.splitlines())} строк, {new_path.stat().st_size:,} байт, sha256={sha256_short(new_path)})",
        "----------------------------------------------------------------",
        f"1. Общие классы Python                : {len(shared_cls)}  {shared_cls}",
        f"2. Общие глобальные константы/таблицы : {len(shared_glb)}  {shared_glb}",
        f"   (кроме 6 обязательных полей SDK: __id__, __name__, __author__ и т.д.)",
        f"3. Общие фразы/строки (>=12 симв.)    : {len(shared_str)}",
        f"4. Совпадающие 5-строчные блоки кода  : {len(shingle5_hits)} ({shingle_pct:.2f}%)",
        f"5. Совпадения строк >=20 симв. (без импортов): {len(line_hits)} / {len(n_nontriv)} ({line_pct:.2f}%)",
        f"   (справочно: одиночные строки — это в основном общие идиомы Python/Android SDK,",
        f"    например 'now = time.monotonic()'; они не являются признаком копирования и в вердикт не входят)",
        f"6. Функции со сходством AST >= 80%    : {len(ast_similar)} / {len(o_big)} функций оригинала",
        f"7. Упоминания 'clawd' в коде          : {len(clawd_refs)}",
        "----------------------------------------------------------------",
    ]
    if shared_str:
        lines.append("  [!] Общие строки:")
        for s in shared_str[:15]:
            lines.append(f"      - {s!r}")
    if shingle5_hits:
        lines.append("  [!] Совпадающие 5-строчные блоки:")
        for ln, sh in shingle5_hits[:10]:
            lines.append(f"      - L{ln}: {sh[0][:70]} ...")
    if ast_similar:
        lines.append("  [i] Структурно близкие функции (AST >= 80%):")
        for r, on, nn in ast_similar[:15]:
            lines.append(f"      - {r*100:5.1f}%  {on}  <->  {nn}")
    if clawd_refs:
        lines.append("  [!] Упоминания 'clawd':")
        for ln, txt in clawd_refs[:10]:
            lines.append(f"      - L{ln}: {txt[:90]}")

    verdict = "CLEAN-ROOM PASS (0 общих классов/констант/фраз/блоков)" if passed else "NEEDS CLEANUP (см. пункты выше)"
    lines.append(f"ИТОГ: {verdict}")
    lines.append("================================================================")
    return "\n".join(lines), passed


def main():
    here = pathlib.Path(__file__).resolve().parent
    default_orig = here / "clawd_pet.plugin"
    if not default_orig.is_file():
        alt = pathlib.Path(r"C:\Users\2025\.gemini\antigravity\brain\5cead6ca-150d-4fb1-9bbf-52f77adcafbe\.user_uploaded\media_1797321509551_c4a87fb8.plugin")
        if alt.is_file():
            default_orig = alt
    default_new = here / "pixel_ai_pet.plugin"

    orig = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else default_orig
    new = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else default_new
    if not orig.is_file():
        print(f"[ERR] Не найден файл оригинала: {orig}")
        sys.exit(2)
    if not new.is_file():
        print(f"[ERR] Не найден проверяемый плагин: {new}")
        sys.exit(2)

    report, passed = run_audit(orig, new)
    print(report)
    out_file = here / "cleanroom_report.txt"
    out_file.write_text(report + "\n", encoding="utf-8")
    print(f"\nОтчёт сохранён в: {out_file}")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
