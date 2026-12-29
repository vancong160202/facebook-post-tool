"""Search the player cards in the Dropbox images by name and season."""
from __future__ import annotations

import base64
import io
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import Callable

from PIL import Image, ImageChops


APP_DIR = Path(__file__).resolve().parent
SETTINGS_PATH = APP_DIR / ".facebook_post_settings.json"
CACHE_DIR = APP_DIR / ".card_cache"
INDEX_PATH = CACHE_DIR / "index.json"
FIXES_PATH = CACHE_DIR / "fixes.json"
SEASONS_PATH = APP_DIR / "seasons.json"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
INDEX_VERSION = 1
CARD_SIZE = (460, 108)
BADGE_SIZE = (54, 44)
MARGIN = 6
SQUARES = [min(255, value * value // 32) for value in range(256)] * 3
# Badges of one season differ less than this from a sample; the two most similar seasons differ by 9.
BADGE_LIMIT = 8
SAME_BADGE = 2
DARK = 34  # brighter than the background behind the cards
UNKNOWN = "?"
POSITION = re.compile(r"^[^A-Za-z]*[Il1J]?(GK|SW|[LRC]?W?B|[LRC]?[DA]?M|[LR]?W|[LRC]?F|[LR]?S|ST)$")
BADGE_TEXT = re.compile(r"^(\d.{0,4}|BWC|WC\d+|EU\d+|BTB)$", re.I)


def plain(text: str) -> str:
    text = text.replace("Đ", "D").replace("đ", "d").replace("Ø", "O").replace("ø", "o").replace("ı", "i")
    text = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9?]+", " ", text.casefold()).split())


def loose(text: str) -> str:
    """Give letters that OCR mixes up the same shape: Süle is read as Stile, Çelik as Gelik."""
    for wrong, right in (("fi", "n"), ("ti", "u"), ("6", "o"), ("0", "o"), ("1", "i"), ("l", "i"), ("g", "c"), ("j", "c")):
        text = text.replace(wrong, right)
    return text


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)


def image_folder() -> Path:
    saved = read_json(SETTINGS_PATH, {}).get("image_folder")
    if saved and Path(saved).is_dir():
        return Path(saved)
    return Path.home() / "Dropbox" / "FCOnline"


# ---------------------------------------------------------------- reading images

def run_ocr(paths: list[Path], done: Callable[[Path, list], None]) -> None:
    with tempfile.TemporaryDirectory() as folder:
        list_file = Path(folder) / "images.txt"
        list_file.write_text("\n".join(map(str, paths)), encoding="utf-8")
        with open(Path(folder) / "errors.txt", "w+b") as errors:
            process = subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(APP_DIR / "ocr.ps1"), "-ListFile", str(list_file)],
                stdout=subprocess.PIPE, stderr=errors, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            for line in process.stdout:
                result = json.loads(line)
                done(Path(result["path"]), result["words"])
            if process.wait():
                errors.seek(0)
                raise RuntimeError(errors.read().decode("utf-8", "replace")[:600])


def names_in(words: list) -> list[tuple[int, int, int, str]]:
    """Text that can be a player name: (x, centre y, height, text)."""
    lines: dict[tuple, list] = {}
    for scale, line, *word in words:
        lines.setdefault((scale, line), []).append(word)
    # The gap between a badge and a name is wider than the gap between two words.
    parts = []
    for line in lines.values():
        part = [line[0]]
        for word in line[1:]:
            before = part[-1]
            gap = word[0] - before[0] - before[2]
            if gap > max(word[3], before[3]) * 0.5 and not re.fullmatch(r"\w\.", before[4]):
                parts.append(part)
                part = []
            part.append(word)
        parts.append(part)
    found = []
    for line in parts:
        while line and (
            POSITION.match(line[0][4]) or BADGE_TEXT.match(line[0][4]) or not re.search(r"[^\W\d_]", line[0][4])
        ) and not (len(line) > 1 and line[0][4] == "X"):
            line = line[1:]
        text = " ".join(word[4] for word in line)
        if len(re.findall(r"[^\W\d_]", text)) >= 3:
            heights = [word[3] for word in line]
            found.append((line[0][0], line[0][1] + line[0][3] // 2, max(heights), text))
    return found


def columns_in(names: list, width: int) -> list[tuple[int, list]]:
    """Names line up in columns; text on shirts does not."""
    tolerance = max(5, width * 0.004)
    left, starts, most = sorted(names), [], 0
    while left:
        best = max(([n for n in left if 0 <= n[0] - start[0] <= tolerance] for start in left), key=len)
        most = max(most, len(best))
        if len(best) < max(3, most * 0.4):  # every column of an image has about as many rows
            break
        starts.append((round(statistics.median(n[0] for n in best)), statistics.median(n[2] for n in best)))
        left = [n for n in left if n not in best]
    columns = []
    for x, height in starts:
        # Misread badges form a column of their own right before the names.
        if any(0 < other - x < height * 3.4 for other, _ in starts):
            continue
        # A name can start late when OCR drops its first letter.
        columns.append((x, [n for n in names if -tolerance <= n[0] - x <= height * 2.2]))
    return sorted(columns)


def with_missing_rows(rows: list, x: int, pitch: float, image_height: int) -> list:
    """Add a "?" where OCR read no name, so that a card is never left out silently."""
    height = round(statistics.median(row[2] for row in rows))
    centres = [row[1] for row in rows]
    missing = []
    for first, second in zip(centres, centres[1:]):
        steps = round((second - first) / pitch)
        missing += [first + (second - first) * step / steps for step in range(1, steps)]
    y = centres[0] - pitch
    while y > height:
        missing.append(y)
        y -= pitch
    y = centres[-1] + pitch
    while y < image_height - height * 2:
        missing.append(y)
        y += pitch
    return sorted([*rows, *((x, round(y), height, UNKNOWN) for y in missing)], key=lambda row: row[1])


def runs(values: list[bool]) -> list[tuple[int, int]]:
    result, start = [], None
    for i, value in enumerate([*values, False]):
        if value and start is None:
            start = i
        elif not value and start is not None:
            result.append((start, i))
            start = None
    return result


def badge_boxes(bright: Image.Image, x: int, rows: list[tuple[int, int]]) -> dict[int, tuple[int, int, int, int]]:
    """Find the season badge just left of each name. rows: (centre y, text height)."""
    height = statistics.median(h for _, h in rows)
    reach = round(height * 3.6)
    start = max(0, x - reach)
    profiles = []
    for y, _ in rows:
        band = bright.crop((start, round(y - height * 0.35), x - 2, round(y + height * 0.35)))
        columns = band.resize((band.width, 1), Image.Resampling.BOX).tobytes()
        profiles.append([value > DARK for value in columns])
    share = [sum(column) / len(rows) for column in zip(*profiles)]
    spans = [s for s in runs([value >= 0.7 for value in share]) if s[1] - s[0] >= height * 0.7]
    if not spans:
        return {}
    left, right = (start + edge for edge in spans[-1])
    if right - left > height * 2.4:  # the portrait touches the badge
        left = right - round(height * 1.6)
    boxes = {}
    for y, _ in rows:
        top = max(0, round(y - height * 1.6))
        strip = bright.crop((left + 2, top, right - 2, round(y + height * 1.6)))
        values = strip.resize((1, strip.height), Image.Resampling.BOX).tobytes()
        inside = [s for s in runs([value > DARK for value in values]) if s[0] <= y - top <= s[1]]
        if inside:
            boxes[y] = (left, top + inside[0][0], right, top + inside[0][1])
    if boxes:
        usual = round(statistics.median(b[3] - b[1] for b in boxes.values()))
        for y, box in boxes.items():
            if abs(box[3] - box[1] - usual) > usual * 0.15:
                boxes[y] = (left, y - usual // 2, right, y - usual // 2 + usual)
        # Dark badges have no clear left edge, but all badges have the same proportions.
        boxes = {y: (right - round(usual * 1.22), box[1], right, box[3]) for y, box in boxes.items()}
    return boxes


def badge_picture(image: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    """The badge at one fixed size, with a margin because the detected edges are a few pixels off."""
    left, top, right, bottom = box
    width, height = BADGE_SIZE
    scale_x, scale_y = (right - left) / width, (bottom - top) / height
    area = (left - MARGIN * scale_x, top - MARGIN * scale_y, right + MARGIN * scale_x, bottom + MARGIN * scale_y)
    return image.resize((width + 2 * MARGIN, height + 2 * MARGIN), Image.Resampling.BICUBIC, box=(
        max(0, area[0]), max(0, area[1]), min(image.width, area[2]), min(image.height, area[3]),
    ))


def pack(picture: Image.Image) -> str:
    data = io.BytesIO()
    picture.save(data, "JPEG", quality=92, subsampling=0)
    return base64.b64encode(data.getvalue()).decode()


@lru_cache(maxsize=4000)
def unpack(data: str) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")


def badge_distance(first: Image.Image, second: Image.Image, shift: tuple[int, int] = (0, 0)) -> float:
    """Squared difference, so that one other digit counts more than overall blur."""
    width, height = BADGE_SIZE
    inside = 4  # skip the border, which the portrait can touch
    size = (width - 2 * inside, height - 2 * inside)
    x = y = MARGIN + inside
    a = first.crop((x, y, x + size[0], y + size[1]))
    x, y = x + shift[0], y + shift[1]
    b = second.crop((x, y, x + size[0], y + size[1]))
    data = ImageChops.difference(a, b).point(SQUARES).resize((4, 4), Image.Resampling.BOX).tobytes()
    return sum(data) / len(data)


def aligned_distance(first: Image.Image, second: Image.Image) -> float:
    """Walk from the best coarse position to the exact one."""
    reach = MARGIN + 4
    tried = {}

    def at(x: int, y: int) -> float:
        if abs(x) > reach or abs(y) > reach:
            return 255
        if (x, y) not in tried:
            tried[x, y] = badge_distance(first, second, (x, y))
        return tried[x, y]

    x, y = min(((x, y) for x in range(-8, 9, 2) for y in (-3, 0, 3)), key=lambda p: at(*p))
    while True:
        best = min(((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)), key=lambda p: at(*p))
        if at(*best) >= at(x, y):
            return at(x, y)
        x, y = best


@lru_cache(maxsize=4000)
def small(data: str, shift: int = 0) -> Image.Image:
    width, height = BADGE_SIZE
    picture = unpack(data).crop((MARGIN + shift, MARGIN, MARGIN + shift + width, MARGIN + height))
    return picture.resize((14, 11), Image.Resampling.BOX)


def nearest_seasons(badge: str, seasons: dict[str, list[str]], count: int = 5) -> list[tuple[float, str]]:
    """Closest seasons first. A quick look at small pictures picks the ones worth aligning."""
    def rough(sample: str) -> int:
        return min(sum(ImageChops.difference(small(sample), small(badge, shift)).tobytes()) for shift in (-5, 0, 5))

    samples = sorted(((rough(sample), season, sample) for season, group in seasons.items() for sample in group))
    return sorted((aligned_distance(unpack(sample), unpack(badge)), season) for _, season, sample in samples[:count])


def is_crossed(image: Image.Image, box: tuple[int, int, int, int]) -> bool:
    """The red X stickers are one flat colour, unlike red shirts."""
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    middle = (top + bottom) // 2
    area = image.crop((max(0, left - width * 3), middle - height // 3, right + width * 3, middle + height // 3))
    pixels = area.resize((max(1, area.width // 3), max(1, area.height // 3)), Image.Resampling.NEAREST).tobytes()
    red = sum(
        1 for r, g, b in zip(pixels[::3], pixels[1::3], pixels[2::3])
        if r > 240 and 38 <= g <= 66 and 38 <= b <= 66
    )
    return red * 9 > width * height * 0.25


def cards_in(image: Image.Image, words: list) -> tuple[list[dict], list[Image.Image]]:
    red, green, blue = image.split()
    bright = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    cards, pictures = [], []
    columns = []
    steps = []
    for x, members in columns_in(names_in(words), image.width):
        rows: list[list] = []
        for name in sorted(members, key=lambda n: n[1]):
            if rows and name[1] - rows[-1][-1][1] < name[2] * 0.8:
                rows[-1].append(name)
            else:
                rows.append([name])
        # Several OCR sizes may have read the row: keep the one that starts at the column.
        best = [min(row, key=lambda n: (abs(n[0] - x) > n[2] * 0.4, -len(n[3]))) for row in rows]
        columns.append((x, best))
        # Shorter steps lead to other text of the same card, such as a rating read as letters.
        steps += [b[1] - a[1] for a, b in zip(best, best[1:]) if b[1] - a[1] > a[2] * 3.2]
    pitch = statistics.median(steps) if steps else 0
    for x, rows in columns:
        best = []
        for name in rows:
            if best and name[1] - best[-1][1] < pitch * 0.7:
                if len(name[3]) > len(best[-1][3]):
                    best[-1] = name
            else:
                best.append(name)
        if pitch:
            best = with_missing_rows(best, x, pitch, image.height)
        boxes = badge_boxes(bright, x, [(n[1], n[2]) for n in best])
        for _, y, _, text in best:
            if y not in boxes:
                continue
            box = boxes[y]
            left, top, right, bottom = box
            width, height = right - left, bottom - top
            cards.append({
                "raw": text,
                "badge": pack(badge_picture(image, box)),
                "crossed": is_crossed(image, box),
            })
            area = (
                max(0, round(left - width * 5.8)), max(0, round(top - height * 0.7)),
                min(image.width, round(right + width * 5.9)), min(image.height, round(bottom + height * 2.1)),
            )
            picture = Image.new("RGB", CARD_SIZE, (20, 22, 22))
            crop = image.crop(area)
            crop.thumbnail(CARD_SIZE, Image.Resampling.LANCZOS)
            picture.paste(crop, (0, 0))
            pictures.append(picture)
    return cards, pictures


# ---------------------------------------------------------------- index

class CardIndex:
    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder or image_folder()
        saved = read_json(INDEX_PATH, {})
        same = saved.get("version") == INDEX_VERSION and saved.get("folder") == str(self.folder)
        self.files: dict[str, dict] = saved["files"] if same else {}
        self.fixes: dict[str, str] = read_json(FIXES_PATH, {})
        self.seasons: dict[str, list[str]] = read_json(SEASONS_PATH, {})
        self.lock = threading.Lock()
        self.cards: list[dict] = []
        self._build_cards()

    def refresh(self, progress: Callable[[int, int], None] = lambda done, total: None) -> list[str]:
        """Read new and changed images. Returns the images that could not be read."""
        if not self.folder.is_dir():
            raise RuntimeError(f"Không thấy folder ảnh: {self.folder}")
        current = {}
        for path in sorted(self.folder.iterdir()):
            if path.suffix.lower() in IMAGE_EXTENSIONS:
                stat = path.stat()
                current[path.name] = [stat.st_size, stat.st_mtime_ns]
        self.files = {name: entry for name, entry in self.files.items() if name in current}
        todo = [self.folder / name for name, stamp in current.items() if self.files.get(name, {}).get("stamp") != stamp]
        done = 0
        failed: list[str] = []

        def add(path: Path, words: list) -> None:
            nonlocal done
            with Image.open(path) as opened:
                cards, pictures = cards_in(opened.convert("RGB"), words)
            self._set_seasons(cards)
            CACHE_DIR.mkdir(exist_ok=True)
            strip = Image.new("RGB", (CARD_SIZE[0], CARD_SIZE[1] * max(1, len(pictures))))
            for i, picture in enumerate(pictures):
                strip.paste(picture, (0, i * CARD_SIZE[1]))
            strip.save(CACHE_DIR / f"{path.name}.cards.jpg", quality=88)
            with self.lock:
                self.files[path.name] = {"stamp": current[path.name], "cards": cards}
                done += 1
                progress(done, len(todo))

        def work(paths: list[Path]) -> None:
            try:
                run_ocr(paths, add)
            except (RuntimeError, OSError, ValueError):
                # One bad image stops its whole batch, so read the rest one at a time.
                for path in paths:
                    if self.files.get(path.name, {}).get("stamp") != current[path.name]:
                        try:
                            run_ocr([path], add)
                        except (RuntimeError, OSError, ValueError):
                            failed.append(path.name)

        if todo:
            progress(0, len(todo))
            workers = min(len(todo), 6, max(1, (os.cpu_count() or 2) // 2))
            with ThreadPoolExecutor(workers) as pool:
                list(pool.map(work, [todo[i::workers] for i in range(workers)]))
            card_picture_strip.cache_clear()
            self._read_missing_names({path.name for path in todo})
        for strip in CACHE_DIR.glob("*.cards.jpg"):
            if strip.name.removesuffix(".cards.jpg") not in current:
                strip.unlink()
        self._save()
        card_picture_strip.cache_clear()
        self._build_cards()
        return sorted(failed)

    def _read_missing_names(self, files: set[str]) -> None:
        """Names that OCR misses in the full image are usually readable on their own."""
        missing = {}
        with tempfile.TemporaryDirectory() as folder:
            for file in files & self.files.keys():
                for row, card in enumerate(self.files[file]["cards"]):
                    if card["raw"] == UNKNOWN:
                        name = card_picture({"file": file, "row": row}).crop((238, 10, CARD_SIZE[0], 58))
                        name = name.resize((name.width * 2, name.height * 2), Image.Resampling.BICUBIC)
                        page = Image.new("RGB", (name.width + 120, name.height + 120), (20, 22, 22))
                        page.paste(name, (60, 60))
                        path = Path(folder) / f"{len(missing)}.png"
                        page.save(path)
                        missing[path.name] = card

            def add(path: Path, words: list) -> None:
                names = [name[3] for name in names_in(words)]
                if names:
                    missing[path.name]["raw"] = max(names, key=len)

            if missing:
                try:
                    run_ocr([Path(folder) / name for name in missing], add)
                except (RuntimeError, OSError, ValueError):
                    pass  # they stay "?" and the window says so

    def _build_cards(self) -> None:
        cards = []
        for file in sorted(self.files):
            for row, card in enumerate(self.files[file]["cards"]):
                name = self.fixes.get(f"{file}|{row}|{card['raw']}", card["raw"])
                cards.append({**card, "file": file, "row": row, "name": name})
        # A sticker over the name leaves "Ne X r Jr": match it with a name read elsewhere.
        names = {plain(card["name"]).replace(" ", ""): card["name"] for card in cards if not re.search(r"\bX\b", card["name"])}
        for card in cards:
            pieces = re.split(r"(?:^|\s)X(?:\s|$)", card["name"])
            if len(pieces) == 2 and card["crossed"]:
                start, end = (plain(piece).replace(" ", "") for piece in pieces)
                scores = sorted(((
                    SequenceMatcher(None, end, name[-len(end):]).ratio() if end else 1, name
                ) for name in names if name.startswith(start) and len(name) > len(start) + len(end)), reverse=True)
                if scores and scores[0][0] >= 0.7 and (len(scores) == 1 or scores[1][0] < scores[0][0]):
                    card["name"] = names[scores[0][1]]
        self.cards = cards

    def _set_seasons(self, cards: list[dict]) -> None:
        seen: list[tuple[str, str]] = []
        for card in cards:
            # Most cards of an image share one badge, so compare with the last ones first.
            for badge, season in reversed(seen):
                if badge_distance(unpack(badge), unpack(card["badge"])) < SAME_BADGE:
                    card["season"] = season
                    break
            else:
                distance, season = min(nearest_seasons(card["badge"], self.seasons), default=(255, UNKNOWN))
                card["season"] = season if distance <= BADGE_LIMIT else UNKNOWN
                seen.append((card["badge"], card["season"]))

    def correct(self, card: dict, name: str, season: str) -> None:
        if name and name != card["name"]:
            self.fixes[f"{card['file']}|{card['row']}|{card['raw']}"] = name
            write_json(FIXES_PATH, self.fixes)
        if season and season != card["season"]:
            picture = unpack(card["badge"])

            def same(badge: str) -> bool:
                return badge_distance(picture, unpack(badge)) < SAME_BADGE

            self.seasons = {
                key: [sample for sample in samples if not same(sample)] for key, samples in self.seasons.items()
            }
            self.seasons.setdefault(season, []).append(card["badge"])
            write_json(SEASONS_PATH, self.seasons)
            for entry in self.files.values():
                for other in entry["cards"]:
                    if same(other["badge"]) or (
                        other["season"] == UNKNOWN and aligned_distance(picture, unpack(other["badge"])) <= BADGE_LIMIT
                    ):
                        other["season"] = season
            self._save()
        self._build_cards()

    def _save(self) -> None:
        write_json(INDEX_PATH, {"version": INDEX_VERSION, "folder": str(self.folder), "files": self.files})

    def search(self, query: str) -> list[dict]:
        """Commas separate alternatives; the words of each one must all match."""
        seasons = {plain(card["season"]) for card in self.cards}
        scored = []
        groups = [words for part in query.split(",") if (words := plain(part).split())]
        for card in self.cards:
            scores = [self._score(card, words, seasons) for words in groups]
            if scores and max(scores) > 0:
                scored.append((scores.index(max(scores)), -max(scores), plain(card["name"]), card["file"], card["row"], card))
        return [item[-1] for item in sorted(scored, key=lambda item: item[:-1])]

    @staticmethod
    def _score(card: dict, words: list[str], seasons: set[str]) -> float:
        name = plain(card["name"])
        total = 1.0
        for word in words:
            if word in seasons:
                if plain(card["season"]) != word:
                    return 0
            elif word in name:
                continue
            elif len(word) >= 4 and loose(word) in loose(name):
                total = min(total, 0.95)
            else:
                # Forgive a mistyped letter, but keep Ronaldinho out of a search for Ronaldo.
                close = max((
                    SequenceMatcher(None, word, part).ratio() for part in name.split() if abs(len(part) - len(word)) <= 1
                ), default=0)
                if len(word) < 5 or close < 0.8:
                    return 0
                total = min(total, close)
        return total


@lru_cache(maxsize=100)
def card_picture_strip(file: str) -> Image.Image:
    with Image.open(CACHE_DIR / f"{file}.cards.jpg") as strip:
        return strip.convert("RGB")


def card_picture(card: dict) -> Image.Image:
    width, height = CARD_SIZE
    return card_picture_strip(card["file"]).crop((0, card["row"] * height, width, (card["row"] + 1) * height))


# ---------------------------------------------------------------- window

def main() -> None:
    if len(sys.argv) > 1:
        sys.stdout.reconfigure(encoding="utf-8")
        index = CardIndex()
        failed = index.refresh()
        for card in index.search(" ".join(sys.argv[1:])):
            print(f"{card['name']:<28}{card['season']:<8}{card['file']}{'  [X]' if card['crossed'] else ''}")
        if failed:
            print("Không đọc được:", ", ".join(failed))
        return
    from search_window import SearchWindow
    SearchWindow().run()


if __name__ == "__main__":
    main()
