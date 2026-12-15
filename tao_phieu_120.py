#!/usr/bin/env python3
"""
Tạo file PDF (khổ A4) của "Phiếu trả lời trắc nghiệm A4-120-BGD" để in.

Cài đặt:   pip install reportlab
Chạy:      python tao_phieu_120.py                       -> phieu_120.pdf
           python tao_phieu_120.py -o phieu.pdf --ma "A4-120-BGD"

Toạ độ được đo từ ảnh mẫu 1821 x 2576 px (= A4, 8.672 px/mm) nên bản in
trùng khít với phiếu mẫu. Chữ tiếng Việt cần font TrueType: chương trình tự tìm
Arial / Times New Roman (Windows, macOS) hoặc Liberation / DejaVu (Linux).
Có thể chỉ định thủ công bằng --sans, --sans-bold, --serif-bold.

Lưu ý khi in: chọn "Kích thước thực" (Actual size / 100%), KHÔNG chọn "Vừa trang",
để các ô vuông đen định vị và ô tròn đúng kích thước.
"""
import argparse
import io
import os

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

PX = 72 / 25.4 / 8.672          # 1 px của ảnh mẫu -> point
PW, PH = A4
FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")


def X(v):
    return v * PX


def Y(v):
    return PH - v * PX


# ----------------------------------------------------------------------------
# FONT
# ----------------------------------------------------------------------------
FONT_CANDIDATES = {
    "sans": ["C:/Windows/Fonts/arial.ttf", "/Library/Fonts/Arial.ttf",
             "/System/Library/Fonts/Supplemental/Arial.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
             "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
             "/usr/share/fonts/liberation/LiberationSans-Regular.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             "/usr/share/fonts/dejavu/DejaVuSans.ttf"],
    "sansb": ["C:/Windows/Fonts/arialbd.ttf", "/Library/Fonts/Arial Bold.ttf",
              "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
              "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"],
    "serifb": ["C:/Windows/Fonts/timesbd.ttf", "/Library/Fonts/Times New Roman Bold.ttf",
               "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf",
               "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
               "/usr/share/fonts/truetype/liberation2/LiberationSerif-Bold.ttf",
               "/usr/share/fonts/liberation/LiberationSerif-Bold.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
               "/usr/share/fonts/dejavu/DejaVuSerif-Bold.ttf"],
}
###############################
def register_fonts(sans=None, sansb=None, serifb=None):
    """Font dùng chung cho mọi phiếu (Noto Sans trong thư mục fonts/). Nhận thêm đường dẫn tuỳ chọn để
    tương thích make_pdf_bytes / dòng lệnh; 'serifb' (chữ đậm trong khung lưu ý) dùng luôn Noto Sans Bold."""
    pdfmetrics.registerFont(TTFont("Sans", sans or os.path.join(FONT_DIR, "NotoSans-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("SansB", sansb or os.path.join(FONT_DIR, "NotoSans-Bold.ttf")))
    return {"sans": "Sans", "sansb": "SansB", "serifb": "SansB"}

###############################

#def register_fonts(sans=None, sansb=None, serifb=None):
#    chosen = {"sans": sans, "sansb": sansb, "serifb": serifb}
#    names = {}
#    for key, path in chosen.items():
#        if not path:
#            path = next((p for p in FONT_CANDIDATES[key] if os.path.exists(p)), None)
#        if not path:
#            try:                                   # DejaVu đi kèm matplotlib (nếu có)
#                import matplotlib
#                d = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
#                path = os.path.join(d, {"sans": "DejaVuSans.ttf", "sansb": "DejaVuSans-Bold.ttf",
#                                        "serifb": "DejaVuSerif-Bold.ttf"}[key])
#            except Exception:
#                path = None
#        if not path or not os.path.exists(path):
#            raise SystemExit(f"Không tìm thấy font cho '{key}'. Hãy dùng --{key.replace('b', '-bold')} <đường dẫn .ttf>")
#        pdfmetrics.registerFont(TTFont("PTN-" + key, path))
#        names[key] = "PTN-" + key
#    return names


# ----------------------------------------------------------------------------
# HÀM VẼ CƠ BẢN (toạ độ tính bằng px của ảnh mẫu, gốc ở góc trên trái)
# ----------------------------------------------------------------------------
NARROW = 82          # chữ trên phiếu gốc là Arial Narrow ~ 82% bề rộng Arial


class Sheet:
    def __init__(self, path, fonts, ma_phieu):
        self.c = canvas.Canvas(path, pagesize=A4)
        self.c.setTitle(f"Phiếu trả lời trắc nghiệm {ma_phieu}")
        self.f = fonts
        self.ma = ma_phieu

    # --- chữ -------------------------------------------------------------
    def text(self, x, y, s, size=10, font="sans", anchor="l", rot=0, scale=NARROW,
             underline=False, gray=0.0):
        """(x, y) = điểm giữa theo chiều cao chữ hoa. Trả về bề rộng chữ (px)."""
        c, fn = self.c, self.f[font]
        w = pdfmetrics.stringWidth(s, fn, size) * scale / 100
        dx = {"l": 0, "c": -w / 2, "r": -w}[anchor]
        c.saveState()
        c.translate(X(x), Y(y))
        c.rotate(rot)
        t = c.beginText()
        t.setFont(fn, size)
        t.setHorizScale(scale)
        t.setFillGray(gray)
        t.setTextOrigin(dx, -0.35 * size)
        t.textOut(s)
        c.drawText(t)
        if underline:
            c.setLineWidth(0.5)
            c.line(dx, -0.35 * size - 1.6, dx + w, -0.35 * size - 1.6)
        c.restoreState()
        return w / PX

    def dots(self, x0, x1, y):
        """Đường chấm chấm ........ (y = giữa dòng chữ)."""
        c = self.c
        c.saveState()
        c.setDash(0.4, 1.9)
        c.setLineCap(1)
        c.setLineWidth(0.9)
        c.line(X(x0), Y(y + 12.5), X(x1), Y(y + 12.5))
        c.restoreState()

    def field(self, x, y, label, x_end):
        w = self.text(x, y, label)
        self.dots(x + w + 4, x_end, y)

    # --- hình ------------------------------------------------------------
    def rect(self, x0, y0, x1, y1, lw=0.7):
        self.c.setLineWidth(lw)
        self.c.rect(X(x0), Y(y1), (x1 - x0) * PX, (y1 - y0) * PX)

    def line(self, x0, y0, x1, y1, lw=0.7):
        self.c.setLineWidth(lw)
        self.c.line(X(x0), Y(y0), X(x1), Y(y1))

    def square(self, cx, cy, size):
        self.c.setFillGray(0)
        self.c.rect(X(cx - size / 2), Y(cy + size / 2), size * PX, size * PX, stroke=0, fill=1)

    def bubble(self, cx, cy, letter=None, r=16.4):
        c = self.c
        c.setLineWidth(0.5)
        c.setStrokeGray(0)
        c.circle(X(cx), Y(cy), r * PX, stroke=1, fill=0)
        if letter:
            self.text(cx, cy + 0.5, letter, size=7, anchor="c", scale=92, gray=0.35)


# ----------------------------------------------------------------------------
# BỐ CỤC PHIẾU
# ----------------------------------------------------------------------------
ANS_COL_X = [[537.7, 585.5, 632.5, 680.5], [822.5, 869.4, 916.7, 963.7],
             [1106.5, 1153.5, 1200.5, 1248.5], [1390.5, 1437.5, 1485.5, 1532.5]]
ANS_LABEL_X = [490.5, 774.5, 1058.5, 1343]            # số câu + ô vuông đen định vị
ANS_Y0, ANS_BLOCK, ANS_ROW = 873.1, 520.7, 47.28      # dòng 1, khoảng cách khối, dòng
SBD_X = [1058.5, 1106.5, 1153.5, 1200.5, 1248.5, 1295.4]
MADE_X = [1437.5, 1485.5, 1532.5]
ID_Y0, ID_ROW = 257.5, 47.33


def build(sh):
    c = sh.c

    # khung ngoài + 4 ô vuông đen lớn ở góc
    sh.rect(59, 85, 1761, 2490)
    for cx, cy in [(145, 172), (1672, 172), (145, 2388), (1672, 2388)]:
        sh.square(cx, cy, 59)

    # tiêu đề
    sh.text(664, 127, "PHIẾU TRẢ LỜI TRẮC NGHIỆM", size=14, font="sansb", anchor="c")
    sh.text(1013, 140, "8. Số báo danh")
    sh.text(1392, 140, "9. Mã đề thi")

    # --- khung giám thị -------------------------------------------------
    sh.rect(234, 169, 484, 771)
    sh.line(234, 470, 484, 470)
    for y0, name in ((202, "Giám thị 1:"), (502, "Giám thị 2:")):
        sh.text(239, y0, name)
        sh.field(239, y0 + 74, "Họ tên: ", 481)
        sh.dots(239, 481, y0 + 150)
        sh.field(239, y0 + 218, "Chữ ký: ", 481)

    # --- khung thông tin thí sinh --------------------------------------
    sh.rect(497, 169, 958, 771)
    for y, label in ((228, "1. Trường: "), (300, "2. Họ tên: "), (445, "3. Ngày sinh: "),
                     (518, "4. Lớp: "), (590, "5. Môn thi: "), (662, "6. Ngày thi: "),
                     (735, "7. Chữ ký: ")):
        sh.field(503, y, label, 955)
    sh.dots(503, 955, 377)

    # --- số báo danh ------------------------------------------------------
    sh.rect(971, 169, 1338, 771)
    sh.rect(1046, 183, 1312, 224)
    for i in range(1, 6):
        x = 1046 + i * (1312 - 1046) / 6
        sh.line(x, 183, x, 224)
    sh.square(1011, 210, 29)
    sh.square(1011, 731, 29)
    for d in range(10):
        y = ID_Y0 + d * ID_ROW
        sh.text(1014, y, str(d), anchor="c", scale=100)
        for x in SBD_X:
            sh.bubble(x, y)

    # --- mã đề thi ---------------------------------------------------------
    sh.rect(1350, 169, 1580, 771)
    sh.rect(1424, 183, 1549, 224)
    for i in range(1, 3):
        x = 1424 + i * (1549 - 1424) / 3
        sh.line(x, 183, x, 224)
    sh.square(1390, 210, 29)
    sh.square(1390, 731, 29)
    for d in range(10):
        y = ID_Y0 + d * ID_ROW
        sh.text(1394, y, str(d), anchor="c", scale=100)
        for x in MADE_X:
            sh.bubble(x, y)

    # --- khung hướng dẫn (nét đứt, bo góc) ----------------------------------
    c.saveState()
    c.setLineWidth(0.7)
    c.setDash(3.9, 2.6)
    c.roundRect(X(234), Y(2433), (418 - 234) * PX, (2433 - 787) * PX, 30 * PX)
    c.restoreState()

    sz = 8.6
    w = sh.text(266, 2351, "Thí sinh lưu ý :", size=10, font="serifb", rot=90, scale=100, underline=True)
    sh.text(266, 2351 - w - 10, "- Giữ cho phiếu phẳng, không bôi bẩn, làm rách. "
            "Phải ghi đầy đủ thông tin các mục", size=sz, rot=90)
    sh.text(306, 2147, "- Dùng bút chì đen tô kín ô tròn tương ứng trong mục Số báo danh, "
            "Mã đề thi trước khi làm.", size=sz, rot=90)
    w = sh.text(348, 2351, "Phần trả lời trắc nghiệm:", size=10, font="serifb", rot=90, scale=100, underline=True)
    sh.text(348, 2351 - w - 10, "- Số thứ tự trả lời dưới đây tương ứng với thứ tự câu trắc nghiệm "
            "trong đề thi", size=sz, rot=90)
    sh.text(388, 2079, "- Đối với mỗi câu trắc nghiệm, thí sinh chọn và tô đậm, tô kín một ô tròn "
            "tương ứng với phương án trả lời đúng", size=sz, rot=90)

    # --- khung đáp án -----------------------------------------------------------
    sh.rect(430, 785, 1580, 2430)
    for x in (727.5, 1011.5, 1296):
        sh.line(x, 785, x, 2430)
    for lx in ANS_LABEL_X:
        for y in (825, 1347, 1867.5, 2388):
            sh.square(lx, y, 29)
    for col in range(4):
        for b in range(3):
            for r in range(10):
                q = col * 30 + b * 10 + r + 1
                y = ANS_Y0 + b * ANS_BLOCK + r * ANS_ROW
                sh.text(ANS_LABEL_X[col], y, str(q), anchor="c", scale=100)
                for x, letter in zip(ANS_COL_X[col], "ABCD"):
                    sh.bubble(x, y, letter)

    # --- nhãn mã phiếu (hình bình hành, xoay dọc) ------------------------------
    c.saveState()
    c.setLineWidth(0.7)
    p = c.beginPath()
    p.moveTo(X(1651), Y(1647))
    p.lineTo(X(1701), Y(1673))
    p.lineTo(X(1701), Y(1929))
    p.lineTo(X(1651), Y(1903))
    p.close()
    c.drawPath(p, stroke=1, fill=0)
    c.restoreState()
    sh.text(1676, 1790, f"Phiếu: {sh.ma}", size=10, anchor="c", rot=90)

    c.showPage()
    c.save()


def make_pdf_bytes(ma="A4-120-BGD", sans=None, sansb=None, serifb=None):
    """Tạo PDF trong bộ nhớ (dùng cho app Streamlit) và trả về bytes."""
    fonts = register_fonts(sans, sansb, serifb)
    buf = io.BytesIO()
    build(Sheet(buf, fonts, ma))
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser(description="Tạo PDF phiếu trả lời trắc nghiệm 120 câu (A4)")
    ap.add_argument("-o", "--out", default="phieu_120.pdf")
    ap.add_argument("--ma", default="A4-120-BGD", help="mã phiếu in ở mép phải")
    ap.add_argument("--sans", help="font Arial (.ttf)")
    ap.add_argument("--sans-bold", help="font Arial Bold (.ttf)")
    ap.add_argument("--serif-bold", help="font Times New Roman Bold (.ttf)")
    a = ap.parse_args()
    fonts = register_fonts(a.sans, a.sans_bold, a.serif_bold)
    build(Sheet(a.out, fonts, a.ma))
    print("Đã tạo", a.out)


if __name__ == "__main__":
    main()
    