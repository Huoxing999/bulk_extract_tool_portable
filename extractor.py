from __future__ import annotations

import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from scanner import ArchiveItem, classify_archive_entry, iter_related_archive_parts


COMMON_7Z_PATHS = [
    r"C:\Program Files\7-Zip\7z.exe",
    r"C:\Program Files (x86)\7-Zip\7z.exe",
    r"C:\Program Files\WinRAR\WinRAR.exe",
    r"C:\Program Files\PeaZip\res\bin\7z\7z.exe",
]
BUNDLED_7Z_RELATIVE_PATHS = [
    Path("7zip") / "7z.exe",
    Path("7z.exe"),
]
ATTEMPT_TIMEOUT_SECONDS = 10
MAX_NESTED_EXTRACTION_DEPTH = 10


@dataclass(slots=True)
class ExtractionResult:
    source_name: str
    final_path: str
    success: bool
    message: str
    matched_password: str | None = None
    renamed_from: str | None = None


class Extractor:
    def __init__(self, seven_zip_path: str) -> None:
        self.seven_zip_path = self.resolve_7z_path(seven_zip_path)

    @classmethod
    def _bundled_7z_candidates(cls) -> list[Path]:
        base_dirs: list[Path] = []
        if getattr(sys, "frozen", False):
            meipass = getattr(sys, "_MEIPASS", "")
            if meipass:
                base_dirs.append(Path(meipass))
            base_dirs.append(Path(sys.executable).resolve().parent)
        else:
            base_dirs.append(Path(__file__).resolve().parent)

        candidates: list[Path] = []
        for base_dir in base_dirs:
            for relative_path in BUNDLED_7Z_RELATIVE_PATHS:
                candidates.append(base_dir / relative_path)
        return candidates

    @classmethod
    def resolve_7z_path(cls, configured_path: str) -> str:
        candidate = (configured_path or "").strip()
        if candidate and candidate.lower() not in {"7z", "7z.exe"}:
            return candidate

        for bundled_path in cls._bundled_7z_candidates():
            if bundled_path.exists():
                return str(bundled_path)

        path_hit = shutil.which("7z") or shutil.which("7z.exe")
        if path_hit:
            return path_hit

        for common_path in COMMON_7Z_PATHS:
            if Path(common_path).exists():
                return common_path

        return candidate or "7z"

    def check_7z_available(self) -> tuple[bool, str]:
        try:
            completed = subprocess.run(
                [self.seven_zip_path],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except FileNotFoundError:
            return False, f"未找到 7-Zip：{self.seven_zip_path}"
        except Exception as exc:
            return False, f"检测 7-Zip 失败：{exc}"

        output = (completed.stdout + completed.stderr).strip()
        if completed.returncode in {0, 7} or "7-Zip" in output or "WinRAR" in output:
            return True, f"7-Zip 可用：{self.seven_zip_path}"
        return False, output or "7-Zip 不可用"

    def extract_items(
        self,
        items: Iterable[ArchiveItem],
        output_dir: str,
        passwords: list[str],
        password_cache: dict[str, str],
        include_plaintext_password_in_log: bool,
        disguised_suffixes: list[str],
        stop_requested: Callable[[], bool],
        log: Callable[[str], None],
    ) -> list[ExtractionResult]:
        items_list = list(items)
        results: list[ExtractionResult] = []
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        total = len(items_list)
        for index, item in enumerate(items_list, start=1):
            if stop_requested():
                log("用户已停止，后续文件不再处理。")
                break

            log(f"正在处理 {index}/{total}: {item.path.name}")
            ordered_passwords = self._build_password_order(item.path.name, passwords, password_cache)
            result = self._extract_single_item(
                item=item,
                output_dir=output_path,
                passwords=ordered_passwords,
                include_plaintext_password_in_log=include_plaintext_password_in_log,
                disguised_suffixes=disguised_suffixes,
                log=log,
                stop_requested=stop_requested,
                processed_paths=set(),
                depth=0,
            )
            if result.success and result.matched_password:
                password_cache[item.path.name] = result.matched_password
            results.append(result)

        return results

    def _build_password_order(
        self,
        file_name: str,
        passwords: list[str],
        password_cache: dict[str, str],
    ) -> list[str]:
        cached = password_cache.get(file_name)
        ordered: list[str] = []
        if cached:
            ordered.append(cached)
        ordered.extend(password for password in passwords if password and password != cached)
        return ordered

    def _extract_single_item(
        self,
        item: ArchiveItem,
        output_dir: Path,
        passwords: list[str],
        include_plaintext_password_in_log: bool,
        disguised_suffixes: list[str],
        log: Callable[[str], None],
        stop_requested: Callable[[], bool],
        processed_paths: set[Path],
        depth: int,
    ) -> ExtractionResult:
        source_path = item.path
        source_key = source_path.resolve()
        if source_key in processed_paths:
            return ExtractionResult(
                source_name=source_path.name,
                final_path=str(source_path),
                success=False,
                message="检测到重复处理路径，已停止复合解压。",
            )
        processed_paths.add(source_key)

        if item.kind == "disguised_candidate":
            return self._extract_disguised_candidate(
                source_path=source_path,
                output_dir=output_dir,
                passwords=passwords,
                include_plaintext_password_in_log=include_plaintext_password_in_log,
                disguised_suffixes=disguised_suffixes,
                log=log,
                stop_requested=stop_requested,
                processed_paths=processed_paths,
                depth=depth,
            )

        if item.kind == "multipart_archive":
            log(f"{source_path.name} 是分卷首包，7-Zip 会自动读取同目录后续分卷。")

        return self._extract_archive_file(
            archive_path=source_path,
            output_dir=output_dir,
            passwords=passwords,
            include_plaintext_password_in_log=include_plaintext_password_in_log,
            original_name=source_path.name,
            renamed_from=None,
            disguised_suffixes=disguised_suffixes,
            log=log,
            stop_requested=stop_requested,
            processed_paths=processed_paths,
            depth=depth,
        )

    def _extract_disguised_candidate(
        self,
        source_path: Path,
        output_dir: Path,
        passwords: list[str],
        include_plaintext_password_in_log: bool,
        disguised_suffixes: list[str],
        log: Callable[[str], None],
        stop_requested: Callable[[], bool],
        processed_paths: set[Path],
        depth: int,
    ) -> ExtractionResult:
        original_name = source_path.name
        seven_path = source_path.with_suffix(".7z")
        source_path.rename(seven_path)
        log(f"{original_name} 已重命名为 {seven_path.name}，按 7z 尝试。")

        first_result = self._extract_archive_file(
            archive_path=seven_path,
            output_dir=output_dir,
            passwords=passwords,
            include_plaintext_password_in_log=include_plaintext_password_in_log,
            original_name=original_name,
            renamed_from=original_name,
            disguised_suffixes=disguised_suffixes,
            log=log,
            stop_requested=stop_requested,
            processed_paths=processed_paths,
            depth=depth,
        )
        if first_result.success:
            return first_result

        rar_path = seven_path.with_suffix(".rar")
        seven_path.rename(rar_path)
        log(f"{original_name} 作为 7z 失败，已重命名为 {rar_path.name}，按 rar 再试。")

        second_result = self._extract_archive_file(
            archive_path=rar_path,
            output_dir=output_dir,
            passwords=passwords,
            include_plaintext_password_in_log=include_plaintext_password_in_log,
            original_name=original_name,
            renamed_from=original_name,
            disguised_suffixes=disguised_suffixes,
            log=log,
            stop_requested=stop_requested,
            processed_paths=processed_paths,
            depth=depth,
        )
        if second_result.success:
            return second_result

        return ExtractionResult(
            source_name=original_name,
            final_path=str(rar_path),
            success=False,
            message="按 .7z 和 .rar 均未成功解压。",
            renamed_from=original_name,
        )

    def _extract_archive_file(
        self,
        archive_path: Path,
        output_dir: Path,
        passwords: list[str],
        include_plaintext_password_in_log: bool,
        original_name: str,
        renamed_from: str | None,
        disguised_suffixes: list[str],
        log: Callable[[str], None],
        stop_requested: Callable[[], bool],
        processed_paths: set[Path],
        depth: int,
    ) -> ExtractionResult:
        target_dir = output_dir / archive_path.stem
        target_dir.mkdir(parents=True, exist_ok=True)

        if stop_requested():
            return ExtractionResult(
                source_name=original_name,
                final_path=str(archive_path),
                success=False,
                message="用户已停止，未开始当前文件解压。",
                renamed_from=renamed_from,
            )

        log(f"尝试 {archive_path.name}，先按无密码解压。")
        no_password_ok, no_password_detail = self._try_extract_without_password(archive_path, target_dir, log)
        log(no_password_detail)
        if no_password_ok:
            log(f"{archive_path.name} 无密码解压成功。")
            cleanup_messages = self._cleanup_after_success(archive_path, log)
            for cleanup_message in cleanup_messages:
                log(cleanup_message)
            nested_result = self._extract_nested_single_archive(
                target_dir=target_dir,
                passwords=passwords,
                include_plaintext_password_in_log=include_plaintext_password_in_log,
                disguised_suffixes=disguised_suffixes,
                log=log,
                stop_requested=stop_requested,
                processed_paths=processed_paths,
                depth=depth,
            )
            return ExtractionResult(
                source_name=original_name,
                final_path=str(archive_path),
                success=True,
                message=nested_result or f"无密码成功解压到 {target_dir}",
                matched_password=None,
                renamed_from=renamed_from,
            )

        self._clear_directory(target_dir)

        if not passwords:
            try:
                target_dir.rmdir()
            except OSError:
                pass
            return ExtractionResult(
                source_name=original_name,
                final_path=str(archive_path),
                success=False,
                message="无密码失败，且密码列表为空。",
                renamed_from=renamed_from,
            )

        for index, password in enumerate(passwords, start=1):
            if stop_requested():
                self._clear_directory(target_dir)
                try:
                    target_dir.rmdir()
                except OSError:
                    pass
                return ExtractionResult(
                    source_name=original_name,
                    final_path=str(archive_path),
                    success=False,
                    message="用户已停止，密码轮试已中断。",
                    renamed_from=renamed_from,
                )
            label = password if include_plaintext_password_in_log else f"第 {index} 个密码"
            log(f"尝试 {archive_path.name}，使用{label}。")
            password_ok, password_detail = self._try_password(archive_path, target_dir, password, log)
            log(password_detail)
            if password_ok:
                log(f"{archive_path.name} 使用候选密码解压成功。")
                cleanup_messages = self._cleanup_after_success(archive_path, log)
                for cleanup_message in cleanup_messages:
                    log(cleanup_message)
                nested_result = self._extract_nested_single_archive(
                    target_dir=target_dir,
                    passwords=passwords,
                    include_plaintext_password_in_log=include_plaintext_password_in_log,
                    disguised_suffixes=disguised_suffixes,
                    log=log,
                    stop_requested=stop_requested,
                    processed_paths=processed_paths,
                    depth=depth,
                )
                return ExtractionResult(
                    source_name=original_name,
                    final_path=str(archive_path),
                    success=True,
                    message=nested_result or f"成功解压到 {target_dir}",
                    matched_password=password,
                    renamed_from=renamed_from,
                )

            self._clear_directory(target_dir)

        self._clear_directory(target_dir)
        try:
            target_dir.rmdir()
        except OSError:
            pass

        return ExtractionResult(
            source_name=original_name,
            final_path=str(archive_path),
            success=False,
            message="无密码和所有候选密码均尝试失败。",
            renamed_from=renamed_from,
        )

    def _cleanup_after_success(self, archive_path: Path, log: Callable[[str], None]) -> list[str]:
        messages: list[str] = []
        for path in iter_related_archive_parts(archive_path):
            try:
                path.unlink()
                messages.append(f"已删除源压缩包：{path.name}")
            except FileNotFoundError:
                continue
            except OSError as exc:
                messages.append(f"删除源压缩包失败：{path.name}（{exc}）")
        if not messages:
            messages.append(f"未找到可删除的源压缩包：{archive_path.name}")
        return messages

    def _extract_nested_single_archive(
        self,
        target_dir: Path,
        passwords: list[str],
        include_plaintext_password_in_log: bool,
        disguised_suffixes: list[str],
        log: Callable[[str], None],
        stop_requested: Callable[[], bool],
        processed_paths: set[Path],
        depth: int,
    ) -> str | None:
        if depth >= MAX_NESTED_EXTRACTION_DEPTH:
            log(f"已达到复合解压最大层数 {MAX_NESTED_EXTRACTION_DEPTH}，停止继续处理。")
            return f"成功解压到 {target_dir}，已达到复合解压最大层数"

        if stop_requested():
            log("用户已停止，跳过复合解压检查。")
            return f"成功解压到 {target_dir}，但复合解压已跳过"

        children = [child for child in target_dir.iterdir()]
        if len(children) != 1:
            log(f"{target_dir.name} 中共有 {len(children)} 个条目，不满足“只有一个文件”条件，停止复合解压。")
            return None

        only_child = children[0]
        if not only_child.is_file():
            log(f"{target_dir.name} 中唯一条目是文件夹 {only_child.name}，停止复合解压。")
            return None

        nested_kind = classify_archive_entry(only_child, disguised_suffixes)
        if not nested_kind:
            log(f"{target_dir.name} 中唯一文件 {only_child.name} 不是可处理压缩包，停止复合解压。")
            return None

        log(f"{target_dir.name} 中唯一文件 {only_child.name} 仍是可处理压缩包，开始复合解压。")
        nested_item = ArchiveItem(path=only_child, display_name=only_child.name, kind=nested_kind)
        nested_result = self._extract_single_item(
            item=nested_item,
            output_dir=target_dir,
            passwords=passwords,
            include_plaintext_password_in_log=include_plaintext_password_in_log,
            disguised_suffixes=disguised_suffixes,
            log=log,
            stop_requested=stop_requested,
            processed_paths=processed_paths,
            depth=depth + 1,
        )
        if nested_result.success:
            return f"成功解压到 {target_dir}，并完成复合解压：{only_child.name}"
        log(f"复合解压失败：{nested_result.message}")
        return f"成功解压到 {target_dir}，但复合解压失败：{nested_result.message}"

    def _try_extract_without_password(
        self,
        archive_path: Path,
        target_dir: Path,
        log: Callable[[str], None],
    ) -> tuple[bool, str]:
        command = [
            self.seven_zip_path,
            "x",
            str(archive_path),
            f"-o{target_dir}",
            "-bso0",
            "-bsp0",
            "-bse0",
            "-y",
        ]
        return self._run_extract_command(command, target_dir, archive_path.name, "无密码尝试", log)

    def _try_password(
        self,
        archive_path: Path,
        target_dir: Path,
        password: str,
        log: Callable[[str], None],
    ) -> tuple[bool, str]:
        command = [
            self.seven_zip_path,
            "x",
            str(archive_path),
            f"-o{target_dir}",
            f"-p{password}",
            "-bso0",
            "-bsp0",
            "-bse0",
            "-y",
        ]
        return self._run_extract_command(command, target_dir, archive_path.name, "密码尝试", log)

    def _run_extract_command(
        self,
        command: list[str],
        target_dir: Path,
        archive_name: str,
        attempt_label: str,
        log: Callable[[str], None],
    ) -> tuple[bool, str]:
        started_at = time.perf_counter()
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="ignore",
            )
        except Exception as exc:
            elapsed = time.perf_counter() - started_at
            return False, f"{archive_name} 的{attempt_label}启动失败（{elapsed:.1f}秒）：{exc}"

        next_heartbeat = 5.0
        while True:
            returncode = process.poll()
            elapsed = time.perf_counter() - started_at
            if returncode is not None:
                break
            if elapsed >= next_heartbeat:
                log(f"{archive_name} 的{attempt_label}仍在进行中，已等待 {elapsed:.1f} 秒。")
                next_heartbeat += 5.0
            if elapsed >= ATTEMPT_TIMEOUT_SECONDS:
                process.kill()
                _, stderr_output = process.communicate(timeout=5)
                detail = (stderr_output or "").strip()
                if detail:
                    return False, f"{archive_name} 的{attempt_label}超时（{elapsed:.1f}秒，限制 {ATTEMPT_TIMEOUT_SECONDS} 秒）：{detail}"
                return False, f"{archive_name} 的{attempt_label}超时（{elapsed:.1f}秒，限制 {ATTEMPT_TIMEOUT_SECONDS} 秒）。"
            time.sleep(0.2)

        _, stderr_output = process.communicate()
        detail = (stderr_output or "").strip().replace("\r", " ").replace("\n", " ")
        extracted = target_dir.exists() and any(target_dir.iterdir())
        if returncode == 0 and extracted:
            return True, f"{archive_name} 的{attempt_label}完成，用时 {elapsed:.1f} 秒。"

        if detail:
            return False, f"{archive_name} 的{attempt_label}失败，返回码 {returncode}，用时 {elapsed:.1f} 秒：{detail}"
        return False, f"{archive_name} 的{attempt_label}失败，返回码 {returncode}，用时 {elapsed:.1f} 秒。"

    def _clear_directory(self, path: Path) -> None:
        if not path.exists():
            return
        for child in path.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                try:
                    child.unlink()
                except OSError:
                    pass
