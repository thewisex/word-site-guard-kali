#!/usr/bin/env python3
"""Kali desktop interface for a private Chromium word/site guard."""

from __future__ import annotations

import shutil
import subprocess
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import messagebox, ttk

from guard_core import (
    API_PORT,
    EXTENSION_DIR,
    GuardState,
    advance_missed_removals,
    install_extension,
    wait_for_api,
)


class WordSiteGuardApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.state = GuardState()

        self.root.title("Word and Site Guard")
        self.root.geometry("680x680")
        self.root.minsize(580, 560)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._build_ui()
        self.refresh_list()
        self.root.rowconfigure(4, weight=1)
        self.root.after(60_000, self._check_deadlines)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(4, weight=1)

        header = ttk.Frame(outer)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="Word and Site Guard", font=("TkDefaultFont", 18, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        self.browser_button = ttk.Button(
            header, text="Set up normal Brave", command=self.setup_normal_brave
        )
        self.browser_button.grid(row=0, column=1, sticky="e")
        ttk.Label(
            outer,
            text=(
                "Add terms, then set up the extension in your regular Brave profile. "
                "Matching URLs and page text are checked there."
            ),
            wraplength=620,
        ).grid(row=1, column=0, sticky="w", pady=(5, 12))

        add_row = ttk.Frame(outer)
        add_row.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        add_row.columnconfigure(0, weight=1)
        self.word_var = tk.StringVar()
        self.word_entry = ttk.Entry(add_row, textvariable=self.word_var)
        self.word_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.word_entry.bind("<Return>", lambda _event: self.add_word())
        ttk.Button(add_row, text="Add blocked word", command=self.add_word).grid(row=0, column=1)

        ttk.Label(outer, text="Blocked list and removal requests", font=("TkDefaultFont", 11, "bold")).grid(
            row=3, column=0, sticky="w", pady=(0, 5)
        )
        self.word_list = ttk.Treeview(outer, columns=("term", "status"), show="headings", selectmode="browse")
        self.word_list.heading("term", text="Word or phrase")
        self.word_list.heading("status", text="Status")
        self.word_list.column("term", width=210, anchor="w")
        self.word_list.column("status", width=390, anchor="w")
        self.word_list.grid(row=4, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=self.word_list.yview)
        scrollbar.grid(row=4, column=1, sticky="ns")
        self.word_list.configure(yscrollcommand=scrollbar.set)
        self.word_list.bind("<<TreeviewSelect>>", lambda _event: self._update_action_buttons())

        actions = ttk.Frame(outer)
        actions.grid(row=5, column=0, sticky="ew", pady=(8, 8))
        self.request_button = ttk.Button(actions, text="Schedule removal (7 days)", command=self.schedule_removal)
        self.request_button.pack(side="left", padx=(0, 6))
        self.confirm_button = ttk.Button(actions, text="Confirm removal today", command=self.confirm_removal)
        self.confirm_button.pack(side="left", padx=6)
        self.cancel_button = ttk.Button(actions, text="Cancel request", command=self.cancel_removal)
        self.cancel_button.pack(side="left", padx=6)

        ttk.Label(
            outer,
            text=(
                "Removal waits: 7 days, then 14, 21, and so on if you miss the scheduled calendar day. "
                "A pending removal can be cancelled at any time. The block stays active until confirmed."
            ),
            wraplength=620,
        ).grid(row=6, column=0, sticky="w", pady=(0, 6))
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(outer, textvariable=self.status_var, wraplength=620).grid(row=7, column=0, sticky="w")

    def _selected_word(self) -> str | None:
        selected = self.word_list.selection()
        return selected[0] if selected else None

    def _update_action_buttons(self) -> None:
        word = self._selected_word()
        if not word:
            for button in (self.request_button, self.confirm_button, self.cancel_button):
                button.state(["disabled"])
            return
        pending = self.state.snapshot()["pending_removals"].get(word)
        self.request_button.state(["!disabled"] if pending is None else ["disabled"])
        self.cancel_button.state(["!disabled"] if pending is not None else ["disabled"])
        due_today = bool(pending and pending.get("due_date") == date.today().isoformat())
        self.confirm_button.state(["!disabled"] if due_today else ["disabled"])

    def refresh_list(self, select_word: str | None = None) -> None:
        snapshot = self.state.snapshot()
        selected = select_word or self._selected_word()
        for item in self.word_list.get_children():
            self.word_list.delete(item)
        for word in sorted(snapshot["words"], key=str.casefold):
            pending = snapshot["pending_removals"].get(word)
            if not pending:
                status = "Blocked"
            elif pending.get("due_date") == date.today().isoformat():
                status = f"Confirm today (waited {pending.get('wait_days')} days)"
            else:
                status = f"Blocked · scheduled {pending.get('due_date')} · {pending.get('wait_days')}-day wait"
            self.word_list.insert("", "end", iid=word, values=(word, status))
        if selected and self.word_list.exists(selected):
            self.word_list.selection_set(selected)
        self._update_action_buttons()

    def add_word(self) -> None:
        try:
            word = self.state.add_word(self.word_var.get())
        except ValueError as error:
            messagebox.showwarning("Cannot add word", str(error), parent=self.root)
            return
        except OSError as error:
            messagebox.showerror("Could not save word", str(error), parent=self.root)
            return
        self.word_var.set("")
        self.refresh_list(select_word=word)
        self.status_var.set(f"Added “{word}”. Brave will sync it before scanning the next page.")

    def schedule_removal(self) -> None:
        word = self._selected_word()
        if not word:
            return
        answer = messagebox.askyesno(
            "Schedule word removal",
            f"“{word}” will remain blocked for seven days.\n\n"
            f"Confirm removal only on {date.fromordinal(date.today().toordinal() + 7)}. "
            "If you miss that calendar day, the next wait increases to 14 days.",
            parent=self.root,
        )
        if not answer:
            return
        try:
            due = self.state.schedule_removal(word)
        except (ValueError, OSError) as error:
            messagebox.showerror("Could not schedule removal", str(error), parent=self.root)
            return
        self.refresh_list(select_word=word)
        self.status_var.set(f"“{word}” remains blocked. Its confirmation date is {due}.")

    def confirm_removal(self) -> None:
        word = self._selected_word()
        if not word:
            return
        if not messagebox.askyesno(
            "Confirm removal",
            f"Remove “{word}” from the block list now?",
            parent=self.root,
        ):
            return
        try:
            self.state.confirm_removal(word)
        except (ValueError, OSError) as error:
            messagebox.showerror("Could not remove word", str(error), parent=self.root)
            return
        self.refresh_list()
        self.status_var.set(f"Removed “{word}” from the block list.")

    def cancel_removal(self) -> None:
        word = self._selected_word()
        if not word:
            return
        try:
            self.state.cancel_removal(word)
        except (ValueError, OSError) as error:
            messagebox.showerror("Could not cancel request", str(error), parent=self.root)
            return
        self.refresh_list(select_word=word)
        self.status_var.set(f"Cancelled removal. “{word}” stays blocked.")

    def setup_normal_brave(self) -> None:
        executable = shutil.which("brave-browser")
        if not executable:
            messagebox.showerror(
                "Browser not found",
                "Brave is not installed. This setup targets your regular Brave profile.",
                parent=self.root,
            )
            return
        try:
            if not wait_for_api():
                raise RuntimeError(
                    "The local guard service is not available. Check that "
                    "word-site-guard.service is running."
                )
            install_extension(API_PORT)
            subprocess.Popen(
                [executable, "brave://extensions/"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except (OSError, RuntimeError) as error:
            messagebox.showerror("Could not prepare Brave", str(error), parent=self.root)
            return
        messagebox.showinfo(
            "Finish one-time Brave setup",
            "Brave's Extensions page is open. In your regular Brave profile:\n\n"
            "1. Turn on Developer mode.\n"
            "2. Click Load unpacked.\n"
            f"3. Select this folder:\n{EXTENSION_DIR}\n\n"
            "The extension has no toolbar button. After loading it once, use normal "
            "Brave as usual. Keep Word and Site Guard running so the local list is available.",
            parent=self.root,
        )
        self.status_var.set("Finish the one-time Load unpacked step in regular Brave.")

    def _check_deadlines(self) -> None:
        try:
            with self.state.lock:
                if advance_missed_removals(self.state.data):
                    self.state.save()
                    self.status_var.set("A missed removal date was extended by another seven days.")
            self.refresh_list()
        except (OSError, ValueError) as error:
            self.status_var.set(f"Could not update removal deadlines: {error}")
        self.root.after(60_000, self._check_deadlines)

    def close(self) -> None:
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    try:
        WordSiteGuardApp(root)
    except Exception as error:
        messagebox.showerror("Word and Site Guard could not start", str(error), parent=root)
        root.destroy()
        raise
    root.mainloop()


if __name__ == "__main__":
    main()
