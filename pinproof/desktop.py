"""PinProof desktop. The only inputs are files explicitly picked in this window."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, ttk

from . import __version__
from .desktop_core import (demo_files, make_report, name_choices, new_text,
                           plan_page, review_board, review_files)


NAVY = "#10354b"
MINT = "#79ead1"
TEAL = "#006b68"
MUTED = "#526b7a"
PALE = "#f1f5f7"
WHITE = "#ffffff"
RUST = "#a33b21"
FAMILY = "Microsoft YaHei UI" if sys.platform == "win32" else "TkDefaultFont"


def open_page(path):
    """Only called for HTML created by this app, following an explicit click."""
    if path.suffix.lower() != ".html" or not path.is_file():
        raise ValueError("报告已移走，请重新保存。")
    if sys.platform == "win32":
        os.startfile(str(path.resolve()))
    else:
        import webbrowser
        if not webbrowser.open(path.resolve().as_uri()):
            raise OSError("系统没有找到浏览器。")


def action(parent, text, cmd, *, primary=False, dark=False):
    bg = TEAL if primary else "#224c60" if dark else "#e7eff2"
    fg = WHITE if primary or dark else NAVY
    return tk.Button(parent, text=text, command=cmd, font=(FAMILY, 10, "bold"),
                     bg=bg, fg=fg, activebackground=NAVY, activeforeground=WHITE,
                     disabledforeground="#88a1a5", bd=0, relief="flat", cursor="hand2",
                     highlightthickness=1, highlightbackground=bg, highlightcolor="#ec8b4d",
                     padx=15, pady=7, takefocus=1)


def label(parent, text, size=10, fg=NAVY, strong=False, **extra):
    return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=fg, anchor="w",
                    font=(FAMILY, size, "bold" if strong else "normal"), **extra)


class App:
    def __init__(self, root):
        self.root = root
        self.paths = [None, None, None]
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.busy = False
        self.invalid = ""
        self.result = self.page = None
        self.demo = False
        self.controls = []
        self.board_mode = False
        self.board_path = None
        self.names = tk.StringVar(root)
        self.strict = tk.BooleanVar(root)
        root.title("PinProof   ·   原理图改版复核")
        if sys.platform == "win32":
            root.iconbitmap(default=str(Path(__file__).with_name("pinproof.ico")))
        root.configure(bg=PALE)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Return>", self.on_enter)
        top = tk.Frame(root, bg=NAVY, padx=26, pady=17)
        top.pack(fill="x")
        label(top, "PinProof", 19, MINT, True).pack(side="left")
        label(top, "原理图改版复核", 11, WHITE).pack(side="left", padx=17)
        self.example = action(top, "试跑问题版", lambda: self.sample(False), dark=True)
        self.fixed = action(top, "试跑修复版", lambda: self.sample(True), dark=True)
        self.fixed.pack(side="right")
        self.example.pack(side="right", padx=9)
        self.controls.extend((self.example, self.fixed))

        body = tk.Frame(root, bg=PALE, padx=26, pady=18)
        body.pack(fill="both", expand=True)
        section = tk.Frame(body, bg=PALE)
        section.pack(fill="x", pady=(0, 13))
        self.compare_tab = action(section, "比较两个版本", lambda: self.mode(False), primary=True)
        self.board_tab = action(section, "对照 PCB 焊盘", lambda: self.mode(True))
        self.compare_tab.pack(side="left")
        self.board_tab.pack(side="left", padx=8)
        self.controls.extend((self.compare_tab, self.board_tab))
        label(section, "离线读取  ·  不改图纸", 10, MUTED).pack(side="right")
        holder = tk.Frame(body, bg=WHITE)
        holder.pack(fill="x")
        form = self.compare_form = tk.Frame(holder, bg=WHITE, padx=18, pady=12)
        form.pack(fill="x")
        self.board_form = tk.Frame(holder, bg=WHITE, padx=18, pady=22)
        label(self.board_form, "选择一份同时包含原理图和 PCB 的工程", 12,
              strong=True).pack(anchor="w")
        line = tk.Frame(self.board_form, bg=WHITE)
        line.pack(fill="x", pady=(18, 14))
        self.board_field = tk.Entry(line, state="readonly", readonlybackground=PALE,
                                    relief="flat", font=(FAMILY, 10), width=34, bd=9,
                                    exportselection=False)
        self.board_field.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.board_picker = action(line, "选择工程…", self.pick_board)
        self.board_picker.pack(side="right")
        self.controls.append(self.board_picker)
        label(self.board_form, "按页核对网名与组内引脚。每个空网焊盘分别处理。", 10,
              MUTED).pack(anchor="w")
        form.columnconfigure(1, weight=1)
        self.inputs, self.pickers = [], []
        for i, (title, hint) in enumerate([
            ("旧版", "选择 .eprj3 工程清单或 .esch2 图页"),
            ("新版", "选择改动后的同类型文件"),
            ("改动清单", "选填 · 已确认的改动清单 JSON"),
        ]):
            label(form, title, 10, strong=True).grid(row=i, column=0, sticky="w", padx=(0, 16))
            entry = tk.Entry(form, state="readonly", readonlybackground=PALE, relief="flat",
                             font=(FAMILY, 10), width=34, bd=9, exportselection=False)
            entry.grid(row=i, column=1, sticky="ew", padx=(0, 12), pady=6)
            button = action(form, "选择文件…", lambda index=i: self.pick(index))
            button.grid(row=i, column=2, sticky="ew")
            self.controls.append(button)
            self.pickers.append(button)
            self.inputs.append((entry, hint))
        self.combo_title = label(form, "原理图", 10, strong=True)
        self.combo = ttk.Combobox(form, state="readonly", font=(FAMILY, 10),
                                  width=20, textvariable=self.names)
        self.combo.bind("<<ComboboxSelected>>", lambda _e: self.reset_result())
        self.options = tk.Frame(form, bg=WHITE)
        self.options.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(8, 2))
        self.check = tk.Checkbutton(self.options, text="普通改名也需复核", variable=self.strict,
                                    command=self.reset_result, font=(FAMILY, 10), fg=NAVY,
                                    bg=WHITE, activebackground=WHITE, takefocus=1)
        self.check.pack(side="left")
        self.editor = action(self.options, "用旧版制作清单…", self.create_plan)
        self.editor.pack(side="right")
        self.clear_plan = action(self.options, "移除清单", lambda: self.set_path(2, None))
        self.clear_plan.pack(side="right", padx=9)
        self.controls.extend((self.editor, self.clear_plan, self.check))

        row = tk.Frame(body, bg=PALE)
        row.pack(fill="x", pady=15)
        self.run = action(row, "开始复核", self.start, primary=True)
        self.run.configure(width=14, pady=10)
        self.run.pack(side="right")
        self.reset = action(row, "清空选择", self.clear)
        self.reset.pack(side="right", padx=10)
        self.controls.extend((self.run, self.reset))
        self.hint = label(row, "", 10, MUTED, justify="left", wraplength=400)
        self.hint.pack(side="left", fill="x", expand=True)
        result = tk.Frame(body, bg=WHITE, padx=18, pady=14)
        result.pack(fill="both", expand=True)
        self.export = action(result, "保存并打开报告…", self.save)
        self.export.pack(side="right", padx=(12, 0))
        self.controls.append(self.export)
        self.head = label(result, "", 13, strong=True, wraplength=425, justify="left")
        self.head.pack(anchor="w")
        self.message = label(result, "", 10, MUTED, justify="left", wraplength=455)
        self.message.pack(anchor="w", pady=(5, 0), fill="x", expand=True)
        self.message.bind("<Configure>", self.wrap)
        self.hint.bind("<Configure>", self.wrap)
        label(body, f"PinProof  {__version__}     ·     结果仅供核对改动，电路功能需另行验证。",
              9, MUTED).pack(anchor="w", pady=(12, 0))
        self.clear()
        root.update_idletasks()
        self.root.minsize(max(root.winfo_reqwidth(), root.winfo_pixels("545p")),
                          root.winfo_reqheight() + root.winfo_pixels("16p"))
        self.pickers[0].focus_set()

    def wrap(self, event):
        if event.width > 80 and int(event.widget.cget("wraplength")) != event.width - 4:
            event.widget.configure(wraplength=event.width - 4)

    def on_enter(self, event):
        if isinstance(event.widget, tk.Button):
            event.widget.invoke()
            return "break"

    def display(self, title, detail, ink=NAVY):
        self.head.configure(text=title, fg=ink)
        self.message.configure(text=detail[:280])

    def refresh(self):
        for ctl in self.controls:
            ctl.configure(state="disabled" if self.busy else "normal")
        self.combo.configure(state="disabled" if self.busy else "readonly")
        if self.busy:
            return
        a, b, plan = self.paths
        choose = bool(self.combo.grid_info()) and not self.names.get()
        if (not self.board_path if self.board_mode else not a or not b or self.invalid or choose):
            self.run.configure(state="disabled")
        if not a or choose or self.invalid:
            self.editor.configure(state="disabled")
        if not plan:
            self.clear_plan.configure(state="disabled")
            self.check.pack(side="left")
        else:
            self.check.pack_forget()
        empty = not self.board_path if self.board_mode else not any(self.paths) and not self.strict.get()
        if empty and not self.result and not self.page:
            self.reset.configure(state="disabled")
        if not self.result and not self.page:
            self.export.configure(state="disabled")
        self.export.configure(text="打开已保存的页面" if self.page else "保存并打开报告…")
        self.hint.configure(text="仅检查保存的网络分配，未检查跨页和实际铜线。" if self.board_mode else
                            "请选择要核对的同名原理图。" if choose else
                            "按改动清单复核。漏改和计划外变化都需复核。" if plan else
                            "直接比较两个版本，或选择一份改动清单。")

    def mode(self, board):
        if self.busy or self.board_mode == board:
            return
        self.board_mode = board
        for tab, form, active in ((self.board_tab, self.board_form, board),
                                  (self.compare_tab, self.compare_form, not board)):
            tab.configure(bg=TEAL if active else "#e7eff2", fg=WHITE if active else NAVY,
                          highlightbackground=TEAL if active else "#e7eff2")
            if not active:
                form.pack_forget()
        (self.board_form if board else self.compare_form).pack(fill="x")
        self.example.configure(text="试跑错接版" if board else "试跑问题版")
        self.fixed.configure(text="试跑同步版" if board else "试跑修复版")
        self.run.configure(text="核对焊盘分配" if board else "开始复核")
        self.reset_result()
        (self.board_picker if board else self.pickers[0]).focus_set()

    def pick_board(self):
        name = filedialog.askopenfilename(parent=self.root,
                                         title="选择含 PCB 的工程清单",
                                         filetypes=[("工程清单", "*.eprj3")])
        if name:
            self.board_path = Path(name)
            self.reset_result()

    def reset_result(self):
        self.result = self.page = None
        self.demo = False
        if self.board_mode:
            field = self.board_field
            field.configure(state="normal", fg=NAVY if self.board_path else MUTED)
            field.delete(0, "end")
            field.insert(0, str(self.board_path) if self.board_path else "选择 .eprj3 工程清单")
            field.configure(state="readonly")
            field.xview_moveto(1 if self.board_path else 0)
            self.display("等待核对", "点「核对焊盘分配」开始。" if self.board_path else
                         "首次使用可先试跑右上角的两个合成示例。")
        elif self.invalid:
            self.display("请检查所选文件", self.invalid, RUST)
        elif self.combo.grid_info() and not self.names.get():
            self.display("等待选择", "从原理图列表选定要核对的图纸。")
        elif all(self.paths[:2]):
            self.display("等待复核", "点「开始复核」检查上方所选的两个版本。")
        else:
            self.display("等待复核", "首次使用可先试跑右上角的两个合成示例。")
        self.refresh()

    def clear(self):
        if self.board_mode:
            self.board_path = None
            self.reset_result()
            return
        self.paths = [None, None, None]
        self.strict.set(False)
        self.refresh_inputs()

    def pick(self, index):
        kind = [("改动清单", "*.json")] if index == 2 else [
            ("工程清单或单页", ("*.eprj3", "*.esch2")), ("工程清单", "*.eprj3"), ("单页", "*.esch2")]
        filename = filedialog.askopenfilename(parent=self.root, filetypes=kind,
                                             title=["选择旧版", "选择新版", "选择改动清单"][index])
        if filename:
            self.set_path(index, Path(filename))

    def set_path(self, index, path):
        if index == 0 and path != self.paths[0]:
            self.paths[2] = None  # A previous plan may not describe the next baseline.
        self.paths[index] = path
        self.refresh_inputs(reload_names=index != 2)

    def refresh_inputs(self, reload_names=True):
        for value, (field, hint) in zip(self.paths, self.inputs):
            field.configure(state="normal", fg=NAVY if value else MUTED)
            field.delete(0, "end")
            field.insert(0, str(value) if value else hint)
            field.configure(state="readonly")
            field.xview_moveto(1 if value else 0)
        if reload_names:
            self.names.set("")
            self.combo.grid_remove()
            self.combo_title.grid_remove()
            self.invalid = ""
            try:
                choices = name_choices(*self.paths[:2])
            except (OSError, ValueError, RecursionError, ArithmeticError) as exc:
                self.invalid = str(exc) or "文件无法读取，请重新选择。"
                self.reset_result()
                return
            if choices:
                self.combo.configure(values=choices)
                self.combo_title.grid(row=3, column=0, sticky="w")
                self.combo.grid(row=3, column=1, sticky="ew", padx=(0, 12), pady=6)
                if len(choices) == 1:
                    self.names.set(choices[0])
        self.reset_result()

    def work(self, job, done, message):
        if self.busy:
            return
        self.busy = True
        self.result = self.page = None
        self.display(message, "正在读取本地数据…", TEAL)
        self.refresh()
        future = self.pool.submit(job)

        def poll():
            if not future.done():
                self.root.after(50, poll)
                return
            self.busy = False
            try:
                done(future.result())
            except Exception as exc:
                self.display("无法判定", str(exc) or "请核对所选文件。", RUST)
            self.refresh()
        self.root.after(50, poll)

    def start(self):
        if self.board_mode:
            source = self.board_path
            if source and not self.busy:
                self.demo = False
                self.work(lambda: review_board(source), self.show, "正在逐页核对焊盘分配")
            return
        a, b, plan = self.paths
        if not a or not b or self.invalid or self.busy or self.run.cget("state") == "disabled":
            return
        name, strict = self.names.get() or None, self.strict.get() and not plan
        self.demo = False
        self.work(lambda: review_files(a, b, plan, name, strict), self.show, "正在核对两版图纸")

    def sample(self, fixed):
        if self.busy:
            return

        def run_demo():
            with tempfile.TemporaryDirectory(prefix="pinproof-demo-") as folder:
                if self.board_mode:
                    from examples.board_demo import build
                    inputs = Path(folder) / "inputs"
                    build(inputs)
                    return review_board(inputs / ("synced" if fixed else "swap") / "lamp.eprj3")
                return review_files(*demo_files(Path(folder), fixed))

        self.demo = True
        self.work(run_demo, self.show, "正在试跑合成示例")

    def show(self, result):
        self.result = result
        self.display(("合成示例  ·  " if self.demo else "") + result.title,
                     result.detail, RUST if result.data["status"] == "review" else TEAL)

    def destination(self, title):
        target = filedialog.askdirectory(parent=self.root, title=title, mustexist=True)
        if not target:
            return None
        directory = Path(target).resolve()
        for path in (*self.paths[:2], self.board_path):
            if not path:
                continue
            parent = path.resolve().parent
            if path.suffix.lower() == ".esch2":
                # A loose sheet may live on the desktop. Do not block every
                # subfolder there. Protect the project tree for sch/name/*.esch2.
                if parent.parent.name.casefold() == "sch":
                    parent = parent.parent.parent
                elif directory != parent:
                    continue
            if directory.is_relative_to(parent):
                self.display("请选择工程目录以外的位置", "报告和清单单独保存，避免写入源工程。", RUST)
                return None
        return directory

    def create_plan(self):
        source, name = self.paths[0], self.names.get() or None
        folder = self.destination("选择清单编辑器保存位置，生成后将在浏览器打开")
        if not folder:
            return

        def generate():
            page = plan_page(source, name)
            path = Path(tempfile.mkdtemp(prefix="PinProof-plan-", dir=folder)) / "plan.html"
            new_text(path, page)
            return path

        self.demo = False
        self.work(generate, self.show_plan, "正在制作离线清单编辑器")

    def show_plan(self, path):
        self.page = path
        self.display("已生成清单编辑器", "在浏览器下载 JSON，然后在上方选择这份清单。", TEAL)
        self.launch()

    def save(self):
        if self.page:
            self.launch()
            return
        if not self.result:
            return
        directory = self.destination("保存 HTML 与 JSON 报告并在浏览器打开")
        if not directory:
            return
        try:
            self.page = make_report(directory, self.result.data, self.result.html)
        except (ValueError, OSError) as exc:
            self.display("未能保存报告", str(exc), RUST)
            return
        self.show(self.result)
        self.message.configure(text="已保存 HTML 和 JSON    " + self.page.parent.name)
        self.refresh()
        self.launch()

    def launch(self):
        try:
            open_page(self.page)
        except (OSError, ValueError) as exc:
            self.display("请手动打开文件", f"{exc}  {self.page}", RUST)
            if not self.page.is_file():
                self.page = None
            self.refresh()

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def main():
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk(className="PinProof")
    root.withdraw()
    App(root)
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
