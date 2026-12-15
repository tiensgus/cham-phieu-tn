#!/usr/bin/env python3
"""
Họ phiếu trả lời trắc nghiệm TN-20 ... TN-120 (khổ 1/2 A4 hoặc 1 tờ A4).

MỘT bản mô tả hình học duy nhất (hàm spec) được dùng cho cả hai việc:
  1. vẽ file PDF để in            -> make_pdf_bytes(n)
  2. toạ độ ô để app chấm điểm    -> grader_layout(n)
nên phiếu in ra và phần mềm chấm không bao giờ lệch nhau.

Dùng riêng:
    python phieu_tn.py --n 40 -o phieu_40.pdf         # 1 phiếu 1/2 A4 (A5 ngang)
    python phieu_tn.py --n 40 --two-up -o p40.pdf     # 2 phiếu trên 1 tờ A4, cắt đôi
    python phieu_tn.py --all --out-dir phieu          # tạo cả 8 mẫu

Cần: pip install reportlab   (và file tao_phieu_120.py cùng thư mục để dùng lại phần font)
"""
import argparse
import functools
import io
import os

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from tao_phieu_120 import register_fonts

MM = 72 / 25.4

# số khối-cột x số khối-hàng (mỗi khối = 10 câu, đánh số chạy dọc từng cột)
GRID = {20: (2, 1), 30: (3, 1), 40: (4, 1), 50: (5, 1),
        60: (3, 2), 80: (4, 2), 100: (5, 2), 120: (4, 3)}
SIZES = sorted(GRID)
A5L, A4 = (210.0, 148.5), (210.0, 297.0)      # mm

# --- thông số hình học (mm) ---------------------------------------------------
ROW_PITCH, HALF_GAP = 5.2, 1.6      # khoảng cách dòng; khe thêm sau câu thứ 5 của khối
BLOCK_PITCH = 66.0                  # khoảng cách giữa 2 hàng khối
BUB_DX = [8.5, 14.7, 20.9, 27.1]    # tâm ô A,B,C,D so với tâm số câu
LABEL_OFF = 12.8                    # từ giữa cột tới tâm số câu
ANS_R, ID_R, ID_PITCH = 2.0, 1.7, 4.7
LETTER_DY = 6.0                     # hàng chữ A B C D: cách mép trên khối bao nhiêu mm
                                    # (hàng ô đầu tiên nằm ở +11; tăng số này = chữ sát vòng tròn hơn)
YA0 = 72.0                          # mép trên khung đáp án
ID_Y_TITLE, ID_Y_NOTE, ID_Y_DIGITS, ID_Y0 = 30.3, 33.6, 37.4, 42.2
SBD_X0, MADE_X0 = 91.5, 147.5       # mép trái lưới số báo danh / mã đề


def page_size(n):
    return A5L if n <= 50 else A4


@functools.lru_cache(maxsize=None)
def spec(n):
    """Toàn bộ hình học của phiếu n câu (đơn vị mm, gốc ở góc trên trái)."""
    C, R = GRID[n]
    W, H = page_size(n)
    cw = min(52.0, 182.0 / C)
    fw = cw * C
    fx0 = (W - fw) / 2
    fx1 = fx0 + fw

    pos, labels, letters = {}, [], []
    markers = [(9, 9, 5.0), (W - 9, 9, 5.0), (9, H - 9, 5.0), (W - 9, H - 9, 5.0)]
    for col in range(C):
        lx = fx0 + cw * (col + 0.5) - LABEL_OFF
        bx = [lx + d for d in BUB_DX]
        for br in range(R):
            r0 = YA0 + br * BLOCK_PITCH
            markers.append((lx, r0 + 4, 2.8))
            letters += [(a, x, r0 + LETTER_DY) for a, x in zip("ABCD", bx)]
            b = col * R + br
            for i in range(10):
                q = b * 10 + i + 1
                y = r0 + 11 + i * ROW_PITCH + (HALF_GAP if i >= 5 else 0)
                pos[q] = [(x, y) for x in bx]
                labels.append((q, lx, y))
        markers.append((lx, YA0 + (R - 1) * BLOCK_PITCH + 65.4, 2.8))

    def id_grid(x0, rows):
        xs = [x0 + ID_PITCH / 2 + ID_PITCH * d for d in range(10)]
        ys = [ID_Y0 + ID_PITCH * i for i in range(rows)]
        return xs, ys

    markers += [(87.0, ID_Y_DIGITS, 2.8), (143.0, ID_Y_DIGITS, 2.8)]
    return {
        "n": n, "W": W, "H": H, "C": C, "R": R, "cw": cw, "fx0": fx0, "fx1": fx1,
        "frame_bottom": YA0 + (R - 1) * BLOCK_PITCH + 68,
        "pos": pos, "labels": labels, "letters": letters, "markers": markers,
        "sbd": id_grid(SBD_X0, 6), "made": id_grid(MADE_X0, 3),
    }


# ----------------------------------------------------------------------------
# 1. TOẠ ĐỘ CHO APP CHẤM ĐIỂM
# ----------------------------------------------------------------------------
def grader_layout(n, ppm=8):
    """Cấu hình bố cục (px, ppm điểm ảnh / mm) cho app.py."""
    s = spec(n)
    k = lambda v: v * ppm
    pos = {q: [(k(x), k(y)) for x, y in v] for q, v in s["pos"].items()}
    ids = {}
    for name in ("sbd", "made"):
        xs, ys = s[name]
        ids[name] = ([k(x) for x in xs], [k(y) for y in ys], 8, 8)
    return {
        "name": f"Phiếu TN-{n} ({n} câu, {'1/2 A4' if n <= 50 else '1 tờ A4'})",
        "size": (round(s["W"] * ppm), round(s["H"] * ppm)),
        "align": "markers",
        "markers": [(k(x), k(y)) for x, y, _ in s["markers"]],
        "marker_wh": ((14, 52), (14, 52)), "marker_tol": 70, "marker_kernel": 61,
        "channel": "gray",
        "n_q": n,
        "pos": pos,
        "bubble": (9, 9), "shift": (5, 5, 5),
        "ring": (20, 20),
        "ids": ids, "ids_transposed": True,        # mỗi hàng = 1 chữ số, các cột = 0..9
        # vị trí ghi kết quả lên phiếu (px) : (x, y, cỡ chữ)
        "txt_sbd": (k(117), k(31.6), 0.9), "txt_made": (k(170), k(31.6), 0.9),
        "txt_right": (k(113.5), k(23.2), 0.9),
        "txt_wrong": (k(148), k(23.2), 1.2),
        "txt_score": (k(170), k(23.2), 1.2),
    }


# ----------------------------------------------------------------------------
# 2. VẼ PDF
# ----------------------------------------------------------------------------
class Pen:
    def __init__(self, c, fonts, page_h_mm, ox=0.0, oy=0.0):
        self.c, self.f, self.ph, self.ox, self.oy = c, fonts, page_h_mm, ox, oy

    def X(self, x):
        return (self.ox + x) * MM

    def Y(self, y):
        return (self.ph - self.oy - y) * MM

    def text(self, x, y, s, size=10, font="sans", anchor="l", scale=82, gray=0.0):
        """(x, y) = giữa chiều cao chữ hoa. Trả về bề rộng chữ (mm)."""
        fn = self.f[font]
        w = pdfmetrics.stringWidth(s, fn, size) * scale / 100
        dx = {"l": 0, "c": -w / 2, "r": -w}[anchor]
        t = self.c.beginText()
        t.setFont(fn, size)
        t.setHorizScale(scale)
        t.setFillGray(gray)
        t.setTextOrigin(self.X(x) + dx, self.Y(y) - 0.35 * size)
        t.textOut(s)
        self.c.drawText(t)
        return w / MM

    def rect(self, x0, y0, x1, y1, lw=0.6, fill=None):
        self.c.setLineWidth(lw)
        if fill is not None:
            self.c.setFillGray(fill)
        self.c.rect(self.X(x0), self.Y(y1), (x1 - x0) * MM, (y1 - y0) * MM,
                    stroke=0 if fill is not None else 1, fill=1 if fill is not None else 0)

    def line(self, x0, y0, x1, y1, lw=0.5):
        self.c.setLineWidth(lw)
        self.c.line(self.X(x0), self.Y(y0), self.X(x1), self.Y(y1))

    def square(self, cx, cy, size):
        self.rect(cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2, fill=0)

    def bubble(self, x, y, label, r, size):
        self.c.setLineWidth(0.5)
        self.c.setStrokeGray(0)
        self.c.circle(self.X(x), self.Y(y), r * MM, stroke=1, fill=0)
        self.text(x, y + 0.1, label, size=size, anchor="c", scale=92, gray=0.35)

    def dots(self, x0, x1, y):
        self.c.saveState()
        self.c.setDash(0.4, 1.9)
        self.c.setLineCap(1)
        self.c.setLineWidth(0.9)
        self.c.line(self.X(x0), self.Y(y + 1.5), self.X(x1), self.Y(y + 1.5))
        self.c.restoreState()

    def field(self, x, y, label, x_end):
        w = self.text(x, y, label, size=10)
        self.dots(x + w + 1, x_end, y)


def draw_guide(pen, s):
    """Khung 'HƯỚNG DẪN TÔ PHIẾU' (phiếu A4 còn chỗ trống phía dưới khung đáp án).

    Bố cục tính theo bề rộng khung (fx0..fx1) nên mẫu nào cũng nằm gọn trong khung:
    các hình ví dụ canh sát lề phải, cách đều nhau; chữ hướng dẫn nằm bên trái và tự
    thu nhỏ nếu dòng dài nhất chạm tới cụm hình ví dụ.
    """
    fx0, fx1 = s["fx0"], s["fx1"]
    y0 = s["frame_bottom"] + 8
    pad = 4.0                       # lề trong của khung
    pen.rect(fx0, y0, fx1, y0 + 36)
    pen.text(fx0 + pad, y0 + 6, "HƯỚNG DẪN TÔ PHIẾU", size=9, font="sansb")

    lines = ("1. Dùng bút chì đen (2B) tô kín, đậm một ô tròn cho mỗi câu.",
             "2. Muốn đổi đáp án: tẩy sạch ô đã tô rồi tô ô khác.",
             "3. Không tô nhiều hơn một ô cho một câu; không tô ngoài số câu của đề.")

    # --- cụm 4 hình ví dụ: canh sát lề phải khung ---------------------------------
    kinds = (("full", "Đúng"), ("tick", "Sai"), ("dot", "Sai"), ("half", "Sai"))
    r_ex, pitch, right_margin = 2.6, 17.0, 10.0
    last_cx = fx1 - right_margin
    first_cx = last_cx - pitch * (len(kinds) - 1)

    # --- chữ hướng dẫn: vừa chỗ bên trái cụm ví dụ ---------------------------------
    size, scale = 8.0, 82
    avail = (first_cx - r_ex - 4.0) - (fx0 + pad)            # bề rộng chữ tối đa (mm)
    widest = max(pdfmetrics.stringWidth(t, pen.f["sans"], size) * scale / 100 / MM for t in lines)
    if widest > avail:
        size *= avail / widest
    for k, t in enumerate(lines):
        pen.text(fx0 + pad, y0 + 13 + 6 * k, t, size=size)

    for i, (kind, lab) in enumerate(kinds):
        cx, cy = first_cx + i * pitch, y0 + 16
        pen.c.setLineWidth(0.5)
        pen.c.setStrokeGray(0)
        pen.c.circle(pen.X(cx), pen.Y(cy), r_ex * MM, stroke=1, fill=0)
        if kind == "full":
            pen.c.setFillGray(0.1)
            pen.c.circle(pen.X(cx), pen.Y(cy), r_ex * MM, stroke=0, fill=1)
        elif kind == "tick":
            pen.line(cx - 2, cy, cx - 0.6, cy + 1.6, 0.8)
            pen.line(cx - 0.6, cy + 1.6, cx + 2.2, cy - 2, 0.8)
        elif kind == "dot":
            pen.c.setFillGray(0.1)
            pen.c.circle(pen.X(cx), pen.Y(cy), 0.7 * MM, stroke=0, fill=1)
        else:
            pen.c.setFillGray(0.1)
            p = pen.c.beginPath()
            p.moveTo(pen.X(cx - r_ex), pen.Y(cy))
            p.arcTo(pen.X(cx - r_ex), pen.Y(cy - r_ex), pen.X(cx + r_ex), pen.Y(cy + r_ex), 180, 180)
            p.close()
            pen.c.drawPath(p, stroke=0, fill=1)
        pen.text(cx, cy + 7, lab, size=7.5, anchor="c")


def draw_sheet(pen, s):
    n, W, H = s["n"], s["W"], s["H"]
    fx0, fx1 = s["fx0"], s["fx1"]

    for x, y, size in s["markers"]:                       # ô vuông đen định vị
        pen.square(x, y, size)

    # ---- hàng tiêu đề -------------------------------------------------------
    pen.text(14, 10.2, f"Mẫu TN-{n}  •  {n} câu", size=6.5, gray=0.4)
    pen.text(14, 16.5, "PHIẾU TRẢ LỜI TRẮC NGHIỆM", size=13, font="sansb")
    pen.text(14, 22.3, "Dùng bút chì đen tô kín MỘT ô tròn cho mỗi câu. "
             "Không gạch xoá, không làm bẩn, rách phiếu.", size=7)
    for (x0, x1, label) in ((112, 142, "Số câu đúng"), (145, 165, "Số câu sai"), (168, 196, "ĐIỂM")):
        pen.rect(x0, 12, x1, 25, lw=0.6)
        pen.text((x0 + x1) / 2, 14.8, label, size=6.5, anchor="c")

    # ---- thông tin thí sinh -----------------------------------------------------
    pen.rect(14, 27.5, 84, 68.5)
    for y, label in ((33.5, "Họ và tên: "), (41.5, "Lớp: "), (49.5, "Môn thi: "),
                     (57.5, "Ngày thi: "), (65.5, "Giám thị ký: ")):
        pen.field(16, y, label, 82)

    # ---- số báo danh / mã đề (mỗi HÀNG là một chữ số, tô 1 ô trong 0..9) ------------
    for key, x0, title, rows in (("sbd", SBD_X0, "Số báo danh", 6), ("made", MADE_X0, "Mã đề thi", 3)):
        xs, ys = s[key]
        bottom = ys[-1] + 3.2
        pen.rect(x0 - 1.5, 27.5, x0 + 10 * ID_PITCH + 1.5, bottom)
        pen.text(x0, ID_Y_TITLE, title, size=8, font="sansb")
        pen.text(x0, ID_Y_NOTE, "(mỗi hàng tô một chữ số)", size=5.5, gray=0.4)
        for d, x in enumerate(xs):
            pen.text(x, ID_Y_DIGITS, str(d), size=6.5, anchor="c", scale=100)
        for y in ys:
            for d, x in enumerate(xs):
                pen.bubble(x, y, str(d), ID_R, 5.5)

    # ---- khung đáp án -----------------------------------------------------------------
    pen.rect(fx0, YA0, fx1, s["frame_bottom"])
    for k in range(1, s["C"]):
        x = fx0 + s["cw"] * k
        pen.line(x, YA0, x, s["frame_bottom"])
    for br in range(1, s["R"]):
        y = YA0 + br * BLOCK_PITCH
        pen.line(fx0, y, fx1, y)
    for a, x, y in s["letters"]:
        pen.text(x, y, a, size=7.5, font="sansb", anchor="c", scale=90)
    for q, x, y in s["labels"]:
        pen.text(x, y, str(q), size=9.5, anchor="c", scale=100)
    for q, row in s["pos"].items():
        for letter, (x, y) in zip("ABCD", row):
            pen.bubble(x, y, letter, ANS_R, 6)

    # ---- hướng dẫn tô (phiếu A4 còn chỗ trống) --------------------------------------------
    free = H - 14 - s["frame_bottom"]
    if free >= 45:
        draw_guide(pen, s)
    elif free >= 8 and H > 200:
        pen.text(fx0, s["frame_bottom"] + 6,
                 "Tô kín, đậm MỘT ô tròn cho mỗi câu. Muốn đổi đáp án: tẩy sạch rồi tô lại.", size=7.5)


def make_pdf_bytes(n, two_up=False, fonts=None):
    """PDF phiếu TN-n. Phiếu 1/2 A4: 1 trang A5 ngang, hoặc two_up=True -> 2 phiếu trên 1 tờ A4."""
    if n not in GRID:
        raise ValueError(f"Không có mẫu {n} câu. Các mẫu có sẵn: {SIZES}")
    fonts = fonts or register_fonts()
    s = spec(n)
    W, H = s["W"], s["H"]
    buf = io.BytesIO()
    if n <= 50 and two_up:
        c = canvas.Canvas(buf, pagesize=(210 * MM, 297 * MM))
        c.setTitle(f"Phiếu trả lời trắc nghiệm TN-{n} (2 phiếu / A4)")
        for k in range(2):
            draw_sheet(Pen(c, fonts, 297, 0, k * H), s)
        c.setStrokeGray(0.6)
        c.setDash(3, 3)
        c.setLineWidth(0.4)
        c.line(0, (297 - H) * MM, 210 * MM, (297 - H) * MM)       # đường cắt
    else:
        c = canvas.Canvas(buf, pagesize=(W * MM, H * MM))
        c.setTitle(f"Phiếu trả lời trắc nghiệm TN-{n}")
        draw_sheet(Pen(c, fonts, H), s)
    c.showPage()
    c.save()
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser(description="Tạo PDF phiếu trả lời trắc nghiệm TN-20 ... TN-120")
    ap.add_argument("--n", type=int, choices=SIZES, help="số câu")
    ap.add_argument("--all", action="store_true", help="tạo cả 8 mẫu")
    ap.add_argument("--two-up", action="store_true", help="phiếu 1/2 A4: in 2 phiếu trên 1 tờ A4")
    ap.add_argument("-o", "--out", help="tên file PDF (khi dùng --n)")
    ap.add_argument("--out-dir", default=".", help="thư mục xuất (khi dùng --all)")
    a = ap.parse_args()
    if a.all:
        os.makedirs(a.out_dir, exist_ok=True)
        for n in SIZES:
            p = os.path.join(a.out_dir, f"phieu_TN-{n}.pdf")
            open(p, "wb").write(make_pdf_bytes(n, a.two_up))
            print("Đã tạo", p)
    elif a.n:
        p = a.out or f"phieu_TN-{a.n}.pdf"
        open(p, "wb").write(make_pdf_bytes(a.n, a.two_up))
        print("Đã tạo", p)
    else:
        ap.error("cần --n <số câu> hoặc --all")


if __name__ == "__main__":
    main()
    
    