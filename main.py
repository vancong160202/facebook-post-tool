from __future__ import annotations

import asyncio
import ctypes
import json
import math
import re
import sys
import threading
import webbrowser
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import AsyncIterator, Callable, Coroutine
from tkinter import BooleanVar, END, Listbox, StringVar, Text, Tk, Toplevel, filedialog, messagebox
from tkinter import ttk

from playwright.async_api import Locator, Page, async_playwright

from dropbox_web import DropboxWeb, authorize_url, connect, new_verifier


APP_DIR = Path(__file__).resolve().parent
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_IMAGES = 100
POST_IMAGE_LIMIT = 80
AUTO_START_POSTING = True
PROJECT_IMAGE_FOLDER = "images"
COMMENT_FOLDER = "Comment"
WEB_IMAGE_FOLDER = APP_DIR / "dropbox-cache" / "FCOnline"
DROPBOX_POST_FOLDER = "/FCOnline"
DROPBOX_COMMENT_FOLDER = f"/{COMMENT_FOLDER}"
COMMENT_TEXT = "Đã bay"
COMMENT_TEXT_WITHOUT_IMAGE = "up"  # Sent when the Comment folder has no image.
COMMENT_FIND_POST_SECONDS = 20
COMMENT_ATTACH_SECONDS = 20
COMMENT_UPLOAD_SECONDS = 90
COMMENT_SEND_SECONDS = 10
COMMENT_CONFIRM_SECONDS = 180
COMMENT_SETTLE_SECONDS = 3
COMMENT_QUIET_SECONDS = 20
# While the app stays open it comments again this long after each run.
AUTO_COMMENT_MINUTES = 60
AUTO_COMMENT_BUSY_MINUTES = 5
AUTO_LOG_FILE = "auto-comment.log"
# While a comment is being saved Facebook writes "Đang viết..." under it; only a
# saved comment can be replied to.
COMMENT_PROGRESS_JS = """text => {
    const shown = node => node.getClientRects().length > 0;
    const pending = /^(đang (viết|đăng|gửi|tải)( lên)?|posting|writing|sending|uploading)\\s*(\\.{1,3}|…)?$/i;
    const reply = /^(trả lời|phản hồi|reply)$/i;
    return {
        pending: [...document.querySelectorAll('span, div, a')]
            .some(node => !node.childElementCount && pending.test(node.textContent.trim()) && shown(node)),
        saved: [...document.querySelectorAll('[role="article"]')].filter(node =>
            shown(node) && node.innerText.split('\\n').some(line => line.trim() === text)
            && !node.querySelector('[role="article"]')
            && [...node.querySelectorAll('[role="button"], button, a')].some(item => reply.test(item.innerText.trim()))
        ).length,
    };
}"""
# Facebook's own state around the comment box, read in one go from the page.
COMMENT_STATE_JS = """(editor, text) => {
    const shown = node => node.getClientRects().length > 0;
    const label = node => (node.getAttribute('aria-label') || node.textContent || '').trim();
    let box = editor.closest('form') || editor;
    for (let i = 0; i < 2 && box.parentElement; i++) box = box.parentElement;
    const card = editor.closest('[role="dialog"], [role="article"]') || document.body;
    const buttons = [...card.querySelectorAll('[role="button"], button')].filter(shown);
    const send = [...document.querySelectorAll('#focused-state-composer-submit [role="button"]')].find(shown)
        || [...(editor.closest('form') || box).querySelectorAll('[role="button"], button')]
            .find(node => shown(node) && /^(bình luận|đăng bình luận|gửi|comment|post comment|send)$/i.test(label(node)));
    return {
        attachments: card.querySelectorAll('img[src^="blob:"]').length + box.querySelectorAll('img').length
            + buttons.filter(node => /(gỡ|xóa|xoá|remove|delete).*(ảnh|file|tệp|photo|image|attachment)/i.test(label(node))).length,
        uploading: [...box.querySelectorAll('[role="progressbar"]')].some(shown),
        sendDisabled: Boolean(send) && (send.getAttribute('aria-disabled') === 'true' || send.disabled === true),
        hasText: editor.innerText.includes(text),
    };
}"""
SETTINGS_FILE = ".facebook_post_settings.json"
PROGRESS_FILE = ".facebook_post_progress.json"
POSTING_TIMEOUT_SECONDS = 30 * 60
POSTING_QUIET_SECONDS = 5
COMMENT_GROUPS = (
    ("FC Online - Chia Sẻ Giờ RESET Giá Cầu Thủ", "https://www.facebook.com/groups/fco.congdongmuabanaccvacauthu"),
    ("FC Online - Hội Chợ Giao Lưu Và Trao Đổi FC Online Việt Nam", "https://www.facebook.com/groups/781097033387394"),
    ("TTCN FC Online - Joyce9999 - Xmen Club", "https://www.facebook.com/groups/joyce9999fconline"),
    ("FC ONLINE - Chia Sẻ Giờ Reset - Mua Bán Trao Đổi", "https://www.facebook.com/groups/1220316721441167"),
    ("FC ONLINE - FO4 Cộng Đồng Giao Lưu FC Online Việt Nam", "https://www.facebook.com/groups/congdongfconlinevn"),
    ("FC Online - Đại Bùi FCO", "https://www.facebook.com/groups/daibuifco"),
    ("SHOP NGUYỄN HỮU DỰ", "https://www.facebook.com/groups/shopnguyenhuudu"),
)
DEFAULT_GROUPS = (
    "TTCN FC Online - Joyce9999 - Xmen Club",
    "FC ONLINE - FO4 Cộng Đồng Giao Lưu FC Online Việt Nam",
    "FC ONLINE - Chia Sẻ Giờ Reset - Mua Bán Trao Đổi",
    "FC Online - Hội Chợ Giao Lưu Và Trao Đổi FC Online Việt Nam",
    "FC Online - Chia Sẻ Giờ RESET Giá Cầu Thủ",
    "CỘNG ĐỒNG FC ONLINE FO4 GARENA VIỆT",
    "Cộng Đồng FC Online Garena Việt Nam - FO4",
    "Mạnh Cuong Tran FC Online - Giao Lưu & Trao Đổi Về FC Online",
    "FC Online - Chia Sẻ Giờ RESET Giá Cầu Thủ (ex)",
)
GROUP_SEARCH_TERMS = {
    "Mạnh Cuong Tran FC Online - Giao Lưu & Trao Đổi Về FC Online": "Manh Cuong Tran FC Online",
}
PRIMARY_GROUP_URL = "https://www.facebook.com/groups/joyce9999fconline"
SECONDARY_PRIMARY_GROUP_NAME = "FCO - Mua Bán Acc FC Online Vietnam"
SECONDARY_PRIMARY_GROUP_URL = "https://www.facebook.com/groups/easports.fconline.muabanvatraodoiaccfco/"
SECONDARY_SHARE_GROUPS = (
    "SHOP NGUYỄN HỮU DỰ",
    "FC Online - Đặng Ngọc Mại FCO",
    "FC ONLINE - GIAO LƯU ĐỘI HÌNH VÀ TRẢI NGHIỆM CẦU THỦ",
    "FC Online - Đại Bùi FCO",
    "TTCN FC Online - Giao Lưu Acc Và Cầu Thủ FCO",
    "FO4 (FC Online) - Cộng Đồng Giao Lưu Acc Và Cầu Thủ FIFA Online 4 🇻🇳",
    "FCO - Cộng Đồng Giao Lưu ACC FC Online Việt Nam",
    "FO4 (FC Online) - Cộng Đồng Giao Lưu FIFA Online 4 🇻🇳",
    "FC ONLINE -CHỢ MUA BÁN,TRAO ĐỔI ACC VÀ CẦU THỦ UY TÍN",
)

FONT = "Segoe UI"
PAGE = "#eef1f7"
PANEL = "#ffffff"
INK = "#172033"
MUTED = "#5b6478"
BORDER = "#cfd6e4"
BLUE = "#1457d9"
BLUE_DARK = "#0f45ad"


def images_in(folder: Path) -> list[Path]:
    """Images directly inside a folder, by file name; empty if it does not exist."""
    if not folder.is_dir():
        return []
    images = (path for path in folder.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS)
    return sorted(images, key=lambda path: path.name.casefold())


class LoginRequired(RuntimeError):
    """Facebook wants a person at the keyboard."""


class ActivityBar(ttk.Progressbar):
    """Moving bar while the tool works, empty bar while it is idle."""

    def start(self, interval: int | None = None) -> None:
        self.configure(mode="indeterminate")
        super().start(interval)

    def stop(self) -> None:
        super().stop()
        self.configure(mode="determinate", value=0)


class FacebookPostApp:
    def __init__(self, root: Tk) -> None:
        self.root = root
        self.comment_only_mode = "--comment" in sys.argv
        self.root.title("Facebook Auto Posting Tool")

        self.image_paths: list[str] = []
        self.busy = False
        self.unattended = False
        self.used_images: set[tuple[str, int]] = set()
        self.auto_timer: str | None = None
        self.auto_comment = BooleanVar(value=True)
        self.next_run_var = StringVar()
        self.progress_path = APP_DIR / PROGRESS_FILE
        self.settings_path = APP_DIR / SETTINGS_FILE
        self.image_folder, self.dropbox = self._load_image_source()
        self.dropbox_verifier = new_verifier()  # A code stays valid if the window is closed and reopened.
        self.comment_entry: dict | None = None  # The Dropbox file behind the current comment image.
        self.group_vars = [StringVar(value=group) for group in DEFAULT_GROUPS]
        self.status_var = StringVar(value="Sẵn sàng")
        self.image_count_var = StringVar(value="Chưa có ảnh")
        self.folder_var = StringVar()

        self._build_ui()
        self.load_project_images()
        self._schedule_auto_comment()
        if not self.dropbox and not self.image_paths:
            self.root.after(500, self.connect_dropbox)  # Nothing to post or comment with yet.
        elif AUTO_START_POSTING and not self.comment_only_mode:
            self.root.after(1000, self.start_posting)
        elif self.comment_only_mode:
            self.root.after(1000, self.start_commenting)

    def _px(self, value: int) -> int:
        """Scale a size drawn for a 100% display to the current one."""
        return round(value * self.root.winfo_fpixels("1i") / 96)

    def _apply_style(self) -> None:
        px = self._px
        self.root.configure(bg=PAGE)
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=(FONT, 10), background=PANEL, foreground=INK)
        style.configure("Page.TFrame", background=PAGE)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("Title.TLabel", background=PAGE, font=(FONT, 20, "bold"))
        style.configure("Heading.TLabel", font=(FONT, 12, "bold"))
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("Status.TLabel", background=PAGE, foreground=MUTED)
        style.configure("TButton", background=PANEL, bordercolor=BORDER, lightcolor=PANEL, darkcolor=PANEL, relief="raised", padding=(px(14), px(7)))
        style.map("TButton", background=[("disabled", PAGE), ("active", "#e6ecf8")], foreground=[("disabled", "#8a92a3")], bordercolor=[("focus", BLUE)])
        style.configure("Primary.TButton", background=BLUE, foreground="white", bordercolor=BLUE, lightcolor=BLUE, darkcolor=BLUE, font=(FONT, 10, "bold"))
        style.map(
            "Primary.TButton",
            background=[("disabled", "#a9bce6"), ("active", BLUE_DARK)],
            foreground=[("disabled", "white")],
            bordercolor=[("disabled", "#a9bce6"), ("focus", INK)],
        )
        style.configure("TCheckbutton", background=PAGE, indicatorbackground=PANEL, indicatorforeground=BLUE)
        style.map("TCheckbutton", background=[("active", PAGE)])
        style.configure("TEntry", fieldbackground=PANEL, bordercolor=BORDER, lightcolor=PANEL, darkcolor=PANEL, padding=(px(8), px(5)))
        style.map("TEntry", bordercolor=[("focus", BLUE)], lightcolor=[("focus", PANEL)])
        style.configure("TNotebook", background=PANEL, borderwidth=0, bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL, tabmargins=0)
        style.configure("TNotebook.Tab", background=PAGE, foreground=MUTED, bordercolor=PANEL, lightcolor=PAGE, padding=(px(14), px(7)))
        style.map("TNotebook.Tab", background=[("selected", BLUE)], foreground=[("selected", "white")], lightcolor=[("selected", BLUE)], padding=[("selected", (px(14), px(7)))], expand=[("selected", 0)])
        style.configure("Vertical.TScrollbar", background=BORDER, troughcolor=PANEL, bordercolor=PANEL, lightcolor=BORDER, darkcolor=BORDER, arrowcolor=MUTED)
        style.configure("TProgressbar", background=BLUE, troughcolor="#dbe2f0", bordercolor=PAGE, lightcolor=BLUE, darkcolor=BLUE, thickness=px(6))

    def _panel(self, parent: ttk.Frame, title: str) -> ttk.Frame:
        panel = ttk.Frame(parent, style="Panel.TFrame", padding=self._px(18))
        ttk.Label(panel, text=title, style="Heading.TLabel").pack(anchor="w", pady=(0, self._px(8)))
        return panel

    def _build_ui(self) -> None:
        px = self._px
        self._apply_style()
        # Leave room for the title bar and taskbar on small or scaled displays.
        width = min(px(980), self.root.winfo_screenwidth() - px(40))
        height = min(px(660), self.root.winfo_screenheight() - px(100))
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(min(px(900), width), height)

        page = ttk.Frame(self.root, style="Page.TFrame", padding=(px(24), px(16)))
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=2, uniform="column")
        page.columnconfigure(1, weight=3, uniform="column")
        page.rowconfigure(1, weight=1)
        ttk.Label(page, text="Đăng bài Facebook", style="Title.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, px(12)))

        left = ttk.Frame(page, style="Page.TFrame")
        left.grid(row=1, column=0, sticky="nsew", padx=(0, px(16)))
        self._build_image_panel(left)
        self._build_caption_panel(left)
        self._build_group_panel(page)

        footer = ttk.Frame(page, style="Page.TFrame")
        footer.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(px(14), 0))
        footer.columnconfigure(0, weight=1)
        self.progress = ActivityBar(footer)
        self.progress.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, px(10)))
        status = ttk.Label(footer, textvariable=self.status_var, style="Status.TLabel")
        status.grid(row=1, column=0, sticky="ew", padx=(0, px(16)))
        status.bind("<Configure>", lambda event: status.configure(wraplength=event.width))
        ttk.Button(footer, text=f"Comment vào {len(COMMENT_GROUPS)} bài", command=self.start_commenting).grid(row=1, column=1, padx=(0, px(10)))
        ttk.Button(footer, text="Mở Facebook và đăng bài", style="Primary.TButton", command=self.start_posting).grid(row=1, column=2)
        auto = ttk.Frame(footer, style="Page.TFrame")
        auto.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(px(8), 0))
        ttk.Checkbutton(
            auto,
            text=f"Treo app: tự comment mỗi {AUTO_COMMENT_MINUTES} phút",
            variable=self.auto_comment, command=self._schedule_auto_comment,
        ).pack(side="left")
        ttk.Label(auto, textvariable=self.next_run_var, style="Status.TLabel").pack(side="left", padx=(px(12), 0))

    def _build_image_panel(self, parent: ttk.Frame) -> None:
        px = self._px
        panel = self._panel(parent, "Ảnh đăng bài")
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, textvariable=self.image_count_var).pack(anchor="w")
        folder = ttk.Label(panel, textvariable=self.folder_var, style="Muted.TLabel")
        folder.pack(fill="x", pady=(0, px(10)))
        folder.bind("<Configure>", lambda event: folder.configure(wraplength=event.width))

        buttons = ttk.Frame(panel, style="Panel.TFrame")
        buttons.pack(side="bottom", fill="x", pady=(px(10), 0))
        ttk.Button(buttons, text="Dropbox", command=self.connect_dropbox).pack(side="left")
        ttk.Button(buttons, text="Folder máy", command=self.choose_dropbox_folder).pack(side="left", padx=(px(8), 0))
        ttk.Button(buttons, text="Nạp lại", command=self.reload_images).pack(side="left", padx=(px(8), 0))

        files = ttk.Frame(panel, style="Panel.TFrame")
        files.pack(fill="both", expand=True)
        self.image_list = Listbox(
            files, height=4, font=(FONT, 10), bg=PANEL, fg=INK, activestyle="none", relief="flat", borderwidth=0,
            highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE, selectbackground="#dbe6fd", selectforeground=INK,
        )
        scrollbar = ttk.Scrollbar(files, orient="vertical", command=self.image_list.yview)
        self.image_list.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.image_list.pack(side="left", fill="both", expand=True)

    def _build_caption_panel(self, parent: ttk.Frame) -> None:
        panel = self._panel(parent, "Caption")
        panel.pack(fill="x", pady=(self._px(16), 0))
        self.caption = Text(
            panel, height=4, width=20, wrap="word", font=(FONT, 11), bg=PANEL, fg=INK, insertbackground=INK, relief="flat", borderwidth=0,
            highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE, padx=self._px(8), pady=self._px(6),
        )
        self.caption.pack(fill="x")
        self.caption.insert("1.0", '"Tặng" ae ít đồ cổ sưu tầm 💥💥')

    def _build_group_panel(self, parent: ttk.Frame) -> None:
        px = self._px
        panel = self._panel(parent, "Group đăng bài")
        panel.grid(row=1, column=1, sticky="nsew")
        tabs = ttk.Notebook(panel)
        tabs.pack(fill="both", expand=True)

        first = ttk.Frame(tabs, style="Panel.TFrame", padding=(0, px(10), 0, 0))
        second = ttk.Frame(tabs, style="Panel.TFrame", padding=(0, px(10), 0, 0))
        tabs.add(first, text="Lượt 1: TTCN Joyce")
        tabs.add(second, text="Lượt 2: Mua Bán Acc")
        for frame in (first, second):
            frame.columnconfigure(1, weight=1)
        for index, group_var in enumerate(self.group_vars):
            self._group_label(first, index)
            ttk.Entry(first, textvariable=group_var, font=(FONT, 10)).grid(row=index, column=1, sticky="ew", pady=px(3))
        for index, group in enumerate((SECONDARY_PRIMARY_GROUP_NAME, *SECONDARY_SHARE_GROUPS)):
            self._group_label(second, index)
            ttk.Label(second, text=group).grid(row=index, column=1, sticky="w", pady=px(8))

    def _group_label(self, frame: ttk.Frame, index: int) -> None:
        text = "Chính" if index == 0 else str(index)
        ttk.Label(frame, text=text, style="Muted.TLabel", width=6).grid(row=index, column=0, sticky="w")

    def load_project_images(self) -> None:
        folder = self.image_folder
        if not folder.exists() and not self.dropbox:
            folder = APP_DIR / PROJECT_IMAGE_FOLDER
        available_images = {path.name.casefold(): path for path in images_in(folder)}
        order_file = folder / "order.txt"
        ordered_paths: list[Path] = []
        listed_names: set[str] = set()
        if order_file.exists():
            for line in order_file.read_text(encoding="utf-8-sig").splitlines():
                filename = line.strip()
                if not filename or filename.startswith("#"):
                    continue
                key = Path(filename).name.casefold()
                if key in available_images and key not in listed_names:
                    ordered_paths.append(available_images[key])
                    listed_names.add(key)

        image_paths = ordered_paths + [path for key, path in available_images.items() if key not in listed_names]
        if len(image_paths) > MAX_IMAGES:
            messagebox.showerror(
                "Quá nhiều ảnh",
                f"Folder đang có {len(image_paths)} ảnh. Facebook chỉ cho tối đa {MAX_IMAGES} ảnh mỗi bài.",
            )
            image_paths = []
        self.image_paths = [str(path) for path in image_paths[:POST_IMAGE_LIMIT]]
        self.image_list.delete(0, END)
        self.image_list.insert(END, *(f"  {Path(path).name}" for path in self.image_paths))
        self.folder_var.set(f"Dropbox web: {DROPBOX_POST_FOLDER}" if self.dropbox else str(folder))
        self.image_count_var.set(self._image_count_text(len(image_paths)))

    @staticmethod
    def _image_count_text(found: int) -> str:
        if not found:
            return "Không có ảnh để đăng"
        if found > POST_IMAGE_LIMIT:
            return f"{POST_IMAGE_LIMIT} ảnh đầu sẽ đăng, bỏ lại {found - POST_IMAGE_LIMIT} ảnh cuối"
        return f"{found} ảnh sẽ đăng, tối đa {POST_IMAGE_LIMIT}"

    def choose_dropbox_folder(self) -> None:
        """Use a folder on this machine instead of Dropbox."""
        if self._warn_if_busy():
            return
        folder = filedialog.askdirectory(title="Chọn folder ảnh trên máy")
        if not folder:
            return
        self.dropbox = None
        self.comment_entry = None
        self.image_folder = Path(folder)
        self._save_settings({"image_folder": str(self.image_folder)})
        self.load_project_images()

    def connect_dropbox(self) -> None:
        if self._warn_if_busy():
            return
        px = self._px
        verifier = self.dropbox_verifier
        window = Toplevel(self.root, bg=PANEL)
        window.title("Kết nối Dropbox")
        window.transient(self.root)
        window.resizable(False, False)
        frame = ttk.Frame(window, style="Panel.TFrame", padding=px(18))
        frame.pack()

        def field(label: str) -> ttk.Entry:
            ttk.Label(frame, text=label, wraplength=px(480)).pack(anchor="w")
            entry = ttk.Entry(frame, width=60, font=(FONT, 10))
            entry.pack(fill="x", pady=(px(4), px(12)))
            return entry

        def open_page() -> None:
            if key.get().strip():
                webbrowser.open(authorize_url(key.get().strip(), verifier))
            else:
                messagebox.showwarning("Thiếu App key", "Hãy dán App key trước.", parent=window)

        def save() -> None:
            app_key, code_text = key.get().strip(), code.get().strip()
            if not app_key or not code_text:
                messagebox.showwarning("Chưa đủ", "Cần cả App key và mã Dropbox đưa.", parent=window)
                return
            window.destroy()
            if self._warn_if_busy():  # An automatic run can begin while this window is open.
                return
            self._connect_dropbox(app_key, code_text, verifier)

        key = field("1. App key của app Dropbox (cách tạo có trong README)")
        ttk.Button(frame, text="2. Mở trang cho phép", command=open_page).pack(anchor="w", pady=(0, px(12)))
        code = field("3. Bấm Cho phép trên trang đó rồi dán mã vào đây")
        ttk.Button(frame, text="Kết nối", style="Primary.TButton", command=save).pack(anchor="e")
        saved = self._load_settings().get("dropbox")
        if isinstance(saved, dict) and saved.get("app_key"):
            key.insert(0, saved["app_key"])
            code.focus_set()
        else:
            key.focus_set()

    def _connect_dropbox(self, app_key: str, code: str, verifier: str) -> None:
        connected: dict[str, str] = {}

        def work() -> None:
            token = connect(app_key, code, verifier)
            connected.update(app_key=app_key, refresh_token=token)

        def done() -> None:
            self._save_settings({"dropbox": connected})
            self.dropbox = DropboxWeb(**connected)
            self.dropbox_verifier = new_verifier()
            self.image_folder = WEB_IMAGE_FOLDER
            self.reload_images()

        self._use_dropbox(work, done, self._show_download_error)

    def reload_images(self) -> None:
        if not self.dropbox:
            self.load_project_images()
            return
        if self._warn_if_busy():
            return
        comments = 0

        def work() -> None:
            nonlocal comments
            comments = len(self.dropbox.files(DROPBOX_COMMENT_FOLDER, IMAGE_EXTENSIONS))
            self._download_post_images()

        def done() -> None:
            self.load_project_images()
            self.status_var.set(f"Đã tải ảnh từ Dropbox. Còn {comments} ảnh comment.")

        self._use_dropbox(work, done, self._show_download_error)

    def _download_post_images(self) -> None:
        self.dropbox.sync_folder(
            DROPBOX_POST_FOLDER, WEB_IMAGE_FOLDER, IMAGE_EXTENSIONS,
            lambda number, total: self._set_status(f"Đang tải ảnh từ Dropbox: {number}/{total}"),
        )

    def _download_comment_image(self) -> None:
        found = self.dropbox.fetch_next(DROPBOX_COMMENT_FOLDER, self._comment_folder(), IMAGE_EXTENSIONS)
        self.comment_entry = found[1] if found else None

    def _show_download_error(self, error: str) -> None:
        self.status_var.set("Không lấy được ảnh từ Dropbox.")
        messagebox.showerror("Không lấy được ảnh", error)

    def _use_dropbox(self, work: Callable[[], None], done: Callable[[], None], failed: Callable[[str], None]) -> None:
        """Talk to Dropbox in the background, then go on in the window's thread."""
        self.busy = True
        self.progress.start(10)
        self.status_var.set("Đang kết nối Dropbox...")

        def finish(error: str | None) -> None:
            self.busy = False
            self.progress.stop()
            if error is None:
                done()
            else:
                failed(error)

        def run() -> None:
            error = None
            try:
                work()
            except Exception as problem:  # noqa: BLE001
                error = str(problem) or type(problem).__name__
            self.root.after(0, finish, error)

        threading.Thread(target=run, daemon=True).start()

    def _save_settings(self, settings: dict) -> None:
        self.settings_path.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load_settings(self) -> dict:
        try:
            settings = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return settings if isinstance(settings, dict) else {}

    def _load_image_source(self) -> tuple[Path, DropboxWeb | None]:
        """The folder to read images from, and the Dropbox connection that fills it, if any."""
        settings = self._load_settings()
        login = settings.get("dropbox")
        if isinstance(login, dict) and login.get("app_key") and login.get("refresh_token"):
            return WEB_IMAGE_FOLDER, DropboxWeb(login["app_key"], login["refresh_token"])
        folder = settings.get("image_folder")
        if isinstance(folder, str) and folder and Path(folder).is_dir():
            return Path(folder), None
        return APP_DIR / PROJECT_IMAGE_FOLDER, None

    def _load_progress(self) -> dict:
        try:
            progress = json.loads(self.progress_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return progress if isinstance(progress, dict) else {}

    def _resume_steps(self, kind: str, signature: list, names: dict[str, str]) -> set[str] | None:
        """Steps to skip after an interrupted run; None means the user cancelled."""
        saved = self._load_progress().get(kind, {})
        done = [step for step in saved.get("done", []) if step in names]
        if not done or saved.get("signature") != signature:
            return set()
        answer = messagebox.askyesnocancel(
            "Lần chạy trước chưa xong",
            "Lần trước đã bấm gửi ở:\n- " + "\n- ".join(names[step] for step in done)
            + "\n\nBỏ qua các group này để tránh đăng trùng?\n"
            "Yes = bỏ qua, No = làm lại tất cả, Cancel = dừng để kiểm tra trên Facebook.",
        )
        if answer is None:
            return None
        return set(done) if answer else set()

    def _save_progress(self, kind: str, signature: list, done: set[str]) -> None:
        progress = self._load_progress()
        if done:
            progress[kind] = {"signature": signature, "done": sorted(done)}
        else:
            progress.pop(kind, None)
        self.progress_path.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _files_signature(paths: list[str]) -> list:
        return [[path, Path(path).stat().st_size, Path(path).stat().st_mtime_ns] for path in paths]

    def _warn_if_busy(self) -> bool:
        if self.busy:
            messagebox.showwarning("Tool đang chạy", "Hãy chờ lượt hiện tại xong, hoặc đóng cửa sổ Chrome của tool rồi thử lại.")
        return self.busy

    def start_posting(self) -> None:
        if self._warn_if_busy():
            return
        if self.dropbox:
            self._use_dropbox(self._download_post_images, self._start_posting_images, self._show_download_error)
        else:
            self._start_posting_images()

    def _start_posting_images(self) -> None:
        self.load_project_images()
        caption = self.caption.get("1.0", END).strip()
        groups = [group.get().strip() for group in self.group_vars]
        if not 1 <= len(self.image_paths) <= POST_IMAGE_LIMIT:
            messagebox.showwarning(
                "Số lượng ảnh không hợp lệ",
                f"Cần có từ 1 đến {POST_IMAGE_LIMIT} ảnh, hiện có {len(self.image_paths)}. Hãy bấm Dropbox hoặc Folder máy để chọn ảnh.",
            )
            return
        if not caption:
            messagebox.showwarning("Thiếu caption", "Vui lòng nhập caption.")
            return
        if not groups[0] or any(not group for group in groups[1:]):
            messagebox.showwarning("Thiếu group", f"Vui lòng nhập đủ 1 group chính và {len(groups) - 1} group thêm.")
            return

        signature = [caption, self._files_signature(self.image_paths)]
        done = self._resume_steps(
            "post", signature, {PRIMARY_GROUP_URL: groups[0], SECONDARY_PRIMARY_GROUP_URL: SECONDARY_PRIMARY_GROUP_NAME}
        )
        if done is None:
            self.status_var.set("Đã dừng theo yêu cầu.")
            return
        if self._warn_if_busy():  # An automatic run can begin while the question is open.
            return

        self._run_in_background(self._post_to_facebook(caption, groups, signature, done))

    def _schedule_auto_comment(self, minutes: int = AUTO_COMMENT_MINUTES) -> None:
        """Replace any waiting run with one that many minutes from now."""
        if self.auto_timer:
            self.root.after_cancel(self.auto_timer)
            self.auto_timer = None
        if not self.auto_comment.get():
            self.next_run_var.set("")
            return
        self._count_down(datetime.now() + timedelta(minutes=minutes))

    def _count_down(self, due: datetime) -> None:
        """Refresh the countdown every second and start the run when it reaches zero."""
        left = (due - datetime.now()).total_seconds()
        if left <= 0:
            self.auto_timer = None
            self._auto_comment_due()
            return
        minutes, seconds = divmod(math.ceil(left), 60)
        self.next_run_var.set(f"Lượt tới: {due:%H:%M} (còn {minutes:02}:{seconds:02})")
        self.auto_timer = self.root.after(1000, self._count_down, due)

    def _auto_comment_due(self) -> None:
        if self.busy:
            self._schedule_auto_comment(AUTO_COMMENT_BUSY_MINUTES)
            return
        self.next_run_var.set("")
        self._begin_commenting(unattended=True)

    def _report_auto_run(self, text: str) -> None:
        """Nobody is watching an automatic run, so it writes a log instead of opening dialogs."""
        line = f"{datetime.now():%H:%M %d/%m} {' '.join(text.split())}"
        self.status_var.set(line)
        with (APP_DIR / AUTO_LOG_FILE).open("a", encoding="utf-8") as log:
            log.write(line + "\n")

    def start_commenting(self) -> None:
        """Run manually after the main posts have had time to appear in each group."""
        if self._warn_if_busy():
            return
        self._begin_commenting(unattended=False)

    def _begin_commenting(self, unattended: bool) -> None:
        def start() -> None:
            self.unattended = unattended
            self._run_in_background(self._comment_on_existing_posts(self._comment_image_path()))

        def failed(error: str) -> None:
            # "up" is for an empty folder, not for a folder that cannot be read.
            if unattended:
                self._report_auto_run(f"Lỗi: {error}")
            else:
                self._show_download_error(error)
            self._schedule_auto_comment()

        if self.dropbox:
            self._use_dropbox(self._download_comment_image, start, failed)
        elif self._comment_folder().is_dir():
            start()
        else:
            failed(f"Không thấy folder ảnh comment: {self._comment_folder()}. Hãy bấm Dropbox để kết nối.")

    def _comment_image_path(self) -> Path | None:
        images = [path for path in images_in(self._comment_folder()) if self._image_key(path) not in self.used_images]
        return images[0] if images else None

    @staticmethod
    def _image_key(path: Path) -> tuple[str, int]:
        return str(path), path.stat().st_mtime_ns

    def _comment_folder(self) -> Path:
        """Keep Comment beside FConline so the location also works on another Windows user."""
        return self.image_folder.parent / COMMENT_FOLDER

    def _run_in_background(self, work: Coroutine) -> None:
        self.busy = True
        self.progress.start(10)
        self.status_var.set("Đang mở Chrome...")
        threading.Thread(target=self._run_browser, args=(work,), daemon=True).start()

    def _run_browser(self, work: Coroutine) -> None:
        try:
            asyncio.run(work)
        except Exception as error:  # noqa: BLE001
            self.root.after(0, self._finish_with_error, str(error), self.unattended, isinstance(error, LoginRequired))
        finally:
            self.root.after(0, self._run_ended)

    def _run_ended(self) -> None:
        self.busy = False
        self.unattended = False
        self._schedule_auto_comment()

    @asynccontextmanager
    async def _facebook_page(self) -> AsyncIterator[tuple[Page, asyncio.Event]]:
        """Signed-in Chrome; on an error it stays open until the user closes it.

        An unattended run closes it instead, so that the next run can start.
        """
        async with async_playwright() as playwright:
            context = await playwright.chromium.launch_persistent_context(
                str(APP_DIR / "chrome-profile"),
                channel="chrome",
                headless=False,
                args=["--start-maximized"],
            )
            closed = asyncio.Event()
            context.on("close", lambda _: closed.set())
            try:
                page = context.pages[0] if context.pages else await context.new_page()
                await page.goto("https://www.facebook.com/", wait_until="domcontentloaded")
                await page.wait_for_timeout(3000)
                self._set_status("Chrome đã mở. Đang kiểm tra Facebook...")
                await self._wait_for_login(page)
                await self._dismiss_optional_dialogs(page)
                yield page, closed
            except Exception as error:  # noqa: BLE001
                if self.unattended:
                    raise
                # Leaving the Playwright block closes Chrome.
                self.root.after(0, self._finish_with_error, str(error))
                await closed.wait()

    async def _comment_on_existing_posts(self, comment_image: Path | None) -> None:
        done: set[str] = set()
        deleted_online = True
        async with self._facebook_page() as (page, closed):
            try:
                failures = await self._comment_on_groups(page, closed, comment_image, done)
            finally:
                if comment_image and done and self.dropbox and self.comment_entry:
                    deleted_online = self.dropbox.delete_used(self.comment_entry, comment_image.parent)
                image_left = not self._discard_used_image(comment_image, done)
                if image_left:
                    self.used_images.add(self._image_key(comment_image))
            problems = []
            if failures:
                problems.append(
                    f"Còn {len(failures)}/{len(COMMENT_GROUPS)} group chưa comment được:\n\n"
                    + "\n".join(f"- {name}: {reason}" for name, reason in failures.items())
                )
            if image_left:
                problems.append(f"Ảnh đã được comment nhưng chưa xóa được, hãy tự xóa để lần sau không dùng lại:\n{comment_image}")
            if problems:
                raise RuntimeError("\n\n".join(problems))
            what = "ảnh" if comment_image else f'"{COMMENT_TEXT_WITHOUT_IMAGE}" (folder Comment hết ảnh)'
            summary = f"comment {what} vào {len(COMMENT_GROUPS)} bài."
            if not deleted_online:
                summary += " Chưa xóa được ảnh trên Dropbox, sẽ xóa ở lượt sau."
            self.root.after(0, self._finish_commenting, summary, self.unattended)

    async def _comment_on_groups(self, page: Page, closed: asyncio.Event, comment_image: Path | None, done: set[str]) -> dict[str, str]:
        """One bad group must not cost the others; unsent groups are retried once at the end."""
        failures: dict[str, str] = {}
        for _ in range(2):
            failures = {}
            for index, (group_name, group_url) in enumerate(COMMENT_GROUPS, start=1):
                if group_url in done:
                    continue
                self._set_status(f"Đang comment vào group {index}/{len(COMMENT_GROUPS)}: {group_name}")

                def mark_sent(url: str = group_url) -> None:
                    done.add(url)

                try:
                    await self._open_comment_group(page, group_name, group_url)
                    await self._open_my_group_posts(page)
                    await self._comment_on_latest_post(page, comment_image, mark_sent)
                except Exception as error:  # noqa: BLE001
                    if closed.is_set():
                        raise RuntimeError("Chrome đã bị đóng khi đang comment.") from error
                    failures[group_name] = str(error).splitlines()[0] if str(error) else type(error).__name__
            if not failures:
                break
        return failures

    @staticmethod
    def _discard_used_image(comment_image: Path | None, done: set[str]) -> bool:
        """Every run uses a new image, so drop this one once any group has it."""
        if comment_image and done:
            try:
                comment_image.unlink(missing_ok=True)
            except OSError:  # Dropbox can hold the file for a moment.
                return False
        return True

    async def _open_comment_group(self, page: Page, group_name: str, group_url: str) -> None:
        """Open the exact comment target without relying on Facebook search."""
        await page.goto(group_url, wait_until="domcontentloaded")
        await page.wait_for_timeout(1800)
        if "/groups/" not in page.url.lower():
            raise RuntimeError(f"Chưa vào được group comment '{group_name}'. URL hiện tại: {page.url}")

    async def _open_my_group_posts(self, page: Page) -> None:
        """Open the same 'group posts' view reached by clicking the signed-in profile."""
        group_url = page.url.split("?", maxsplit=1)[0].rstrip("/")
        cookies = await page.context.cookies()
        user_id = next((cookie["value"] for cookie in cookies if cookie["name"] == "c_user"), None)
        if not user_id:
            raise RuntimeError("Không xác định được tài khoản Facebook đang đăng nhập.")
        await page.goto(f"{group_url}/user/{user_id}/", wait_until="domcontentloaded")
        await page.wait_for_timeout(2000)

    async def _comment_on_latest_post(self, page: Page, comment_image: Path | None, mark_sent: Callable[[], None]) -> None:
        """Comment on the newest post and only report it sent once Facebook took it."""
        post, comment_action = await self._latest_group_post_and_comment_action(page)
        await comment_action.click(timeout=10000)

        editor = await self._active_comment_editor(page, post, comment_action)
        text = COMMENT_TEXT if comment_image else COMMENT_TEXT_WITHOUT_IMAGE
        await self._type_comment(editor, text)
        if comment_image:
            await self._attach_image_to_comment(page, editor, comment_image)
        await self._send_comment(page, editor, text)
        mark_sent()

    async def _comment_state(self, editor, text: str = "") -> dict:
        return await editor.evaluate(COMMENT_STATE_JS, text, timeout=5000)

    async def _type_comment(self, editor, text: str) -> None:
        await editor.focus()
        if not (await self._comment_state(editor, text))["hasText"]:
            await editor.press_sequentially(text)
        if not (await self._comment_state(editor, text))["hasText"]:
            raise RuntimeError("Không nhập được chữ vào ô bình luận.")

    async def _wait_until(self, page: Page, seconds: int, condition: Callable) -> bool:
        deadline = asyncio.get_running_loop().time() + seconds
        while True:
            if await condition():
                return True
            if asyncio.get_running_loop().time() >= deadline:
                return False
            await page.wait_for_timeout(500)

    async def _text_in_editor(self, page: Page, text: str) -> bool:
        """The text stays in its box until Facebook accepts the comment or post."""
        return await page.evaluate(
            """text => [...document.querySelectorAll('[contenteditable="true"]')]
                .some(node => node.getClientRects().length > 0 && node.innerText.includes(text))""",
            text,
        )

    async def _wait_until_comment_saved(self, page: Page, text: str, saved_before: int) -> None:
        """Stay on the post: leaving while it says "Đang viết..." loses the comment."""
        self._set_status("Đã bấm gửi, đang chờ Facebook đăng xong comment...")
        clock = asyncio.get_running_loop().time
        deadline = clock() + COMMENT_CONFIRM_SECONDS
        saved_since = quiet_since = None
        while clock() < deadline:
            state = await page.evaluate(COMMENT_PROGRESS_JS, text)
            now = clock()
            quiet_since = None if state["pending"] else quiet_since or now
            saved_since = None if state["pending"] or state["saved"] <= saved_before else saved_since or now
            if saved_since and now - saved_since >= COMMENT_SETTLE_SECONDS:
                return
            # The new comment may be hidden by Facebook's sorting; a long quiet
            # spell without "Đang viết..." is then the best evidence there is.
            if quiet_since and now - quiet_since >= COMMENT_QUIET_SECONDS:
                return
            await page.wait_for_timeout(500)
        raise RuntimeError(f"Facebook vẫn báo đang viết comment sau {COMMENT_CONFIRM_SECONDS} giây.")

    async def _send_comment(self, page: Page, editor, text: str) -> None:
        async def ready() -> bool:
            state = await self._comment_state(editor)
            return not state["uploading"] and not state["sendDisabled"]

        if not await self._wait_until(page, COMMENT_UPLOAD_SECONDS, ready):
            raise RuntimeError(f"Ô bình luận chưa sẵn sàng để gửi sau {COMMENT_UPLOAD_SECONDS} giây.")
        await page.wait_for_timeout(1500)

        saved_before = (await page.evaluate(COMMENT_PROGRESS_JS, text))["saved"]

        async def left_the_box() -> bool:
            return not await self._text_in_editor(page, text)

        # Facebook silently ignores Enter while it is busy. Pressing again is
        # safe only because the text is still in the box, so nothing was sent.
        for _ in range(4):
            await editor.focus()
            await page.keyboard.press("Enter")
            if await self._wait_until(page, COMMENT_SEND_SECONDS, left_the_box):
                break
        else:
            raise RuntimeError("Đã bấm gửi nhiều lần nhưng comment vẫn nằm trong ô nhập.")

        await self._wait_until_comment_saved(page, text, saved_before)
        rejected = page.get_by_text(re.compile(
            r"không thể đăng bình luận|không đăng được bình luận|unable to post comment|couldn.t post comment", re.I
        )).locator("visible=true")
        if await rejected.count():
            raise RuntimeError(f"Facebook từ chối comment: {(await rejected.first.inner_text()).strip()[:120]}")
        await page.wait_for_timeout(2000)

    async def _latest_group_post_and_comment_action(self, page: Page):
        """Wait for the feed: a slow connection shows no post in the first seconds."""
        found = None

        async def find() -> bool:
            nonlocal found
            found = await self._find_group_post(page)
            return found is not None

        if not await self._wait_until(page, COMMENT_FIND_POST_SECONDS, find):
            raise RuntimeError("Không tìm thấy card bài mới nhất hoặc icon Bình luận trong card đó.")
        return found

    async def _find_group_post(self, page: Page):
        """Facebook may have sidebars with comment icons; restrict the target to a feed card."""
        viewport_width = await page.evaluate("window.innerWidth")
        selectors = (
            '[role="article"]',
            '[data-pagelet^="FeedUnit_"]',
            '[aria-posinset="1"]',
            '[role="feed"] > div',
        )
        fallback = None
        for selector in selectors:
            posts = page.locator(selector)
            for index in range(await posts.count()):
                post = posts.nth(index)
                if not await post.is_visible():
                    continue
                box = await post.bounding_box()
                if not box or box["height"] < 100 or box["y"] < 70:
                    continue
                comment_action = await self._comment_action_in_post(post)
                if comment_action is None:
                    continue
                if box["x"] >= viewport_width * 0.25:
                    return post, comment_action
                fallback = (post, comment_action)
        return fallback

    async def _comment_action_in_post(self, post):
        controls = post.locator('[role="button"], button, [aria-label]')
        for index in range(await controls.count()):
            control = controls.nth(index)
            if not await control.is_visible():
                continue
            label = (await control.get_attribute("aria-label") or "").casefold()
            text = (await control.text_content() or "").strip().casefold()
            if "bình luận" in label or "comment" in label or "bình luận" in text or "comment" in text:
                return control
        return None

    async def _active_comment_editor(self, page: Page, post, comment_action):
        # Facebook usually re-renders the action row immediately after clicking
        # Comment. The old button locator can then disappear, so never let its
        # bounding box block finding the newly opened editor.
        try:
            action_box = await comment_action.bounding_box(timeout=1000)
        except Exception:  # noqa: BLE001
            action_box = None
        await page.wait_for_timeout(1000)
        for _ in range(20):
            # Facebook may open the post in a dialog that covers the feed card.
            dialog_editor = page.locator('[role="dialog"] [contenteditable="true"]').locator("visible=true").last
            if await dialog_editor.count():
                return dialog_editor
            editors = post.locator('[contenteditable="true"]')
            if not await editors.count():
                editors = page.locator('[contenteditable="true"]')
            for index in range(await editors.count() - 1, -1, -1):
                editor = editors.nth(index)
                if not await editor.is_visible():
                    continue
                editor_box = await editor.bounding_box()
                if editor_box and (not action_box or editor_box["y"] >= action_box["y"] - 30):
                    return editor
            await page.wait_for_timeout(500)
        raise RuntimeError("Đã bấm icon Bình luận nhưng không thấy ô nhập bình luận của bài mới nhất.")

    async def _attach_image_to_comment(
        self,
        page: Page,
        editor,
        comment_image: Path,
    ) -> None:
        """Put the image in the comment box through its own file input."""
        before = (await self._comment_state(editor))["attachments"]

        async def attached() -> bool:
            return (await self._comment_state(editor))["attachments"] > before

        file_input = editor.locator("xpath=ancestor::form[1]//input[@type='file']").first
        for attempt in range(2):  # The second try only happens while no image is in the box.
            if attempt:
                # Chrome ignores choosing the same file again. Reset it silently:
                # Facebook removes the input when it is told that no file is chosen.
                await file_input.evaluate("input => { input.value = ''; }", timeout=5000)
            await file_input.set_input_files(comment_image, timeout=COMMENT_ATTACH_SECONDS * 1000)
            if await self._wait_until(page, COMMENT_ATTACH_SECONDS, attached):
                return
        raise RuntimeError("Đã gắn ảnh nhưng ảnh không hiện trong ô bình luận.")

    async def _post_to_facebook(self, caption: str, groups: list[str], signature: list, done: set[str]) -> None:
        campaigns = (
            (PRIMARY_GROUP_URL, groups),
            (SECONDARY_PRIMARY_GROUP_URL, [SECONDARY_PRIMARY_GROUP_NAME, *SECONDARY_SHARE_GROUPS]),
        )
        async with self._facebook_page() as (page, _):
            for group_url, campaign_groups in campaigns:
                if group_url in done:
                    continue

                def mark_sent(url: str = group_url) -> None:
                    done.add(url)
                    self._save_progress("post", signature, done)

                await self._open_group(page, campaign_groups[0], group_url)
                await self._create_post(page, caption, campaign_groups, mark_sent)
            self._save_progress("post", signature, set())
            self._set_status("Đã xác nhận hoàn tất cả 2 chiến dịch đăng bài.")
            self.root.after(0, self._finish_posting)

    async def _wait_for_login(self, page: Page) -> None:
        if not await self._needs_facebook_auth(page):
            return
        if self.unattended:
            raise LoginRequired("Facebook đòi đăng nhập hoặc xác minh. Đã tắt tự comment, hãy bấm nút comment để đăng nhập lại.")

        self._set_status("Vui lòng đăng nhập và hoàn tất xác minh 2 bước trong Chrome...")
        for _ in range(600):
            if not await self._needs_facebook_auth(page):
                return
            await page.wait_for_timeout(1000)
        raise RuntimeError("Hết thời gian chờ đăng nhập/xác minh Facebook. Hãy hoàn tất trong Chrome rồi chạy lại tool.")

    async def _needs_facebook_auth(self, page: Page) -> bool:
        url = page.url.lower()
        auth_paths = ("login", "two_step_verification", "checkpoint", "security_check", "challenge")
        return any(path in url for path in auth_paths) or await self._login_form_visible(page)

    async def _login_form_visible(self, page: Page) -> bool:
        selectors = (
            'input[name="email"]',
            'input[name="pass"]',
            'input[type="password"]',
            'button[name="login"]',
        )
        for selector in selectors:
            if await page.locator(selector).first.is_visible():
                return True
        return False

    async def _create_post(self, page: Page, caption: str, groups: list[str], mark_sent: Callable[[], None]) -> None:
        self._set_status("Đang mở bài viết trong group chính...")
        await self._click_create_post(page)
        await page.wait_for_timeout(1000)

        self._set_status(f"Đang tải {len(self.image_paths)} ảnh...")
        file_input = page.locator('input[type="file"]').last
        await file_input.set_input_files(self.image_paths)
        await page.wait_for_timeout(2000)

        self._set_status(f"Đang chọn group chính và {len(groups) - 1} group phụ...")
        await self._click_group_selector(page)
        for group in groups[1:]:
            search = page.locator(
                'input[placeholder="Tìm kiếm nhóm"], input[placeholder="Search groups"]'
            ).last
            await search.wait_for(state="visible", timeout=30000)
            await search.fill(GROUP_SEARCH_TERMS.get(group, group))
            await page.wait_for_timeout(700)
            await self._select_group_result(page, group, GROUP_SEARCH_TERMS.get(group, group))
        await self._click_first_visible(page, ("Xong", "Done"), "nút xác nhận chọn group")
        self._set_status("Đang nhập caption lần cuối trước khi đăng...")
        composer = await self._caption_editor(page)
        if composer is None:
            raise RuntimeError("Không tìm thấy lại ô caption sau khi chọn group.")
        await composer.click()
        await composer.fill(caption)
        typed_caption = await composer.inner_text()
        if caption not in typed_caption:
            await composer.press("Control+A")
            await composer.insert_text(caption)
            typed_caption = await composer.inner_text()
        if caption not in typed_caption:
            raise RuntimeError("Caption chưa được ghi vào bài ngay trước khi đăng, nên tool đã dừng.")
        await self._click_post_button(page)
        mark_sent()
        try:
            await page.wait_for_timeout(1500)
            if await composer.is_visible() and not (await composer.inner_text()).strip():
                await self._close_empty_composer(page)
        except Exception as error:  # noqa: BLE001
            raise RuntimeError(
                "Đã bấm Đăng nhưng chưa xử lý được popup sau khi gửi. Chrome vẫn được giữ mở để kiểm tra."
            ) from error
        await self._wait_for_post_confirmation(page, caption)

    async def _wait_for_post_confirmation(self, page: Page, caption: str) -> None:
        self._set_status("Đang chờ Facebook xử lý ảnh và kiểm tra bài đã lên...")
        await self._wait_until_posting_finishes(page, caption)
        await page.wait_for_timeout(3000)
        editor = await self._caption_editor(page)
        if editor is not None and await editor.is_visible():
            if not (await editor.inner_text()).strip():
                await self._close_empty_composer(page)
                return

        matches = page.get_by_text(caption, exact=True)
        for index in range(await matches.count()):
            if await matches.nth(index).is_visible():
                return
        raise RuntimeError(
            "Facebook đã xử lý xong nhưng không tìm thấy caption trên bài đăng. "
            "Có thể bài đã đăng trắng; tool không báo thành công và giữ Chrome mở để kiểm tra."
        )

    async def _wait_until_posting_finishes(self, page: Page, caption: str) -> None:
        """Leaving early drops the upload, so the page must stay quiet for a few seconds."""
        clock = asyncio.get_running_loop().time
        deadline = clock() + POSTING_TIMEOUT_SECONDS
        quiet_since = None
        while clock() < deadline:
            if await self._still_posting(page, caption):
                quiet_since = None
            else:
                quiet_since = quiet_since or clock()
                if clock() - quiet_since >= POSTING_QUIET_SECONDS:
                    return
            await page.wait_for_timeout(1000)
        raise RuntimeError(f"Facebook vẫn báo đang đăng sau {POSTING_TIMEOUT_SECONDS // 60} phút. Hãy kiểm tra trong Chrome.")

    async def _still_posting(self, page: Page, caption: str) -> bool:
        if await self._text_in_editor(page, caption):
            return True
        for label in ("Đang đăng", "Posting", "Đang tải lên", "Uploading"):
            if await page.get_by_text(label, exact=True).locator("visible=true").count():
                return True
        return False

    async def _close_empty_composer(self, page: Page) -> None:
        close_candidates = (
            page.locator('[aria-label="Đóng"]').last,
            page.locator('[aria-label="Close"]').last,
            page.get_by_role("button", name=re.compile(r"Đóng|Close", re.I)).last,
        )
        for candidate in close_candidates:
            if await candidate.is_visible():
                await candidate.click(timeout=10000)
                await page.wait_for_timeout(1000)
                return

    async def _caption_editor(self, page: Page):
        caption_selectors = (
            '[contenteditable="true"][aria-label*="Bạn viết"]',
            '[contenteditable="true"][aria-label*="What\'s on your mind"]',
            '[contenteditable="true"][data-placeholder*="Bạn viết"]',
            '[contenteditable="true"][data-placeholder*="What\'s on your mind"]',
        )
        for selector in caption_selectors:
            editors = page.locator(selector)
            for index in range(await editors.count() - 1, -1, -1):
                editor = editors.nth(index)
                if await editor.is_visible():
                    return editor

        editors = page.locator('[contenteditable="true"]')
        for index in range(await editors.count()):
            editor = editors.nth(await editors.count() - index - 1)
            if await editor.is_visible():
                return editor
        return None

    async def _click_when_ready(self, page: Page, candidates: tuple[Locator, ...], error: str) -> None:
        """Click the first candidate that is visible and enabled, waiting up to a minute."""
        for _ in range(60):
            for candidate in candidates:
                if await candidate.is_visible() and await candidate.is_enabled():
                    await candidate.click(timeout=10000)
                    return
            await page.wait_for_timeout(1000)
        raise RuntimeError(f"{error} URL hiện tại: {page.url}")

    async def _click_post_button(self, page: Page) -> None:
        labels = re.compile(r"^Đăng$|^Post$", re.I)
        candidates = (
            page.get_by_role("button", name=labels).last,
            page.locator('button').filter(has_text=labels).last,
        )
        await self._click_when_ready(page, candidates, "Không tìm thấy nút Đăng đang hoạt động sau khi chọn group.")

    async def _select_group_result(self, page: Page, group: str, search_term: str) -> None:
        result = await self._visible_text_match(page, group)
        if result is None:
            result = await self._visible_text_match(page, group.split(" - ")[0])
        if result is None:
            result = await self._visible_text_match(page, search_term)
        if result is None:
            raise RuntimeError(f"Không thấy kết quả group '{group}' sau khi search '{search_term}'.")
        await result.scroll_into_view_if_needed()

        row = result.locator(
            "xpath=ancestor::*[.//*[@role='checkbox'] or .//*[@aria-checked] or .//input[@type='checkbox']][1]"
        )
        if await row.count() and await row.is_visible():
            checkbox = row.locator("[role='checkbox'], [aria-checked], input[type='checkbox']").last
            if await checkbox.count() and await checkbox.is_visible():
                await checkbox.click(timeout=10000)
                return

        result_box = await result.bounding_box()
        if result_box:
            checkbox_candidates = page.locator("[role='checkbox'], [aria-checked], input[type='checkbox']")
            nearest = None
            nearest_distance = float("inf")
            for index in range(await checkbox_candidates.count()):
                candidate = checkbox_candidates.nth(index)
                if not await candidate.is_visible():
                    continue
                box = await candidate.bounding_box()
                if not box or box["x"] <= result_box["x"]:
                    continue
                distance = abs((box["y"] + box["height"] / 2) - (result_box["y"] + result_box["height"] / 2))
                if distance < nearest_distance:
                    nearest = candidate
                    nearest_distance = distance
            if nearest is not None and nearest_distance < 80:
                await nearest.click(timeout=10000)
                return

            search_box = await page.locator(
                'input[placeholder="Tìm kiếm nhóm"], input[placeholder="Search groups"]'
            ).last.bounding_box()
            if search_box:
                await page.mouse.click(
                    search_box["x"] + search_box["width"] - 35,
                    result_box["y"] + result_box["height"] / 2,
                )
                await page.wait_for_timeout(500)
                return

            row_box = await result.evaluate(
                """element => {
                    const textRect = element.getBoundingClientRect();
                    let current = element.parentElement;
                    while (current) {
                        const rect = current.getBoundingClientRect();
                        if (rect.width > textRect.width * 1.5 && rect.height >= 30 && rect.height <= 110) {
                            return {x: rect.x, y: rect.y, width: rect.width, height: rect.height};
                        }
                        current = current.parentElement;
                    }
                    return null;
                }"""
            )
            if row_box:
                await page.mouse.click(
                    row_box["x"] + row_box["width"] - 28,
                    row_box["y"] + row_box["height"] / 2,
                )
                return
        raise RuntimeError(f"Tìm thấy group '{group}' nhưng không tìm thấy ô checkbox để chọn.")

    async def _visible_text_match(self, page: Page, text: str):
        exact_candidates = page.get_by_text(text, exact=True)
        for index in range(await exact_candidates.count()):
            candidate = exact_candidates.nth(index)
            if await candidate.is_visible():
                return candidate

        candidates = page.get_by_text(re.compile(re.escape(text), re.I))
        for index in range(await candidates.count()):
            candidate = candidates.nth(index)
            if await candidate.is_visible():
                return candidate
        return None

    async def _click_group_selector(self, page: Page) -> None:
        labels = re.compile(
            r"Thêm nhóm|Add group|Đăng vào nhóm|Post to group|Chọn nhóm|Choose group|Share to groups",
            re.I,
        )
        candidates = (
            page.locator('button:has-text("Thêm nhóm")').last,
            page.locator('[role="button"]:has-text("Thêm nhóm")').last,
            page.get_by_text("Thêm nhóm", exact=True).last,
            page.get_by_role("button", name=labels).last,
            page.get_by_text(labels).last,
            page.locator('[role="button"]').filter(has_text=labels).last,
            page.locator('[aria-label]').filter(has_text=labels).last,
        )
        await self._click_when_ready(
            page,
            candidates,
            "Không tìm thấy bộ chọn group trong màn hình tạo bài. Facebook không cung cấp tính năng đăng nhiều group "
            "cho giao diện/tài khoản này.",
        )

    async def _open_group(self, page: Page, group_name: str, group_url: str) -> None:
        self._set_status(f"Đang mở group chính: {group_name}")
        await page.goto(group_url, wait_until="domcontentloaded")
        await page.wait_for_timeout(2500)
        if "/groups/" not in page.url.lower():
            raise RuntimeError(f"Chưa vào được group chính '{group_name}'. URL hiện tại: {page.url}")

    async def _dismiss_optional_dialogs(self, page: Page) -> None:
        for label in ("Không phải bây giờ", "Not now", "Đóng", "Close"):
            candidate = page.get_by_text(label, exact=True).last
            if await candidate.is_visible():
                try:
                    await candidate.click(timeout=3000)
                    await page.wait_for_timeout(500)
                except Exception:  # noqa: BLE001
                    pass

    async def _click_create_post(self, page: Page) -> None:
        labels = re.compile(
            r"Tạo bài viết|Create post|Bạn đang nghĩ gì|Bạn viết gì đi|What's on your mind|Viết bài",
            re.I,
        )
        candidates = (
            page.get_by_role("button", name=labels).last,
            page.locator('[role="button"]').filter(has_text=labels).last,
            page.locator('[aria-label*="Tạo bài viết"]').last,
            page.locator('[aria-label*="Create post"]').last,
        )
        await self._click_when_ready(page, candidates, "Không tìm thấy nút mở khung tạo bài viết sau khi đã đóng hộp thoại phụ.")

    async def _click_first_visible(self, page: Page, labels: tuple[str, ...], description: str) -> None:
        for label in labels:
            candidate = page.get_by_text(label, exact=True).last
            if await candidate.is_visible():
                await candidate.click(timeout=30000)
                return
        raise RuntimeError(
            f"Không tìm thấy {description}. Facebook có thể đang ở màn hình khác hoặc giao diện đã thay đổi. "
            f"URL hiện tại: {page.url}"
        )

    def _set_status(self, text: str) -> None:
        self.root.after(0, lambda: self.status_var.set(text))

    def _finish_with_error(self, error: str, unattended: bool = False, login_required: bool = False) -> None:
        self.progress.stop()
        if unattended:
            if login_required:
                self.auto_comment.set(False)
            self._report_auto_run(f"Lỗi: {error}")
            return
        self.status_var.set("Có lỗi. Hãy kiểm tra rồi đóng Chrome trước khi chạy lại.")
        messagebox.showerror("Không thể hoàn tất", error)

    def _finish_posting(self) -> None:
        self.progress.stop()
        self.status_var.set("Đã đăng xong cả 2 lượt.")
        messagebox.showinfo("Hoàn tất", "Đã đăng thành công trên 2 group chính và các group chia sẻ kèm theo.")

    def _finish_commenting(self, summary: str, unattended: bool = False) -> None:
        self.progress.stop()
        if unattended:
            self._report_auto_run(f"Đã tự {summary}")
            return
        self.status_var.set(f"Đã {summary}")
        messagebox.showinfo("Hoàn tất", f"Đã {summary}")


if __name__ == "__main__":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # Sharp text on scaled displays.
    except (AttributeError, OSError):
        pass
    app_root = Tk()
    FacebookPostApp(app_root)
    app_root.mainloop()
