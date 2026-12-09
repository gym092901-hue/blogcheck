from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.otf"
BG = (247, 244, 236)
GREEN = (29, 107, 79)
DARK = (31, 42, 36)
TRACK = (233, 228, 214)
GRAY = (107, 119, 110)

W, H = 1304, 976


def f(size):
    return ImageFont.truetype(FONT, size)


# ---------- cover (652x488 ratio -> 2x) ----------
im = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(im)
d.rectangle([0, 0, W, 32], fill=GREEN)

d.text((92, 118), "블로그 SEO 진단", font=f(88), fill=DARK)
d.text((94, 238), "18개 항목 실측 · 100점 만점 점수표", font=f(38), fill=GRAY)
d.text((94, 292), "고치는 순서까지 정리", font=f(38), fill=GRAY)

# donut
cx, cy, ro, ri = 360, 672, 160, 120
d.arc([cx - ro, cy - ro, cx + ro, cy + ro], start=-90, end=147.6, fill=GREEN, width=ro - ri)
d.arc([cx - ro, cy - ro, cx + ro, cy + ro], start=147.6, end=270, fill=TRACK, width=ro - ri)
big = f(104)
tw = d.textlength("66", font=big)
d.text((cx - tw / 2, cy - 78), "66", font=big, fill=DARK)
w2 = d.textlength("점", font=f(26))
d.text((cx - w2 / 2, cy + 42), "점", font=f(26), fill=GRAY)

d.text((624, 596), "PDF 8~10쪽", font=f(48), fill=DARK)
d.text((624, 676), "24시간 안에 발송", font=f(34), fill=GRAY)
d.text((624, 728), "수정 1회 포함", font=f(34), fill=GRAY)

im.save("work/blogcheck/kmong_cover_clean.png") if False else im.save("kmong_cover_clean.png")
im.resize((652, 488), Image.LANCZOS).save("kmong_cover_clean_small.png")

# ---------- report image: masks the sample blog domain ----------
rep = Image.open("kmong_report.png").convert("RGB")
dr = ImageDraw.Draw(rep)
# sample domain line sits under the score; cover it with the card background
dr.rectangle([166, 198, 780, 244], fill=BG)
dr.text((168, 202), "티스토리 블로그 · 샘플 진단", font=ImageFont.truetype(FONT, 27), fill=GRAY)
rep.save("kmong_report_clean.png")
print("ok")
