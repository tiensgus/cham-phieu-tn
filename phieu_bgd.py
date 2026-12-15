#!/usr/bin/env python3
"""
Phiếu trả lời trắc nghiệm 3 phần (mẫu TLTN 2026, khổ A4) - BẢN ĐEN TRẮNG để in.

  Phần I  : 40 câu nhiều lựa chọn A-D (4 khối x 10 câu)
  Phần II : 8 câu Đúng/Sai (mỗi câu 4 ý a-d)
  Phần III: 6 câu trả lời số (4 cột; dấu "-" ở cột 1, dấu "," ở cột 2-3)
  Số báo danh 6 chữ số, mã đề 3 chữ số, 31 ô vuông đen định vị.

Toạ độ lấy từ chính file PDF mẫu (đơn vị pt, gốc ở góc TRÊN-TRÁI). MỘT bản mô tả hình học
duy nhất (hàm spec) được dùng cho cả hai việc:
  1. vẽ file PDF để in            -> make_pdf_bytes()
  2. toạ độ ô để app chấm điểm    -> grader_layout()
nên phiếu in ra và phần mềm chấm không bao giờ lệch nhau.

Dùng riêng:
    python phieu_bgd.py -o phieu_TLTN_2026.pdf

Cần: pip install reportlab   (và file tao_phieu_120.py cùng thư mục để dùng lại phần font)
"""
import argparse
import functools
import io

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from tao_phieu_120 import register_fonts

PW, PH = 595.0, 841.0                       # khổ A4 (pt)
NAME = "Phiếu TLTN 2026 (A4: I 40 câu A-D • II 8 câu Đúng/Sai • III 6 câu trả lời số)"

# ---- ô vuông đen định vị (tâm, pt) -------------------------------------------------
MARK_BIG = [(37.05, 36.09), (421.54, 36.09), (557.52, 36.09), (422.71, 263.9),
            (557.52, 263.9), (37.05, 273.28), (37.05, 805.0), (557.52, 805.0)]          # 14,9 pt
MARK_SMALL = [(506.82, 166.89), (506.82, 248.66), (175.06, 300.96), (297.35, 301.11),
              (419.85, 301.11), (174.85, 446.92), (297.35, 446.92), (419.85, 446.92),
              (174.86, 467.83), (297.37, 467.83), (419.88, 467.83), (174.87, 553.83),
              (297.37, 553.83), (419.87, 553.83), (140.36, 564.28), (218.88, 564.3),
              (375.56, 564.3), (453.7, 564.3), (140.36, 785.19), (218.88, 785.2),
              (297.02, 785.2), (375.57, 785.2), (453.71, 785.2)]                           # 7,2 pt
BIG, SMALL = 14.9, 7.2

# ---- số báo danh (6 cột) và mã đề (3 cột): mỗi CỘT một chữ số, 10 hàng 0..9 ----------------
SBD_X = [435.97, 447.44, 458.56, 469.76, 481.16, 492.51]
MADE_X = [520.75, 532.01, 543.17]
ID_Y = [93.45, 109.78, 126.11, 142.44, 158.77, 175.1, 191.43, 207.76, 224.09, 240.42]
ID_LABEL_X = 421.51                         # nhãn ⓪..⑨ bên trái bảng
ID_CELL_W, ID_CELL_H, ID_HEAD_Y = 11.3, 16.3, 73.65     # ô lưới và hộp viết tay phía trên

# ---- Phần I: 4 khối x (4 cột A-D) x 10 hàng ---------------------------------------------
P1_X = [[83.83, 108.37, 133.01, 157.08], [205.93, 230.46, 255.06, 279.32],
        [327.9, 352.43, 377.03, 401.29], [450.39, 474.92, 499.52, 523.78]]
P1_Y = [320.49, 333.05, 345.61, 358.87, 371.42, 384.68, 397.24, 409.8, 422.35, 435.61]
P1_FRAMES = [(61.5, 300.6, 165.8, 447.5), (184.0, 300.7, 288.6, 447.5),
             (306.7, 300.8, 411.2, 447.5), (429.3, 300.9, 534.2, 447.6)]

# ---- Phần II: 8 câu x (2 cột Đúng/Sai) x 4 hàng (ý a-d) ----------------------------------
P2_X = [(82.94, 107.57), (132.59, 156.46), (205.85, 230.31), (254.78, 279.24),
        (327.86, 352.37), (377.51, 401.97), (450.72, 475.2), (499.68, 524.11)]
P2_Y = [504.05, 516.61, 529.17, 541.73]
P2_FRAMES = [(62.3, 467.3, 167.0, 553.8), (184.3, 467.3, 288.5, 553.8),
             (306.9, 467.3, 411.2, 553.8), (429.5, 467.4, 533.9, 553.9)]
P2_DIV = [120.0, 241.5, 364.2, 486.8]       # vạch chia đôi mỗi khối (2 câu / khối)

# ---- Phần III: 6 câu x 4 cột x (10 hàng chữ số; hàng phẩy; hàng trừ) ------------------------
P3_X = [[78.48, 95.23, 112.18, 129.09], [157.32, 174.06, 191.02, 207.93],
        [235.46, 252.2, 269.16, 286.07], [313.6, 331.04, 348.0, 364.9],
        [392.44, 409.18, 426.14, 443.04], [470.58, 487.32, 504.28, 521.18]]
P3_Y = [643.01, 655.56, 668.82, 682.08, 694.63, 707.19, 720.45, 733.01, 746.26, 759.52]
P3_Y_MINUS, P3_Y_COMMA = 616.49, 629.05
P3_FRAME_X = [62.2, 140.4, 218.7, 297.0, 375.3, 453.6, 531.9]
P3_FRAME_Y = (576.9, 772.6)
P3_BOX_X0 = [72.6, 151.5, 229.6, 309.2, 386.6, 464.7]   # 4 ô viết tay liền nhau mỗi câu
P3_BOX_W, P3_BOX_Y0, P3_BOX_Y1 = 15.6, 594.63, 607.67
P3_TITLE_X = [74.0, 152.0, 231.0, 309.0, 387.0, 466.0]

BUB_D = 9.3                                  # đường kính ô tròn (pt)


@functools.lru_cache(maxsize=None)
def spec():
    """Toàn bộ hình học của phiếu (pt, gốc trên-trái)."""
    pos = {}
    for b in range(4):
        for r in range(10):
            pos[b * 10 + r + 1] = [(x, P1_Y[r]) for x in P1_X[b]]
    part2 = {}
    for q, (xd, xs) in enumerate(P2_X, 1):
        part2[q] = {l: [(xd, y), (xs, y)] for l, y in zip("abcd", P2_Y)}
    part3 = {}
    for q, xs in enumerate(P3_X, 1):
        part3[q] = {"digits": [[(x, y) for y in P3_Y] for x in xs],
                    "minus": (xs[0], P3_Y_MINUS),                               # chỉ ở cột 1
                    "comma": [(xs[1], P3_Y_COMMA), (xs[2], P3_Y_COMMA)]}        # chỉ ở cột 2 và 3
    return {"pos": pos, "part2": part2, "part3": part3,
            "markers": [(x, y, BIG) for x, y in MARK_BIG] + [(x, y, SMALL) for x, y in MARK_SMALL],
            "sbd": (SBD_X, ID_Y), "made": (MADE_X, ID_Y)}


# ----------------------------------------------------------------------------
# 1. TOẠ ĐỘ CHO APP CHẤM ĐIỂM
# ----------------------------------------------------------------------------
def grader_layout(ppm=8):
    """Cấu hình bố cục (px, ppm điểm ảnh / mm) cho app.py (kiểu phiếu 'bgd': 3 phần)."""
    s = spec()
    k = ppm * 25.4 / 72                       # pt -> px
    P = lambda p: (p[0] * k, p[1] * k)
    r_ring = BUB_D / 2 * k
    return {
        "name": NAME,
        "kind": "bgd",
        "size": (round(PW * k), round(PH * k)),
        "align": "markers",
        "markers": [(x * k, y * k) for x, y, _ in s["markers"]],
        "marker_wh": ((14, 52), (14, 52)), "marker_tol": 110, "marker_kernel": 61,
        "channel": "gray",
        "n_q": 40, "n_q2": 8, "n_q3": 6,
        "pos": {q: [P(p) for p in v] for q, v in s["pos"].items()},
        "part2": {q: {l: [P(p) for p in pts] for l, pts in rows.items()} for q, rows in s["part2"].items()},
        "part3": {q: {"digits": [[P(p) for p in col] for col in g["digits"]],
                      "minus": P(g["minus"]), "comma": [P(p) for p in g["comma"]]}
                  for q, g in s["part3"].items()},
        "bubble": (round(r_ring * 0.7), round(r_ring * 0.7)), "shift": (4, 4, 2),
        "ring": (round(r_ring * 1.3), round(r_ring * 1.3)),
        "ids": {"sbd": ([x * k for x in SBD_X], [y * k for y in ID_Y], round(r_ring * 0.7), round(r_ring * 0.7)),
                "made": ([x * k for x in MADE_X], [y * k for y in ID_Y], round(r_ring * 0.7), round(r_ring * 0.7))},
        # vị trí ghi kết quả lên phiếu (px; chữ không dấu vì font OpenCV)
        "txt_score": (232 * k, 140 * k, 1.3),                    # dòng "2. Điểm thi"
        "txt_l1": (60 * k, 40 * k, 0.6), "txt_l2": (60 * k, 54 * k, 0.6),
        "box_sbd": [(x * k - 11, ID_HEAD_Y * k + 11) for x in SBD_X],
        "box_made": [(x * k - 11, ID_HEAD_Y * k + 11) for x in MADE_X],
    }


# ----------------------------------------------------------------------------
# 2. VẼ PDF (toàn bộ nét đen)
# ----------------------------------------------------------------------------
class Pen:
    def __init__(self, c, fonts):
        self.c, self.f = c, fonts

    def Y(self, y):
        return PH - y

    def text(self, x, y, s, size=9.0, font="sans", anchor="l", scale=100, max_w=None):
        """(x, y) = giữa chiều cao chữ hoa (pt, gốc trên-trái). Trả về bề rộng chữ (pt).
        max_w: nếu chữ rộng hơn mức này thì tự co lại cho vừa (để đổi font vẫn không bị đè lên ô khác)."""
        fn = self.f[font]
        w = pdfmetrics.stringWidth(s, fn, size) * scale / 100
        if max_w and w > max_w:
            scale = scale * max_w / w
            w = max_w
        dx = {"l": 0, "c": -w / 2, "r": -w}[anchor]
        t = self.c.beginText()
        t.setFont(fn, size)
        t.setHorizScale(scale)
        t.setFillGray(0)
        t.setTextOrigin(x + dx, self.Y(y) - 0.35 * size)
        t.textOut(s)
        self.c.drawText(t)
        return w

    def line(self, x0, y0, x1, y1, lw=0.7):
        self.c.setLineWidth(lw)
        self.c.setStrokeGray(0)
        self.c.line(x0, self.Y(y0), x1, self.Y(y1))

    def rect(self, x0, y0, x1, y1, lw=0.8):
        self.c.setLineWidth(lw)
        self.c.setStrokeGray(0)
        self.c.rect(x0, self.Y(y1), x1 - x0, y1 - y0, stroke=1, fill=0)

    def circle(self, x, y, r, lw=0.5):
        self.c.setLineWidth(lw)
        self.c.setStrokeGray(0)
        self.c.circle(x, self.Y(y), r, stroke=1, fill=0)

    def square(self, cx, cy, size):
        self.c.setFillGray(0)
        self.c.rect(cx - size / 2, self.Y(cy + size / 2), size, size, stroke=0, fill=1)

    def dots(self, x0, x1, y):
        """đường chấm chấm (dòng điền thông tin)"""
        self.c.saveState()
        self.c.setDash(0.5, 1.8)
        self.c.setLineCap(1)
        self.c.setLineWidth(0.7)
        self.c.setStrokeGray(0)
        self.c.line(x0, self.Y(y + 3.2), x1, self.Y(y + 3.2))
        self.c.restoreState()

    def field(self, x, y, label, x_end, size=9.5):
        w = self.text(x, y, label, size=size)
        self.dots(x + w + 1.5, x_end, y)


def draw_sheet(pen, s):
    # ---- ô vuông định vị --------------------------------------------------------------
    for x, y, size in s["markers"]:
        pen.square(x, y, size)

    # ---- tiêu đề + dòng thông tin -----------------------------------------------------
    pen.text(279.4, 44.6, "PHIẾU TRẢ LỜI TRẮC NGHIỆM", size=14, font="sansb", anchor="c", max_w=236)
    pen.field(185.2, 64.1, "Kỳ thi ", 362.0, size=10)
    pen.field(41.2, 83.1, "Bài thi: ", 270.0, size=10)
    pen.text(277.5, 83.1, "Ngày thi: ......../......../ 20........", size=10, max_w=133)

    pen.rect(41.2, 94.8, 162.5, 249.3, lw=0.7)                         # ô chữ ký cán bộ coi thi
    pen.line(41.2, 172.1, 162.5, 172.1, lw=0.7)
    for y0, n in ((103.0, 1), (177.5, 2)):
        pen.text(101.8, y0, "Họ tên, chữ ký", size=9.5, anchor="c", max_w=112)
        pen.text(101.8, y0 + 10, f"của cán bộ coi thi {n}", size=9.5, anchor="c", max_w=112)

    pen.rect(168.2, 94.8, 411.3, 249.3, lw=0.7)                         # ô thông tin thí sinh
    for y, label in ((111.3, "1. Hội đồng thi:"), (136.4, "2. Điểm thi:"), (162.3, "3. Phòng thi số:"),
                     (189.1, "4. Họ và tên thí sinh:"), (238.3, "6. Chữ ký của thí sinh:")):
        pen.field(172.8, y, label, 406.0)
    pen.text(172.8, 214.1, "5. Ngày sinh: ......../......../................(Nam/ Nữ).", size=9.5, max_w=233)

    pen.text(230.5, 262.4, "Chú ý: Thí sinh cần đọc kỹ hướng dẫn ở mặt sau Phiếu này.", size=8.5,
             font="sansb", anchor="c", max_w=262)

    # ---- số báo danh / mã đề ----------------------------------------------------------------
    pen.text(457.5, 58.3, "7. Số báo danh", size=9, anchor="c", max_w=62)
    pen.text(524.0, 58.3, "8. Mã đề thi", size=9, anchor="c", max_w=50)
    hw, hh = ID_CELL_W, ID_CELL_H
    for xs in (SBD_X, MADE_X):
        for x in xs:
            pen.rect(x - hw / 2, ID_HEAD_Y - hh / 2, x + hw / 2, ID_HEAD_Y + hh / 2, lw=0.5)   # hộp viết tay
            for y in ID_Y:
                pen.rect(x - hw / 2, y - hh / 2, x + hw / 2, y + hh / 2, lw=0.5)               # ô lưới
                pen.circle(x, y, BUB_D / 2)
    for d, y in enumerate(ID_Y):                                                                # nhãn ⓪..⑨
        pen.circle(ID_LABEL_X, y, 4.8)
        pen.text(ID_LABEL_X, y, str(d), size=8, anchor="c")

    # ---- Phần I -------------------------------------------------------------------------------
    pen.text(62.0, 290.3, "PHẦN I", size=10, font="sansb")
    for fr in P1_FRAMES:
        pen.rect(*fr, lw=0.9)
    for b in range(4):
        for l, x in zip("ABCD", P1_X[b]):
            pen.text(x, 309.0, l, size=6.2, anchor="c")
        for r in range(10):
            y = P1_Y[r]
            pen.text(P1_X[b][0] - 12.5, y, str(b * 10 + r + 1), size=9, font="sansb", anchor="c", max_w=10.5)
            for x in P1_X[b]:
                pen.circle(x, y, BUB_D / 2)

    # ---- Phần II ------------------------------------------------------------------------------
    pen.text(63.0, 458.5, "PHẦN II", size=10, font="sansb")
    for fr in P2_FRAMES:
        pen.rect(*fr, lw=0.9)
    for x in P2_DIV:
        pen.line(x, 467.4, x, 553.8, lw=0.9)
    for q, (xd, xs) in enumerate(P2_X, 1):
        pen.text((xd + xs) / 2 - 2.6, 479.6, f"Câu {q}", size=9, font="sansb", anchor="c")
        pen.text(xd + 3.5, 491.7, "Đúng", size=8.5, anchor="c", max_w=22)
        pen.text(xs + 0.3, 491.7, "Sai", size=8.5, anchor="c", max_w=14)
        for y in P2_Y:
            pen.circle(xd, y, BUB_D / 2)
            pen.circle(xs, y, BUB_D / 2)
    for g in range(4):
        for l, y in zip("abcd", P2_Y):
            pen.text(P2_X[2 * g][0] - 7.5, y, f"{l})", size=9, anchor="r", max_w=9)

    # ---- Phần III -----------------------------------------------------------------------------
    pen.text(63.0, 565.2, "PHẦN III", size=10, font="sansb")
    for i in range(6):
        pen.rect(P3_FRAME_X[i], P3_FRAME_Y[0], P3_FRAME_X[i + 1], P3_FRAME_Y[1], lw=0.9)
        xs = P3_X[i]
        pen.text(P3_TITLE_X[i], 587.7, f"Câu {i + 1}", size=9, font="sansb")
        for j in range(4):                                                  # 4 ô viết tay
            x0 = P3_BOX_X0[i] + j * P3_BOX_W
            pen.rect(x0, P3_BOX_Y0, x0 + P3_BOX_W, P3_BOX_Y1, lw=0.5)
        pen.line(xs[0] - 13.9, P3_Y_MINUS, xs[0] - 10.0, P3_Y_MINUS, lw=0.9)         # dấu "-"
        pen.circle(xs[0], P3_Y_MINUS, BUB_D / 2)
        pen.text(xs[0] - 12.0, P3_Y_COMMA - 0.5, ",", size=11, font="sansb", anchor="c")
        for x in xs[1:3]:
            pen.circle(x, P3_Y_COMMA, BUB_D / 2)
        for d, y in enumerate(P3_Y):
            pen.text(xs[0] - 11.2, y, str(d), size=9, font="sansb", anchor="c", max_w=5.8)
            for x in xs:
                pen.circle(x, y, BUB_D / 2)


def make_pdf_bytes(fonts=None):
    """PDF phiếu TLTN 3 phần, 1 trang A4, đen trắng."""
    fonts = fonts or register_fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PW, PH))
    c.setTitle("Phiếu trả lời trắc nghiệm TLTN 2026 (A4, đen trắng)")
    draw_sheet(Pen(c, fonts), spec())
    c.showPage()
    c.save()
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser(description="Tạo PDF phiếu TLTN 3 phần (đen trắng)")
    ap.add_argument("-o", "--out", default="phieu_TLTN_2026.pdf", help="tên file PDF")
    a = ap.parse_args()
    open(a.out, "wb").write(make_pdf_bytes())
    print("Đã tạo", a.out)


if __name__ == "__main__":
    main()
    