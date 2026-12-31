"""Sync Lustyx Python core, TextMate grammar/theme, official examples, and mascot icons into the Android project."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = REPO_ROOT.parent / "Lustyx"

PY_ROOT_DIR = REPO_ROOT / "app" / "src" / "main" / "python"
PY_DEST_DIR = PY_ROOT_DIR / "lustyx"
ANDROID_RUNNER_PATH = PY_ROOT_DIR / "android_runner.py"
BUILD_GRADLE_PATH = REPO_ROOT / "app" / "build.gradle.kts"
EDITOR_KT_PATH = (
    REPO_ROOT
    / "app"
    / "src"
    / "main"
    / "java"
    / "io"
    / "github"
    / "zeunb174"
    / "lustyx"
    / "editor"
    / "LustyxEditor.kt"
)
ASSETS_DIR = REPO_ROOT / "app" / "src" / "main" / "assets"
TEXTMATE_DIR = ASSETS_DIR / "textmate"
RES_DIR = REPO_ROOT / "app" / "src" / "main" / "res"
AVATAR_DEST = RES_DIR / "drawable-xhdpi" / "alili_avatar.png"

STDLIB_MODULE_PATHS: tuple[str, ...] = (
    "std/pleasure",
    "std/afterglow",
    "std/pillowtalk",
    "std/smut",
    "std/session",
)

COMMON_STDLIB_HELPERS: tuple[str, ...] = (
    "safewords",
    "limit",
    "edition",
    "platform",
    "ishost",
    "retreat",
    "args",
    "env",
)

EXAMPLE_META: dict[str, tuple[str, str]] = {
    "hello": ("Hello Lustyx", "가장 간단한 빠른 시작 예제"),
    "hello_world": ("Hello, World! 풀 기능", "contract · dom role · @gag · partner 종합"),
    "trial": ("심야의 시련 게임", "swallow() 대화형 텍스트 게임"),
    "demo": ("종합 데모", "Lustyx 문법·컬렉션·OOP·동시성 데모"),
    "multifile": ("멀티파일 모듈 (invite)", "main.lx + atelier.lx 상호 모듈 로드"),
    "concurrency_inspector": ("동시성 워커 데모", "partner · orgy · cuffs 멀티스레드 실행"),
}

ADAPTIVE_SIZES: dict[str, int] = {
    "mipmap-mdpi": 108,
    "mipmap-hdpi": 162,
    "mipmap-xhdpi": 216,
    "mipmap-xxhdpi": 324,
    "mipmap-xxxhdpi": 432,
}

LEGACY_SIZES: dict[str, int] = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}


def _remove_pycache_dirs(root: Path) -> None:
    if not root.exists():
        return
    for pycache in sorted(root.rglob("__pycache__"), reverse=True):
        if pycache.is_dir():
            shutil.rmtree(pycache)


def sync_python_core(source_root: Path) -> tuple[int, str]:
    src_pkg = source_root / "lustyx"
    if not src_pkg.is_dir():
        raise FileNotFoundError(f"lustyx package directory not found: {src_pkg}")

    PY_DEST_DIR.mkdir(parents=True, exist_ok=True)
    src_files = {p.name: p for p in src_pkg.glob("*.py") if p.is_file()}
    if not src_files:
        raise FileNotFoundError(f"No .py files found in: {src_pkg}")

    for existing in list(PY_DEST_DIR.glob("*.py")):
        if existing.name not in src_files:
            existing.unlink()

    for name, src_path in sorted(src_files.items()):
        shutil.copy2(src_path, PY_DEST_DIR / name)

    _remove_pycache_dirs(PY_ROOT_DIR)

    init_text = (PY_DEST_DIR / "__init__.py").read_text(encoding="utf-8")
    ver_match = re.search(r'^__version__\s*=\s*"([^"]+)"', init_text, re.MULTILINE)
    if not ver_match:
        raise RuntimeError(f"Could not find __version__ in {PY_DEST_DIR / '__init__.py'}")
    version = ver_match.group(1)

    return len(src_files), version


def sync_versions(version: str) -> None:
    gradle_text = BUILD_GRADLE_PATH.read_text(encoding="utf-8")
    new_gradle, gradle_count = re.subn(
        r'^(\s*versionName\s*=\s*)"[^"]*"',
        rf'\g<1>"{version}"',
        gradle_text,
        count=1,
        flags=re.MULTILINE,
    )
    if gradle_count != 1:
        raise RuntimeError(f"Could not update versionName in {BUILD_GRADLE_PATH}")
    if new_gradle != gradle_text:
        BUILD_GRADLE_PATH.write_text(new_gradle, encoding="utf-8")

    runner_text = ANDROID_RUNNER_PATH.read_text(encoding="utf-8")
    new_runner, runner_count = re.subn(
        r'^(.*?Lustyx\s+v)\d+\.\d+\.\d+',
        rf'\g<1>{version}',
        runner_text,
        count=1,
        flags=re.MULTILINE,
    )
    if runner_count != 1:
        raise RuntimeError(f"Could not update version docstring in {ANDROID_RUNNER_PATH}")
    if new_runner != runner_text:
        ANDROID_RUNNER_PATH.write_text(new_runner, encoding="utf-8")


def _format_kotlin_word_lines(items: list[str], indent: str = "    ", max_per_line: int = 8) -> list[str]:
    lines: list[str] = []
    for i in range(0, len(items), max_per_line):
        chunk = ", ".join(f'"{w}"' for w in items[i : i + max_per_line])
        lines.append(f"{indent}{chunk},")
    return lines


def sync_completion_words(source_root: Path) -> int:
    prev_dont_write = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    src_str = str(source_root)
    sys.path.insert(0, src_str)
    try:
        import importlib.util  # noqa: PLC0415

        spec_path = source_root / "lustyx" / "spec.py"
        if not spec_path.is_file():
            raise FileNotFoundError(f"Missing SSOT spec file: {spec_path}")
        mod_spec = importlib.util.spec_from_file_location("_lustyx_sync_spec", spec_path)
        if mod_spec is None or mod_spec.loader is None:
            raise RuntimeError(f"Failed to load spec module: {spec_path}")
        spec_mod = importlib.util.module_from_spec(mod_spec)
        mod_spec.loader.exec_module(spec_mod)
    finally:
        if sys.path and sys.path[0] == src_str:
            sys.path.pop(0)
        sys.dont_write_bytecode = prev_dont_write

    seen: set[str] = set()

    def take(words: list[str] | tuple[str, ...]) -> list[str]:
        out: list[str] = []
        for w in words:
            if w not in seen:
                seen.add(w)
                out.append(w)
        return out

    keywords = take(spec_mod.ALL_KEYWORDS)
    decorators_and_builtins = take(("@gag", "@blindfold", *spec_mod.ALL_BUILTINS))
    types = take(spec_mod.BUILTIN_TYPE_NAMES)
    error_types = take(spec_mod.ALL_ERROR_NAMES)
    stdlib_mods = take(STDLIB_MODULE_PATHS)
    methods = take((*spec_mod.KNOWN_METHODS, *spec_mod.MAGIC_METHODS))
    stdlib_helpers = take(COMMON_STDLIB_HELPERS)

    kt_lines = [
        "val LUSTYX_COMPLETION_WORDS: Array<String> = arrayOf(",
        f"    // Keywords ({len(keywords)})",
        *_format_kotlin_word_lines(keywords),
        f"    // Decorators & Builtins ({len(spec_mod.ALL_BUILTINS)})",
        *_format_kotlin_word_lines(decorators_and_builtins),
        f"    // Types ({len(types)})",
        *_format_kotlin_word_lines(types),
        f"    // Exception Types ({len(error_types)})",
        *_format_kotlin_word_lines(error_types, max_per_line=4),
        "    // Standard library modules",
        *_format_kotlin_word_lines(stdlib_mods, max_per_line=5),
        "    // Common Lustyx methods & magic hooks",
        *_format_kotlin_word_lines(methods),
        "    // Common stdlib helpers",
        *_format_kotlin_word_lines(stdlib_helpers),
        ")",
    ]
    replacement = "\n".join(kt_lines)

    editor_text = EDITOR_KT_PATH.read_text(encoding="utf-8")
    new_editor, count = re.subn(
        r"val LUSTYX_COMPLETION_WORDS: Array<String> = arrayOf\(.*?\n\)",
        lambda _m: replacement,
        editor_text,
        count=1,
        flags=re.DOTALL,
    )
    if count != 1:
        raise RuntimeError(f"Could not locate LUSTYX_COMPLETION_WORDS in {EDITOR_KT_PATH}")
    if new_editor != editor_text:
        EDITOR_KT_PATH.write_text(new_editor, encoding="utf-8")
    return len(seen)


def sync_textmate(source_root: Path) -> None:
    vscode_dir = source_root / "lustyx-vscode"
    copies = [
        (
            vscode_dir / "syntaxes" / "lustyx.tmLanguage.json",
            TEXTMATE_DIR / "lustyx" / "syntaxes" / "lustyx.tmLanguage.json",
        ),
    ]
    for src, dst in copies:
        if not src.is_file():
            raise FileNotFoundError(f"Missing TextMate source asset: {src}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    # Copy language-configuration.json and normalize object lineComment -> string for sora-editor/tm4e
    lang_cfg_src = vscode_dir / "language-configuration.json"
    lang_cfg_dst = TEXTMATE_DIR / "lustyx" / "language-configuration.json"
    if not lang_cfg_src.is_file():
        raise FileNotFoundError(f"Missing TextMate source asset: {lang_cfg_src}")
    lang_cfg_data = json.loads(lang_cfg_src.read_text(encoding="utf-8"))
    comments = lang_cfg_data.get("comments")
    if isinstance(comments, dict):
        lc = comments.get("lineComment")
        if isinstance(lc, dict) and isinstance(lc.get("comment"), str):
            comments["lineComment"] = lc["comment"]
    lang_cfg_dst.parent.mkdir(parents=True, exist_ok=True)
    lang_cfg_dst.write_text(json.dumps(lang_cfg_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Copy Alili Dark theme and inject mobile indent-guide & suggest colors if absent upstream
    theme_src = vscode_dir / "themes" / "alili-color-theme.json"
    theme_dst = TEXTMATE_DIR / "themes" / "alili-dark.json"
    if not theme_src.is_file():
        raise FileNotFoundError(f"Missing TextMate source asset: {theme_src}")
    theme_data = json.loads(theme_src.read_text(encoding="utf-8"))
    colors = theme_data.setdefault("colors", {})
    mobile_defaults = {
        "editorIndentGuide.background": "#261E2E",
        "editorIndentGuide.activeBackground": "#6B3858",
        "editorSuggestWidget.background": "#19151D",
        "editorSuggestWidget.foreground": "#EAE1EE",
        "editorSuggestWidget.selectedBackground": "#31233B",
        "editorSuggestWidget.highlightForeground": "#FF4D8D",
    }
    for key, val in mobile_defaults.items():
        colors.setdefault(key, val)
    theme_dst.parent.mkdir(parents=True, exist_ok=True)
    theme_dst.write_text(json.dumps(theme_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    languages_json = {
        "languages": [
            {
                "grammar": "textmate/lustyx/syntaxes/lustyx.tmLanguage.json",
                "name": "lustyx",
                "scopeName": "source.lustyx",
                "languageConfiguration": "textmate/lustyx/language-configuration.json",
            }
        ]
    }
    languages_path = TEXTMATE_DIR / "languages.json"
    languages_path.parent.mkdir(parents=True, exist_ok=True)
    languages_path.write_text(json.dumps(languages_json, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def sync_examples(source_root: Path) -> int:
    src_str = str(source_root)
    sys.path.insert(0, src_str)
    try:
        from web.builder.examples_data import get_playground_examples  # noqa: PLC0415

        raw_examples = get_playground_examples()
    finally:
        if sys.path and sys.path[0] == src_str:
            sys.path.pop(0)

    items = []
    for ex_id, data in raw_examples.items():
        title, default_subtitle = EXAMPLE_META.get(ex_id, (ex_id, data.get("note", "")))
        subtitle = default_subtitle or data.get("note", "")
        files = data.get("files", {})
        if not isinstance(files, dict) or not files:
            continue
        items.append(
            {
                "id": ex_id,
                "title": title,
                "subtitle": subtitle,
                "entry": data.get("entry") or next(iter(files.keys())),
                "files": {str(k): str(v) for k, v in files.items()},
            }
        )

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = ASSETS_DIR / "examples.json"
    out_path.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(items)


def _remove_obsolete_icon_files() -> None:
    obsolete = [
        RES_DIR / "drawable-nodpi" / "ic_launcher_alili_img.png",
        RES_DIR / "drawable" / "ic_launcher_alili_foreground.xml",
    ]
    for path in obsolete:
        if path.exists():
            path.unlink()

    for density in ADAPTIVE_SIZES:
        d = RES_DIR / density
        for name in ("ic_launcher.webp", "ic_launcher_round.webp"):
            candidate = d / name
            if candidate.exists():
                candidate.unlink()


def sync_icons(source_root: Path) -> None:
    src_logo = source_root / "logo.png"
    if not src_logo.is_file():
        raise FileNotFoundError(f"Missing 4096x4096 mascot logo: {src_logo}")

    _remove_obsolete_icon_files()
    AVATAR_DEST.parent.mkdir(parents=True, exist_ok=True)
    for density in ADAPTIVE_SIZES:
        (RES_DIR / density).mkdir(parents=True, exist_ok=True)

    ps_script = r'''
param(
    [string]$SrcLogo,
    [string]$ResDir,
    [string]$AvatarDest
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

function New-HighQualityBitmap([int]$Width, [int]$Height) {
    $bmp = New-Object System.Drawing.Bitmap($Width, $Height, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $bmp.SetResolution(96, 96)
    return $bmp
}

function Configure-Graphics($g) {
    $g.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
    $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
}

function Save-AdaptiveForeground($srcImg, [string]$OutPath, [int]$Size) {
    $bmp = New-HighQualityBitmap $Size $Size
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    try {
        Configure-Graphics $g
        # Clean sky-to-pink pastel gradient bleed matching logo.png backdrop (zero seam, zero black bars)
        $bgRect = New-Object System.Drawing.Rectangle(0, 0, $Size, $Size)
        $grad = New-Object System.Drawing.Drawing2D.LinearGradientBrush(
            $bgRect,
            [System.Drawing.Color]::FromArgb(255, 116, 202, 229),
            [System.Drawing.Color]::FromArgb(255, 246, 94, 165),
            90.0
        )
        try {
            $g.FillRectangle($grad, $bgRect)
        } finally {
            $grad.Dispose()
        }

        # 72% framing: Android adaptive visible mask is center ~66.7% (16.67%..83.33%)
        # so 72% (14%..86%) keeps 100% of the visible squircle/circle inside logo.png with full head/halo/collar
        $artSize = [int][Math]::Round($Size * 0.72)
        $offset = [int][Math]::Round(($Size - $artSize) / 2.0)
        $destRect = New-Object System.Drawing.Rectangle($offset, $offset, $artSize, $artSize)
        $attrs = New-Object System.Drawing.Imaging.ImageAttributes
        $attrs.SetWrapMode([System.Drawing.Drawing2D.WrapMode]::TileFlipXY)
        try {
            $g.DrawImage($srcImg, $destRect, 0, 0, $srcImg.Width, $srcImg.Height, [System.Drawing.GraphicsUnit]::Pixel, $attrs)
        } finally {
            $attrs.Dispose()
        }
        $bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $g.Dispose()
        $bmp.Dispose()
    }
}

function Save-SquareIcon($srcImg, [string]$OutPath, [int]$Size, [bool]$Round) {
    $bmp = New-HighQualityBitmap $Size $Size
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    try {
        Configure-Graphics $g
        $g.Clear([System.Drawing.Color]::Transparent)
        if ($Round) {
            $clipPath = New-Object System.Drawing.Drawing2D.GraphicsPath
            $clipPath.AddEllipse(0, 0, $Size, $Size)
            $g.SetClip($clipPath)
        }
        $destRect = New-Object System.Drawing.Rectangle(0, 0, $Size, $Size)
        $attrs = New-Object System.Drawing.Imaging.ImageAttributes
        $attrs.SetWrapMode([System.Drawing.Drawing2D.WrapMode]::TileFlipXY)
        try {
            $g.DrawImage($srcImg, $destRect, 0, 0, $srcImg.Width, $srcImg.Height, [System.Drawing.GraphicsUnit]::Pixel, $attrs)
        } finally {
            $attrs.Dispose()
        }
        if ($Round) {
            $g.ResetClip()
            $clipPath.Dispose()
        }
        $bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $g.Dispose()
        $bmp.Dispose()
    }
}

$raw = [System.Drawing.Image]::FromFile($SrcLogo)
# Progressive 2-step pre-downsample from 4096x4096 -> 1024x1024 for razor-sharp mipmaps without aliasing
$mid = New-HighQualityBitmap 1024 1024
$mg = [System.Drawing.Graphics]::FromImage($mid)
try {
    Configure-Graphics $mg
    $attrs = New-Object System.Drawing.Imaging.ImageAttributes
    $attrs.SetWrapMode([System.Drawing.Drawing2D.WrapMode]::TileFlipXY)
    try {
        $mg.DrawImage($raw, (New-Object System.Drawing.Rectangle(0, 0, 1024, 1024)), 0, 0, $raw.Width, $raw.Height, [System.Drawing.GraphicsUnit]::Pixel, $attrs)
    } finally {
        $attrs.Dispose()
    }
} finally {
    $mg.Dispose()
    $raw.Dispose()
}

try {
    $adaptive = @{
        'mipmap-mdpi' = 108
        'mipmap-hdpi' = 162
        'mipmap-xhdpi' = 216
        'mipmap-xxhdpi' = 324
        'mipmap-xxxhdpi' = 432
    }
    foreach ($k in $adaptive.Keys) {
        $out = Join-Path (Join-Path $ResDir $k) 'ic_launcher_foreground_alili.png'
        Save-AdaptiveForeground $mid $out $adaptive[$k]
    }

    $legacy = @{
        'mipmap-mdpi' = 48
        'mipmap-hdpi' = 72
        'mipmap-xhdpi' = 96
        'mipmap-xxhdpi' = 144
        'mipmap-xxxhdpi' = 192
    }
    foreach ($k in $legacy.Keys) {
        $dir = Join-Path $ResDir $k
        Save-SquareIcon $mid (Join-Path $dir 'ic_launcher.png') $legacy[$k] $false
        Save-SquareIcon $mid (Join-Path $dir 'ic_launcher_round.png') $legacy[$k] $true
    }

    Save-SquareIcon $mid $AvatarDest 256 $false
} finally {
    $mid.Dispose()
}
'''

    script_path = REPO_ROOT / "scripts" / "_gen_icons.ps1"
    script_path.write_text(ps_script, encoding="utf-8")
    try:
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                "-SrcLogo",
                str(src_logo),
                "-ResDir",
                str(RES_DIR),
                "-AvatarDest",
                str(AVATAR_DEST),
            ],
            check=True,
        )
    finally:
        if script_path.exists():
            script_path.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync Lustyx assets into the Android project")
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help=f"Path to Lustyx repository root (default: {DEFAULT_SOURCE})",
    )
    args = parser.parse_args()
    source_root = args.source.resolve()

    py_count, version = sync_python_core(source_root)
    sync_versions(version)
    sync_textmate(source_root)
    completion_count = sync_completion_words(source_root)
    example_count = sync_examples(source_root)
    sync_icons(source_root)

    print(f"Synced {py_count} .py files (Lustyx v{version}) -> {PY_DEST_DIR}")
    print(f"Synced versionName & android_runner docstring -> v{version}")
    print(f"Synced TextMate grammar/config/theme -> {TEXTMATE_DIR}")
    print(f"Synced {completion_count} completion words -> {EDITOR_KT_PATH}")
    print(f"Synced {example_count} official examples -> {ASSETS_DIR / 'examples.json'}")
    print(f"Generated crisp Alili mipmap icons (5 densities) + avatar -> {RES_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
