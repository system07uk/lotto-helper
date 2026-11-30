"""황금 트로피 아이콘 초안. 4096px로 그린 뒤 1024px로 줄여 가장자리를 매끈하게 만든다."""
import math
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

out_dir = sys.argv[1]
os.makedirs(out_dir, exist_ok=True)
N = 1024
SS = 3                                  # 확대 배율
W = N * SS
FONTS = "C:/Windows/Fonts/"


def s(v):
    return int(round(v * SS))


def gold_gradient(size):
    """왼쪽에서 오른쪽으로 흐르는 금빛(가장자리는 어둡고 왼쪽 1/3 지점이 가장 밝다)."""
    stops = [(0.00, (140, 92, 8)), (0.10, (201, 146, 20)), (0.30, (255, 226, 122)),
             (0.42, (255, 244, 190)), (0.55, (247, 196, 48)), (0.80, (214, 150, 16)),
             (1.00, (128, 82, 6))]
    strip = Image.new("RGB", (256, 1))
    for x in range(256):
        t = x / 255
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            if a <= t <= b:
                k = (t - a) / (b - a)
                strip.putpixel((x, 0), tuple(int(ca[i] + (cb[i] - ca[i]) * k) for i in range(3)))
                break
    return strip.resize(size, Image.BILINEAR)


def cup_half_width(t):
    """컵의 위(t=0)에서 아래(t=1)까지 반쪽 너비."""
    return 268 * (1 - 0.70 * t ** 2.3)


CX, CUP_TOP, CUP_BOT = 512, 215, 615


def trophy_masks():
    back = Image.new("L", (W, W), 0)        # 손잡이 (컵 뒤)
    d = ImageDraw.Draw(back)
    for side in (-1, 1):
        cx = CX + side * 262
        d.ellipse([s(cx - 122), s(250), s(cx + 122), s(500)], fill=255)
        d.ellipse([s(cx - 80), s(292), s(cx + 80), s(458)], fill=0)

    front = Image.new("L", (W, W), 0)       # 컵 + 기둥 + 받침
    d = ImageDraw.Draw(front)
    steps = 80
    left = [(CX - cup_half_width(i / steps), CUP_TOP + (CUP_BOT - CUP_TOP) * i / steps)
            for i in range(steps + 1)]
    right = [(2 * CX - x, y) for x, y in reversed(left)]
    d.polygon([(s(x), s(y)) for x, y in left + right], fill=255)
    d.ellipse([s(CX - 268), s(CUP_TOP - 34), s(CX + 268), s(CUP_TOP + 34)], fill=255)   # 입구 테
    d.polygon([(s(CX - 46), s(600)), (s(CX + 46), s(600)),
               (s(CX + 66), s(712)), (s(CX - 66), s(712))], fill=255)                  # 기둥
    d.ellipse([s(CX - 84), s(628), s(CX + 84), s(676)], fill=255)                       # 마디
    d.rounded_rectangle([s(CX - 150), s(700), s(CX + 150), s(756)], radius=s(18), fill=255)
    d.rounded_rectangle([s(CX - 212), s(748), s(CX + 212), s(832)], radius=s(22), fill=255)
    return back, front


def paint(mask, canvas, darker=1.0):
    box = mask.getbbox()
    grad = gold_gradient((box[2] - box[0], box[3] - box[1]))
    if darker != 1.0:
        grad = grad.point(lambda v: int(v * darker))
    layer = Image.new("RGB", (W, W))
    layer.paste(grad, box[:2])
    edge = mask.filter(ImageFilter.MaxFilter(2 * s(5) + 1))       # 짙은 테두리
    canvas.paste((94, 58, 4), mask=edge)
    canvas.paste(layer, mask=mask)


def script_font(px):
    for name in ("SCRIPTBL.TTF", "segoescb.ttf"):
        try:
            return ImageFont.truetype(FONTS + name, px)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_text(canvas, lines, top, size, fill, shadow, gap=0.9):
    d = ImageDraw.Draw(canvas)
    font = script_font(s(size))
    y = s(top)
    for line in lines:
        box = d.textbbox((0, 0), line, font=font)
        x = s(CX) - (box[2] - box[0]) // 2 - box[0]
        if shadow:
            d.text((x + s(3), y + s(3)), line, font=font, fill=shadow)
        d.text((x, y), line, font=font, fill=fill)
        y += int(s(size) * gap)


def sparkle(d, x, y, r, fill):
    pts = []
    for i in range(8):
        rad = r if i % 2 == 0 else r * 0.22
        ang = math.pi / 4 * i - math.pi / 2
        pts.append((s(x + rad * math.cos(ang)), s(y + rad * math.sin(ang))))
    d.polygon(pts, fill=fill)


def background(colors):
    """둥근 사각형 바탕(가운데가 밝은 방사형)."""
    inner, outer = colors
    bg = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    grad = Image.new("RGB", (256, 256))
    for yy in range(256):
        for xx in range(256):
            t = min(1.0, math.hypot(xx - 128, yy - 105) / 165)
            grad.putpixel((xx, yy), tuple(int(inner[i] + (outer[i] - inner[i]) * t) for i in range(3)))
    grad = grad.resize((W, W), Image.BILINEAR)
    mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(mask).rounded_rectangle([s(28), s(28), s(N - 28), s(N - 28)], radius=s(200), fill=255)
    bg.paste(grad, mask=mask)
    ring = Image.new("L", (W, W), 0)
    rd = ImageDraw.Draw(ring)
    rd.rounded_rectangle([s(28), s(28), s(N - 28), s(N - 28)], radius=s(200), outline=255, width=s(12))
    bg.paste((226, 170, 40, 255), mask=ring)
    return bg


def make(variant):
    canvas = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    if variant["bg"]:
        canvas = background(variant["bg"])
    back, front = trophy_masks()
    dy = variant.get("dy", 0)
    if dy:
        back = ImageChops.offset(back, 0, s(dy))
        front = ImageChops.offset(front, 0, s(dy))
    paint(back, canvas, darker=0.86)
    paint(front, canvas)

    d = ImageDraw.Draw(canvas, "RGBA")
    # 입구 안쪽 그늘, 받침 경계선, 컵의 빛줄기
    d.ellipse([s(CX - 236), s(CUP_TOP - 20 + dy), s(CX + 236), s(CUP_TOP + 22 + dy)], fill=(120, 76, 6, 255))
    d.line([s(CX - 150), s(752 + dy), s(CX + 150), s(752 + dy)], fill=(94, 58, 4, 255), width=s(5))
    shine = Image.new("L", (W, W), 0)
    ImageDraw.Draw(shine).ellipse([s(CX - 208), s(262 + dy), s(CX - 150), s(520 + dy)], fill=120)
    shine = shine.filter(ImageFilter.GaussianBlur(s(10)))
    canvas.paste((255, 255, 255, 255), mask=ImageChops.multiply(shine, front))

    if variant["text"] == "cup":
        draw_text(canvas, ["Lotto", "Helper"], 268 + dy, 136, (84, 46, 0, 255), (255, 240, 170, 255), 0.84)

    d = ImageDraw.Draw(canvas, "RGBA")
    star = (255, 248, 210, 255)
    sparkle(d, 196, 196 + dy, 46, star)
    sparkle(d, 846, 250 + dy, 34, star)
    sparkle(d, 812, 640 + dy, 26, star)
    return canvas.resize((N, N), Image.LANCZOS)


VARIANTS = {
    "A_navy": {"bg": ((38, 62, 128), (10, 18, 48)), "text": "cup", "dy": 22},
    "B_green": {"bg": ((22, 120, 84), (4, 44, 34)), "text": "cup", "dy": 22},
    "C_transparent": {"bg": None, "text": "cup", "dy": 0},
}
icons = {}
for name, v in VARIANTS.items():
    icons[name] = make(v)
    icons[name].save(os.path.join(out_dir, f"icon_draft_{name}.png"))

# 한 장으로 모아 보기: 위는 큰 그림 3개, 아래는 실제 아이콘 크기(64/48/32/16)
sheet = Image.new("RGB", (3 * 400 + 80, 400 + 170), (238, 238, 240))
dd = ImageDraw.Draw(sheet)
label = ImageFont.truetype(FONTS + "malgunbd.ttf", 22)
small = ImageFont.truetype(FONTS + "malgun.ttf", 16)
names = {"A_navy": "A  남색 바탕", "B_green": "B  초록 바탕", "C_transparent": "C  바탕 없음"}
for i, (name, im) in enumerate(icons.items()):
    x = 20 + i * 420
    big = im.resize((360, 360), Image.LANCZOS)
    if name == "C_transparent":                      # 투명 바탕은 체크무늬 위에 올려 보여 준다
        for yy in range(0, 360, 20):
            for xx in range(0, 360, 20):
                if (xx // 20 + yy // 20) % 2 == 0:
                    dd.rectangle([x + xx, 40 + yy, x + xx + 19, 40 + yy + 19], fill=(214, 214, 218))
    sheet.paste(big, (x, 40), big)
    dd.text((x, 8), names[name], font=label, fill=(30, 30, 40))
    cx = x
    for size in (64, 48, 32, 16):
        tiny = im.resize((size, size), Image.LANCZOS)
        sheet.paste(tiny, (cx, 430 + (64 - size)), tiny)
        dd.text((cx, 500), f"{size}px", font=small, fill=(90, 90, 100))
        cx += size + 28
sheet.save(os.path.join(out_dir, "icon_draft_compare.png"))
print("saved", os.listdir(out_dir))


# ---------------------------------------------------------------- 실제 아이콘 파일 (A안)
# python make_icon.py <초안 폴더> <프로젝트 폴더>  처럼 둘째 인자를 주면
# lotto_helper.ico / lotto_helper.png 를 프로젝트 폴더에 만든다.
if len(sys.argv) > 2:
    target = sys.argv[2]
    with_text = icons["A_navy"]
    plain = make({**VARIANTS["A_navy"], "text": None})     # 작은 크기용: 글자 없는 트로피
    # 48px 이상은 글자 있는 그림, 그보다 작으면 글자가 뭉개지므로 트로피만
    frames = [(with_text if size >= 48 else plain).resize((size, size), Image.LANCZOS)
              for size in (256, 128, 64, 48, 32, 24, 16)]
    frames[0].save(os.path.join(target, "lotto_helper.ico"), format="ICO",
                   sizes=[f.size for f in frames], append_images=frames[1:])
    # 브라우저 탭용 (작게: 앱이 data 주소로 통째로 넣는다)
    with_text.resize((128, 128), Image.LANCZOS).save(os.path.join(target, "lotto_helper.png"))
    check = Image.open(os.path.join(target, "lotto_helper.ico"))
    print("ico sizes:", sorted(check.info.get("sizes", [])))
