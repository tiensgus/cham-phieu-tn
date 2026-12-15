#!/usr/bin/env python3
"""
Phiếu trả lời trắc nghiệm TLTN (Trung tâm Khảo thí và Đảm bảo chất lượng - ĐH Văn Hiến),
BM08.TTKT&ĐBCL, 50 câu, mỗi đáp án là một ô vuông nhỏ: học sinh ĐÁNH DẤU X vào đáp án chọn,
Ⓧ để bỏ đáp án đã chọn, tô đen ● để chọn lại đáp án đã bỏ.

Mô-đun này làm 2 việc từ cùng một bộ toạ độ (đo trực tiếp từ file PDF mẫu của bạn):
  1. make_pdf_bytes()   -> vẽ lại phiếu thành PDF A4 để in
  2. grader_layout()    -> toạ độ các ô để app.py chấm điểm

Dùng riêng:   python phieu_vanhien.py -o phieu_TLTN_VanHien.pdf
Cần:          pip install reportlab
"""
import argparse
import base64
import io
import os

from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

PW, PH = 595.44, 841.68            # khổ A4 (pt); mọi toạ độ dưới đây tính theo pt, gốc ở góc trên trái
S = 203.2 / 72                     # pt -> px khi chấm (8 px/mm)

# ---- ô đáp án -------------------------------------------------------------------------
BLOCK_X0 = [[74.52, 93.4, 112.3, 131.2], [169.0, 187.9, 206.8, 225.6], [263.3, 282.1, 301.0, 319.8],
            [357.6, 376.4, 395.3, 414.6], [452.9, 471.7, 490.6, 509.4]]
ROW_TOP0, ROW_PITCH = 551.76, 19.85
BOX_W, BOX_H = 15.0, 16.5

# ---- ô vuông / thanh đen định vị (toạ độ tâm phần mực) ---------------------------------------
SQUARES = [(42.0, 38.8), (554.0, 38.8), (42.0, 327.2), (554.0, 327.2), (42.0, 789.3), (554.0, 789.3)]
SQ_SIZE = 12.8
DASH_TOP = [(x, 545.8) for x in (63.4, 157.9, 252.3, 346.5, 441.9)]
DASH_BOT = [(x, 763.6) for x in (157.9, 252.3, 346.5, 441.9, 536.1)]
DASHES = DASH_TOP + DASH_BOT
CUT_Y = 300.0                      # nếu đã cắt bỏ phần trên (dòng kéo cắt ở y ~ 289 pt)

# ---- khung bảng (x0, y0, x1, y1) ----------------------------------------------------------------
HLINES = [(52.32, 54.1, 546.1), (143.66, 54.1, 546.1), (199.34, 54.1, 546.1), (268.85, 54.1, 546.1),
          (340.73, 54.1, 546.1), (410.23, 54.1, 546.1), (421.63, 54.1, 224.2), (492.91, 54.1, 546.1),
          (531.67, 54.1, 546.1), (769.92, 54.1, 546.1)]
VLINES = [(54.12, 52.6, 268.6), (54.12, 341.0, 492.7), (54.12, 531.9, 769.7),
          (129.74, 421.9, 492.7),
          (224.21, 52.6, 143.4), (224.21, 199.6, 268.6), (224.21, 341.0, 492.7),
          (356.23, 199.6, 268.6), (356.23, 341.0, 410.0),
          (451.54, 52.6, 143.4), (451.54, 199.6, 268.6), (451.54, 341.0, 410.0),
          (545.88, 52.6, 268.6), (545.88, 341.0, 492.7), (545.88, 531.9, 769.7)]

DOTS_1 = "   Họ và tên SV: .................................................................................. Ngày sinh: ..............................."
DOTS_2 = "   MSSV: ................................. Ngành: .......................................................... Lớp: ............................"
CUTLINE = "- " * 65 + "-"
# (x, baseline, cỡ, font, chữ)   font: R = Times thường, B = Times đậm
TEXTS = [
    (81.1, 120.9, 10, "B", "TRUNG TÂM KHẢO THÍ"), (70.9, 132.4, 10, "B", "VÀ ĐẢM BẢO CHẤT LƯỢNG"),
    (292.1, 63.6, 12, "B", "PHIẾU TRẢ LỜI"), (260.2, 77.4, 12, "B", "THI KẾT THÚC HỌC PHẦN"),
    (261.2, 90.1, 11, "R", "(Áp dụng cho bài thi Trắc nghiệm)"),
    (224.4, 102.7, 11, "R", "   Học kỳ: .............  Năm học: .........................."),
    (224.4, 115.5, 11, "R", "   Tên học phần: ..............................................."),
    (224.4, 128.1, 11, "R", "   Ngày thi: ......................................................."),
    (224.4, 140.8, 11, "R", "   Phòng thi: ......................................................"),
    (479.6, 77.2, 12, "R", "Ký hiệu"), (454.7, 89.2, 10, "R", "BM08.TTKT&ĐBCL"), (479.4, 102.5, 12, "R", "(TLTN)"),
    (54.4, 168.5, 12, "R", DOTS_1), (54.4, 196.1, 12, "R", DOTS_2),
    (100.8, 210.4, 12, "R", "Cán bộ coi thi 1"), (88.6, 224.2, 12, "R", "(Ký và ghi rõ họ tên)"),
    (251.8, 210.4, 12, "R", "Cán bộ coi thi 2"), (239.6, 224.2, 12, "R", "(Ký và ghi rõ họ tên)"),
    (388.6, 210.4, 12, "R", "Mã đề"), (476.6, 210.4, 12, "R", "Số phách"),
    (77.2, 295.4, 12, "B", CUTLINE),
    (100.8, 351.8, 12, "R", "Cán bộ coi thi 1"), (88.6, 365.6, 12, "R", "(Ký và ghi rõ họ tên)"),
    (251.8, 351.8, 12, "R", "Cán bộ coi thi 2"), (239.6, 365.6, 12, "R", "(Ký và ghi rõ họ tên)"),
    (388.6, 351.8, 12, "R", "Mã đề"), (476.6, 351.8, 12, "R", "Số phách"),
    (92.4, 421.4, 12, "R", "ĐIỂM KẾT LUẬN"), (336.9, 421.4, 12, "R", "H"), (345.6, 421.4, 12, "B", "ướng dẫn trả lời:"),
    (224.4, 442.0, 12, "R", "   - Đánh dấu"), (302.7, 442.0, 12, "R", "  vào phương án được cho là đúng nhất"),
    (224.4, 464.0, 12, "R", "   - Đánh dấu"), (307.4, 464.0, 12, "R", " khi muốn bỏ phương án đã chọn"),
    (224.4, 488.0, 12, "R", "   - Tô đen"), (309.3, 488.0, 12, "R", "khi muốn chọn lại phương án đã bỏ"),
    (85.6, 432.7, 12, "R", "Số"), (166.7, 432.7, 12, "R", "Chữ"), (273.8, 522.5, 12, "B", "BÀI LÀM"),
]
LETTER_X = [[78.1, 97.5, 115.9, 134.9], [172.7, 191.9, 210.4, 229.2], [266.9, 286.2, 304.8, 323.6],
            [361.3, 380.5, 399.3, 418.8], [456.7, 475.9, 494.4, 513.2]]
NUM_X = [61.0, 152.5, 246.9, 341.2, 436.5]

LOGO_B64 = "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"

FONT_FILES = {
    "R": ["C:/Windows/Fonts/times.ttf", "/Library/Fonts/Times New Roman.ttf",
          "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
          "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
          "/usr/share/fonts/truetype/liberation2/LiberationSerif-Regular.ttf",
          "/usr/share/fonts/liberation/LiberationSerif-Regular.ttf",
          "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/dejavu/DejaVuSerif.ttf"],
    "B": ["C:/Windows/Fonts/timesbd.ttf", "/Library/Fonts/Times New Roman Bold.ttf",
          "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf",
          "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
          "/usr/share/fonts/truetype/liberation2/LiberationSerif-Bold.ttf",
          "/usr/share/fonts/liberation/LiberationSerif-Bold.ttf",
          "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSerif-Bold.ttf"],
}


def _register(times=None, times_bold=None):
    names = {}
    for key, given in (("R", times), ("B", times_bold)):
        path = given or next((p for p in FONT_FILES[key] if os.path.exists(p)), None)
        if not path:
            try:
                import matplotlib
                d = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
                path = os.path.join(d, "DejaVuSerif.ttf" if key == "R" else "DejaVuSerif-Bold.ttf")
            except Exception:
                path = None
        if not path or not os.path.exists(path):
            raise SystemExit("Không tìm thấy font Times New Roman / Liberation Serif. "
                             "Hãy chỉ định bằng --times và --times-bold.")
        pdfmetrics.registerFont(TTFont("VH-" + key, path))
        names[key] = "VH-" + key
    return names


# ----------------------------------------------------------------------------
# 1. VẼ PDF
# ----------------------------------------------------------------------------
def box_rects():
    """[(q, [(x0, top) của A,B,C,D])] cho 50 câu."""
    out = []
    for b in range(5):
        for r in range(10):
            out.append((b * 10 + r + 1, [(x0, ROW_TOP0 + r * ROW_PITCH) for x0 in BLOCK_X0[b]]))
    return out


def make_pdf_bytes(times=None, times_bold=None, with_logo=True):
    f = _register(times, times_bold)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PW, PH))
    c.setTitle("Phiếu trả lời trắc nghiệm TLTN - BM08.TTKT&ĐBCL")
    Y = lambda y: PH - y

    # khung bảng
    c.setStrokeGray(0)
    c.setLineWidth(0.5)
    for y, x0, x1 in HLINES:
        c.line(x0, Y(y), x1, Y(y))
    for x, y0, y1 in VLINES:
        c.line(x, Y(y0), x, Y(y1))

    # ô vuông + thanh đen định vị
    c.setFillGray(0)
    for cx, cy in SQUARES:
        c.rect(cx - SQ_SIZE / 2, Y(cy) - SQ_SIZE / 2, SQ_SIZE, SQ_SIZE, stroke=0, fill=1)
    for cx, cy in DASHES:
        h = 2.8 if cy < 600 else 3.2
        c.rect(cx - 5.15, Y(cy) - h / 2, 10.3, h, stroke=0, fill=1)

    # chữ
    for x, base, size, fk, s in TEXTS:
        c.setFont(f[fk], size)
        c.setFillGray(0)
        c.drawString(x, Y(base), s)
    c.setFont("ZapfDingbats", 16)                         # ✂
    c.drawString(54.1, Y(295.4), "\x22")
    if with_logo:
        c.drawImage(ImageReader(io.BytesIO(base64.b64decode(LOGO_B64))), 119.4, Y(100.1), 39.5, 36.0)

    # ký hiệu trong phần hướng dẫn: x  /  Ⓧ  /  ●
    c.setLineWidth(1.3)
    c.line(296.6, Y(442.0 - 1.2), 302.0, Y(442.0 - 6.6))
    c.line(296.6, Y(442.0 - 6.6), 302.0, Y(442.0 - 1.2))
    c.setLineWidth(0.7)
    c.circle(298.6, Y(460.2), 5.4, stroke=1, fill=0)
    c.setLineWidth(0.9)
    c.line(296.2, Y(457.8), 301.0, Y(462.6))
    c.line(296.2, Y(462.6), 301.0, Y(457.8))
    c.circle(297.6, Y(484.2), 4.4, stroke=0, fill=1)

    # tiêu đề cột A B C D, số câu
    c.setFont(f["B"], 12)
    for b in range(5):
        for letter, x in zip("ABCD", LETTER_X[b]):
            c.drawString(x, Y(542.9), letter)
    c.setFont(f["B"], 11)
    for b in range(5):
        for r in range(10):
            q = b * 10 + r + 1
            c.drawString(58.2 if q == 10 else NUM_X[b], Y(565.1 + r * 19.86), str(q))

    # 200 ô đáp án: viền xám + chữ Ⓧ mờ (gợi ý) bên trong
    for q, boxes in box_rects():
        for x0, top in boxes:
            c.setStrokeGray(0.498)
            c.setLineWidth(0.96)
            c.rect(x0, Y(top + BOX_H), BOX_W, BOX_H, stroke=1, fill=0)
            cx, cy = x0 + BOX_W / 2, Y(top + BOX_H / 2)
            c.setStrokeGray(0.949)
            c.setLineWidth(0.7)
            c.circle(cx, cy, 5.2, stroke=1, fill=0)
            c.line(cx - 2.6, cy - 2.6, cx + 2.6, cy + 2.6)
            c.line(cx - 2.6, cy + 2.6, cx + 2.6, cy - 2.6)
    c.showPage()
    c.save()
    return buf.getvalue()


# ----------------------------------------------------------------------------
# 2. TOẠ ĐỘ CHO APP CHẤM ĐIỂM
# ----------------------------------------------------------------------------
def grader_layout(cut=False):
    """cut=False: ảnh cả tờ A4;  cut=True: ảnh chỉ còn phần dưới (đã cắt theo dòng kéo)."""
    y0 = CUT_Y if cut else 0.0
    k = lambda x, y: (x * S, (y - y0) * S)
    pos = {}
    for q, boxes in box_rects():
        pos[q] = [k(x0 + BOX_W / 2, top + BOX_H / 2) for x0, top in boxes]
    marks = [m for m in SQUARES + DASHES if m[1] > y0]
    return {
        "name": "Phiếu TLTN Văn Hiến (50 câu, đánh dấu X) - " + ("đã cắt phần trên" if cut else "cả tờ A4"),
        "size": (round(PW * S), round((PH - y0) * S)),
        "align": "markers",
        "markers": [k(x, y) for x, y in marks],
        "marker_wh": ((20, 60), (5, 50)), "marker_tol": 70, "marker_kernel": 61,
        "channel": "gray",
        "mark": "x",                                # kiểu đánh dấu: X / Ⓧ / tô đen
        "n_q": 50,
        "pos": pos,
        "box": (BOX_W * S, BOX_H * S),
        "ring": (27, 29),
        "ids": {},                                   # phiếu không có ô tô số báo danh / mã đề
        "txt_score": (*k(64, 481), 2.0),            # ô "Số" (ĐIỂM)
        "txt_right": (*k(140, 470), 1.3),           # ô "Chữ": số câu đúng / tổng
    }


def main():
    ap = argparse.ArgumentParser(description="Tạo PDF phiếu TLTN Văn Hiến (50 câu)")
    ap.add_argument("-o", "--out", default="phieu_TLTN_VanHien.pdf")
    ap.add_argument("--times", help="font Times New Roman (.ttf)")
    ap.add_argument("--times-bold", help="font Times New Roman Bold (.ttf)")
    ap.add_argument("--no-logo", action="store_true")
    a = ap.parse_args()
    open(a.out, "wb").write(make_pdf_bytes(a.times, a.times_bold, not a.no_logo))
    print("Đã tạo", a.out)


if __name__ == "__main__":
    main()
    