from collections import deque
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from tkinter import Button, Checkbutton, Entry, IntVar, Label, StringVar, Tk, filedialog, messagebox

from PIL import Image, ImageFilter

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = BASE_DIR / "generated_pets"


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return BASE_DIR


CONFIG_FILE = app_dir() / "DesktopPetMaker.config.json"


def color_distance(left: tuple[int, int, int], right: tuple[int, int, int]) -> int:
    return sum((left[index] - right[index]) ** 2 for index in range(3))


def remove_edge_background(image: Image.Image, tolerance: int = 44) -> Image.Image:
    rgba = image.convert("RGBA")
    width, height = rgba.size
    pixels = rgba.load()
    corner_colors = [
        pixels[0, 0][:3],
        pixels[width - 1, 0][:3],
        pixels[0, height - 1][:3],
        pixels[width - 1, height - 1][:3],
    ]
    threshold = tolerance * tolerance
    foreground_seed = Image.new("L", (width, height), 0)
    seed_pixels = foreground_seed.load()

    for y in range(height):
        for x in range(width):
            r, g, b, a = pixels[x, y]
            if a < 16:
                continue
            color = (r, g, b)
            if not any(color_distance(color, bg) <= threshold for bg in corner_colors):
                seed_pixels[x, y] = 255

    # Dilating non-background pixels creates a soft barrier around the subject.
    # This prevents dark body parts, clothing, hair, or arms from being eaten
    # when they are close in color to a dark background.
    protected = foreground_seed.filter(ImageFilter.MaxFilter(13)).load()

    def is_background(x: int, y: int) -> bool:
        r, g, b, a = pixels[x, y]
        if a < 16:
            return True
        if protected[x, y] > 0:
            return False
        color = (r, g, b)
        return any(color_distance(color, bg) <= threshold for bg in corner_colors)

    visited = bytearray(width * height)
    queue: deque[tuple[int, int]] = deque()

    def enqueue(x: int, y: int) -> None:
        index = y * width + x
        if visited[index] or not is_background(x, y):
            return
        visited[index] = 1
        queue.append((x, y))

    for x in range(width):
        enqueue(x, 0)
        enqueue(x, height - 1)
    for y in range(height):
        enqueue(0, y)
        enqueue(width - 1, y)

    while queue:
        x, y = queue.popleft()
        if x > 0:
            enqueue(x - 1, y)
        if x < width - 1:
            enqueue(x + 1, y)
        if y > 0:
            enqueue(x, y - 1)
        if y < height - 1:
            enqueue(x, y + 1)

    out = rgba.copy()
    out_pixels = out.load()
    for y in range(height):
        row = y * width
        for x in range(width):
            if visited[row + x]:
                r, g, b, _a = out_pixels[x, y]
                out_pixels[x, y] = (r, g, b, 0)
    return keep_main_subject(out)


def keep_main_subject(image: Image.Image, bridge_size: int = 15) -> Image.Image:
    rgba = image.convert("RGBA")
    width, height = rgba.size
    alpha = rgba.getchannel("A")
    bridged = alpha.point(lambda value: 255 if value > 12 else 0).filter(ImageFilter.MaxFilter(bridge_size))
    mask_pixels = bridged.load()
    visited = bytearray(width * height)
    components: list[list[tuple[int, int]]] = []

    for start_y in range(height):
        for start_x in range(width):
            start_index = start_y * width + start_x
            if visited[start_index] or mask_pixels[start_x, start_y] == 0:
                continue
            visited[start_index] = 1
            queue: deque[tuple[int, int]] = deque([(start_x, start_y)])
            component: list[tuple[int, int]] = []

            while queue:
                x, y = queue.popleft()
                component.append((x, y))
                for nx in (x - 1, x, x + 1):
                    for ny in (y - 1, y, y + 1):
                        if nx == x and ny == y:
                            continue
                        if nx < 0 or ny < 0 or nx >= width or ny >= height:
                            continue
                        index = ny * width + nx
                        if visited[index] or mask_pixels[nx, ny] == 0:
                            continue
                        visited[index] = 1
                        queue.append((nx, ny))

            components.append(component)

    if not components:
        return rgba

    main_component = max(components, key=len)
    keep = bytearray(width * height)
    for x, y in main_component:
        keep[y * width + x] = 1

    out = rgba.copy()
    out_pixels = out.load()
    original_alpha = alpha.load()
    for y in range(height):
        row = y * width
        for x in range(width):
            if not keep[row + x] and original_alpha[x, y] > 0:
                r, g, b, _a = out_pixels[x, y]
                out_pixels[x, y] = (r, g, b, 0)
    return out


def fill_internal_holes(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    width, height = rgba.size
    alpha = rgba.getchannel("A")
    solid = alpha.point(lambda value: 255 if value > 12 else 0)
    solid = solid.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))
    solid_pixels = solid.load()
    visited = bytearray(width * height)
    queue: deque[tuple[int, int]] = deque()

    def enqueue(x: int, y: int) -> None:
        index = y * width + x
        if visited[index] or solid_pixels[x, y] != 0:
            return
        visited[index] = 1
        queue.append((x, y))

    for x in range(width):
        enqueue(x, 0)
        enqueue(x, height - 1)
    for y in range(height):
        enqueue(0, y)
        enqueue(width - 1, y)

    while queue:
        x, y = queue.popleft()
        if x > 0:
            enqueue(x - 1, y)
        if x < width - 1:
            enqueue(x + 1, y)
        if y > 0:
            enqueue(x, y - 1)
        if y < height - 1:
            enqueue(x, y + 1)

    out = rgba.copy()
    out_pixels = out.load()
    original_pixels = rgba.load()
    for y in range(height):
        row = y * width
        for x in range(width):
            if solid_pixels[x, y] == 0 and not visited[row + x]:
                # Fill holes with a softly blended local color from nearby
                # visible pixels. This protects belly/chest centers from being
                # cut into transparent voids.
                colors = []
                for radius in (3, 7, 13):
                    for nx in range(max(0, x - radius), min(width, x + radius + 1)):
                        for ny in range(max(0, y - radius), min(height, y + radius + 1)):
                            r, g, b, a = original_pixels[nx, ny]
                            if a > 32:
                                colors.append((r, g, b))
                    if colors:
                        break
                if colors:
                    r = sum(color[0] for color in colors) // len(colors)
                    g = sum(color[1] for color in colors) // len(colors)
                    b = sum(color[2] for color in colors) // len(colors)
                    out_pixels[x, y] = (r, g, b, 255)
    return out


def refine_living_subject(image: Image.Image) -> Image.Image:
    """Prefer the central living subject over attached props.

    This approximates the "lift subject" idea used by photo apps: border pixels
    are sure background, the central character area is sure foreground, and the
    rest is resolved by iterative segmentation. It helps remove held objects or
    screenshot fragments that are connected to the body but visually different.
    """
    if cv2 is None or np is None:
        return image

    rgba = image.convert("RGBA")
    alpha = np.array(rgba.getchannel("A"))
    if alpha.max() == 0:
        return rgba

    arr = np.array(rgba)
    rgb = arr[:, :, :3]
    height, width = alpha.shape

    mask = np.full((height, width), cv2.GC_BGD, dtype=np.uint8)
    visible = alpha > 18
    mask[visible] = cv2.GC_PR_FGD

    # Transparent/near-transparent pixels and a thin image border are definite bg.
    mask[alpha <= 18] = cv2.GC_BGD
    border = max(6, min(width, height) // 80)
    mask[:border, :] = cv2.GC_BGD
    mask[-border:, :] = cv2.GC_BGD
    mask[:, :border] = cv2.GC_BGD
    mask[:, -border:] = cv2.GC_BGD

    # Sure foreground: central visible area, biased toward the character body.
    ys, xs = np.where(visible)
    if len(xs) < 50:
        return rgba
    left, right = int(xs.min()), int(xs.max())
    top, bottom = int(ys.min()), int(ys.max())
    box_w = max(1, right - left)
    box_h = max(1, bottom - top)
    core_x1 = left + int(box_w * 0.24)
    core_x2 = left + int(box_w * 0.76)
    core_y1 = top + int(box_h * 0.12)
    core_y2 = top + int(box_h * 0.88)
    core = np.zeros((height, width), dtype=bool)
    core[core_y1:core_y2, core_x1:core_x2] = True
    sure_fg = visible & core

    # Keep lower center as probable foreground for legs/tail, but not definite:
    # this preserves limbs while allowing a held prop to be rejected.
    if sure_fg.sum() > 80:
        mask[sure_fg] = cv2.GC_FGD

    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    try:
        cv2.grabCut(bgr, mask, None, bgd_model, fgd_model, 5, cv2.GC_INIT_WITH_MASK)
    except cv2.error:
        return rgba

    refined = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype("uint8")
    refined = cv2.morphologyEx(refined, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
    refined = cv2.morphologyEx(refined, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)

    # Never allow the final mask to invent pixels outside the earlier cutout.
    refined = np.where(alpha > 18, refined, 0).astype("uint8")
    result = arr.copy()
    result[:, :, 3] = np.where(refined > 0, arr[:, :, 3], 0).astype("uint8")
    return fill_internal_holes(keep_main_subject(Image.fromarray(result, "RGBA"), bridge_size=9))


def crop_to_subject(image: Image.Image, padding: int = 72) -> Image.Image:
    rgba = image.convert("RGBA")
    bbox = rgba.getchannel("A").getbbox()
    if not bbox:
        return rgba
    left, top, right, bottom = bbox
    left = max(0, left - padding)
    top = max(0, top - padding)
    right = min(rgba.width, right + padding)
    bottom = min(rgba.height, bottom + padding)
    cropped = rgba.crop((left, top, right, bottom))
    return cropped


def ensure_safe_subject_margin(image: Image.Image, min_margin: int = 56) -> Image.Image:
    rgba = image.convert("RGBA")
    bbox = rgba.getchannel("A").getbbox()
    if not bbox:
        return rgba
    left, top, right, bottom = bbox
    margins = [left, top, rgba.width - right, rgba.height - bottom]
    if min(margins) >= min_margin:
        return rgba

    new_width = rgba.width + max(0, min_margin - left) + max(0, min_margin - (rgba.width - right))
    new_height = rgba.height + max(0, min_margin - top) + max(0, min_margin - (rgba.height - bottom))
    offset_x = max(0, min_margin - left)
    offset_y = max(0, min_margin - top)
    canvas = Image.new("RGBA", (new_width, new_height), (255, 255, 255, 0))
    canvas.alpha_composite(rgba, (offset_x, offset_y))
    return canvas


def dominant_living_color(image: Image.Image) -> tuple[int, int, int] | None:
    rgba = image.convert("RGBA")
    width, height = rgba.size
    pixels = rgba.load()
    bins: dict[tuple[int, int, int], int] = {}
    for y in range(height):
        for x in range(width):
            r, g, b, a = pixels[x, y]
            if a < 32:
                continue
            brightness = (r + g + b) / 3
            if brightness < 55:
                continue
            # Skip near-white highlights/background residue.
            if r > 235 and g > 235 and b > 235:
                continue
            key = (r // 32, g // 32, b // 32)
            bins[key] = bins.get(key, 0) + 1
    if not bins:
        return None
    key = max(bins, key=bins.get)
    return tuple(channel * 32 + 16 for channel in key)


def remove_held_props(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    bbox = rgba.getchannel("A").getbbox()
    main_color = dominant_living_color(rgba)
    if not bbox or main_color is None:
        return rgba

    width, height = rgba.size
    left, top, right, bottom = bbox
    box_w = max(1, right - left)
    box_h = max(1, bottom - top)
    pixels = rgba.load()
    prop_mask = Image.new("L", (width, height), 0)
    prop_pixels = prop_mask.load()

    # Only inspect outer torso zones. The center chest/belly area is protected
    # because users strongly prefer a complete body over aggressive prop removal.
    inspect_left = left + int(box_w * 0.06)
    inspect_right = left + int(box_w * 0.94)
    inspect_top = top + int(box_h * 0.36)
    inspect_bottom = top + int(box_h * 0.88)
    protected_center_left = left + int(box_w * 0.28)
    protected_center_right = left + int(box_w * 0.72)
    protected_center_top = top + int(box_h * 0.38)
    protected_center_bottom = top + int(box_h * 0.78)
    threshold = 92 * 92

    for y in range(inspect_top, inspect_bottom):
        for x in range(inspect_left, inspect_right):
            if protected_center_left <= x <= protected_center_right and protected_center_top <= y <= protected_center_bottom:
                continue
            r, g, b, a = pixels[x, y]
            if a < 32:
                continue
            if color_distance((r, g, b), main_color) > threshold:
                prop_pixels[x, y] = 255

    # Smooth into object-like chunks, then remove only large central chunks.
    prop_mask = prop_mask.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.MinFilter(5))
    mask_pixels = prop_mask.load()
    visited = bytearray(width * height)
    remove = bytearray(width * height)
    min_area = max(900, int(box_w * box_h * 0.025))

    for start_y in range(inspect_top, inspect_bottom):
        for start_x in range(inspect_left, inspect_right):
            index = start_y * width + start_x
            if visited[index] or mask_pixels[start_x, start_y] == 0:
                continue
            visited[index] = 1
            queue: deque[tuple[int, int]] = deque([(start_x, start_y)])
            component: list[tuple[int, int]] = []
            touches_outer_side = False

            while queue:
                x, y = queue.popleft()
                component.append((x, y))
                if x <= left + int(box_w * 0.08) or x >= right - int(box_w * 0.08):
                    touches_outer_side = True
                for nx in (x - 1, x, x + 1):
                    for ny in (y - 1, y, y + 1):
                        if nx == x and ny == y:
                            continue
                        if nx < inspect_left or ny < inspect_top or nx >= inspect_right or ny >= inspect_bottom:
                            continue
                        next_index = ny * width + nx
                        if visited[next_index] or mask_pixels[nx, ny] == 0:
                            continue
                        visited[next_index] = 1
                        queue.append((nx, ny))

            xs = [point[0] for point in component]
            ys = [point[1] for point in component]
            comp_left, comp_right = min(xs), max(xs)
            comp_top, comp_bottom = min(ys), max(ys)
            comp_center_x = (comp_left + comp_right) / 2
            comp_center_y = (comp_top + comp_bottom) / 2
            in_protected_center = (
                protected_center_left <= comp_center_x <= protected_center_right
                and protected_center_top <= comp_center_y <= protected_center_bottom
            )
            close_to_outer_body = (
                comp_left <= left + int(box_w * 0.22)
                or comp_right >= right - int(box_w * 0.22)
                or comp_bottom >= bottom - int(box_h * 0.22)
            )

            if len(component) >= min_area and not touches_outer_side and close_to_outer_body and not in_protected_center:
                for x, y in component:
                    remove[y * width + x] = 1

    out = rgba.copy()
    out_pixels = out.load()
    for y in range(height):
        row = y * width
        for x in range(width):
            if remove[row + x]:
                r, g, b, _a = out_pixels[x, y]
                out_pixels[x, y] = (r, g, b, 0)
    return fill_internal_holes(keep_main_subject(out, bridge_size=7))


def prepare_pet_image(source: Path, auto_cut: bool, remove_props: bool = True) -> Image.Image:
    with Image.open(source) as image:
        rgba = image.convert("RGBA")
    if auto_cut:
        alpha = rgba.getchannel("A")
        has_real_alpha = alpha.getextrema()[0] < 245
        rgba = keep_main_subject(rgba) if has_real_alpha else remove_edge_background(rgba)
        rgba = refine_living_subject(rgba)
        if remove_props:
            rgba = remove_held_props(rgba)
        rgba = fill_internal_holes(rgba)
        rgba = crop_to_subject(rgba)
        rgba = ensure_safe_subject_margin(rgba)
    return rgba


PET_TEMPLATE = r'''import os
import math
import random
import sys
import time
from pathlib import Path
from tkinter import Label, Menu, Tk

from PIL import Image, ImageOps, ImageTk


BASE_DIR = Path(__file__).resolve().parent
PET_IMAGE = BASE_DIR / "assets" / "pet.png"
TRANSPARENT_COLOR = "#010203"
CONTROL_FILE = BASE_DIR / ".pet_control"

SAYINGS = [
    "我在这里。",
    "一起加油!",
    "记得喝水。",
    "休息一下吗?",
    "今天也要开心。",
]


class SimpleDesktopPet:
    def __init__(self) -> None:
        self.root = Tk()
        self.root.title("简单桌宠")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.wm_attributes("-transparentcolor", TRANSPARENT_COLOR)
        self.root.configure(bg=TRANSPARENT_COLOR)

        self.scale = 0.26
        self.facing_left = False
        self.animation_running = False
        self.drag_start_x = 0
        self.drag_start_y = 0
        self.pose_phase = random.random() * math.tau
        self.image = self._load_image()

        self.label = Label(self.root, bg=TRANSPARENT_COLOR, borderwidth=0, highlightthickness=0)
        self.label.pack()
        self.menu = self._build_menu()
        self._bind_events()
        self._render()
        self._place_initially()
        self._schedule_core_idle()
        self._schedule_idle()
        self.root.mainloop()

    def _load_image(self) -> Image.Image:
        if not PET_IMAGE.exists():
            raise FileNotFoundError(f"Missing image: {PET_IMAGE}")
        return Image.open(PET_IMAGE).convert("RGBA")

    def _build_menu(self) -> Menu:
        menu = Menu(self.root, tearoff=False)
        menu.add_command(label="跳一下", command=self.hop)
        menu.add_command(label="摇一摇", command=self.wiggle)
        menu.add_command(label="点点头", command=self.nod)
        menu.add_command(label="转一圈", command=self.twirl)
        menu.add_command(label="跳舞", command=self.dance)
        menu.add_separator()
        menu.add_command(label="一键放大半屏", command=self.zoom_to_half_screen)
        menu.add_command(label="一键缩小图标大小", command=self.shrink_to_icon_size)
        menu.add_command(label="小一点", command=lambda: self.resize(-0.04))
        menu.add_command(label="大一点", command=lambda: self.resize(0.04))
        menu.add_command(label="左右转身", command=self.flip)
        menu.add_separator()
        menu.add_command(label="退出", command=self.quit)
        return menu

    def _bind_events(self) -> None:
        self.label.bind("<ButtonPress-1>", self.start_drag)
        self.label.bind("<B1-Motion>", self.drag)
        self.label.bind("<ButtonRelease-1>", lambda _event: self.play_random_action())
        self.label.bind("<Double-Button-1>", lambda _event: self.dance())
        self.label.bind("<Button-3>", self.open_menu)
        self.root.bind("<Control-Up>", lambda _event: self.zoom_to_half_screen())
        self.root.bind("<Control-Down>", lambda _event: self.shrink_to_icon_size())
        self.root.bind("<Escape>", lambda _event: self.quit())

    def _segment_body(self, image: Image.Image) -> dict[str, Image.Image]:
        rgba = image.convert("RGBA")
        width, height = rgba.size
        alpha = rgba.getchannel("A")
        bbox = alpha.getbbox()
        if not bbox:
            return {"body": rgba}

        left, top, right, bottom = bbox
        box_w = max(1, right - left)
        box_h = max(1, bottom - top)
        center_x = left + box_w * 0.5
        parts = {
            "body": Image.new("RGBA", rgba.size, (255, 255, 255, 0)),
            "head": Image.new("RGBA", rgba.size, (255, 255, 255, 0)),
            "left_arm": Image.new("RGBA", rgba.size, (255, 255, 255, 0)),
            "right_arm": Image.new("RGBA", rgba.size, (255, 255, 255, 0)),
            "left_leg": Image.new("RGBA", rgba.size, (255, 255, 255, 0)),
            "right_leg": Image.new("RGBA", rgba.size, (255, 255, 255, 0)),
        }
        source = rgba.load()
        targets = {name: part.load() for name, part in parts.items()}

        for y in range(top, bottom):
            rel_y = (y - top) / box_h
            for x in range(left, right):
                r, g, b, a = source[x, y]
                if a <= 0:
                    continue
                rel_x = (x - left) / box_w
                if rel_y < 0.34 and 0.16 < rel_x < 0.84:
                    part = "head"
                elif rel_y > 0.84 and 0.20 < rel_x < 0.46:
                    part = "left_leg"
                elif rel_y > 0.84 and 0.54 <= rel_x < 0.86:
                    part = "right_leg"
                elif rel_y > 0.44 and rel_y < 0.82 and rel_x < 0.20:
                    part = "left_arm"
                elif rel_y > 0.44 and rel_y < 0.82 and rel_x > 0.80:
                    part = "right_arm"
                else:
                    part = "body"
                targets[part][x, y] = (r, g, b, a)
        return parts

    def _rotate_part(self, part: Image.Image, angle: float, anchor: tuple[float, float]) -> tuple[Image.Image, tuple[int, int]]:
        bbox = part.getchannel("A").getbbox()
        if not bbox:
            return part, (0, 0)
        cropped = part.crop(bbox)
        local_anchor = (anchor[0] - bbox[0], anchor[1] - bbox[1])
        pad = max(20, int(max(cropped.size) * 0.35))
        padded = Image.new("RGBA", (cropped.width + pad * 2, cropped.height + pad * 2), (255, 255, 255, 0))
        padded.alpha_composite(cropped, (pad, pad))
        pivot = (local_anchor[0] + pad, local_anchor[1] + pad)
        rotated = padded.rotate(angle, resample=Image.Resampling.BICUBIC, center=pivot, expand=True)
        paste_x = int(anchor[0] - pivot[0] - (rotated.width - padded.width) / 2)
        paste_y = int(anchor[1] - pivot[1] - (rotated.height - padded.height) / 2)
        return rotated, (paste_x, paste_y)

    def _paste_part(self, canvas: Image.Image, part: Image.Image, offset: tuple[int, int]) -> None:
        x, y = offset
        left = max(0, x)
        top = max(0, y)
        right = min(canvas.width, x + part.width)
        bottom = min(canvas.height, y + part.height)
        if left >= right or top >= bottom:
            return
        crop = part.crop((left - x, top - y, right - x, bottom - y))
        alpha = crop.getchannel("A").point(lambda value: int(value * 0.55))
        crop.putalpha(alpha)
        canvas.alpha_composite(crop, (left, top))

    def _articulate_from_core(self, image: Image.Image, core_angle: float, limb_angle: float, head_angle: float) -> Image.Image:
        rgba = image.convert("RGBA")
        bbox = rgba.getchannel("A").getbbox()
        if not bbox:
            return rgba
        left, top, right, bottom = bbox
        box_w = max(1, right - left)
        box_h = max(1, bottom - top)
        core = (left + box_w * 0.5, top + box_h * 0.58)
        parts = self._segment_body(rgba)
        # Keep the complete character as a base layer, then overlay subtle
        # core-driven parts. This avoids visible gaps when a single flat image
        # is approximated as an articulated body.
        canvas = rgba.copy()

        anchors = {
            "head": (left + box_w * 0.5, top + box_h * 0.34),
            "left_arm": (left + box_w * 0.32, top + box_h * 0.44),
            "right_arm": (left + box_w * 0.68, top + box_h * 0.44),
            "left_leg": (left + box_w * 0.42, top + box_h * 0.74),
            "right_leg": (left + box_w * 0.58, top + box_h * 0.74),
        }
        angles = {
            "head": core_angle * 0.55 + head_angle,
            "left_arm": core_angle * 0.65 - limb_angle,
            "right_arm": core_angle * 0.65 + limb_angle,
            "left_leg": core_angle * 0.35 + limb_angle * 0.45,
            "right_leg": core_angle * 0.35 - limb_angle * 0.45,
        }
        for name in ("left_leg", "right_leg", "left_arm", "right_arm"):
            part, offset = self._rotate_part(parts[name], angles[name], anchors[name])
            self._paste_part(canvas, part, offset)
        return canvas

    def _render(self, squash: float = 1.0, stretch: float = 1.0, core_angle: float | None = None, limb_angle: float | None = None, head_angle: float | None = None) -> None:
        image = self.image
        if self.facing_left:
            image = ImageOps.mirror(image)
        if core_angle is None or limb_angle is None or head_angle is None:
            phase = time.monotonic() * 2.2 + self.pose_phase
            core_angle = math.sin(phase) * 1.8
            limb_angle = math.sin(phase + 0.85) * 3.4
            head_angle = math.sin(phase + 0.35) * 1.2
        image = self._articulate_from_core(image, core_angle, limb_angle, head_angle)
        width = max(80, int(image.width * self.scale * stretch))
        height = max(80, int(image.height * self.scale * squash))
        resized = image.resize((width, height), Image.Resampling.LANCZOS)
        key_rgb = (1, 2, 3)
        rendered = Image.new("RGBA", resized.size, (*key_rgb, 255))
        rendered.alpha_composite(resized)
        pixels = rendered.load()
        alpha = resized.getchannel("A").load()
        for y in range(rendered.height):
            for x in range(rendered.width):
                if alpha[x, y] == 0:
                    pixels[x, y] = (*key_rgb, 255)
        self.tk_image = ImageTk.PhotoImage(rendered)
        self.label.configure(image=self.tk_image)

    def _place_initially(self) -> None:
        self.root.update_idletasks()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = screen_w - self.root.winfo_width() - 90
        y = screen_h - self.root.winfo_height() - 120
        self.root.geometry(f"+{max(0, x)}+{max(0, y)}")

    def start_drag(self, event) -> None:
        self.drag_start_x = event.x
        self.drag_start_y = event.y

    def drag(self, event) -> None:
        x = self.root.winfo_x() + event.x - self.drag_start_x
        y = self.root.winfo_y() + event.y - self.drag_start_y
        self.root.geometry(f"+{x}+{y}")

    def open_menu(self, event) -> None:
        self.menu.tk_popup(event.x_root, event.y_root)

    def resize(self, delta: float) -> None:
        self.scale = min(0.75, max(0.08, self.scale + delta))
        self._render()
        self._keep_on_screen()

    def zoom_to_half_screen(self) -> None:
        self._scale_to_height(self.root.winfo_screenheight() * 0.5)

    def shrink_to_icon_size(self) -> None:
        self._scale_to_height(260)

    def _scale_to_height(self, target_height: float) -> None:
        self.scale = min(0.75, max(0.08, target_height / self.image.height))
        self._render()
        self._keep_on_screen()

    def _keep_on_screen(self) -> None:
        self.root.update_idletasks()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = min(max(0, self.root.winfo_x()), max(0, screen_w - self.root.winfo_width()))
        y = min(max(0, self.root.winfo_y()), max(0, screen_h - self.root.winfo_height()))
        self.root.geometry(f"+{x}+{y}")

    def _schedule_core_idle(self) -> None:
        if not self.animation_running:
            self._render()
        self.root.after(180, self._schedule_core_idle)

    def flip(self) -> None:
        self.facing_left = not self.facing_left
        self._render()

    def hop(self) -> None:
        if self.animation_running:
            return
        self.animation_running = True
        original_y = self.root.winfo_y()
        frames = [-18, -31, -22, -10, 0]

        def animate(index: int = 0) -> None:
            if index >= len(frames):
                self.root.geometry(f"+{self.root.winfo_x()}+{original_y}")
                self.animation_running = False
                self._render()
                return
            self.root.geometry(f"+{self.root.winfo_x()}+{original_y + frames[index]}")
            core = [-2.8, 2.6, 1.4, -1.2, 0.0][index]
            self._render(0.94 if index == len(frames) - 1 else 1.0, core_angle=core, limb_angle=-core * 1.4, head_angle=core * 0.35)
            self.root.after(70, lambda: animate(index + 1))

        animate()

    def wiggle(self) -> None:
        if self.animation_running:
            return
        self.animation_running = True
        original_x = self.root.winfo_x()
        offsets = [-12, 12, -10, 10, -6, 6, 0]

        def animate(index: int = 0) -> None:
            if index >= len(offsets):
                self.root.geometry(f"+{original_x}+{self.root.winfo_y()}")
                self.animation_running = False
                self._render()
                return
            self.root.geometry(f"+{original_x + offsets[index]}+{self.root.winfo_y()}")
            core = [-4, 4, -3.5, 3.5, -2, 2, 0][index]
            self._render(stretch=0.98 if index % 2 else 1.03, core_angle=core, limb_angle=-core * 1.2, head_angle=core * 0.25)
            self.root.after(65, lambda: animate(index + 1))

        animate()

    def nod(self) -> None:
        if self.animation_running:
            return
        self.animation_running = True
        squashes = [1.0, 0.92, 0.86, 0.95, 1.05, 1.0]

        def animate(index: int = 0) -> None:
            if index >= len(squashes):
                self.animation_running = False
                self._render()
                return
            core = [0, 1.5, 2.2, -0.8, -1.5, 0][index]
            self._render(squash=squashes[index], core_angle=core, limb_angle=core * 0.8, head_angle=-core * 1.2)
            self.root.after(80, lambda: animate(index + 1))

        animate()

    def twirl(self) -> None:
        if self.animation_running:
            return
        self.animation_running = True
        original_facing_left = self.facing_left
        flips = [False, True, False, True, False]

        def animate(index: int = 0) -> None:
            if index >= len(flips):
                self.facing_left = original_facing_left
                self.animation_running = False
                self._render()
                return
            self.facing_left = flips[index]
            core = [0, 4.5, -3.5, 4.5, 0][index]
            self._render(stretch=0.75 if index in (1, 3) else 1.0, core_angle=core, limb_angle=-core * 0.8, head_angle=core * 0.3)
            self.root.after(95, lambda: animate(index + 1))

        animate()

    def dance(self) -> None:
        if self.animation_running:
            return
        self.animation_running = True
        original_x = self.root.winfo_x()
        original_y = self.root.winfo_y()
        steps = [(-10, -8, 1.00, 1.02), (8, -18, 0.96, 1.04), (14, -6, 1.03, 0.98), (-8, -14, 0.97, 1.04), (0, 0, 1.00, 1.00)]

        def animate(index: int = 0) -> None:
            if index >= len(steps):
                self.root.geometry(f"+{original_x}+{original_y}")
                self.animation_running = False
                self._render()
                return
            dx, dy, squash, stretch = steps[index]
            self.root.geometry(f"+{original_x + dx}+{original_y + dy}")
            core = [-4, 4.5, 3.5, -4.5, 0][index]
            self._render(squash=squash, stretch=stretch, core_angle=core, limb_angle=-core * 1.35, head_angle=core * 0.25)
            self.root.after(120, lambda: animate(index + 1))

        animate()

    def play_random_action(self) -> None:
        random.choice([self.hop, self.wiggle, self.nod, self.twirl, self.dance])()

    def _schedule_idle(self) -> None:
        if random.choice([True, False, False]):
            self.play_random_action()
        self.root.after(random.randint(2600, 6200), self._schedule_idle)

    def quit(self) -> None:
        self.root.destroy()


if __name__ == "__main__":
    try:
        SimpleDesktopPet()
    except Exception as exc:
        print(f"Desktop pet failed to start: {exc}", file=sys.stderr)
        raise
'''


class PetMaker:
    def __init__(self) -> None:
        self.config = self.load_config()
        self.root = Tk()
        self.root.title("桌宠生成器")
        self.root.geometry("720x440")
        self.root.resizable(False, False)
        self.root.configure(bg="#fff6e8")

        self.image_path = StringVar()
        self.name = StringVar(value="my_pet")
        self.output_dir = StringVar(value=self.config.get("output_dir", str(DEFAULT_OUTPUT_DIR)))
        self.auto_cut = IntVar(value=int(self.config.get("auto_cut", 1)))
        self.remove_props = IntVar(value=int(self.config.get("remove_props", 1)))
        self.status = StringVar(value="请选择主体清晰独立的图片。会优先生物主体，尽量排除抱着的外物。")

        self.font_title = ("Microsoft YaHei UI", 22, "bold")
        self.font_section = ("Microsoft YaHei UI", 12, "bold")
        self.font_body = ("Microsoft YaHei UI", 10)
        self.font_small = ("Microsoft YaHei UI", 9)

        self._build_ui()
        self.root.mainloop()

    def _label(self, text: str, x: int, y: int, **kwargs) -> Label:
        label = Label(self.root, text=text, bg=kwargs.pop("bg", "#fff6e8"), fg=kwargs.pop("fg", "#4f3728"), font=kwargs.pop("font", self.font_body), **kwargs)
        label.place(x=x, y=y)
        return label

    def _entry(self, variable: StringVar, x: int, y: int, width: int) -> Entry:
        entry = Entry(
            self.root,
            textvariable=variable,
            width=width,
            relief="flat",
            bg="#fffdf8",
            fg="#3b2a20",
            insertbackground="#d16b1d",
            font=self.font_body,
        )
        entry.place(x=x, y=y, height=34)
        return entry

    def _button(self, text: str, command, x: int, y: int, width: int, primary: bool = False) -> Button:
        button = Button(
            self.root,
            text=text,
            command=command,
            width=width,
            relief="flat",
            cursor="hand2",
            bg="#f28c28" if primary else "#ffe0b7",
            activebackground="#df7419" if primary else "#ffd29a",
            fg="#ffffff" if primary else "#6a3b14",
            activeforeground="#ffffff" if primary else "#6a3b14",
            font=("Microsoft YaHei UI", 10, "bold"),
            borderwidth=0,
        )
        button.place(x=x, y=y, height=36)
        return button

    def _card(self, x: int, y: int, w: int, h: int) -> None:
        Label(self.root, bg="#ffe9c9").place(x=x + 3, y=y + 4, width=w, height=h)
        Label(self.root, bg="#fffaf2").place(x=x, y=y, width=w, height=h)

    def _build_ui(self) -> None:
        self._label("桌宠生成器", 34, 24, font=self.font_title, fg="#3d2719")
        self._label("建议使用透明或中性背景、主体独立、轮廓清晰完整的角色图。", 36, 66, fg="#8a6041", font=self.font_body)

        self._card(28, 104, 664, 216)
        self._label("素材与输出", 52, 124, bg="#fffaf2", font=self.font_section, fg="#5d351b")

        self._label("图片文件", 52, 166, bg="#fffaf2", fg="#7a563d")
        self._entry(self.image_path, 130, 158, 56)
        self._button("选择图片", self.choose_image, 578, 157, 10)

        self._label("桌宠名称", 52, 214, bg="#fffaf2", fg="#7a563d")
        self._entry(self.name, 130, 206, 24)
        self._label("输出目录", 314, 214, bg="#fffaf2", fg="#7a563d")
        self._entry(self.output_dir, 392, 206, 27)
        self._button("选择目录", self.choose_output_dir, 578, 205, 10)

        Checkbutton(
            self.root,
            text="生物主体提取，排除外物",
            variable=self.auto_cut,
            bg="#fffaf2",
            activebackground="#fffaf2",
            fg="#5b3b28",
            selectcolor="#fff3df",
            font=self.font_body,
        ).place(x=130, y=254)
        Checkbutton(
            self.root,
            text="排除怀抱/手持物品",
            variable=self.remove_props,
            bg="#fffaf2",
            activebackground="#fffaf2",
            fg="#5b3b28",
            selectcolor="#fff3df",
            font=self.font_body,
        ).place(x=130, y=278)
        self._label("保护身体中心不挖空；保留 head/legs/tail，保守清理边缘杂质。", 300, 260, bg="#fffaf2", fg="#9b7657", font=self.font_small)

        self._button("生成桌宠", self.generate_pet, 300, 284, 16)
        self._button("生成并启动", self.generate_and_run, 446, 284, 16, primary=True)

        self._card(28, 342, 664, 66)
        Label(
            self.root,
            textvariable=self.status,
            bg="#fffaf2",
            fg="#6a432a",
            font=self.font_body,
            wraplength=610,
            justify="left",
            anchor="w",
        ).place(x=52, y=360, width=610, height=32)

    def load_config(self) -> dict:
        if not CONFIG_FILE.exists():
            return {}
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
        return data if isinstance(data, dict) else {}

    def save_config(self) -> None:
        data = {
            "image_dir": self.config.get("image_dir", ""),
            "output_dir": self.output_dir.get().strip() or str(DEFAULT_OUTPUT_DIR),
            "auto_cut": int(self.auto_cut.get()),
            "remove_props": int(self.remove_props.get()),
        }
        try:
            CONFIG_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass
        self.config = data

    def choose_image(self) -> None:
        initial_dir = self.config.get("image_dir") or str(Path.home())
        path = filedialog.askopenfilename(
            title="选择桌宠图片",
            initialdir=initial_dir,
            filetypes=[("图片文件", "*.png;*.jpg;*.jpeg;*.webp;*.bmp"), ("所有文件", "*.*")],
        )
        if path:
            self.image_path.set(path)
            self.config["image_dir"] = str(Path(path).parent)
            self.save_config()

    def choose_output_dir(self) -> None:
        initial_dir = self.output_dir.get().strip() or self.config.get("output_dir") or str(DEFAULT_OUTPUT_DIR)
        path = filedialog.askdirectory(title="选择输出目录", initialdir=initial_dir)
        if path:
            self.output_dir.set(path)
            self.save_config()

    def _safe_name(self) -> str:
        raw = self.name.get().strip() or "my_pet"
        safe = "".join(ch for ch in raw if ch.isalnum() or ch in ("_", "-", ".")).strip("._")
        return safe or "my_pet"

    def _unique_target_dir(self) -> Path:
        base_dir = Path(self.output_dir.get())
        base_name = self._safe_name()
        target_dir = base_dir / base_name
        if not target_dir.exists():
            return target_dir
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return base_dir / f"{base_name}_{timestamp}"

    def generate_pet(self) -> Path | None:
        source = Path(self.image_path.get())
        if not source.exists():
            messagebox.showerror("缺少图片", "请先选择一张图片。")
            return None
        self.config["image_dir"] = str(source.parent)
        self.save_config()

        target_dir = self._unique_target_dir()
        assets_dir = target_dir / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)

        target_image = assets_dir / "pet.png"
        prepared = prepare_pet_image(source, bool(self.auto_cut.get()), bool(self.remove_props.get()))
        prepared.save(target_image)

        (target_dir / "desktop_pet.py").write_text(PET_TEMPLATE, encoding="utf-8")
        (target_dir / "start_pet.bat").write_text('@echo off\ncd /d "%~dp0"\npython desktop_pet.py\n', encoding="utf-8")
        (target_dir / "requirements.txt").write_text("Pillow>=10.0.0\n", encoding="utf-8")
        (target_dir / "README.txt").write_text(
            "双击 start_pet.bat 启动桌宠。\n右键桌宠可触发动作、缩放、退出。\n图片要求：isolated character on transparent/neutral background；sharp clean edges；crisp contour；no cut limbs；head, legs, tail 等部位完整。\n如果缺少依赖，运行 python -m pip install -r requirements.txt\n",
            encoding="utf-8",
        )

        self.status.set(f"已生成桌宠文件夹: {target_dir}。已保留安全边距，图片尺寸: {prepared.width} x {prepared.height}")
        return target_dir

    def generate_and_run(self) -> None:
        target_dir = self.generate_pet()
        if not target_dir:
            return
        subprocess.Popen([sys.executable, "desktop_pet.py"], cwd=str(target_dir), close_fds=True)


if __name__ == "__main__":
    PetMaker()
