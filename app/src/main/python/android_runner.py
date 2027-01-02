"""Android Chaquopy runtime adapter for Lustyx v0.1.2."""

from __future__ import annotations

import json
from pathlib import Path
import platform
import shutil
import time
from typing import Any, Optional

import lustyx
from lustyx.containers import LustBuiltin
from lustyx.errors import (
    LustError,
    LustExit,
    LustRuntimeError,
    OverstimulatedError,
)
from lustyx.i18n import msg, normalize_lang, use_lang

import android_analyzer


def _emit_to(callback: Any, kind: str, text: str) -> None:
    if callback is None:
        return
    if hasattr(callback, "onEvent"):
        callback.onEvent(kind, text)
    else:
        callback(kind, text)


def _call_swallow(callback: Any, prompt_text: str) -> Any:
    if hasattr(callback, "onSwallow"):
        return callback.onSwallow(prompt_text)
    return callback(prompt_text)


class AndroidInterpreter(lustyx.Interpreter):
    """Native multithreaded Lustyx interpreter wired to Chaquopy callbacks."""

    def __init__(
        self,
        debug: bool = True,
        on_event: Any = None,
        on_swallow: Any = None,
        fs_root: Optional[str | Path] = None,
    ) -> None:
        self._on_event = on_event
        self._on_swallow = on_swallow
        super().__init__(debug=debug, single_thread=False, fs_root=fs_root)

    def _emit(self, kind: str, text: str) -> None:
        _emit_to(self._on_event, kind, text)

    def _emit_stdout(self, text: str) -> None:
        with self._io_lock:
            self._emit("moan", text)

    def _emit_stderr(self, text: str) -> None:
        with self._io_lock:
            cleaned = text[len("[whimper] "):] if text.startswith("[whimper] ") else text
            self._emit("whimper", cleaned)

    def _emit_warning(self, name: str, message: str) -> None:
        with self._io_lock:
            self._emit("warning", f"[{name}] {message}")

    def _emit_moan(self, text: str) -> None:
        with self._io_lock:
            self._emit("moan", text)

    def _emit_whimper(self, text: str) -> None:
        with self._io_lock:
            self._emit("whimper", text)

    def _emit_whisper(self, text: str) -> None:
        with self._io_lock:
            self._emit("whisper", text)

    def _read_stdin(self, prompt_text: str) -> str:
        if self._on_swallow is None:
            raise LustRuntimeError(
                msg(
                    "현재 환경에서는 swallow() 입력 브리지가 연결되어 있지 않습니다.",
                    "swallow() input bridge is not connected in this environment.",
                )
            )
        with self._stdin_lock:
            try:
                value = _call_swallow(self._on_swallow, prompt_text)
            except LustError:
                raise
            except Exception as err:
                raise LustRuntimeError(
                    msg(f"swallow() 입력 오류: {err}", f"swallow() input error: {err}")
                ) from None
            if value is None:
                raise LustRuntimeError(
                    msg("swallow() 입력이 취소되었습니다.", "swallow() input was cancelled.")
                )
            return str(value)

    def _platform_label(self) -> str:
        return "android"

    def _register_std_modules(self) -> None:
        super()._register_std_modules()
        session_mod = self._module_cache.get("std/session")
        if session_mod is not None and "platform" in session_mod.exports:
            session_mod.exports["platform"] = LustBuiltin(
                "session.platform", self._platform_label
            )


def get_runtime_info() -> str:
    return json.dumps(
        {
            "version": lustyx.__version__,
            "pythonVersion": platform.python_version(),
            "platform": "android",
        },
        ensure_ascii=False,
    )


def _error_result(err: LustError, *, elapsed_ms: Optional[float] = None) -> dict[str, Any]:
    is_blindfolded = getattr(err, "_is_blindfolded", False)
    result: dict[str, Any] = {
        "ok": False,
        "exitCode": 1,
        "errorType": err.kind,
        "line": None if is_blindfolded else err.line,
        "file": None if is_blindfolded else (str(err.file) if err.file else None),
        "message": err.raw_message,
        "fullError": str(err),
    }
    if elapsed_ms is not None:
        result["elapsedMs"] = elapsed_ms
    return result


def check_code(
    source: str,
    filename: str = "main.lx",
    lang: str = "ko",
    workspace_files_json: Optional[str] = None,
) -> str:
    effective_lang = normalize_lang(lang, strict=False)
    with use_lang(effective_lang):
        try:
            workspace_files: Optional[dict[str, str]] = None
            if workspace_files_json:
                try:
                    parsed_ws = json.loads(workspace_files_json)
                    if isinstance(parsed_ws, dict) and all(
                        isinstance(k, str) and isinstance(v, str) for k, v in parsed_ws.items()
                    ):
                        workspace_files = parsed_ws
                except (ValueError, TypeError):
                    workspace_files = None
            payload = android_analyzer.analyze_source(
                source,
                filename=filename,
                lang=effective_lang,
                workspace_files=workspace_files,
            )
            return json.dumps(payload, ensure_ascii=False)
        except Exception as exc:
            err_msg = str(exc)
            err_type = exc.__class__.__name__
            return json.dumps(
                {
                    "ok": False,
                    "exitCode": 1,
                    "errorCount": 1,
                    "warningCount": 0,
                    "errorType": err_type,
                    "line": 1,
                    "file": filename,
                    "message": err_msg,
                    "fullError": f"{err_type}: {err_msg}",
                    "diagnostics": [
                        {
                            "severity": "error",
                            "code": "internal-error",
                            "errorType": err_type,
                            "line": 1,
                            "column": 0,
                            "endLine": 1,
                            "endColumn": 0,
                            "startOffset": 0,
                            "endOffset": 1 if source else 0,
                            "message": err_msg,
                            "quickFix": None,
                        }
                    ],
                },
                ensure_ascii=False,
            )


def run_code(
    source: str,
    workspace_dir: str,
    entry_filename: str = "main.lx",
    debug: bool = True,
    lang: str = "ko",
    on_event: Any = None,
    on_swallow: Any = None,
) -> str:
    effective_lang = normalize_lang(lang, strict=False)
    with use_lang(effective_lang):
        started = time.perf_counter()
        result: dict[str, Any] = {
            "ok": True,
            "exitCode": 0,
            "errorType": None,
            "line": None,
            "file": None,
            "message": None,
            "fullError": None,
        }
        try:
            workspace_path = Path(workspace_dir)
            workspace_path.mkdir(parents=True, exist_ok=True)
            entry_path = workspace_path / entry_filename
            entry_path.parent.mkdir(parents=True, exist_ok=True)
            entry_path.write_text(source, encoding="utf-8")

            interp = AndroidInterpreter(
                debug=debug,
                on_event=on_event,
                on_swallow=on_swallow,
                fs_root=workspace_path,
            )
            interp.run_file(entry_path)
        except LustExit as sig:
            result["exitCode"] = int(sig.code)
            result["ok"] = int(sig.code) == 0
        except RecursionError:
            err = OverstimulatedError(
                msg(
                    "호출 또는 표현식 중첩 깊이가 한도를 초과했습니다.",
                    "Call or expression nesting depth exceeded the limit.",
                )
            )
            result = _error_result(err)
            _emit_to(on_event, "error", str(err))
        except LustError as err:
            result = _error_result(err)
            _emit_to(on_event, "error", str(err))
        except Exception as exc:
            full = msg(
                f"내부 런타임 오류 ({exc.__class__.__name__}): {exc}",
                f"Internal runtime error ({exc.__class__.__name__}): {exc}",
            )
            result = {
                "ok": False,
                "exitCode": 1,
                "errorType": exc.__class__.__name__,
                "line": None,
                "file": None,
                "message": str(exc),
                "fullError": full,
            }
            _emit_to(on_event, "error", full)
        finally:
            result["elapsedMs"] = round((time.perf_counter() - started) * 1000.0, 2)
        return json.dumps(result, ensure_ascii=False)


def run_workspace_code(
    files_json: str,
    workspace_dir: str,
    entry_filename: str = "main.lx",
    debug: bool = True,
    lang: str = "ko",
    on_event: Any = None,
    on_swallow: Any = None,
) -> str:
    """Execute an in-memory map of files inside an isolated sandbox directory."""
    effective_lang = normalize_lang(lang, strict=False)
    with use_lang(effective_lang):
        started = time.perf_counter()
        result: dict[str, Any] = {
            "ok": True,
            "exitCode": 0,
            "errorType": None,
            "line": None,
            "file": None,
            "message": None,
            "fullError": None,
        }
        try:
            files = json.loads(files_json)
            if not isinstance(files, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in files.items()
            ):
                raise LustRuntimeError(
                    msg(
                        "유효하지 않은 샌드박스 파일 목록입니다.",
                        "Invalid sandbox files payload.",
                    )
                )

            workspace_path = Path(workspace_dir).resolve()
            if workspace_path.exists():
                shutil.rmtree(workspace_path)
            workspace_path.mkdir(parents=True, exist_ok=True)

            for rel_name, content in files.items():
                cleaned = rel_name.replace("\\", "/").lstrip("/")
                parts = [p for p in cleaned.split("/") if p and p != "."]
                if not parts or any(p == ".." or ":" in p or "\x00" in p for p in parts):
                    raise LustRuntimeError(
                        msg(
                            f"허용되지 않는 샌드박스 파일 이름입니다: {rel_name}",
                            f"Invalid sandbox filename: {rel_name}",
                        )
                    )
                target = workspace_path.joinpath(*parts)
                target.relative_to(workspace_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")

            entry_cleaned = entry_filename.replace("\\", "/").lstrip("/")
            entry_parts = [p for p in entry_cleaned.split("/") if p and p != "."]
            if not entry_parts or any(p == ".." or ":" in p or "\x00" in p for p in entry_parts):
                raise LustRuntimeError(
                    msg(
                        f"허용되지 않는 실행 파일 이름입니다: {entry_filename}",
                        f"Invalid entry filename: {entry_filename}",
                    )
                )
            entry_path = workspace_path.joinpath(*entry_parts)
            entry_path.relative_to(workspace_path)
            if not entry_path.is_file():
                raise LustRuntimeError(
                    msg(
                        f"실행할 파일 '{entry_filename}'을 찾을 수 없습니다.",
                        f"Entry file '{entry_filename}' not found.",
                    )
                )

            interp = AndroidInterpreter(
                debug=debug,
                on_event=on_event,
                on_swallow=on_swallow,
                fs_root=workspace_path,
            )
            interp.run_file(entry_path)
        except LustExit as sig:
            result["exitCode"] = int(sig.code)
            result["ok"] = int(sig.code) == 0
        except RecursionError:
            err = OverstimulatedError(
                msg(
                    "호출 또는 표현식 중첩 깊이가 한도를 초과했습니다.",
                    "Call or expression nesting depth exceeded the limit.",
                )
            )
            result = _error_result(err)
            _emit_to(on_event, "error", str(err))
        except LustError as err:
            result = _error_result(err)
            _emit_to(on_event, "error", str(err))
        except Exception as exc:
            full = msg(
                f"내부 런타임 오류 ({exc.__class__.__name__}): {exc}",
                f"Internal runtime error ({exc.__class__.__name__}): {exc}",
            )
            result = {
                "ok": False,
                "exitCode": 1,
                "errorType": exc.__class__.__name__,
                "line": None,
                "file": None,
                "message": str(exc),
                "fullError": full,
            }
            _emit_to(on_event, "error", full)
        finally:
            result["elapsedMs"] = round((time.perf_counter() - started) * 1000.0, 2)
        return json.dumps(result, ensure_ascii=False)
