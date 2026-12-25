from __future__ import annotations

"""Safely rebase the Taiwan Traditional Chinese fork onto the latest upstream release.

The source archive uploaded during bootstrap is expanded on the first run. Later runs
use the source tree committed by the previous successful run. If Git cannot merge the
TW overlay with upstream without conflicts, the job stops before publishing anything.
"""

import argparse
import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import zipfile

UPSTREAM_REPO = "Nekodake/TFT_Decision_Engine"
TW_REPO = "Molopo1114/TDE-Traditional-TW"
UPSTREAM_API = f"https://api.github.com/repos/{UPSTREAM_REPO}/releases/latest"
TW_RELEASE_API = f"https://api.github.com/repos/{TW_REPO}/releases/tags/"
BOOTSTRAP_ZIP_NAMES = ("TDE_TW_ShopHighlight_Fix.zip", "TDE_TW_ShopHighlight_Fix(1).zip", "TDE_TW_Source.zip")
SKIP_ROOT = {".git", ".github", ".venv", "venv", "build", "dist", "__pycache__", ".pytest_cache"}
SKIP_OVERLAY = {"README.md", "USER_GUIDE.md", "LICENSE", "latest_release.json", "tft_assistant/__init__.py", "tft_assistant/updater.py", "tests"}
PHRASE_MAP = (
    ("音乐制作人", "音樂製作人"), ("音乐", "音樂"), ("制作", "製作"), ("日志", "日誌"),
    ("里面", "裡面"), ("里边", "裡邊"), ("后台", "後台"), ("后面", "後面"),
    ("后续", "後續"), ("头发", "頭髮"), ("发展", "發展"), ("干杯", "乾杯"),
    ("干净", "乾淨"), ("面条", "麵條"),
)


def run(
    args: list[str], *, cwd: Path | None = None, check: bool = True,
    stream: bool = False, timeout: int = 600,
) -> subprocess.CompletedProcess:
    print("+", " ".join(args), flush=True)
    if stream:
        result = subprocess.run(
            args, cwd=str(cwd) if cwd else None, text=True, timeout=timeout,
        )
    else:
        result = subprocess.run(
            args, cwd=str(cwd) if cwd else None, text=True, capture_output=True,
            timeout=timeout,
        )
        if result.stdout:
            print(result.stdout, end="", flush=True)
        if result.stderr:
            print(result.stderr, end="", flush=True)
    if check and result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(args)}")
    return result


def http_json(url: str) -> tuple[int, dict | None]:
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "TDE-TW-Updater/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
            return response.status, payload if isinstance(payload, dict) else None
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = None
        return exc.code, payload if isinstance(payload, dict) else None


def version_tuple(value: str) -> tuple[int, ...]:
    numbers = re.findall(r"\d+", str(value or ""))
    return tuple(int(item) for item in numbers[:4])


def app_version_from_source(root: Path) -> str:
    init_file = root / "tft_assistant" / "__init__.py"
    if not init_file.is_file():
        raise RuntimeError("找不到 tft_assistant/__init__.py，無法讀取目前版本。")
    source = init_file.read_text(encoding="utf-8")
    match = re.search(r'^APP_VERSION\s*=\s*[\'"]([^\'"]+)[\'"]', source, flags=re.M)
    if not match:
        raise RuntimeError("無法從 tft_assistant/__init__.py 讀取 APP_VERSION。")
    return match.group(1)


def safe_extract(zip_path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        base = destination.resolve()
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            if target != base and base not in target.parents:
                raise RuntimeError(f"ZIP 含有不安全路徑：{member.filename}")
        archive.extractall(destination)


def copy_tree(source: Path, destination: Path, *, exclude: set[str] | None = None) -> None:
    excluded = exclude or set()
    for child in source.iterdir():
        if child.name in excluded:
            continue
        target = destination / child.name
        if child.is_dir():
            if target.exists() and not target.is_dir():
                target.unlink()
            shutil.copytree(child, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(child, target)


def bootstrap_source(root: Path) -> None:
    if (root / "tft_assistant" / "__init__.py").is_file():
        return
    archive = next((root / name for name in BOOTSTRAP_ZIP_NAMES if (root / name).is_file()), None)
    if archive is None:
        raise RuntimeError("此儲存庫沒有原始碼資料夾，也找不到已上傳的 TDE 台灣繁體版 ZIP。")
    with tempfile.TemporaryDirectory(prefix="tde-tw-bootstrap-") as temp:
        extracted = Path(temp)
        safe_extract(archive, extracted)
        candidates = [p for p in extracted.iterdir() if p.is_dir()]
        source_root = candidates[0] if len(candidates) == 1 else extracted
        if not (source_root / "tft_assistant" / "__init__.py").is_file():
            raise RuntimeError("ZIP 解壓後找不到 TDE 原始碼，請確認上傳的是 Source ZIP。")
        copy_tree(source_root, root, exclude={".git", ".github", "dist", ".venv", "build"})
    archive.unlink(missing_ok=True)
    print(f"Bootstrapped source from {archive.name}", flush=True)


def overlay_taiwan_source(root: Path, upstream_tree: Path) -> None:
    for child in root.iterdir():
        if child.name in SKIP_ROOT or child.name in BOOTSTRAP_ZIP_NAMES:
            continue
        if child.name == "tests":
            locale_test = child / "test_locale_tw.py"
            if locale_test.is_file():
                target_test = upstream_tree / "tests" / locale_test.name
                target_test.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(locale_test, target_test)
            continue
        if child.name in {"README.md", "USER_GUIDE.md", "LICENSE", "latest_release.json", "data", "dist"}:
            continue
        if child.name == "tft_assistant":
            for item in child.iterdir():
                relative = f"tft_assistant/{item.name}"
                if relative in SKIP_OVERLAY or item.name in {"__pycache__", "assets"}:
                    continue
                target = upstream_tree / "tft_assistant" / item.name
                if item.is_dir():
                    shutil.copytree(item, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, target)
            continue
        target = upstream_tree / child.name
        if child.is_dir():
            shutil.copytree(child, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(child, target)


def delocalize_python_literals(root: Path) -> int:
    """Reverse only deterministic S2T text changes before merging functional edits.

    This removes translation-only conflicts while leaving actual Taiwan-specific
    code changes intact for a normal three-way merge against newer upstream code.
    Ambiguous character mappings are deliberately not reversed.
    """
    mapping_path = root / "tft_assistant" / "s2t_char_map.json"
    if not mapping_path.is_file():
        raise RuntimeError("缺少繁體中文轉換表，無法安全分離翻譯差異。")
    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    reverse_candidates: dict[str, set[str]] = {}
    for simplified, traditional in mapping.items():
        simplified, traditional = str(simplified), str(traditional)
        if len(simplified) == 1 and len(traditional) == 1:
            reverse_candidates.setdefault(traditional, set()).add(simplified)
    reverse_map = {traditional: next(iter(values)) for traditional, values in reverse_candidates.items() if len(values) == 1}
    reverse_table = str.maketrans(reverse_map)
    reverse_phrases = tuple((traditional, simplified) for simplified, traditional in reversed(PHRASE_MAP))

    def reverse_translate(value: str) -> str:
        value = value.translate(reverse_table)
        for traditional, simplified in reverse_phrases:
            value = value.replace(traditional, simplified)
        return value

    targets = [root / "app.py"] if (root / "app.py").is_file() else []
    targets.extend((root / "tft_assistant").rglob("*.py"))
    changed_files = 0
    for path in targets:
        if path.name == "locale_tw.py" or "__pycache__" in path.parts:
            continue
        original = path.read_bytes()
        try:
            source = original.decode("utf-8")
            tree = ast.parse(source, filename=str(path))
        except (UnicodeDecodeError, SyntaxError) as exc:
            raise RuntimeError(f"無法解析 Python 檔案 {path}: {exc}") from exc
        lines = source.splitlines(keepends=True)
        starts: list[int] = []
        cursor = 0
        for line in lines:
            starts.append(cursor)
            cursor += len(line.encode("utf-8"))
        replacements: list[tuple[int, int, bytes]] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str) or not node.value:
                continue
            if not re.search(r"[\u3400-\u9fff]", node.value):
                continue
            start = starts[node.lineno - 1] + node.col_offset
            end = starts[node.end_lineno - 1] + node.end_col_offset
            segment = original[start:end].decode("utf-8")
            if _is_url_or_absolute_path(node.value):
                continue
            restored = reverse_translate(segment)
            if restored != segment:
                replacements.append((start, end, restored.encode("utf-8")))
        if replacements:
            updated = bytearray(original)
            for start, end, replacement in sorted(replacements, reverse=True):
                updated[start:end] = replacement
            path.write_bytes(bytes(updated))
            changed_files += 1
    print(f"Reversed deterministic S2T literals in {changed_files} Python files before merge.", flush=True)
    return changed_files


def remove_redundant_shop_scan_refresh(root: Path) -> bool:
    """Remove an obsolete extra refresh appended to drain_shop_scan.

    The main QtApp.drain() loop already refreshes the overlay after draining the
    shop queue. This old extra call breaks lightweight QtApp test doubles.
    """
    path = root / "tft_assistant" / "qt_ui" / "app.py"
    if not path.is_file():
        return False
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        raise RuntimeError(f"無法解析 {path}: {exc}") from exc
    target = next(
        (node for node in ast.walk(tree)
         if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "drain_shop_scan"),
        None,
    )
    if target is None or not target.body:
        return False
    last = target.body[-1]
    is_extra_refresh = (
        isinstance(last, ast.Expr)
        and isinstance(last.value, ast.Call)
        and isinstance(last.value.func, ast.Attribute)
        and isinstance(last.value.func.value, ast.Name)
        and last.value.func.value.id == "self"
        and last.value.func.attr == "update_overlay"
    )
    if not is_extra_refresh:
        return False
    lines = source.splitlines(keepends=True)
    del lines[last.lineno - 1:last.end_lineno]
    path.write_text("".join(lines), encoding="utf-8")
    print("Removed obsolete duplicate update_overlay() at the end of drain_shop_scan().", flush=True)
    return True


def load_translator(root: Path):
    mapping_path = root / "tft_assistant" / "s2t_char_map.json"
    if not mapping_path.is_file():
        raise RuntimeError("缺少繁體中文轉換表 tft_assistant/s2t_char_map.json。")
    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    table = str.maketrans(mapping)

    def translate(value: str) -> str:
        for simplified, traditional in PHRASE_MAP:
            value = value.replace(simplified, traditional)
        return value.translate(table)

    return translate


def _is_url_or_absolute_path(value: str) -> bool:
    value = str(value or "").strip()
    return "://" in value or bool(re.match(r"^(?:[A-Za-z]:[\\/]|\\\\|/|\.\.?[\\/])", value))


def localize_python_literals(root: Path, translate) -> int:
    changed_files = 0
    targets = [root / "app.py"] if (root / "app.py").is_file() else []
    targets.extend((root / "tft_assistant").rglob("*.py"))
    for path in targets:
        if path.name == "locale_tw.py" or "__pycache__" in path.parts:
            continue
        original = path.read_bytes()
        try:
            source = original.decode("utf-8")
            tree = ast.parse(source, filename=str(path))
        except (UnicodeDecodeError, SyntaxError) as exc:
            raise RuntimeError(f"無法解析 Python 檔案 {path}: {exc}") from exc
        lines = source.splitlines(keepends=True)
        starts: list[int] = []
        cursor = 0
        for line in lines:
            starts.append(cursor)
            cursor += len(line.encode("utf-8"))
        replacements: list[tuple[int, int, bytes]] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str) or not node.value:
                continue
            if not re.search(r"[\u3400-\u9fff]", node.value):
                continue
            start = starts[node.lineno - 1] + node.col_offset
            end = starts[node.end_lineno - 1] + node.end_col_offset
            segment = original[start:end].decode("utf-8")
            if _is_url_or_absolute_path(node.value):
                continue
            localized = translate(segment)
            if localized != segment:
                replacements.append((start, end, localized.encode("utf-8")))
        if replacements:
            updated = bytearray(original)
            for start, end, replacement in sorted(replacements, reverse=True):
                updated[start:end] = replacement
            path.write_bytes(bytes(updated))
            changed_files += 1
    return changed_files


def localize_json_values(value, translate):
    if isinstance(value, dict):
        return {key: localize_json_values(item, translate) for key, item in value.items()}
    if isinstance(value, list):
        return [localize_json_values(item, translate) for item in value]
    if isinstance(value, str):
        if _is_url_or_absolute_path(value):
            return value
        return translate(value)
    return value


def localize_docs_and_json(root: Path, translate) -> None:
    for name in ("README.md", "USER_GUIDE.md", "LOCALE_TW.md"):
        path = root / name
        if path.is_file():
            path.write_text(translate(path.read_text(encoding="utf-8")), encoding="utf-8")
    json_files = [root / "latest_release.json", *((root / "tft_assistant" / "assets").rglob("*.json"))]
    for path in json_files:
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            path.write_text(json.dumps(localize_json_values(data, translate), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def set_update_repository(root: Path) -> None:
    path = root / "tft_assistant" / "__init__.py"
    source = path.read_text(encoding="utf-8")
    updated, count = re.subn(r'(?m)^GITHUB_REPO\s*=\s*[\'"][^\'"]+[\'"]', f'GITHUB_REPO = "{TW_REPO}"', source, count=1)
    if count != 1:
        raise RuntimeError("找不到 GITHUB_REPO 設定，無法將程式內更新來源切換到台灣繁體版。")
    path.write_text(updated, encoding="utf-8")


def write_release_notes(root: Path, upstream_release: dict, translate) -> None:
    body = str(upstream_release.get("body") or "本次上游更新已同步至台灣繁體中文版。")
    title = str(upstream_release.get("name") or upstream_release.get("tag_name") or "TDE 更新")
    content = f"# {translate(title)}\n\n{translate(body)}\n\n---\n\n本版本由 TDE 台灣繁體中文版自動同步建置。"
    dist = root / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    (dist / "release_notes_zh_TW.md").write_text(content, encoding="utf-8")
    manifest_path = root / "latest_release.json"
    manifest = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
    manifest["notes"] = translate(body)
    manifest["name"] = f"雲頂決策助手 TDE {upstream_release.get('tag_name', '')} 台灣繁體中文版"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def set_output(name: str, value: str) -> None:
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(f"{name}={value}\n")



def resolve_known_conflicts(upstream_tree: Path, conflict_paths: list[str]) -> bool:
    """Resolve reviewed, file-specific conflicts without choosing an entire old file."""
    strategies = {
        "tft_assistant/artifacts.py": "ours_artifacts",
        "tft_assistant/board_scanner.py": "theirs",
        "tft_assistant/overlay_model.py": "theirs",
        "tft_assistant/qt_ui/overlay.py": "ours",
    }
    if not conflict_paths or any(path not in strategies for path in conflict_paths):
        return False

    for relative in conflict_paths:
        path = upstream_tree / relative
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        output: list[str] = []
        ours: list[str] = []
        theirs: list[str] = []
        mode = "normal"
        resolved_count = 0
        for line in lines:
            if line.startswith("<<<<<<< "):
                if mode != "normal":
                    raise RuntimeError(f"巢狀 Git conflict marker：{relative}")
                ours, theirs, mode = [], [], "ours"
                continue
            if line.startswith("=======") and mode == "ours":
                mode = "theirs"
                continue
            if line.startswith(">>>>>>> ") and mode == "theirs":
                strategy = strategies[relative]
                if strategy in ("ours", "ours_artifacts"):
                    chosen = ours
                else:
                    chosen = theirs
                output.extend(chosen)
                if strategy == "ours_artifacts":
                    output = [
                        item.replace("DA_Artifact_RapidFirecannon", "DA_Artifact_RapidFireCannon")
                        for item in output
                    ]
                mode = "normal"
                resolved_count += 1
                continue
            if mode == "normal":
                output.append(line)
            elif mode == "ours":
                ours.append(line)
            else:
                theirs.append(line)
        if mode != "normal" or resolved_count == 0:
            raise RuntimeError(f"Git conflict markers 格式不完整：{relative}")
        resolved_text = "".join(output)
        if relative == "tft_assistant/board_scanner.py":
            alias_line = "    name = normalized(raw_no_tail or raw)\n"
            alias_hook = (
                alias_line
                + "    if name in _TRAIT_OCR_ALIASES:\n"
                + "        name = _TRAIT_OCR_ALIASES[name]\n"
            )
            if "if name in _TRAIT_OCR_ALIASES" not in resolved_text:
                if alias_line not in resolved_text:
                    raise RuntimeError("上游特性掃描器缺少預期的 trait OCR 正規化位置。")
                resolved_text = resolved_text.replace(alias_line, alias_hook, 1)
        path.write_text(resolved_text, encoding="utf-8", newline="")
        print(f"Resolved {relative} using reviewed strategy: {strategies[relative]}", flush=True)

    run(["git", "add", "--", *conflict_paths], cwd=upstream_tree)
    remaining = run(["git", "diff", "--name-only", "--diff-filter=U"], cwd=upstream_tree).stdout.strip()
    if remaining:
        raise RuntimeError("仍有未解決的 Git 衝突：" + remaining)
    run(["git", "commit", "--no-edit"], cwd=upstream_tree)
    return True

def prepare(root: Path) -> tuple[bool, str]:
    bootstrap_source(root)
    current_version = app_version_from_source(root)

    status, upstream_release = http_json(UPSTREAM_API)
    if status != 200 or not upstream_release:
        raise RuntimeError(f"無法取得原作者最新正式版資訊（HTTP {status}）。")
    latest_tag = str(upstream_release.get("tag_name") or "").strip()
    latest_version = latest_tag.lstrip("vV")
    if not latest_tag or not version_tuple(latest_version):
        raise RuntimeError("原作者最新正式版沒有有效版本號。")

    tw_status, tw_release = http_json(TW_RELEASE_API + latest_tag)
    tw_assets = {str(a.get("name")) for a in (tw_release or {}).get("assets", []) if isinstance(a, dict)}
    has_full = "TDE_Win64_Portable.zip" in tw_assets
    has_patch = "TDE_Patch.zip" in tw_assets
    upstream_is_newer = version_tuple(latest_version) > version_tuple(current_version)
    release_incomplete = tw_status != 200 or not (has_full and has_patch)

    print(f"Current TW source: {current_version}; latest upstream release: {latest_version}", flush=True)
    if not upstream_is_newer and not release_incomplete:
        print("No upstream release to sync and the TW release is already complete.", flush=True)
        return False, current_version

    if upstream_is_newer:
        with tempfile.TemporaryDirectory(prefix="tde-tw-upstream-") as temp:
            upstream_tree = Path(temp) / "upstream"
            run(["git", "clone", f"https://github.com/{UPSTREAM_REPO}.git", str(upstream_tree)])
            run(["git", "fetch", "--tags", "--force", "origin"], cwd=upstream_tree)
            base_tag = f"v{current_version}"

            # Validate the pristine upstream release before applying Taiwan-only
            # code changes or Traditional Chinese data. This keeps upstream tests
            # meaningful while a separate TW smoke/localization suite checks the fork.
            if upstream_is_newer:
                run(["git", "checkout", "--detach", latest_tag], cwd=upstream_tree)
                upstream_requirements = upstream_tree / "requirements.txt"
                if upstream_requirements.is_file():
                    run(["python", "-m", "pip", "install", "-r", str(upstream_requirements)], cwd=upstream_tree, stream=True)
                release_data_script = root / ".github" / "scripts" / "prepare_release_data.py"
                upstream_data_script = upstream_tree / ".github" / "scripts" / "prepare_release_data.py"
                upstream_data_script.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(release_data_script, upstream_data_script)
                run(["python", ".github/scripts/prepare_release_data.py"], cwd=upstream_tree, stream=True)
                test_command = [
                    "python", "-m", "unittest",
                    "tests.test_item_intelligence",
                    "tests.test_artifacts",
                    "tests.test_early_and_unlocks",
                    "tests.test_updater",
                    "tests.test_match_audit_fixes",
                    "-v",
                ]
                test_result = subprocess.run(
                    test_command, cwd=str(upstream_tree), text=True, capture_output=True,
                    env={**os.environ, "PYTHONUTF8": "1", "QT_QPA_PLATFORM": "offscreen"},
                    timeout=600,
                )
                print(test_result.stdout[-12000:], flush=True)
                if test_result.returncode:
                    print(test_result.stderr[-12000:], flush=True)
                    raise RuntimeError(
                        f"原作者 {latest_tag} 的乾淨版本回歸測試失敗，停止套用台灣版及發布。"
                    )
                run(["git", "checkout", "--detach", base_tag], cwd=upstream_tree)
                run(["git", "clean", "-fd"], cwd=upstream_tree)

            delocalize_python_literals(root)
            overlay_taiwan_source(root, upstream_tree)
            run(["git", "config", "user.name", "TDE TW Sync Bot"], cwd=upstream_tree)
            run(["git", "config", "user.email", "tde-tw-sync@users.noreply.github.com"], cwd=upstream_tree)
            run(["git", "add", "-A"], cwd=upstream_tree)
            staged = run(["git", "diff", "--cached", "--quiet"], cwd=upstream_tree, check=False)
            if staged.returncode == 1:
                run(["git", "commit", "-m", "Apply Taiwan Traditional Chinese localization overlay"], cwd=upstream_tree)
            elif staged.returncode != 0:
                raise RuntimeError("無法檢查台灣繁體版覆蓋檔案的 Git 差異。")

            # Never silently prefer upstream or Taiwan code in overlapping hunks.
            # A conflict must stop this run so a maintainer can review it.
            merge = run(["git", "merge", "--no-edit", latest_tag], cwd=upstream_tree, check=False)
            if merge.returncode:
                conflict_result = subprocess.run(
                    ["git", "diff", "--name-only", "--diff-filter=U"],
                    cwd=str(upstream_tree), text=True, capture_output=True,
                )
                conflict_paths = [line.strip() for line in conflict_result.stdout.splitlines() if line.strip()]
                print("Conflicting files: " + ", ".join(conflict_paths), flush=True)
                try:
                    resolved = resolve_known_conflicts(upstream_tree, conflict_paths)
                except Exception:
                    run(["git", "merge", "--abort"], cwd=upstream_tree, check=False)
                    raise
                if not resolved:
                    diagnostic = subprocess.run(
                        ["git", "diff", "--cc", "--unified=4"],
                        cwd=str(upstream_tree), text=True, capture_output=True,
                    )
                    print(diagnostic.stdout[:24000], flush=True)
                    run(["git", "merge", "--abort"], cwd=upstream_tree, check=False)
                    raise RuntimeError(
                        "遇到未經審核的原作者／台灣版程式碼衝突，已停止同步及發布："
                        + (merge.stderr.strip() or merge.stdout.strip() or "未知 Git 錯誤")
                    )

            for child in list(root.iterdir()):
                if child.name in SKIP_ROOT:
                    continue
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            copy_tree(upstream_tree, root, exclude={".git", ".github", "dist", ".venv", "build"})
            (root / ".tw_upstream_version").write_text(latest_tag + "\n", encoding="utf-8")

    (root / ".tw_sync_release.json").write_text(
        json.dumps(upstream_release, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    set_output("needs_upstream_tests", "true" if upstream_is_newer else "false")
    return True, latest_version


def localize(root: Path, latest_version: str) -> str:
    release_path = root / ".tw_sync_release.json"
    if not release_path.is_file():
        raise RuntimeError("找不到同步階段的原作者版本資料，請重新執行同步。")
    upstream_release = json.loads(release_path.read_text(encoding="utf-8"))
    remove_redundant_shop_scan_refresh(root)
    translate = load_translator(root)
    localized_count = localize_python_literals(root, translate)
    localize_docs_and_json(root, translate)
    set_update_repository(root)
    write_release_notes(root, upstream_release, translate)
    version = app_version_from_source(root)
    if version_tuple(version) != version_tuple(latest_version):
        raise RuntimeError(f"同步後程式版本 {version} 與上游版本 {latest_version} 不一致，取消發布。")
    release_path.unlink(missing_ok=True)
    print(f"Localized Python files: {localized_count}; build target: {version}", flush=True)
    return version


def main() -> int:
    parser = argparse.ArgumentParser(description="Synchronize and localize the Taiwan Traditional Chinese TDE fork.")
    parser.add_argument("--phase", choices=("prepare", "localize"), default="prepare")
    args = parser.parse_args()
    root = Path(os.environ.get("GITHUB_WORKSPACE") or Path(__file__).resolve().parents[2]).resolve()

    if args.phase == "prepare":
        has_update, version = prepare(root)
        set_output("has_update", "true" if has_update else "false")
        set_output("version", version)
        return 0

    release_path = root / ".tw_sync_release.json"
    if not release_path.is_file():
        raise RuntimeError("找不到同步階段資料，無法執行繁體中文轉換。")
    upstream_release = json.loads(release_path.read_text(encoding="utf-8"))
    latest_version = str(upstream_release.get("tag_name") or "").lstrip("vV")
    version = localize(root, latest_version)
    set_output("version", version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
