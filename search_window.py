"""Window of the card search. Start it with search.py."""
from __future__ import annotations

import ctypes
import os
import queue
import threading
from tkinter import BooleanVar, Canvas, StringVar, Tk, Toplevel, messagebox, ttk

from PIL import ImageTk

from search import CARD_SIZE, UNKNOWN, CardIndex, card_picture


FONT = "Segoe UI"
MAX_ROWS = 150
ROW = CARD_SIZE[1] + 10
HINT = "Gõ tên, thêm mùa nếu cần. Dấu phẩy để tìm nhiều người: neymar 22ts, ronaldo"


class SearchWindow:
    def __init__(self) -> None:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
        self.root = Tk()
        self.root.title("Tìm thẻ FC Online")
        self.root.geometry("820x760")
        self.root.minsize(700, 400)
        self.index = CardIndex()
        self.events: queue.Queue = queue.Queue()
        self.pictures: list = []
        self.shown: list[dict] = []
        self.timer: str | None = None
        self.scanning = False
        self.query = StringVar()
        self.hide_crossed = BooleanVar(value=False)
        self.status = StringVar()

        top = ttk.Frame(self.root, padding=(14, 12, 14, 6))
        top.pack(fill="x")
        entry = ttk.Entry(top, textvariable=self.query, font=(FONT, 15))
        entry.pack(side="left", fill="x", expand=True)
        entry.focus_set()
        self.scan_button = ttk.Button(top, text="Quét lại", command=self.scan)
        self.scan_button.pack(side="left", padx=(10, 0))
        options = ttk.Frame(self.root, padding=(14, 0, 14, 8))
        options.pack(fill="x")
        ttk.Checkbutton(options, text="Ẩn thẻ đã đánh X", variable=self.hide_crossed, command=self.show).pack(side="right")
        ttk.Label(options, textvariable=self.status, font=(FONT, 10)).pack(side="left")
        ttk.Label(
            self.root, text="Bấm vào thẻ để mở ảnh gốc. Chuột phải để sửa tên hoặc mùa đọc sai.",
            foreground="#666", padding=(14, 6),
        ).pack(side="bottom", anchor="w")

        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True)
        self.canvas = Canvas(body, bg="#101213", highlightthickness=0)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.query.trace_add("write", lambda *_: self.show_soon())
        self.root.bind("<MouseWheel>", lambda event: self.canvas.yview_scroll(-event.delta // 40, "units"))
        self.root.bind("<Escape>", lambda _: self.query.set(""))
        self.canvas.configure(yscrollincrement=20)
        self.canvas.bind("<Button-1>", self.open_image)
        self.canvas.bind("<Button-3>", self.edit_card)
        self.show()
        self.scan()
        self.root.after(100, self.read_events)

    def run(self) -> None:
        self.root.mainloop()

    def scan(self) -> None:
        if self.scanning:
            return
        self.scanning = True
        self.scan_button.state(["disabled"])

        def work() -> None:
            try:
                failed = self.index.refresh(lambda done, total: self.events.put(("progress", (done, total))))
                self.events.put(("done", failed))
            except Exception as error:  # shown to the user; the window must stay usable
                self.events.put(("error", str(error)))

        threading.Thread(target=work, daemon=True).start()

    def read_events(self) -> None:
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "progress":
                self.status.set(f"Đang đọc ảnh mới: {value[0]}/{value[1]}")
                continue
            self.scanning = False
            self.scan_button.state(["!disabled"])
            self.show()
            if kind == "error":
                messagebox.showerror("Không quét được ảnh", value)
            elif value:
                messagebox.showwarning("Có ảnh không đọc được", "Các ảnh này không có trong kết quả:\n" + "\n".join(value))
        self.root.after(100, self.read_events)

    def show_soon(self) -> None:
        if self.timer:
            self.root.after_cancel(self.timer)
        self.timer = self.root.after(150, self.show)

    def show(self) -> None:
        self.timer = None
        query = self.query.get()
        found = self.index.search(query)
        crossed = sum(card["crossed"] for card in found)
        if self.hide_crossed.get():
            found = [card for card in found if not card["crossed"]]
        self.canvas.delete("all")
        self.canvas.yview_moveto(0)
        self.pictures = []
        self.shown = found[:MAX_ROWS]
        for i, card in enumerate(self.shown):
            y = i * ROW + 5
            try:
                picture = ImageTk.PhotoImage(card_picture(card))
            except OSError:  # the image is being read again
                picture = None
            if picture:
                self.pictures.append(picture)
                self.canvas.create_image(10, y, image=picture, anchor="nw")
            x = CARD_SIZE[0] + 30
            self.canvas.create_text(x, y + 10, text=card["name"], fill="white", font=(FONT, 13, "bold"), anchor="nw")
            self.canvas.create_text(x, y + 40, text=f"Mùa {card['season']}", fill="#7ee787", font=(FONT, 12), anchor="nw")
            self.canvas.create_text(x, y + 68, text=card["file"], fill="#a8b0b8", font=(FONT, 11), anchor="nw")
            if card["crossed"]:
                self.canvas.create_text(x + 110, y + 68, text="Đã đánh X", fill="#ff6b6b", font=(FONT, 11, "bold"), anchor="nw")
        self.canvas.configure(scrollregion=(0, 0, 1, max(1, len(self.shown) * ROW)))
        if self.scanning and query:
            return
        if not query.strip():
            unread = sum(UNKNOWN in (card["name"], card["season"]) for card in self.index.cards)
            extra = f" ({unread} thẻ chưa đọc được, gõ ? để xem)" if unread else ""
            self.status.set(f"{len(self.index.cards)} thẻ{extra}. {HINT}" if not unread else f"{len(self.index.cards)} thẻ{extra}")
        else:
            more = f", hiện {MAX_ROWS} thẻ đầu" if len(found) > MAX_ROWS else ""
            self.status.set(f"{len(found)} thẻ{more}" + (f", {crossed} thẻ đã đánh X" if crossed else ""))

    def card_at(self, event) -> dict | None:
        row = int(self.canvas.canvasy(event.y) // ROW)
        return self.shown[row] if 0 <= row < len(self.shown) else None

    def open_image(self, event) -> None:
        card = self.card_at(event)
        if card:
            try:
                os.startfile(self.index.folder / card["file"])
            except OSError as error:
                messagebox.showerror("Không mở được ảnh", str(error))

    def edit_card(self, event) -> None:
        card = self.card_at(event)
        if not card or self.scanning:
            return
        window = Toplevel(self.root)
        window.title("Sửa thẻ")
        window.transient(self.root)
        frame = ttk.Frame(window, padding=14)
        frame.pack()
        name, season = StringVar(value=card["name"]), StringVar(value=card["season"])
        for row, (label, value) in enumerate((("Tên", name), ("Mùa (áp dụng cho mọi thẻ cùng nhãn)", season))):
            ttk.Label(frame, text=label).grid(row=row * 2, column=0, sticky="w")
            ttk.Entry(frame, textvariable=value, width=34, font=(FONT, 11)).grid(row=row * 2 + 1, column=0, pady=(0, 10))

        def save(_=None) -> None:
            self.index.correct(card, name.get().strip(), season.get().strip())
            window.destroy()
            self.show()

        ttk.Button(frame, text="Lưu", command=save).grid(row=4, column=0, sticky="e")
        window.bind("<Return>", save)
        window.bind("<Escape>", lambda _: window.destroy())
        window.grab_set()
