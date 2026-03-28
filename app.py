from __future__ import annotations

import queue
import sys
import threading
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk


from config_store import ConfigStore
from extractor import Extractor
from scanner import ArchiveItem, normalize_suffixes, scan_archives


def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_DIR = get_app_dir()
CONFIG_PATH = APP_DIR / "config.json"
LOG_DIR = APP_DIR / "logs"


class BulkExtractorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("批量解压助手")
        self.root.geometry("980x680")
        self.root.minsize(860, 600)

        self.store = ConfigStore(CONFIG_PATH)
        self.config = self.store.load()

        self.archive_items: list[ArchiveItem] = []
        self.log_queue: queue.Queue[str] = queue.Queue()
        self.worker_thread: threading.Thread | None = None
        self.stop_event = threading.Event()

        self.archive_dir_var = tk.StringVar(value=self.config.get("archive_dir", ""))
        self.output_dir_var = tk.StringVar(value=self.config.get("output_dir", ""))
        detected_7z_path = Extractor.resolve_7z_path(self.config.get("seven_zip_path", ""))
        self.config["seven_zip_path"] = detected_7z_path
        self.seven_zip_path_var = tk.StringVar(value=detected_7z_path)
        self.jpg_mode_var = tk.BooleanVar(value=bool(self.config.get("jpg_mode_enabled", True)))
        self.disguised_suffixes_var = tk.StringVar(value=",".join(self.config.get("disguised_suffixes", [".jpg", ".jpeg"])))
        self.log_password_var = tk.BooleanVar(value=bool(self.config.get("log_plaintext_passwords", False)))
        self.status_var = tk.StringVar(value="就绪")

        self._build_ui()
        self._refresh_passwords()
        self._scan_files()
        self.root.after(200, self._flush_log_queue)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=8)
        main.pack(fill="both", expand=True)

        top_action_frame = ttk.Frame(main)
        top_action_frame.pack(fill="x", pady=(0, 6))
        ttk.Button(top_action_frame, text="开始解压", command=self._start_extraction).pack(side="left")
        ttk.Button(top_action_frame, text="停止", command=self._stop_extraction).pack(side="left", padx=6)
        ttk.Button(top_action_frame, text="刷新列表", command=self._scan_files).pack(side="left", padx=6)
        ttk.Button(top_action_frame, text="检查7Z", command=self._check_7z).pack(side="left", padx=6)
        ttk.Button(top_action_frame, text="保存配置", command=self._save_config).pack(side="left", padx=6)
        ttk.Label(top_action_frame, textvariable=self.status_var).pack(side="left", padx=12)

        path_frame = ttk.LabelFrame(main, text="路径设置", padding=8)
        path_frame.pack(fill="x")

        self._build_path_row(path_frame, "压缩包目录", self.archive_dir_var, self._choose_archive_dir, 0)
        self._build_path_row(path_frame, "输出目录", self.output_dir_var, self._choose_output_dir, 1)
        self._build_path_row(path_frame, "7-Zip 路径", self.seven_zip_path_var, self._choose_seven_zip_path, 2)

        option_frame = ttk.Frame(path_frame)
        option_frame.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        ttk.Checkbutton(option_frame, text="启用伪装后缀", variable=self.jpg_mode_var, command=self._on_scan_option_changed).pack(side="left", padx=(0, 8))
        ttk.Label(option_frame, text="后缀").pack(side="left")
        disguised_entry = ttk.Entry(option_frame, textvariable=self.disguised_suffixes_var, width=26)
        disguised_entry.pack(side="left", padx=(4, 8))
        disguised_entry.bind("<FocusOut>", lambda _event: self._on_disguised_suffixes_changed())
        ttk.Checkbutton(option_frame, text="显示明文密码", variable=self.log_password_var, command=self._save_config).pack(side="left")

        center = ttk.Frame(main)
        center.pack(fill="both", expand=True, pady=8)
        center.columnconfigure(0, weight=1)
        center.columnconfigure(1, weight=1)
        center.rowconfigure(0, weight=1)

        password_frame = ttk.LabelFrame(center, text="候选密码", padding=8)
        password_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        password_frame.rowconfigure(0, weight=1)
        password_frame.columnconfigure(0, weight=1)
        password_frame.columnconfigure(1, weight=0)

        self.password_listbox = tk.Listbox(password_frame, activestyle="dotbox")
        self.password_listbox.grid(row=0, column=0, rowspan=3, sticky="nsew")

        password_buttons = ttk.Frame(password_frame)
        password_buttons.grid(row=0, column=1, sticky="ne", padx=(6, 0))
        for column in range(3):
            password_buttons.columnconfigure(column, weight=1)

        ttk.Button(password_buttons, text="新增", command=self._add_password, width=6).grid(row=0, column=0, sticky="ew", padx=1, pady=1)
        ttk.Button(password_buttons, text="编辑", command=self._edit_password, width=6).grid(row=0, column=1, sticky="ew", padx=1, pady=1)
        ttk.Button(password_buttons, text="删除", command=self._delete_password, width=6).grid(row=0, column=2, sticky="ew", padx=1, pady=1)
        ttk.Button(password_buttons, text="上移", command=lambda: self._move_password(-1), width=6).grid(row=1, column=0, sticky="ew", padx=1, pady=1)
        ttk.Button(password_buttons, text="下移", command=lambda: self._move_password(1), width=6).grid(row=1, column=1, sticky="ew", padx=1, pady=1)
        ttk.Button(password_buttons, text="导入", command=self._bulk_import_passwords, width=6).grid(row=1, column=2, sticky="ew", padx=1, pady=1)
        ttk.Button(password_buttons, text="清空", command=self._clear_passwords, width=6).grid(row=2, column=0, columnspan=3, sticky="ew", padx=1, pady=(4, 1))

        file_frame = ttk.LabelFrame(center, text="待处理文件（仅当前目录第一层）", padding=8)
        file_frame.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        file_frame.rowconfigure(0, weight=1)
        file_frame.columnconfigure(0, weight=1)

        columns = ("name", "type")
        self.file_tree = ttk.Treeview(file_frame, columns=columns, show="headings", height=14)
        self.file_tree.heading("name", text="文件名")
        self.file_tree.heading("type", text="类型")
        self.file_tree.column("name", width=320, anchor="w")
        self.file_tree.column("type", width=90, anchor="center")
        self.file_tree.grid(row=0, column=0, sticky="nsew")

        log_frame = ttk.LabelFrame(main, text="日志", padding=8)
        log_frame.pack(fill="both", expand=True)
        log_frame.rowconfigure(0, weight=1)
        log_frame.columnconfigure(0, weight=1)

        self.log_text = tk.Text(log_frame, wrap="word", state="disabled", height=8)
        self.log_text.grid(row=0, column=0, sticky="nsew")

        self.progress_var = tk.StringVar(value="")
        ttk.Label(log_frame, textvariable=self.progress_var).grid(row=1, column=0, sticky="w", pady=(6, 0))

    def _build_path_row(self, parent: ttk.LabelFrame, label: str, variable: tk.StringVar, callback, row: int) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=2)
        entry = ttk.Entry(parent, textvariable=variable)
        entry.grid(row=row, column=1, sticky="ew", padx=6, pady=2)
        entry.bind("<FocusOut>", lambda _event: self._save_config())
        ttk.Button(parent, text="选择", command=callback, width=8).grid(row=row, column=2, pady=2)
        parent.columnconfigure(1, weight=1)

    def _choose_archive_dir(self) -> None:
        selected = filedialog.askdirectory(initialdir=self.archive_dir_var.get() or str(APP_DIR))
        if selected:
            self.archive_dir_var.set(selected)
            self._save_config()
            self._scan_files()

    def _choose_output_dir(self) -> None:
        selected = filedialog.askdirectory(initialdir=self.output_dir_var.get() or str(APP_DIR))
        if selected:
            self.output_dir_var.set(selected)
            self._save_config()

    def _choose_seven_zip_path(self) -> None:
        selected = filedialog.askopenfilename(
            title="选择 7z.exe",
            filetypes=[("7z executable", "7z.exe"), ("Executable", "*.exe"), ("All files", "*.*")],
        )
        if selected:
            self.seven_zip_path_var.set(selected)
            self._save_config()

    def _add_password(self) -> None:
        value = simpledialog.askstring("新增密码", "输入密码：", parent=self.root)
        if value:
            self.config.setdefault("passwords", []).append(value)
            self._refresh_passwords()
            self._save_config()

    def _edit_password(self) -> None:
        selected = self._selected_password_index()
        if selected is None:
            return
        current = self.config["passwords"][selected]
        value = simpledialog.askstring("编辑密码", "修改密码：", initialvalue=current, parent=self.root)
        if value:
            self.config["passwords"][selected] = value
            self._refresh_passwords()
            self.password_listbox.selection_set(selected)
            self._save_config()

    def _delete_password(self) -> None:
        selected = self._selected_password_index()
        if selected is None:
            return
        del self.config["passwords"][selected]
        self._refresh_passwords()
        self._save_config()

    def _clear_passwords(self) -> None:
        passwords = self.config.get("passwords", [])
        if not passwords:
            return
        if not messagebox.askyesno("清空候选密码", "确认清空全部候选密码吗？"):
            return
        self.config["passwords"] = []
        self._refresh_passwords()
        self._save_config()

    def _move_password(self, offset: int) -> None:
        selected = self._selected_password_index()
        if selected is None:
            return
        target = selected + offset
        passwords = self.config["passwords"]
        if target < 0 or target >= len(passwords):
            return
        passwords[selected], passwords[target] = passwords[target], passwords[selected]
        self._refresh_passwords()
        self.password_listbox.selection_set(target)
        self._save_config()

    def _bulk_import_passwords(self) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("批量导入密码")
        dialog.transient(self.root)
        dialog.resizable(True, True)
        dialog.minsize(520, 360)

        self.root.update_idletasks()
        root_x = self.root.winfo_rootx()
        root_y = self.root.winfo_rooty()
        root_width = self.root.winfo_width()
        root_height = self.root.winfo_height()
        dialog_width = min(720, max(520, root_width - 80))
        dialog_height = min(520, max(360, root_height - 120))
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        pos_x = max(20, min(root_x + (root_width - dialog_width) // 2, screen_width - dialog_width - 40))
        pos_y = max(20, min(root_y + (root_height - dialog_height) // 2, screen_height - dialog_height - 60))
        dialog.geometry(f"{dialog_width}x{dialog_height}+{pos_x}+{pos_y}")

        container = ttk.Frame(dialog, padding=10)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(1, weight=1)

        ttk.Label(container, text="每行一个密码，重复项会自动跳过。", anchor="w").grid(row=0, column=0, sticky="ew", pady=(0, 8))

        text_frame = ttk.Frame(container)
        text_frame.grid(row=1, column=0, sticky="nsew")
        text_frame.columnconfigure(0, weight=1)
        text_frame.rowconfigure(0, weight=1)

        text = tk.Text(text_frame, wrap="word")
        text.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(text_frame, orient="vertical", command=text.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        text.configure(yscrollcommand=scrollbar.set)

        button_frame = ttk.Frame(container)
        button_frame.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        button_frame.columnconfigure(0, weight=1)

        def confirm() -> None:
            lines = [line.strip() for line in text.get("1.0", "end").splitlines()]
            new_passwords = [line for line in lines if line]
            if new_passwords:
                existing = self.config.setdefault("passwords", [])
                for item in new_passwords:
                    if item not in existing:
                        existing.append(item)
                self._refresh_passwords()
                self._save_config()
            dialog.destroy()

        ttk.Button(button_frame, text="取消", command=dialog.destroy, width=10).pack(side="right")
        ttk.Button(button_frame, text="导入", command=confirm, width=10).pack(side="right", padx=(0, 8))

        dialog.grab_set()
        text.focus_set()

    def _selected_password_index(self) -> int | None:
        selection = self.password_listbox.curselection()
        if not selection:
            return None
        return int(selection[0])

    def _refresh_passwords(self) -> None:
        self.password_listbox.delete(0, "end")
        for password in self.config.get("passwords", []):
            self.password_listbox.insert("end", password)

    def _on_disguised_suffixes_changed(self) -> None:
        normalized = normalize_suffixes(self.disguised_suffixes_var.get().split(","))
        self.disguised_suffixes_var.set(",".join(normalized))
        self.config["disguised_suffixes"] = normalized
        self._save_config()
        self._scan_files()

    def _on_scan_option_changed(self) -> None:
        self._save_config()
        self._scan_files()

    def _scan_files(self) -> None:
        disguised_suffixes = normalize_suffixes(self.disguised_suffixes_var.get().split(","))
        self.config["disguised_suffixes"] = disguised_suffixes
        self.archive_items = scan_archives(
            self.archive_dir_var.get(),
            self.jpg_mode_var.get(),
            disguised_suffixes,
        )
        for item_id in self.file_tree.get_children():
            self.file_tree.delete(item_id)
        for item in self.archive_items:
            if item.kind == "archive":
                kind_label = "压缩包"
            elif item.kind == "multipart_archive":
                kind_label = "分卷首包"
            else:
                kind_label = "伪装候选"
            self.file_tree.insert("", "end", values=(item.display_name, kind_label))
        self.status_var.set(f"已扫描到 {len(self.archive_items)} 个待处理文件")

    def _check_7z(self) -> None:
        extractor = Extractor(self.seven_zip_path_var.get())
        self.seven_zip_path_var.set(extractor.seven_zip_path)
        self._save_config()
        ok, message = extractor.check_7z_available()
        if ok:
            messagebox.showinfo("7-Zip", message)
        else:
            messagebox.showerror("7-Zip", message)

    def _start_extraction(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            messagebox.showwarning("提示", "任务正在运行中。")
            return

        archive_dir = self.archive_dir_var.get().strip()
        output_dir = self.output_dir_var.get().strip()
        passwords = self.config.get("passwords", [])
        if not archive_dir or not Path(archive_dir).is_dir():
            messagebox.showerror("错误", "请选择有效的压缩包目录。")
            return
        if not output_dir:
            messagebox.showerror("错误", "请选择输出目录。")
            return
        if not self.archive_items:
            messagebox.showwarning("提示", "当前目录没有可处理文件。")
            return

        self._save_config()
        self.stop_event.clear()
        self.status_var.set("处理中...")
        self._append_log("开始批量解压。")
        self.worker_thread = threading.Thread(target=self._run_extraction, daemon=True)
        self.worker_thread.start()

    def _run_extraction(self) -> None:
        extractor = Extractor(self.seven_zip_path_var.get().strip())
        ok, message = extractor.check_7z_available()
        if not ok:
            self.log_queue.put(f"7-Zip 不可用：{message}")
            self.log_queue.put("__TASK_DONE__")
            return

        results = extractor.extract_items(
            items=self.archive_items,
            output_dir=self.output_dir_var.get().strip(),
            passwords=list(self.config.get("passwords", [])),
            password_cache=self.config.setdefault("password_cache", {}),
            include_plaintext_password_in_log=self.log_password_var.get(),
            disguised_suffixes=list(self.config.get("disguised_suffixes", [])),
            stop_requested=self.stop_event.is_set,
            log=self.log_queue.put,
        )
        self._write_run_log(results)
        self._save_config()
        self.log_queue.put(f"本次任务完成，共处理 {len(results)} 个文件。")
        self.log_queue.put("__TASK_DONE__")

    def _stop_extraction(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            self.stop_event.set()
            self._append_log("已请求停止。")
        else:
            self.status_var.set("当前没有运行中的任务")

    def _flush_log_queue(self) -> None:
        while True:
            try:
                message = self.log_queue.get_nowait()
            except queue.Empty:
                break
            if message == "__TASK_DONE__":
                self.status_var.set("就绪")
                self.progress_var.set("")
            else:
                self._append_log(message)
        self.root.after(200, self._flush_log_queue)

    def _append_log(self, message: str) -> None:
        if message.startswith("正在处理 "):
            self.progress_var.set(message)
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{timestamp}] {message}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _write_run_log(self, results) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        path = LOG_DIR / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        lines = []
        for result in results:
            status = "SUCCESS" if result.success else "FAILED"
            rename_note = f" renamed_from={result.renamed_from}" if result.renamed_from else ""
            lines.append(f"{status} file={result.source_name}{rename_note} message={result.message}")
        path.write_text("\n".join(lines), encoding="utf-8")
        self.log_queue.put(f"日志已保存到 {path}")

    def _save_config(self) -> None:
        self.config.update(
            {
                "archive_dir": self.archive_dir_var.get().strip(),
                "output_dir": self.output_dir_var.get().strip(),
                "seven_zip_path": self.seven_zip_path_var.get().strip() or "7z",
                "jpg_mode_enabled": self.jpg_mode_var.get(),
                "disguised_suffixes": normalize_suffixes(self.disguised_suffixes_var.get().split(",")),
                "log_plaintext_passwords": self.log_password_var.get(),
            }
        )
        self.store.save(self.config)

    def _on_close(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            if not messagebox.askyesno("退出", "任务仍在运行，确认退出吗？"):
                return
        self._save_config()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    app = BulkExtractorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
