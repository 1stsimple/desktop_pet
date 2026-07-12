import os
import random
import subprocess
import sys
import math
import time
from pathlib import Path
from tkinter import Label, Menu, Tk, Toplevel

from PIL import Image, ImageOps, ImageTk


BASE_DIR = Path(__file__).resolve().parent
FRAME_DIR = BASE_DIR / "assets" / "frames"
SKIN_DIR = BASE_DIR / "assets" / "skins"
FALLBACK_IMAGE = BASE_DIR / "assets" / "nailong_style_pet.png"
TRANSPARENT_COLOR = "#010203"
CONTROL_FILE = BASE_DIR / ".pet_control"

FRAME_FILES = {
    "idle": FRAME_DIR / "idle.png",
    "wave": FRAME_DIR / "wave.png",
    "laugh": FRAME_DIR / "laugh.png",
    "surprise": FRAME_DIR / "surprise.png",
}

SKINS = {
    "base": ("原版", SKIN_DIR / "base"),
    "new_year": ("新年红", SKIN_DIR / "new_year"),
    "blue_hoodie": ("蓝卫衣", SKIN_DIR / "blue_hoodie"),
    "sleepy": ("睡衣帽", SKIN_DIR / "sleepy"),
    "peach_jar": ("黄桃罐头", SKIN_DIR / "peach_jar"),
}

SAYINGS = [
    "我在这里。",
    "一起加油!",
    "记得喝水。",
    "休息一下吗?",
    "今天也要开心。",
]


class DesktopPet:
    def __init__(self) -> None:
        self.root = Tk()
        self.root.title("奶龙风格桌宠")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.wm_attributes("-transparentcolor", TRANSPARENT_COLOR)
        self.root.configure(bg=TRANSPARENT_COLOR)

        self.scale = 0.24
        self.current_frame = "idle"
        self.current_skin = "base"
        self.animation_running = False
        self.pid = os.getpid()
        self.last_control_mtime = self._initial_control_mtime()
        self.start_offset = self._read_start_offset()
        self.facing_left = False
        self.drag_start_x = 0
        self.drag_start_y = 0
        self.bubble_visible = True
        self.pose_phase = random.random() * math.tau
        self.frames = self._load_frames(self.current_skin)

        self.label = Label(self.root, bg=TRANSPARENT_COLOR, borderwidth=0, highlightthickness=0)
        self.label.pack()

        self.bubble = Toplevel(self.root)
        self.bubble.overrideredirect(True)
        self.bubble.attributes("-topmost", True)
        self.bubble.configure(bg=TRANSPARENT_COLOR)
        self.bubble.wm_attributes("-transparentcolor", TRANSPARENT_COLOR)
        self.bubble_label = Label(
            self.bubble,
            text="",
            bg="#fff7d6",
            fg="#4b331f",
            padx=12,
            pady=7,
            font=("Microsoft YaHei UI", 10),
            relief="solid",
            borderwidth=1,
        )
        self.bubble_label.pack()
        self.bubble.withdraw()

        self.menu = self._build_menu()
        self._bind_events()
        self._render()
        self._place_initially()
        self._schedule_control_check()
        self._schedule_core_idle()
        self._schedule_idle()
        self.root.mainloop()

    def _read_start_offset(self) -> int:
        if "--offset" not in sys.argv:
            return 0
        index = sys.argv.index("--offset")
        try:
            return int(sys.argv[index + 1])
        except (IndexError, ValueError):
            return 0

    def _initial_control_mtime(self) -> float:
        if not CONTROL_FILE.exists():
            return 0.0
        return CONTROL_FILE.stat().st_mtime

    def _load_frames(self, skin_name: str = "base") -> dict[str, Image.Image]:
        frames: dict[str, Image.Image] = {}
        skin_dir = SKINS.get(skin_name, SKINS["base"])[1]

        for name in FRAME_FILES:
            path = skin_dir / f"{name}.png"
            if not path.exists():
                path = FRAME_FILES[name]
            if path.exists():
                frames[name] = Image.open(path).convert("RGBA")

        if not frames:
            if not FALLBACK_IMAGE.exists():
                raise FileNotFoundError(f"Missing pet image: {FALLBACK_IMAGE}")
            frames["idle"] = Image.open(FALLBACK_IMAGE).convert("RGBA")

        frames.setdefault("idle", next(iter(frames.values())))
        return frames

    def _build_menu(self) -> Menu:
        menu = Menu(self.root, tearoff=False)
        menu.add_command(label="说句话", command=self.say)
        menu.add_command(label="跳一下", command=self.hop)
        menu.add_command(label="摇一摇", command=self.wiggle)
        menu.add_command(label="点点头", command=self.nod)
        menu.add_command(label="转一圈", command=self.twirl)
        menu.add_command(label="跳舞", command=self.dance)
        menu.add_command(label="挥手", command=lambda: self.play_frame("wave"))
        menu.add_command(label="眯眼笑", command=lambda: self.play_frame("laugh"))
        menu.add_command(label="惊喜", command=lambda: self.play_frame("surprise"))
        menu.add_separator()
        menu.add_command(label="召唤分身", command=lambda: self.spawn_clones(1))
        menu.add_command(label="召唤3个分身", command=lambda: self.spawn_clones(3))
        menu.add_command(label="只留当前这个", command=self.keep_only_this)
        menu.add_command(label="关闭全部桌宠", command=self.close_all_pets)
        menu.add_separator()
        menu.add_command(label="一键放大半屏", command=self.zoom_to_half_screen)
        menu.add_command(label="一键缩小图标大小", command=self.shrink_to_icon_size)
        menu.add_command(label="小一点", command=lambda: self.resize(-0.04))
        menu.add_command(label="大一点", command=lambda: self.resize(0.04))
        menu.add_command(label="左右转身", command=self.flip)
        menu.add_separator()

        skin_menu = Menu(menu, tearoff=False)
        for skin_name, (label, _path) in SKINS.items():
            skin_menu.add_command(label=label, command=lambda name=skin_name: self.set_skin(name))
        menu.add_cascade(label="切换皮肤", menu=skin_menu)

        menu.add_separator()
        menu.add_checkbutton(label="显示气泡", command=self.toggle_bubble)
        menu.add_command(label="退出", command=self.quit)
        return menu

    def _bind_events(self) -> None:
        self.label.bind("<ButtonPress-1>", self.start_drag)
        self.label.bind("<B1-Motion>", self.drag)
        self.label.bind("<ButtonRelease-1>", lambda _event: self.play_random_action())
        self.label.bind("<Double-Button-1>", lambda _event: self.play_frame("laugh", "开心!"))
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
        masks = {name: part.load() for name, part in parts.items()}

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
                masks[part][x, y] = (r, g, b, a)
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
        image = self.frames.get(self.current_frame, self.frames["idle"])
        if self.facing_left:
            image = ImageOps.mirror(image)
        if core_angle is None or limb_angle is None or head_angle is None:
            phase = time.monotonic() * 2.2 + self.pose_phase
            core_angle = math.sin(phase) * 1.8
            limb_angle = math.sin(phase + 0.85) * 3.4
            head_angle = math.sin(phase + 0.35) * 1.2
        image = self._articulate_from_core(image, core_angle, limb_angle, head_angle)

        width = max(120, int(image.width * self.scale * stretch))
        height = max(120, int(image.height * self.scale * squash))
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
        x = screen_w - self.root.winfo_width() - 90 - self.start_offset * 34
        y = screen_h - self.root.winfo_height() - 120 - self.start_offset * 22
        x = max(0, x)
        y = max(0, y)
        self.root.geometry(f"+{x}+{y}")

    def start_drag(self, event) -> None:
        self.drag_start_x = event.x
        self.drag_start_y = event.y
        self._hide_bubble()

    def drag(self, event) -> None:
        x = self.root.winfo_x() + event.x - self.drag_start_x
        y = self.root.winfo_y() + event.y - self.drag_start_y
        self.root.geometry(f"+{x}+{y}")

    def open_menu(self, event) -> None:
        self.menu.tk_popup(event.x_root, event.y_root)

    def spawn_clones(self, count: int = 1) -> None:
        script_path = Path(__file__).resolve()
        python_path = Path(sys.executable)
        pythonw_path = python_path.with_name("pythonw.exe")
        executable = str(pythonw_path if pythonw_path.exists() else python_path)
        creationflags = 0
        if os.name == "nt":
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS

        for index in range(count):
            offset = random.randint(1, 10) + index
            subprocess.Popen(
                [executable, str(script_path), "--offset", str(offset)],
                cwd=str(BASE_DIR),
                close_fds=True,
                creationflags=creationflags,
            )
        self.say(f"召唤{count}个分身!")

    def _write_control(self, command: str) -> None:
        CONTROL_FILE.write_text(f"{command}\n{self.pid}\n{random.random()}", encoding="utf-8")

    def close_all_pets(self) -> None:
        self._write_control("quit_all")

    def keep_only_this(self) -> None:
        self._write_control(f"keep_only:{self.pid}")
        self.say("只留下我!")

    def _schedule_control_check(self) -> None:
        self._check_control_file()
        self.root.after(450, self._schedule_control_check)

    def _schedule_core_idle(self) -> None:
        if not self.animation_running:
            self._render()
        self.root.after(180, self._schedule_core_idle)

    def _check_control_file(self) -> None:
        if not CONTROL_FILE.exists():
            return
        mtime = CONTROL_FILE.stat().st_mtime
        if mtime <= self.last_control_mtime:
            return
        self.last_control_mtime = mtime
        lines = CONTROL_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
        if not lines:
            return
        command = lines[0].strip()
        if command == "quit_all":
            self.quit()
        elif command.startswith("keep_only:"):
            try:
                keeper_pid = int(command.split(":", 1)[1])
            except ValueError:
                return
            if self.pid != keeper_pid:
                self.quit()

    def resize(self, delta: float) -> None:
        self.scale = min(0.55, max(0.14, self.scale + delta))
        self._render()
        self._keep_on_screen()

    def zoom_to_half_screen(self) -> None:
        target_height = self.root.winfo_screenheight() * 0.5
        self._scale_to_height(target_height)

    def shrink_to_icon_size(self) -> None:
        self._scale_to_height(260)

    def _scale_to_height(self, target_height: float) -> None:
        image = self.frames.get(self.current_frame, self.frames["idle"])
        self.scale = min(0.65, max(0.12, target_height / image.height))
        self._render()
        self._keep_on_screen()

    def _keep_on_screen(self) -> None:
        self.root.update_idletasks()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        x = min(max(0, self.root.winfo_x()), max(0, screen_w - width))
        y = min(max(0, self.root.winfo_y()), max(0, screen_h - height))
        self.root.geometry(f"+{x}+{y}")

    def flip(self) -> None:
        self.facing_left = not self.facing_left
        self._render()

    def toggle_bubble(self) -> None:
        self.bubble_visible = not self.bubble_visible
        if not self.bubble_visible:
            self._hide_bubble()

    def set_skin(self, skin_name: str) -> None:
        if skin_name not in SKINS:
            skin_name = "base"
        self.current_skin = skin_name
        self.frames = self._load_frames(skin_name)
        self.current_frame = "idle"
        self._render()
        self._keep_on_screen()
        self.say(f"换上{SKINS[skin_name][0]}!")

    def play_frame(self, frame_name: str, text: str | None = None) -> None:
        if self.animation_running:
            return
        if frame_name not in self.frames:
            frame_name = "idle"
        self.animation_running = True
        self.current_frame = frame_name
        self._render()
        if text:
            self.say(text)
        self.root.after(1300, self.back_to_idle)

    def back_to_idle(self) -> None:
        self.current_frame = "idle"
        self.animation_running = False
        self._render()

    def say(self, text: str | None = None) -> None:
        if not self.bubble_visible:
            return
        self.bubble_label.configure(text=text or random.choice(SAYINGS))
        self.bubble.update_idletasks()
        x = self.root.winfo_x() + max(0, self.root.winfo_width() // 2 - self.bubble.winfo_width() // 2)
        y = max(10, self.root.winfo_y() - self.bubble.winfo_height() - 8)
        self.bubble.geometry(f"+{x}+{y}")
        self.bubble.deiconify()
        self.root.after(2600, self._hide_bubble)

    def _hide_bubble(self) -> None:
        self.bubble.withdraw()

    def hop(self) -> None:
        if self.animation_running:
            return
        self.animation_running = True
        original_y = self.root.winfo_y()
        frames = [-18, -31, -22, -10, 0]
        self.current_frame = random.choice(["wave", "laugh", "surprise"])

        def animate(index: int = 0) -> None:
            if index >= len(frames):
                self.root.geometry(f"+{self.root.winfo_x()}+{original_y}")
                self.back_to_idle()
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
        self.current_frame = random.choice(["idle", "laugh"])

        def animate(index: int = 0) -> None:
            if index >= len(offsets):
                self.root.geometry(f"+{original_x}+{self.root.winfo_y()}")
                self.back_to_idle()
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
        self.current_frame = random.choice(["idle", "laugh"])

        def animate(index: int = 0) -> None:
            if index >= len(squashes):
                self.back_to_idle()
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
        self.current_frame = random.choice(["wave", "surprise"])

        def animate(index: int = 0) -> None:
            if index >= len(flips):
                self.facing_left = original_facing_left
                self.back_to_idle()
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
        steps = [
            ("wave", -10, -8, 1.00, 1.02),
            ("laugh", 8, -18, 0.96, 1.04),
            ("surprise", 14, -6, 1.03, 0.98),
            ("wave", -8, -14, 0.97, 1.04),
            ("laugh", 0, 0, 1.00, 1.00),
        ]

        def animate(index: int = 0) -> None:
            if index >= len(steps):
                self.root.geometry(f"+{original_x}+{original_y}")
                self.back_to_idle()
                return
            frame, dx, dy, squash, stretch = steps[index]
            self.current_frame = frame
            self.root.geometry(f"+{original_x + dx}+{original_y + dy}")
            core = [-4, 4.5, 3.5, -4.5, 0][index]
            self._render(squash=squash, stretch=stretch, core_angle=core, limb_angle=-core * 1.35, head_angle=core * 0.25)
            self.root.after(120, lambda: animate(index + 1))

        animate()

    def play_random_action(self) -> None:
        action = random.choice(
            [
                self.hop,
                self.wiggle,
                self.nod,
                self.twirl,
                self.dance,
                lambda: self.play_frame("wave"),
                lambda: self.play_frame("laugh"),
                lambda: self.play_frame("surprise"),
            ]
        )
        action()

    def _schedule_idle(self) -> None:
        action = random.choice(["say", "random", "random", "idle"])
        if action == "say":
            self.say()
        elif action == "random":
            self.play_random_action()
        self.root.after(random.randint(2200, 5200), self._schedule_idle)

    def quit(self) -> None:
        self.bubble.destroy()
        self.root.destroy()


if __name__ == "__main__":
    try:
        DesktopPet()
    except Exception as exc:
        print(f"Desktop pet failed to start: {exc}", file=sys.stderr)
        raise
