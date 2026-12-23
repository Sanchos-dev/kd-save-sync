

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import List, Optional

import savesync_core as core

APP_DIR = core.app_dir()
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
BACKUPS_DIR = os.path.join(APP_DIR, "backups")
EXPORTS_DIR = os.path.join(APP_DIR, "exports")


BG = "#181825"
CARD = "#1e1e2e"
FIELD = "#313244"
FIELD_HOVER = "#45475a"
TEXT = "#cdd6f4"
SUBTEXT = "#a6adc8"
GREEN = "#a6e3a1"
BLUE = "#89b4fa"
RED = "#f38ba8"
YELLOW = "#f9e2af"
ACCENT = "#b4befe"
DARK_TEXT = "#11111b"


class SaveSyncApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"{core.APP_NAME} v{core.APP_VERSION}")
        self.root.geometry("1040x760")
        self.root.minsize(900, 680)
        self.root.configure(bg=BG)

        self.config = core.load_config(CONFIG_PATH)
        self.pc_dir = core.resolve_pc_save_dir(self.config, APP_DIR)
        self.action_buttons: List[tk.Button] = []
        self.backup_detail_var = tk.StringVar(value="")
        self.pc_path_var = tk.StringVar(value="")
        self.pc_status_var = tk.StringVar(value="")

        self._setup_style()
        self._setup_ui()
        self.refresh_pc_status()
        self.refresh_backups_list()

        self.log(f"{core.APP_NAME} v{core.APP_VERSION} started.")
        self.log(f"PC saves folder: {self.pc_dir}")
        self.log(
            "Before every change to PC saves, a backup is created in "
            f"{BACKUPS_DIR}"
        )
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)


    def _setup_style(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=CARD, foreground=TEXT)
        style.configure(
            "TLabel", background=CARD, foreground=TEXT, font=("Segoe UI", 10)
        )
        style.configure(
            "Header.TLabel",
            background=CARD,
            foreground=ACCENT,
            font=("Segoe UI", 12, "bold"),
        )
        style.configure(
            "Hint.TLabel",
            background=CARD,
            foreground=SUBTEXT,
            font=("Segoe UI", 8, "italic"),
        )
        style.configure(
            "Status.TLabel", background=CARD, foreground=GREEN, font=("Segoe UI", 9)
        )
        style.configure(
            "TEntry",
            fieldbackground=FIELD,
            foreground=TEXT,
            insertcolor=TEXT,
            bordercolor=FIELD,
            lightcolor=FIELD,
            darkcolor=FIELD,
        )
        style.map("TEntry", fieldbackground=[("disabled", "#292a3a")])

    @staticmethod
    def _button(
        parent: tk.Widget,
        text: str,
        command,
        bg: str = FIELD,
        fg: str = TEXT,
        hover: Optional[str] = None,
        size: int = 10,
        padx: int = 10,
        pady: int = 6,
    ) -> tk.Button:
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=hover or FIELD_HOVER,
            activeforeground=fg,
            disabledforeground="#7f849c",
            bd=0,
            relief=tk.FLAT,
            cursor="hand2",
            font=("Segoe UI", size, "bold"),
            padx=padx,
            pady=pady,
            highlightthickness=0,
        )
        return btn

    def _card(self, parent: tk.Widget) -> tk.Frame:
        return tk.Frame(
            parent,
            bg=CARD,
            highlightthickness=1,
            highlightbackground="#313244",
            bd=0,
        )


    def _setup_ui(self) -> None:
        root = self.root


        header = tk.Frame(root, bg=BG)
        header.pack(fill=tk.X, padx=16, pady=(14, 6))
        tk.Label(
            header,
            text="🏎️  Keep Driving Save Sync",
            bg=BG,
            fg=TEXT,
            font=("Segoe UI", 18, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            header,
            text=f"v{core.APP_VERSION}  •  PC ⇄ Switch (JKSV)",
            bg=BG,
            fg=SUBTEXT,
            font=("Segoe UI", 9),
        ).pack(side=tk.LEFT, padx=(12, 0), pady=(8, 0))
        tk.Label(
            header,
            text="Made by Sanchos • sanchos.su",
            bg=BG,
            fg=SUBTEXT,
            font=("Segoe UI", 9, "italic"),
        ).pack(side=tk.RIGHT, pady=(8, 0))


        console_card = self._card(root)
        console_card.pack(side=tk.BOTTOM, fill=tk.X, padx=16, pady=(6, 14))
        console_header = tk.Frame(console_card, bg=CARD)
        console_header.pack(fill=tk.X, padx=12, pady=(8, 4))
        ttk.Label(console_header, text="Log", style="Header.TLabel").pack(
            side=tk.LEFT
        )
        tk.Label(
            console_header,
            text="Every save operation is preceded by a backup",
            bg=CARD,
            fg=SUBTEXT,
            font=("Segoe UI", 8, "italic"),
        ).pack(side=tk.RIGHT)

        self.log_area = scrolledtext.ScrolledText(
            console_card,
            bg="#11111b",
            fg=TEXT,
            bd=0,
            insertbackground=TEXT,
            font=("Consolas", 10),
            height=10,
            wrap=tk.WORD,
            padx=8,
            pady=6,
        )
        self.log_area.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))
        self.log_area.configure(state=tk.DISABLED)


        main = tk.Frame(root, bg=BG)
        main.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=16, pady=(4, 0))
        main.columnconfigure(0, weight=1, uniform="cols")
        main.columnconfigure(1, weight=1, uniform="cols")
        main.rowconfigure(0, weight=1)

        left = tk.Frame(main, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right = tk.Frame(main, bg=BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        self._build_local_card(left)
        self._build_ftp_card(left)
        self._build_backups_card(right)

    def _build_local_card(self, parent: tk.Widget) -> None:
        card = self._card(parent)
        card.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(
            card, text="Switch Save Import (Local File)", style="Header.TLabel"
        ).pack(anchor=tk.W, padx=12, pady=(10, 4))

        row = tk.Frame(card, bg=CARD)
        row.pack(fill=tk.X, padx=12)
        row.columnconfigure(0, weight=1)
        self.local_entry = ttk.Entry(row)
        self.local_entry.insert(0, self.config.get("local_save_path", ""))
        self.local_entry.grid(row=0, column=0, sticky=tk.EW)
        self._button(
            row, "📄 File", self.browse_save_file, bg=FIELD, fg=TEXT, size=8, padx=8, pady=4
        ).grid(row=0, column=1, padx=(4, 0))
        self._button(
            row, "📁 Folder", self.browse_save_folder, bg=FIELD, fg=TEXT, size=8, padx=8, pady=4
        ).grid(row=0, column=2, padx=(4, 0))

        ttk.Label(
            card,
            text="JKSV .zip, extracted folder, or savedata.ini",
            style="Hint.TLabel",
        ).pack(anchor=tk.W, padx=12, pady=(3, 6))

        self.local_btn = self._button(
            card,
            "📥 Import Local Save ➔ PC",
            self.run_local_import,
            bg=GREEN,
            fg=DARK_TEXT,
            hover="#b8efb4",
        )
        self.local_btn.pack(fill=tk.X, padx=12, pady=(0, 12))
        self.action_buttons.append(self.local_btn)

    def _build_ftp_card(self, parent: tk.Widget) -> None:
        card = self._card(parent)
        card.pack(fill=tk.BOTH, expand=True)
        ttk.Label(card, text="Switch FTP Sync", style="Header.TLabel").pack(
            anchor=tk.W, padx=12, pady=(10, 4)
        )

        fields = tk.Frame(card, bg=CARD)
        fields.pack(fill=tk.X, padx=12)
        fields.columnconfigure(1, weight=1)

        def add_row(row: int, label: str, value: str) -> ttk.Entry:
            ttk.Label(fields, text=label).grid(
                row=row, column=0, sticky=tk.W, pady=3, padx=(0, 6)
            )
            entry = ttk.Entry(fields)
            entry.insert(0, value)
            entry.grid(row=row, column=1, sticky=tk.EW, pady=3)
            return entry

        self.ip_entry = add_row(0, "IP Switch:", str(self.config.get("switch_ip", "")))
        self.port_entry = add_row(
            1, "FTP Port:", str(self.config.get("ftp_port", 5000))
        )
        self.profile_entry = add_row(
            2, "Profile:", str(self.config.get("profile_name", "user"))
        )
        self.jksv_entry = add_row(
            3, "JKSV Path:", str(self.config.get("jksv_folder", "/JKSV/Keep Driving"))
        )
        ttk.Label(
            card,
            text="Profile is used in the new backup name: \"Name - date.zip\"",
            style="Hint.TLabel",
        ).pack(anchor=tk.W, padx=12, pady=(3, 6))

        btns = tk.Frame(card, bg=CARD)
        btns.pack(fill=tk.X, padx=12, pady=(0, 12))
        self.sync_btn = self._button(
            btns,
            "📥 Switch ➔ PC (FTP)",
            self.run_switch_to_pc,
            bg=GREEN,
            fg=DARK_TEXT,
            hover="#b8efb4",
            size=9,
        )
        self.sync_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 3))
        self.export_btn = self._button(
            btns,
            "📤 PC ➔ Switch (FTP)",
            self.run_pc_to_switch,
            bg=ACCENT,
            fg=DARK_TEXT,
            hover="#c7d1ff",
            size=9,
        )
        self.export_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(3, 0))
        self.action_buttons.extend([self.sync_btn, self.export_btn])

    def _build_backups_card(self, parent: tk.Widget) -> None:
        card = self._card(parent)
        card.pack(fill=tk.BOTH, expand=True)
        ttk.Label(card, text="PC Saves & Backups", style="Header.TLabel").pack(
            anchor=tk.W, padx=12, pady=(10, 4)
        )

        tk.Label(
            card,
            textvariable=self.pc_path_var,
            bg=CARD,
            fg=SUBTEXT,
            font=("Consolas", 8),
            anchor=tk.W,
            justify=tk.LEFT,
            wraplength=440,
        ).pack(fill=tk.X, padx=12)
        tk.Label(
            card,
            textvariable=self.pc_status_var,
            bg=CARD,
            fg=GREEN,
            font=("Segoe UI", 9, "bold"),
            anchor=tk.W,
            justify=tk.LEFT,
            wraplength=440,
        ).pack(fill=tk.X, padx=12, pady=(2, 6))

        path_btns = tk.Frame(card, bg=CARD)
        path_btns.pack(fill=tk.X, padx=12, pady=(0, 8))
        self._button(
            path_btns, "✏️ PC Folder", self.change_pc_dir, bg=FIELD, fg=TEXT, size=8, padx=8, pady=4
        ).pack(side=tk.LEFT, padx=(0, 3))
        self._button(
            path_btns, "📂 Open", self.open_pc_folder, bg=FIELD, fg=TEXT, size=8, padx=8, pady=4
        ).pack(side=tk.LEFT, padx=3)
        self.backup_btn = self._button(
            path_btns, "💾 Backup Now", self.backup_now, bg=BLUE, fg=DARK_TEXT, size=8, padx=8, pady=4
        )
        self.backup_btn.pack(side=tk.RIGHT)
        self.action_buttons.append(self.backup_btn)

        list_frame = tk.Frame(card, bg=CARD)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=12)
        self.backups_listbox = tk.Listbox(
            list_frame,
            bg=FIELD,
            fg=TEXT,
            bd=0,
            highlightthickness=0,
            selectbackground=ACCENT,
            selectforeground=DARK_TEXT,
            font=("Consolas", 9),
            activestyle="none",
            exportselection=False,
        )
        self.backups_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar = ttk.Scrollbar(
            list_frame, orient=tk.VERTICAL, command=self.backups_listbox.yview
        )
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.backups_listbox.config(yscrollcommand=scrollbar.set)
        self.backups_listbox.bind("<<ListboxSelect>>", self._on_backup_select)
        self.backups_listbox.bind("<Double-Button-1>", lambda _e: self.restore_pc_backup())

        tk.Label(
            card,
            textvariable=self.backup_detail_var,
            bg=CARD,
            fg=SUBTEXT,
            font=("Segoe UI", 8),
            anchor=tk.W,
            justify=tk.LEFT,
            wraplength=440,
        ).pack(fill=tk.X, padx=12, pady=(4, 4))

        btns = tk.Frame(card, bg=CARD)
        btns.pack(fill=tk.X, padx=12, pady=(0, 12))
        self.restore_btn = self._button(
            btns, "🔄 Restore", self.restore_pc_backup, bg=ACCENT, fg=DARK_TEXT, size=9
        )
        self.restore_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 3))
        self.delete_btn = self._button(
            btns, "🗑 Delete Backup", self.delete_pc_backup, bg=FIELD, fg=RED, size=9
        )
        self.delete_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(3, 0))
        self.action_buttons.extend([self.restore_btn, self.delete_btn])


    def log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_area.configure(state=tk.NORMAL)
        self.log_area.insert(tk.END, f"[{timestamp}] {message}\n")
        self.log_area.see(tk.END)
        self.log_area.configure(state=tk.DISABLED)
        self.root.update_idletasks()

    def _set_busy(self, busy: bool, note: str = "") -> None:
        for btn in self.action_buttons:
            btn.configure(state=tk.DISABLED if busy else tk.NORMAL)
        if busy and note:
            self.root.configure(cursor="watch")
        else:
            self.root.configure(cursor="")

    def _sync_config_from_ui(self) -> None:
        self.config["local_save_path"] = self.local_entry.get().strip()
        self.config["switch_ip"] = self.ip_entry.get().strip()
        try:
            self.config["ftp_port"] = int(self.port_entry.get().strip())
        except ValueError:
            self.config["ftp_port"] = 5000
            self.port_entry.delete(0, tk.END)
            self.port_entry.insert(0, "5000")
        self.config["profile_name"] = self.profile_entry.get().strip() or "user"
        self.config["jksv_folder"] = self.jksv_entry.get().strip() or "/JKSV/Keep Driving"
        try:
            core.save_config(CONFIG_PATH, self.config)
        except Exception as exc:
            self.log(f"Could not save settings: {exc}")

    def _on_close(self) -> None:
        try:
            self._sync_config_from_ui()
        finally:
            self.root.destroy()

    def _ftp_settings(self):
        ip = self.ip_entry.get().strip()
        try:
            port = int(self.port_entry.get().strip())
        except ValueError:
            raise core.SaveSyncError("FTP port must be a number.")
        if not ip:
            raise core.SaveSyncError("Enter the Switch IP address.")
        return ip, port, self.jksv_entry.get().strip()


    def refresh_pc_status(self) -> None:
        info = core.save_dir_info(self.pc_dir)
        self.pc_path_var.set(f"📁 {self.pc_dir or 'path not detected'}")
        if info["has_save"]:
            try:
                with open(os.path.join(self.pc_dir, core.SAVE_FILE), "rb") as fh:
                    summary = core.summarize_savedata(fh.read(), core.SAVE_FILE)
                progress = f" • {summary.progress}" if summary.progress else ""
                kb = info["size"] / 1024
                self.pc_status_var.set(
                    f"✅ Save found: {kb:.0f} KB{progress} • modified "
                    f"{info['modified'].strftime('%Y-%m-%d %H:%M')}"
                )
            except Exception as exc:
                self.pc_status_var.set(f"⚠️ Save file is invalid: {exc}")
        elif info["exists"]:
            self.pc_status_var.set(
                "⚠️ Folder exists but savedata.ini is missing — run the game or choose the path"
            )
        else:
            self.pc_status_var.set(
                "⚠️ Saves folder not found — choose it manually (✏️ PC Folder)"
            )

    def refresh_backups_list(self) -> None:
        self.backups_listbox.delete(0, tk.END)
        for name in core.list_pc_backups(BACKUPS_DIR):
            self.backups_listbox.insert(tk.END, name)
        self.backup_detail_var.set("")
        self._on_backup_select()

    def _selected_backup(self) -> Optional[str]:
        selection = self.backups_listbox.curselection()
        if not selection:
            return None
        return self.backups_listbox.get(selection[0])

    def _on_backup_select(self, _event=None) -> None:
        name = self._selected_backup()
        if not name:
            count = self.backups_listbox.size()
            self.backup_detail_var.set(
                f"Backups: {count}. Double-click a backup to restore it."
            )
            return
        path = os.path.join(BACKUPS_DIR, name)
        save_path = os.path.join(path, core.SAVE_FILE)
        if not os.path.isfile(save_path):
            self.backup_detail_var.set("Backup has no savedata.ini")
            return
        try:
            with open(save_path, "rb") as fh:
                summary = core.summarize_savedata(fh.read(), core.SAVE_FILE)
            kb = summary.size / 1024
            self.backup_detail_var.set(
                f"Selected backup: {kb:.0f} KB • {summary.progress} • "
                f"{summary.keys} settings"
            )
        except Exception as exc:
            self.backup_detail_var.set(f"Could not read backup: {exc}")


    def browse_save_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Select a JKSV backup or savedata.ini",
            filetypes=[
                ("JKSV backup", "*.zip"),
                ("Keep Driving save", "savedata.ini"),
                ("All files", "*.*"),
            ],
        )
        if path:
            self.local_entry.delete(0, tk.END)
            self.local_entry.insert(0, path)

    def browse_save_folder(self) -> None:
        path = filedialog.askdirectory(title="Select an extracted JKSV backup")
        if path:
            self.local_entry.delete(0, tk.END)
            self.local_entry.insert(0, path)

    def change_pc_dir(self) -> None:
        initial = self.pc_dir if self.pc_dir and os.path.isdir(self.pc_dir) else None

        path = filedialog.askdirectory(
            title="Select the saves folder (…/KeepDriving/savedata)",
            initialdir=initial,
        )
        if not path:
            return
        path = os.path.normpath(path)
        if os.path.basename(path).lower() == "keepdriving" and os.path.isdir(
            os.path.join(path, "savedata")
        ):
            path = os.path.join(path, "savedata")
        self.config["pc_save_dir"] = path
        core.save_config(CONFIG_PATH, self.config)
        self.pc_dir = core.resolve_pc_save_dir(self.config, APP_DIR)
        self.log(f"PC saves folder changed: {self.pc_dir}")
        self.refresh_pc_status()

    def open_pc_folder(self) -> None:
        if not self.pc_dir or not os.path.isdir(self.pc_dir):
            messagebox.showwarning("Folder Not Found", f"Folder does not exist:\n{self.pc_dir}")
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(self.pc_dir)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", self.pc_dir])
            else:
                subprocess.Popen(["xdg-open", self.pc_dir])
        except Exception as exc:
            messagebox.showerror("Error", f"Could not open folder:\n{exc}")

    def backup_now(self) -> None:
        self._sync_config_from_ui()
        self._set_busy(True)
        try:
            path = core.create_pc_backup(self.pc_dir, BACKUPS_DIR, log=self.log)
            if not path:
                self.log("Backup not created: the PC saves folder is empty or missing.")
                messagebox.showwarning(
                    "Backup Not Created",
                    "The PC saves folder is empty or missing.\n"
                    f"{self.pc_dir}",
                )
                return
            self.refresh_backups_list()
            messagebox.showinfo(
                "Backup Created", f"PC saves backed up:\n{os.path.basename(path)}"
            )
        except Exception as exc:
            self.log(f"Backup error: {exc}")
            messagebox.showerror("Backup Error", str(exc))
        finally:
            self._set_busy(False)

    def restore_pc_backup(self) -> None:
        name = self._selected_backup()
        if not name:
            messagebox.showwarning(
                "No Backup Selected", "Choose a backup from the list to restore."
            )
            return
        if not messagebox.askyesno(
            "Restore Backup?",
            f"Restore \"{name}\"?\n\n"
            "Current PC saves will be replaced. A backup of the current saves "
            "is created automatically first.",
        ):
            return
        self._sync_config_from_ui()
        self._set_busy(True)
        try:
            self.log(f"Restoring backup: {name}...")
            core.restore_pc_backup(name, BACKUPS_DIR, self.pc_dir, log=self.log)
            self.refresh_backups_list()
            self.refresh_pc_status()
            messagebox.showinfo(
                "Done", f"Backup restored:\n{name}\n\nStart the game (Steam Cloud disabled)."
            )
        except Exception as exc:
            self.log(f"Restore error: {exc}")
            messagebox.showerror("Restore Error", str(exc))
        finally:
            self._set_busy(False)

    def delete_pc_backup(self) -> None:
        name = self._selected_backup()
        if not name:
            messagebox.showwarning("No Backup Selected", "Choose a backup to delete.")
            return
        if not messagebox.askyesno(
            "Delete Backup?", f"Delete backup \"{name}\" permanently?"
        ):
            return
        try:
            shutil.rmtree(os.path.join(BACKUPS_DIR, name))
            self.log(f"Backup deleted: {name}")
            self.refresh_backups_list()
        except Exception as exc:
            messagebox.showerror("Error", f"Could not delete backup:\n{exc}")


    def _deploy_loaded(self, save: core.SwitchSave, source_label: str) -> None:
        summary = core.summarize_savedata(save.files[core.SAVE_FILE], core.SAVE_FILE)
        self.log(
            f"Loaded save ({source_label}): {summary.size / 1024:.0f} KB, "
            f"{summary.progress}, {summary.keys} settings."
        )
        core.deploy_to_pc(save.files, self.pc_dir, BACKUPS_DIR, log=self.log)
        self.refresh_pc_status()
        self.refresh_backups_list()

    def run_local_import(self) -> None:
        self._sync_config_from_ui()
        src = self.local_entry.get().strip()
        if not src:
            messagebox.showwarning(
                "No File Selected",
                "Choose a JKSV .zip, an extracted folder, or a savedata.ini file.",
            )
            return
        self._set_busy(True)
        try:
            save = core.load_switch_source(src)
            if save.kind == "zip":
                kept = core.save_switch_archive(src, BACKUPS_DIR)
                if kept:
                    self.log(f"Original ZIP kept: {os.path.relpath(kept, APP_DIR)}")
            self._deploy_loaded(save, os.path.basename(save.source.rstrip(os.sep)))
            self.log("[Done] Local Switch save imported to PC.")
            messagebox.showinfo(
                "Import Complete",
                "The Switch save was imported into the PC saves folder.\n\n"
                "Make sure Steam Cloud is disabled before starting the game.",
            )
        except Exception as exc:
            self.log(f"Import error: {exc}")
            messagebox.showerror("Import Error", str(exc))
        finally:
            self._set_busy(False)

    def run_switch_to_pc(self) -> None:
        self._sync_config_from_ui()
        self._set_busy(True)
        try:
            ip, port, jksv = self._ftp_settings()
            self.log("── Switch ➔ PC (FTP) ──")
            name, data, _folder = core.fetch_latest_from_switch(
                ip, port, jksv, log=self.log
            )
            self.log(f"Downloaded backup: {name} ({len(data) / 1024:.0f} KB)")
            saved = core.save_switch_bytes(data, name, BACKUPS_DIR)
            if saved:
                self.log(f"Switch backup copy: {os.path.relpath(saved, APP_DIR)}")
            files, _meta = core.read_savedata_from_zip(data)
            self._deploy_loaded(
                core.SwitchSave(files=files, meta=_meta, source=name, kind="zip"),
                name,
            )
            self.log("[Done] Switch save transferred to PC.")
            messagebox.showinfo(
                "Sync Complete",
                f"Downloaded and installed backup:\n{name}\n\n"
                "Close the game and make sure Steam Cloud is disabled before launching.",
            )
        except Exception as exc:
            self.log(f"Sync error: {exc}")
            messagebox.showerror("Sync Error", str(exc))
        finally:
            self._set_busy(False)

    def run_pc_to_switch(self) -> None:
        self._sync_config_from_ui()
        self._set_busy(True)
        try:
            ip, port, jksv = self._ftp_settings()
            self.log("── PC ➔ Switch ──")
            files = core.read_pc_files(self.pc_dir)
            summary = core.summarize_savedata(files[core.SAVE_FILE], core.SAVE_FILE)
            self.log(
                f"PC save: {summary.size / 1024:.0f} KB, {summary.progress}, "
                f"{summary.keys} settings."
            )

            core.create_pc_backup(self.pc_dir, BACKUPS_DIR, log=self.log)

            template_zips: List[str] = core.list_switch_backup_zips(BACKUPS_DIR)
            local_path = self.local_entry.get().strip()
            if local_path.lower().endswith(".zip") and os.path.isfile(local_path):
                template_zips.insert(0, local_path)
            profile = self.profile_entry.get().strip() or "user"
            zip_path = core.write_export(
                files,
                profile,
                EXPORTS_DIR,
                template_zips=template_zips,
                backups_dir=BACKUPS_DIR,
                log=self.log,
            )
            with open(zip_path, "rb") as fh:
                data = fh.read()

            zip_name = os.path.basename(zip_path)
            try:
                folder = core.upload_zip_to_switch(
                    ip, port, zip_name, data, jksv, log=self.log
                )
                self.log(f"[Done] Backup uploaded to Switch: {folder}/{zip_name}")
                messagebox.showinfo(
                    "Export Complete",
                    f"Backup uploaded to Switch:\n{zip_name}\n\n"
                    "Now open JKSV on the Switch, select Keep Driving, find "
                    "this backup in the list and press Restore.",
                )
            except Exception as ftp_exc:
                self.log(f"FTP unavailable, ZIP kept locally: {ftp_exc}")
                messagebox.showwarning(
                    "ZIP Created, Upload Skipped",
                    "The Switch backup was created, but uploading it via FTP failed:\n"
                    f"{ftp_exc}\n\n"
                    f"File: {zip_path}\n\n"
                    "Copy it manually to /JKSV/Keep Driving/ on the Switch SD card "
                    "and restore it with JKSV.",
                )
        except Exception as exc:
            self.log(f"Export error: {exc}")
            messagebox.showerror("Export Error", str(exc))
        finally:
            self._set_busy(False)


def main() -> None:
    root = tk.Tk()
    SaveSyncApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
