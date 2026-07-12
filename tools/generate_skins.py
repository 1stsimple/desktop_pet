from pathlib import Path

from PIL import Image, ImageChops, ImageDraw


BASE_DIR = Path(__file__).resolve().parents[1]
FRAME_DIR = BASE_DIR / "assets" / "frames"
SKIN_DIR = BASE_DIR / "assets" / "skins"
FRAME_NAMES = ["idle", "wave", "laugh", "surprise"]


def subject_mask(image: Image.Image) -> Image.Image:
    return image.getchannel("A")


def clipped_layer(size: tuple[int, int], mask: Image.Image, draw_func) -> Image.Image:
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw_func(draw, size)
    alpha = ImageChops.multiply(layer.getchannel("A"), mask)
    layer.putalpha(alpha)
    return layer


def body_area_alpha(size: tuple[int, int]) -> Image.Image:
    w, h = size
    body = Image.new("L", size, 0)
    draw = ImageDraw.Draw(body)
    draw.rounded_rectangle(
        (int(w * 0.19), int(h * 0.36), int(w * 0.81), int(h * 0.86)),
        radius=max(45, w // 10),
        fill=255,
    )
    draw.rectangle((0, 0, w, int(h * 0.34)), fill=0)
    return body


def apply_body_clip(layer: Image.Image, subject: Image.Image) -> Image.Image:
    alpha = ImageChops.multiply(layer.getchannel("A"), subject)
    alpha = ImageChops.multiply(alpha, body_area_alpha(layer.size))
    layer.putalpha(alpha)
    return layer


def save_skin(name: str, frame_name: str, image: Image.Image) -> None:
    out_dir = SKIN_DIR / name
    out_dir.mkdir(parents=True, exist_ok=True)
    image.save(out_dir / f"{frame_name}.png")


def make_base(frame_name: str, image: Image.Image) -> None:
    save_skin("base", frame_name, image)


def make_new_year(frame_name: str, image: Image.Image) -> None:
    mask = subject_mask(image)
    w, h = image.size

    def draw_clothes(draw: ImageDraw.ImageDraw, size: tuple[int, int]) -> None:
        w, h = size
        draw.rounded_rectangle(
            (int(w * 0.22), int(h * 0.39), int(w * 0.78), int(h * 0.84)),
            radius=max(35, w // 13),
            fill=(206, 30, 36, 235),
        )
        draw.line(
            [(int(w * 0.50), int(h * 0.41)), (int(w * 0.50), int(h * 0.82))],
            fill=(255, 213, 92, 250),
            width=max(8, w // 90),
        )
        for y in (0.52, 0.64, 0.76):
            draw.rounded_rectangle(
                (int(w * 0.40), int(h * y), int(w * 0.60), int(h * (y + 0.035))),
                radius=max(6, w // 80),
                fill=(255, 213, 92, 250),
            )
        draw.rounded_rectangle(
            (int(w * 0.31), int(h * 0.405), int(w * 0.69), int(h * 0.47)),
            radius=max(10, w // 42),
            fill=(235, 48, 42, 235),
            outline=(255, 211, 94, 255),
            width=max(6, w // 120),
        )

    layer = apply_body_clip(clipped_layer((w, h), mask, draw_clothes), mask)
    save_skin("new_year", frame_name, Image.alpha_composite(image, layer))


def make_blue_hoodie(frame_name: str, image: Image.Image) -> None:
    mask = subject_mask(image)
    w, h = image.size

    def draw_clothes(draw: ImageDraw.ImageDraw, size: tuple[int, int]) -> None:
        w, h = size
        draw.rounded_rectangle(
            (int(w * 0.23), int(h * 0.41), int(w * 0.77), int(h * 0.83)),
            radius=max(30, w // 15),
            fill=(57, 132, 227, 220),
        )
        draw.rounded_rectangle(
            (int(w * 0.38), int(h * 0.69), int(w * 0.62), int(h * 0.77)),
            radius=max(15, w // 35),
            fill=(43, 104, 190, 235),
        )
        draw.line([(int(w * 0.49), int(h * 0.43)), (int(w * 0.47), int(h * 0.58))], fill=(244, 248, 255, 240), width=max(5, w // 150))
        draw.line([(int(w * 0.51), int(h * 0.43)), (int(w * 0.53), int(h * 0.58))], fill=(244, 248, 255, 240), width=max(5, w // 150))
        draw.rounded_rectangle(
            (int(w * 0.34), int(h * 0.39), int(w * 0.66), int(h * 0.47)),
            radius=max(16, w // 30),
            fill=(76, 154, 242, 230),
        )

    layer = apply_body_clip(clipped_layer((w, h), mask, draw_clothes), mask)
    save_skin("blue_hoodie", frame_name, Image.alpha_composite(image, layer))


def make_sleepy(frame_name: str, image: Image.Image) -> None:
    mask = subject_mask(image)
    w, h = image.size

    def draw_clothes(draw: ImageDraw.ImageDraw, size: tuple[int, int]) -> None:
        w, h = size
        draw.rounded_rectangle(
            (int(w * 0.25), int(h * 0.43), int(w * 0.75), int(h * 0.83)),
            radius=max(35, w // 14),
            fill=(172, 124, 216, 205),
        )
        for offset in range(-2, 3):
            x = int(w * (0.42 + offset * 0.06))
            draw.ellipse((x, int(h * 0.52), x + int(w * 0.03), int(h * 0.55)), fill=(247, 226, 255, 225))
        draw.rounded_rectangle(
            (int(w * 0.32), int(h * 0.40), int(w * 0.68), int(h * 0.47)),
            radius=max(16, w // 30),
            fill=(214, 172, 237, 220),
        )

    layer = apply_body_clip(clipped_layer((w, h), mask, draw_clothes), mask)

    hat = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    hat_draw = ImageDraw.Draw(hat)
    hat_draw.polygon(
        [(int(w * 0.36), int(h * 0.12)), (int(w * 0.59), int(h * 0.04)), (int(w * 0.67), int(h * 0.19))],
        fill=(160, 106, 205, 235),
    )
    hat_draw.ellipse((int(w * 0.57), int(h * 0.03), int(w * 0.66), int(h * 0.11)), fill=(255, 245, 210, 245))
    hat_draw.rounded_rectangle(
        (int(w * 0.32), int(h * 0.17), int(w * 0.70), int(h * 0.22)),
        radius=max(12, w // 40),
        fill=(226, 190, 244, 235),
    )

    save_skin("sleepy", frame_name, Image.alpha_composite(Image.alpha_composite(image, layer), hat))


def make_peach_jar(frame_name: str, image: Image.Image) -> None:
    w, h = image.size
    jar = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(jar)

    jar_box = (int(w * 0.18), int(h * 0.40), int(w * 0.82), int(h * 0.91))
    rim_box = (int(w * 0.24), int(h * 0.37), int(w * 0.76), int(h * 0.45))
    water_box = (int(w * 0.20), int(h * 0.50), int(w * 0.80), int(h * 0.89))

    # Keep the container visually transparent. Tk's color-key window cannot show
    # real translucent pixels cleanly, so the jar is expressed with light strokes.
    draw.ellipse(rim_box, outline=(255, 255, 255, 255), width=max(3, w // 210))

    for x, y, rx, ry in [
        (0.30, 0.60, 0.095, 0.055),
        (0.66, 0.66, 0.085, 0.052),
        (0.42, 0.75, 0.075, 0.046),
    ]:
        draw.ellipse(
            (int(w * (x - rx)), int(h * (y - ry)), int(w * (x + rx)), int(h * (y + ry))),
            fill=(255, 196, 95, 255),
            outline=(255, 236, 180, 255),
            width=max(3, w // 220),
        )

    behind = Image.alpha_composite(jar, image)

    front = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fdraw = ImageDraw.Draw(front)
    fdraw.rounded_rectangle(jar_box, radius=max(42, w // 10), outline=(255, 255, 255, 255), width=max(3, w // 210))
    fdraw.ellipse(rim_box, outline=(255, 255, 255, 255), width=max(3, w // 210))
    fdraw.arc(rim_box, 180, 360, fill=(255, 255, 255, 255), width=max(3, w // 240))
    fdraw.line(
        [(int(w * 0.30), int(h * 0.45)), (int(w * 0.24), int(h * 0.82))],
        fill=(255, 255, 255, 255),
        width=max(3, w // 240),
    )
    fdraw.line(
        [(int(w * 0.69), int(h * 0.45)), (int(w * 0.75), int(h * 0.78))],
        fill=(244, 250, 255, 255),
        width=max(2, w // 300),
    )
    fdraw.rounded_rectangle(
        (int(w * 0.24), int(h * 0.43), int(w * 0.76), int(h * 0.89)),
        radius=max(34, w // 13),
        outline=(255, 231, 166, 255),
        width=max(2, w // 300),
    )

    save_skin("peach_jar", frame_name, Image.alpha_composite(behind, front))


def make_preview() -> None:
    names = [
        ("base", "base"),
        ("new_year", "new year"),
        ("blue_hoodie", "hoodie"),
        ("sleepy", "sleepy"),
        ("peach_jar", "peach jar"),
    ]
    cards = []
    for skin, label in names:
        image = Image.open(SKIN_DIR / skin / "idle.png").convert("RGBA")
        image.thumbnail((235, 235))
        card = Image.new("RGBA", (255, 285), (255, 255, 255, 0))
        card.alpha_composite(image, ((255 - image.width) // 2, 10))
        draw = ImageDraw.Draw(card)
        draw.text((12, 260), label, fill=(40, 40, 40, 255))
        cards.append(card)

    sheet = Image.new("RGBA", (255 * len(cards), 285), (255, 255, 255, 0))
    for index, card in enumerate(cards):
        sheet.alpha_composite(card, (255 * index, 0))
    sheet.save(SKIN_DIR / "skins_preview.png")


def main() -> None:
    SKIN_DIR.mkdir(parents=True, exist_ok=True)
    for frame_name in FRAME_NAMES:
        image = Image.open(FRAME_DIR / f"{frame_name}.png").convert("RGBA")
        make_base(frame_name, image)
        make_new_year(frame_name, image)
        make_blue_hoodie(frame_name, image)
        make_sleepy(frame_name, image)
        make_peach_jar(frame_name, image)
    make_preview()


if __name__ == "__main__":
    main()
