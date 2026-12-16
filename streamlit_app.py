"""
Chấm Phiếu Trả Lời Trắc Nghiệm - hỗ trợ nhiều mẫu phiếu (cấu hình theo LAYOUTS)

Chạy:
    pip install streamlit opencv-python-headless numpy pandas pillow
    streamlit run app.py

Muốn thêm mẫu phiếu mới: viết 1 hàm tạo toạ độ ô (như layout_a5_50 / layout_120)
rồi thêm vào dict LAYOUTS. Dùng mục "Kiểm tra căn chỉnh" trong app để chỉnh toạ độ.

Bản này: tự nhận diện mẫu phiếu bgd 2026 (dựa vào các ô vuông đen định vị), tự xoay ảnh về đúng chiều,
tự tìm / làm phẳng / cắt tờ phiếu trong ảnh chụp, và hỗ trợ phiếu TLTN 3 phần (mẫu "bgd":
Phần I nhiều lựa chọn, Phần II Đúng/Sai, Phần III trả lời số) với thang điểm chỉnh được.

Có thêm phiếu TLTN Văn Hiến (50 câu, đánh dấu X / Ⓧ / tô đen) - cả tờ A4 hoặc đã cắt phần trên.
Muốn tạo PDF phiếu Văn Hiến cần reportlab (pip install reportlab). Font dùng chung với các phiếu khác
(register_fonts trong tao_phieu_120.py); nếu thiếu thì dùng Times New Roman / Liberation Serif.
"""
import base64
import hashlib
import io
import os
import re
import zipfile
from decimal import Decimal, InvalidOperation

import cv2
import numpy as np
import pandas as pd
import streamlit as st
from PIL import Image, ImageOps

try:                                   # các file này để cùng thư mục với app.py
    import tao_phieu_120 as phieu_pdf  # phiếu A4-120-BGD (mẫu cũ)
except ImportError:
    phieu_pdf = None
try:
    import phieu_tn                    # họ phiếu TN-20 ... TN-120
except ImportError:
    phieu_tn = None
try:
    import phieu_bgd                   # phiếu TLTN 3 phần 2026 (I: A-D, II: Đúng/Sai, III: trả lời số), đen trắng
except ImportError:
    phieu_bgd = None

LETTERS = "ABCD"
AUTO = "auto"                          # giá trị "tự nhận diện" trong ô chọn mẫu / xoay
MIN_MARKER_RATIO = 0.6                 # tỉ lệ ô định vị tối thiểu phải khớp để tin kết quả


# ----------------------------------------------------------------------------
# 1. KHAI BÁO CÁC MẪU PHIẾU
#    Mỗi mẫu = kích thước ảnh chuẩn + toạ độ (x, y) tâm từng ô tròn.
# ----------------------------------------------------------------------------
def layout_a5_50():
    """Phiếu A5-50: 50 câu, mã đề 3 số, SBD 6 số, có ô vuông đen định vị."""
    pos = {}
    blocks = [([299, 389, 477, 562], 637, 39.56, 1, 17),
              ([905, 990, 1076, 1161], 637, 39.6, 18, 34),
              ([1510, 1597, 1685, 1773], 636, 39.7, 35, 50)]
    for xs, y0, step, q0, q1 in blocks:
        for q in range(q0, q1 + 1):
            pos[q] = [(x, y0 + (q - q0) * step) for x in xs]
    ys = [164 + i * 39.7 for i in range(10)]
    return {
        "name": "Phiếu A5-50 (50 câu, ô vuông đen định vị)",
        "size": (2026, 1325),
        "align": "markers",
        "markers": [(211, 126), (819, 127), (216, 600), (821, 600), (1423, 598)],
        "channel": "gray",
        "n_q": 50,
        "pos": pos,
        "bubble": (14, 8), "shift": (6, 4, 3),          # rx, ry ; dịch tối đa x, y ; bước
        "ring": (24, 14),                                # bán kính nét khoanh kết quả
        "ids": {"made": ([297, 385, 471], ys, 20, 8),
                "sbd": ([905, 992, 1078, 1165, 1252, 1339], ys, 20, 8)},
        "txt_made": (50, 125, 1.1), "txt_sbd": (640, 125, 1.1),
        "txt_sum": (1430, 125, 0.95), "txt_score": (1540, 285, 2.2),
    }


def layout_120():
    """Phiếu 120 câu: 4 cột x 6 khối x 5 câu, không có ô vuông định vị."""
    pos = {}
    cols_x = [[111, 152, 194, 236], [347, 389, 431, 473],
              [584, 626, 668, 710], [821, 863, 905, 947]]
    for c, xs in enumerate(cols_x):
        for i in range(30):
            q = c * 30 + i + 1
            y = 515 + (i // 5) * 153.6 + (i % 5) * 25.8
            pos[q] = [(x, y) for x in xs]
    ys = [162 + i * 29.5 for i in range(10)]
    return {
        "name": "Phiếu 120 câu (khung hồng)",
        "size": (1000, 1441),
        "align": "paper",                                # tìm cạnh tờ giấy
        "markers": [],
        "channel": "red",                                # mực hồng sáng trên kênh đỏ,
        "n_q": 120,                                      # bút đen/xanh thì tối
        "pos": pos,
        "bubble": (6, 6), "shift": (3, 3, 3),
        "ring": (13, 13),
        "ids": {"made": ([931, 952, 973], ys, 6, 6),
                "sbd": ([773, 794, 814, 835, 855, 875], ys, 6, 6)},
        "txt_made": (925, 108, 0.6), "txt_sbd": (765, 108, 0.6),
        "txt_sum": (60, 28, 0.8), "txt_score": None,
    }


def layout_40():
    """Phiếu 40 câu (4 khối x 10 câu), 4 ô vuông đen ở góc, không có ô tô mã đề / SBD."""
    pos = {}
    cols_x = [[181.5, 206.5, 231.5, 256.5], [307.5, 332.5, 357.5, 382.5],
              [432.5, 457.5, 484.5, 508.7], [559.5, 585.5, 610.5, 635.5]]
    for c, xs in enumerate(cols_x):
        for i in range(10):
            pos[c * 10 + i + 1] = [(x, 189.5 + i * 26.44) for x in xs]
    return {
        "name": "Phiếu 40 câu (4 ô vuông đen ở góc, bút chì)",
        "size": (789, 554),
        "align": "markers",
        "markers": [(54, 40), (735.5, 40), (54, 497), (735.5, 497)],
        "marker_wh": ((10, 30), (10, 30)), "marker_tol": 60,
        "channel": "gray",
        "n_q": 40,
        "pos": pos,
        "bubble": (6, 6), "shift": (3, 3, 3),
        "ring": (14, 14),
        "ids": {},                                       # phiếu không có ô tô mã đề / SBD
        "txt_wrong": (585, 108, 0.8),                    # ô "SỐ CÂU SAI"
        "txt_score": (662, 108, 0.9),                    # ô "ĐIỂM"
        "txt_sum": (80, 490, 0.6),
    }


def layout_a4_120():
    """Phiếu A4-120-BGD: 120 câu (4 cột x 3 khối x 10 câu), mã đề 3 số, SBD 6 số,
    có nhiều ô vuông đen định vị. Toạ độ khớp với file tao_phieu_120.py."""
    ans_x = [[537.7, 585.5, 632.5, 680.5], [822.5, 869.4, 916.7, 963.7],
             [1106.5, 1153.5, 1200.5, 1248.5], [1390.5, 1437.5, 1485.5, 1532.5]]
    label_x = [490.5, 774.5, 1058.5, 1343]
    pos = {}
    for col in range(4):
        for b in range(3):
            for r in range(10):
                q = col * 30 + b * 10 + r + 1
                y = 873.1 + b * 520.7 + r * 47.28
                pos[q] = [(x, y) for x in ans_x[col]]
    ys = [257.5 + i * 47.33 for i in range(10)]
    markers = [(145, 172), (1672, 172), (145, 2388), (1672, 2388)]
    markers += [(x, y) for x in label_x for y in (825, 1347, 1867.5, 2388)]
    return {
        "name": "Phiếu A4-120-BGD (120 câu, dùng chung cho đề 20-120 câu)",
        "size": (1821, 2576),
        "align": "markers",
        "markers": markers,
        "marker_wh": ((20, 75), (20, 75)), "marker_tol": 70, "marker_kernel": 91,
        "channel": "gray",
        "n_q": 120,
        "pos": pos,
        "bubble": (9, 9), "shift": (6, 6, 3),
        "ring": (22, 22),
        "ids": {"made": ([1437.5, 1485.5, 1532.5], ys, 9, 9),
                "sbd": ([1058.5, 1106.5, 1153.5, 1200.5, 1248.5, 1295.4], ys, 9, 9)},
        "txt_made": (1528, 142, 1.0), "txt_sbd": (1190, 142, 1.0),
        "txt_score": (200, 140, 1.6),
        "txt_sum": (440, 2462, 0.9),
    }


# ---- Phiếu TLTN 3 phần (Phần I: 40 câu A-D; Phần II: 8 câu Đúng/Sai; Phần III: 6 câu trả lời số) ----
# Toạ độ đo trên ảnh mẫu 576x788 (mỗi khối là một lưới: gốc, vectơ cột u, vectơ hàng v, đã tính độ
# nghiêng nhẹ của bản scan), nhân _BGD_S để ra khung chuẩn 1728x2364.
_BGD_S = 3.0
_BGD_P1 = [
    ((68.0, 291.12), (22.3, -0.12), (-0.04, 13.51)),
    ((194.51, 290.37), (22.51, -0.13), (-0.04, 13.52)),
    ((321.06, 289.76), (22.26, -0.11), (-0.04, 13.52)),
    ((447.46, 288.95), (22.47, -0.13), (-0.03, 13.53)),
]    # 4 khối: 4 cột (A-D) x 10 hàng
_BGD_P2 = [
    ((67.17, 480.94), (22.38, -0.06), (-0.07, 13.41)),
    ((111.67, 480.7), (22.5, -0.12), (-0.07, 13.45)),
    ((193.17, 480.38), (23.0, -0.06), (-0.07, 13.41)),
    ((238.63, 480.18), (22.56, -0.19), (-0.09, 13.46)),
    ((319.87, 479.69), (22.25, -0.12), (0.0, 13.38)),
    ((364.88, 479.52), (22.06, -0.06), (-0.09, 13.36)),
    ((446.24, 479.32), (22.5, -0.12), (-0.07, 13.33)),
    ((491.19, 478.96), (22.94, -0.06), (-0.09, 13.36)),
]    # 8 câu: 2 cột (Đúng, Sai) x 4 hàng (ý a-d)
_BGD_P3 = [
    ((63.53, 612.67), (13.42, -0.08), (-0.05, 15.1)),
    ((144.16, 612.3), (13.51, -0.05), (-0.05, 15.08)),
    ((225.31, 611.93), (13.5, -0.09), (-0.06, 15.07)),
    ((305.93, 611.41), (13.33, -0.13), (-0.05, 15.05)),
    ((386.15, 610.84), (13.56, -0.02), (-0.06, 15.04)),
    ((467.39, 610.67), (13.47, -0.08), (-0.07, 15.02)),
]    # 6 câu: 4 cột x 10 hàng (chữ số 0-9); hàng -1: dấu phẩy, hàng -2: dấu trừ


def _bgd_pt(o, u, v, c, r):
    return ((o[0] + c * u[0] + r * v[0]) * _BGD_S, (o[1] + c * u[1] + r * v[1]) * _BGD_S)


def layout_bgd():
    S = _BGD_S
    pos = {}
    for b, (o, u, v) in enumerate(_BGD_P1):
        for r in range(10):
            pos[b * 10 + r + 1] = [_bgd_pt(o, u, v, c, r) for c in range(4)]
    part2 = {}
    for i, (o, u, v) in enumerate(_BGD_P2):
        part2[i + 1] = {l: [_bgd_pt(o, u, v, c, r) for c in range(2)] for r, l in enumerate("abcd")}
    part3 = {}
    for i, (o, u, v) in enumerate(_BGD_P3):
        part3[i + 1] = {"digits": [[_bgd_pt(o, u, v, c, r) for r in range(10)] for c in range(4)],
                        "minus": _bgd_pt(o, u, v, 0, -2),                       # chỉ ở cột 1
                        "comma": [_bgd_pt(o, u, v, c, -1) for c in (1, 2)]}      # chỉ ở cột 2 và 3
    ys = [(85.9 + 15.8 * r) * S for r in range(10)]
    sbd_x = [(398.9 + 10.95 * c) * S for c in range(8)]
    made_x = [(496.6 + 11.0 * c) * S for c in range(4)]
    markers = [(24.8, 12.0), (552.0, 8.2), (25.5, 257.5), (552.3, 254.1), (25.4, 432.1),
               (551.5, 429.5), (23.5, 543.5), (550.9, 540.9), (22.5, 774.1), (549.7, 770.5)]
    return {
        "name": "Phiếu TLTN 3 phần (I: 40 câu A-D • II: 8 câu Đúng/Sai • III: 6 câu trả lời số)",
        "kind": "bgd",
        "size": (round(576 * S), round(788 * S)),
        "align": "markers",
        "markers": [(x * S, y * S) for x, y in markers],
        "marker_wh": ((20, 48), (20, 48)), "marker_tol": 110, "marker_kernel": 61,
        "channel": "gray",
        "n_q": 40, "n_q2": 8, "n_q3": 6,
        "pos": pos, "part2": part2, "part3": part3,
        "bubble": (9, 9), "shift": (4, 4, 2),
        "ring": (15, 15),
        "ids": {"sbd": (sbd_x, ys, 9, 9), "made": (made_x, ys, 9, 9)},
        "id_min": 0.65,                       # chữ số in sẵn trong ô làm ô trống đạt tới ~0,43 -> cần ngưỡng cao hơn
        # vị trí ghi kết quả lên phiếu (px, chữ không dấu vì font OpenCV)
        "txt_score": (225 * S, 118 * S, 1.3),                  # dòng "2. Điểm thi"
        "txt_l1": (34 * S, 36 * S, 0.7), "txt_l2": (34 * S, 48 * S, 0.7),
        "box_sbd": [(x - 11, 66 * S) for x in sbd_x], "box_made": [(x - 11, 66 * S) for x in made_x],
    }


# ---- Phiếu TLTN Văn Hiến (50 câu, mỗi đáp án là một ô vuông: ĐÁNH DẤU X = chọn, Ⓧ = bỏ chọn, tô đen ● = chọn lại) ----
# Toạ độ đo trực tiếp từ file PDF mẫu (pt, gốc ở góc trên trái, khổ A4); VH_S đổi pt -> px khi chấm (8 px/mm).
# Từ cùng một bộ toạ độ: vh_make_pdf_bytes() vẽ phiếu PDF để in, layout_vanhien() cho toạ độ để chấm.
VH_PW, VH_PH = 595.44, 841.68            # khổ A4 (pt); mọi toạ độ dưới đây tính theo pt, gốc ở góc trên trái
VH_S = 203.2 / 72                     # pt -> px khi chấm (8 px/mm)

# ---- ô đáp án -------------------------------------------------------------------------
VH_BLOCK_X0 = [[74.52, 93.4, 112.3, 131.2], [169.0, 187.9, 206.8, 225.6], [263.3, 282.1, 301.0, 319.8],
            [357.6, 376.4, 395.3, 414.6], [452.9, 471.7, 490.6, 509.4]]
VH_ROW_TOP0, VH_ROW_PITCH = 551.76, 19.85
VH_BOX_W, VH_BOX_H = 15.0, 16.5

# ---- ô vuông / thanh đen định vị (toạ độ tâm phần mực) ---------------------------------------
VH_SQUARES = [(42.0, 38.8), (554.0, 38.8), (42.0, 327.2), (554.0, 327.2), (42.0, 789.3), (554.0, 789.3)]
VH_SQ_SIZE = 12.8
VH_DASH_TOP = [(x, 545.8) for x in (63.4, 157.9, 252.3, 346.5, 441.9)]
VH_DASH_BOT = [(x, 763.6) for x in (157.9, 252.3, 346.5, 441.9, 536.1)]
VH_DASHES = VH_DASH_TOP + VH_DASH_BOT
VH_CUT_Y = 300.0                      # nếu đã cắt bỏ phần trên (dòng kéo cắt ở y ~ 289 pt)

# ---- khung bảng (x0, y0, x1, y1) ----------------------------------------------------------------
VH_HLINES = [(52.32, 54.1, 546.1), (143.66, 54.1, 546.1), (199.34, 54.1, 546.1), (268.85, 54.1, 546.1),
          (340.73, 54.1, 546.1), (410.23, 54.1, 546.1), (421.63, 54.1, 224.2), (492.91, 54.1, 546.1),
          (531.67, 54.1, 546.1), (769.92, 54.1, 546.1)]
VH_VLINES = [(54.12, 52.6, 268.6), (54.12, 341.0, 492.7), (54.12, 531.9, 769.7),
          (129.74, 421.9, 492.7),
          (224.21, 52.6, 143.4), (224.21, 199.6, 268.6), (224.21, 341.0, 492.7),
          (356.23, 199.6, 268.6), (356.23, 341.0, 410.0),
          (451.54, 52.6, 143.4), (451.54, 199.6, 268.6), (451.54, 341.0, 410.0),
          (545.88, 52.6, 268.6), (545.88, 341.0, 492.7), (545.88, 531.9, 769.7)]

VH_DOTS_1 = "   Họ và tên SV: .................................................................................. Ngày sinh: ..............................."
VH_DOTS_2 = "   MSSV: ................................. Ngành: .......................................................... Lớp: ............................"
VH_CUTLINE = "- " * 65 + "-"
# (x, baseline, cỡ, font, chữ)   font: R = Times thường, B = Times đậm
VH_TEXTS = [
    (81.1, 120.9, 10, "B", "TRUNG TÂM KHẢO THÍ"), (70.9, 132.4, 10, "B", "VÀ ĐẢM BẢO CHẤT LƯỢNG"),
    (292.1, 63.6, 12, "B", "PHIẾU TRẢ LỜI"), (260.2, 77.4, 12, "B", "THI KẾT THÚC HỌC PHẦN"),
    (261.2, 90.1, 11, "R", "(Áp dụng cho bài thi Trắc nghiệm)"),
    (224.4, 102.7, 11, "R", "   Học kỳ: .............  Năm học: .........................."),
    (224.4, 115.5, 11, "R", "   Tên học phần: ..............................................."),
    (224.4, 128.1, 11, "R", "   Ngày thi: ......................................................."),
    (224.4, 140.8, 11, "R", "   Phòng thi: ......................................................"),
    (479.6, 77.2, 12, "R", "Ký hiệu"), (454.7, 89.2, 10, "R", "BM08.TTKT&ĐBCL"), (479.4, 102.5, 12, "R", "(TLTN)"),
    (54.4, 168.5, 12, "R", VH_DOTS_1), (54.4, 196.1, 12, "R", VH_DOTS_2),
    (100.8, 210.4, 12, "R", "Cán bộ coi thi 1"), (88.6, 224.2, 12, "R", "(Ký và ghi rõ họ tên)"),
    (251.8, 210.4, 12, "R", "Cán bộ coi thi 2"), (239.6, 224.2, 12, "R", "(Ký và ghi rõ họ tên)"),
    (388.6, 210.4, 12, "R", "Mã đề"), (476.6, 210.4, 12, "R", "Số phách"),
    (77.2, 295.4, 12, "B", VH_CUTLINE),
    (100.8, 351.8, 12, "R", "Cán bộ coi thi 1"), (88.6, 365.6, 12, "R", "(Ký và ghi rõ họ tên)"),
    (251.8, 351.8, 12, "R", "Cán bộ coi thi 2"), (239.6, 365.6, 12, "R", "(Ký và ghi rõ họ tên)"),
    (388.6, 351.8, 12, "R", "Mã đề"), (476.6, 351.8, 12, "R", "Số phách"),
    (92.4, 421.4, 12, "R", "ĐIỂM KẾT LUẬN"), (336.9, 421.4, 12, "R", "H"), (345.6, 421.4, 12, "B", "ướng dẫn trả lời:"),
    (224.4, 442.0, 12, "R", "   - Đánh dấu"), (302.7, 442.0, 12, "R", "  vào phương án được cho là đúng nhất"),
    (224.4, 464.0, 12, "R", "   - Đánh dấu"), (307.4, 464.0, 12, "R", " khi muốn bỏ phương án đã chọn"),
    (224.4, 488.0, 12, "R", "   - Tô đen"), (309.3, 488.0, 12, "R", "khi muốn chọn lại phương án đã bỏ"),
    (85.6, 432.7, 12, "R", "Số"), (166.7, 432.7, 12, "R", "Chữ"), (273.8, 522.5, 12, "B", "BÀI LÀM"),
]
VH_LETTER_X = [[78.1, 97.5, 115.9, 134.9], [172.7, 191.9, 210.4, 229.2], [266.9, 286.2, 304.8, 323.6],
            [361.3, 380.5, 399.3, 418.8], [456.7, 475.9, 494.4, 513.2]]
VH_NUM_X = [61.0, 152.5, 246.9, 341.2, 436.5]

VH_LOGO_B64 = "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAA0JCgsKCA0LCwsPDg0QFCEVFBISFCgdHhghMCoyMS8qLi00O0tANDhHOS0uQllCR05QVFVUMz9dY1xSYktTVFH/2wBDAQ4PDxQRFCcVFSdRNi42UVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVH/wAARCAAvADQDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD04kAZPAFctrPi6K2Yw2SiV8ZBA3FhjOQOy4/iPsQrKc0zxlrDwxmygwxPysCMhmwDg9tqqQxB67lzkbhXHXDLbLGiK8+oSP5qTq5LBiVIYcBjuwSAcEbs89T0UqSesjOUuiL13rOtyxfajcPCApIyS3mDIwCv3Dwc5Cjge4y57m5juJorPWrNnwQrwQRxbzl+N2BjhByMjLqM85qDTtHfVLWa8vri4T7uwR27txkjgAYIA4AXp7VYbw5YP5SrcXqkDDn7BL85yeeRxwQPwpyr0ovl7eVxKEnr+pYsfFGoWjPl/tNvEQjMm9xkgtyJMPn5TzkAYPBrs9I1i21SIGMhZMZ25yGHcqe45HUAjIyBmvMrm2l0bUpV+zvNaq/O9GAdA44JIAPYdCMnI7VPFdmyniv7aWdoXYedKqYCyYzkZAG8ZPyDjGRkhjVOEai5oiUnF2Z6vRVXTbxb6ySYFd33X2HK5HcHuD1B7gg96K5WrGx51qc4udekLTRIoj8wNOxAYO3mDoMk7GAwMEhcZ7Hn57lpbxrhN0ZLbkG7lAPugEY6DAGMdK1/Esc1jqxeJpIcgxjaSMBCUUZH+wEP/AhWUlheuqslncMrDIIiYgj8q9KCVrnLJ6nWeHLnVpbDUGnedpDEDbNKOpw2CN3B7Vb0ya/OqknzBY/NtD+Zu287d2/vn05/DFc9O0tt4btUkiKulxkpIv8AvcEVjy3Ly8lY1PfYgHof8/XHSvMjhvbObVlq1t20Ol1OTl+8s6lc6pJiK/kududypLkD64NS6PJGYp7eaMvG5UsVIRkHILByQONwGDwcnpipddtru51WWWK2mkXCjKIWHQelZpS8siGZJ7cuCASGTcO4/lXfRanSi0rXVzCfuza7G5b6pq8FjbLpk5VDH+8LKMswYqP/ABwIPwopbXR9YudPtTp0YKrHiUFgMMSWH/jjIfxoo9zrYNTpvGWi/a4GuYwB/E7cfIwGAx9FIwGPbCHgKay/D99utxYXIMd3b/IUfgkDpx7Dj8K7+ub1fwpBd7ZLbCMn3F3FdnPG1gDgexBA6Lt5NYU6tlyyKqU+bYje1iu4mSeMSIOcFNw/+tVKy0DTrWYyRx75CcpuBbbz0H889azLh9Y0SVIZdRQ5z5cNyp3v75TcPzapbvWdXijDywxWQIw08shcfUBcnr9a316Mw5GtDclIiDGQ7VUZJbjA9a5eWN/EWrI8SM1nEfLQZwZW6kD0z3PZRk+h0bLw9qOrqk15dmeA4IIOyJh6gD5j7gqnswrr9M0m102MeUgMgXbvxjAznCjsM/n1JJ5qJVVHbc0hSd7sm0+0FlaLCCGblmYDAJPXA7DsB2AA7UVZorjbudJ//9k="

VH_FONT_FILES = {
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


def _vh_register(times=None, times_bold=None):
    """Đăng ký font Times New Roman (hoặc Liberation Serif / DejaVu Serif) cho reportlab.
    Thứ tự tìm: đường dẫn chỉ định -> cạnh app (thư mục fonts/ hoặc cùng thư mục) -> font hệ thống."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    here = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
    local = {"R": ["times.ttf", "Times New Roman.ttf", "LiberationSerif-Regular.ttf", "DejaVuSerif.ttf"],
             "B": ["timesbd.ttf", "Times New Roman Bold.ttf", "LiberationSerif-Bold.ttf", "DejaVuSerif-Bold.ttf"]}
    names = {}
    for key, given in (("R", times), ("B", times_bold)):
        cands = ([given] if given else []) + [os.path.join(d, n) for n in local[key] for d in (here, os.path.join(here, "fonts"))] \
            + VH_FONT_FILES[key]
        path = next((p for p in cands if p and os.path.exists(p)), None)
        if not path:
            try:                                    # cách cuối: font DejaVu đi kèm matplotlib
                import matplotlib
                d = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
                p = os.path.join(d, "DejaVuSerif.ttf" if key == "R" else "DejaVuSerif-Bold.ttf")
                path = p if os.path.exists(p) else None
            except Exception:
                path = None
        if not path:
            raise RuntimeError("Không tìm thấy font Times New Roman / Liberation Serif. Hãy chép times.ttf và "
                               "timesbd.ttf vào thư mục fonts/ cạnh app (hoặc cài gói fonts-liberation).")
        if "VH-" + key not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("VH-" + key, path))
        names[key] = "VH-" + key
    return names



def _vh_fonts(times=None, times_bold=None):
    """Chọn bộ font cho PDF: ưu tiên font chung của các phiếu khác (register_fonts của tao_phieu_120: 'sans'/'sansb'),
    để phiếu Văn Hiến cùng kiểu chữ với phiếu TN / TLTN 2026. Không có thì dùng Times New Roman / Liberation Serif.
    Trả về (font, hệ số co chữ theo chiều ngang %): font sans rộng hơn Times nên co ~88% cho vừa bố cục gốc."""
    reg = getattr(phieu_pdf, "register_fonts", None)
    if reg and not (times or times_bold):
        try:
            fs = reg()
            return {"R": fs["sans"], "B": fs["sansb"]}, 88
        except (Exception, SystemExit):
            pass
    return _vh_register(times, times_bold), 100


_VH_COLS = [(54.12, 224.21), (224.21, 356.23), (356.23, 451.54), (451.54, 545.88)]
_VH_CENTER_COL = {"TRUNG TÂM KHẢO THÍ", "VÀ ĐẢM BẢO CHẤT LƯỢNG", "Cán bộ coi thi 1", "Cán bộ coi thi 2",
                  "(Ký và ghi rõ họ tên)", "Mã đề", "Số phách", "Ký hiệu", "BM08.TTKT&ĐBCL", "(TLTN)",
                  "ĐIỂM KẾT LUẬN"}
_VH_CENTER_FIX = {"PHIẾU TRẢ LỜI": (224.21, 451.54), "THI KẾT THÚC HỌC PHẦN": (224.21, 451.54),
                  "(Áp dụng cho bài thi Trắc nghiệm)": (224.21, 451.54), "Số": (54.12, 129.74),
                  "Chữ": (129.74, 224.21), "BÀI LÀM": (54.12, 545.88)}


def _vh_draw_texts(c, f, scale, Y):
    """Vẽ chữ của phiếu. Chữ căn giữa theo ô (như bản gốc), chữ căn trái tự co lại nếu rộng hơn chỗ trống
    (tới nét dọc kế tiếp, hoặc tới chữ đứng sau cùng dòng) để đổi font không bị đè lên khung / ký hiệu."""
    from reportlab.pdfbase import pdfmetrics
    for i, (x, base, size, fk, s) in enumerate(VH_TEXTS):
        fn = f[fk]
        key = s.strip()
        centre = None
        if key in _VH_CENTER_FIX:
            a, b = _VH_CENTER_FIX[key]
            centre = (a + b) / 2
        elif key in _VH_CENTER_COL:
            a, b = next(col for col in _VH_COLS if col[0] <= x < col[1])
            centre = (a + b) / 2
        w0 = pdfmetrics.stringWidth(key if centre else s.lstrip(" "), fn, size) * scale / 100
        if centre is not None:                          # căn giữa, không rộng hơn chữ gốc quá 5%
            cap = 2 * (centre - x) * 1.05
            k = min(1.0, cap / w0) if w0 else 1.0
            c.saveState()
            t = c.beginText()
            t.setFont(fn, size)
            t.setHorizScale(scale * k)
            t.setTextOrigin(centre - w0 * k / 2, Y(base))
            t.textOut(key)
            c.drawText(t)
            c.restoreState()
            continue
        lead = len(s) - len(s.lstrip(" "))              # khoảng trắng đầu dòng (bản gốc dùng để thụt lề)
        x0, txt = x + lead * 0.25 * size, s.lstrip(" ")
        if txt.startswith("- -"):                       # dòng kéo cắt: ép về đúng bề dài gốc (~459 pt)
            natural = pdfmetrics.stringWidth(txt, fn, size)
            k, cap = 1.0, None
            t_scale = 458.7 / natural * 100
        else:
            vx = [v for v, y0, y1 in VH_VLINES if y0 - 1 <= base <= y1 + 1 and v > x0 + 5]
            cap = (min(vx) - 4 if vx else VH_PW - 20) - x0
            nxt = next((nx for nx, nb, *_ in VH_TEXTS[i + 1:i + 2] if abs(nb - base) < 0.5 and nx > x0), None)
            if nxt is not None:                          # còn chữ khác cùng dòng (hoặc ký hiệu X / Ⓧ / ●)
                cap = min(cap, nxt - (7 if base in (442.0, 464.0, 488.0) else 1) - x0)
            w = pdfmetrics.stringWidth(txt, fn, size) * scale / 100
            t_scale = scale * min(1.0, cap / w) if w else scale
        c.saveState()
        t = c.beginText()
        t.setFont(fn, size)
        t.setHorizScale(t_scale)
        t.setTextOrigin(x0, Y(base))
        t.textOut(txt)
        c.drawText(t)
        c.restoreState()


def _vh_box_rects():
    """[(q, [(x0, top) của A,B,C,D])] cho 50 câu."""
    out = []
    for b in range(5):
        for r in range(10):
            out.append((b * 10 + r + 1, [(x0, VH_ROW_TOP0 + r * VH_ROW_PITCH) for x0 in VH_BLOCK_X0[b]]))
    return out


def vh_make_pdf_bytes(times=None, times_bold=None, with_logo=True):
    """PDF A4 phiếu TLTN Văn Hiến (50 câu, đánh dấu X), vẽ từ cùng bộ toạ độ dùng để chấm."""
    from reportlab.lib.utils import ImageReader          # nhập muộn: thiếu reportlab thì app vẫn chấm bình thường
    from reportlab.pdfgen import canvas
    f, fscale = _vh_fonts(times, times_bold)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(VH_PW, VH_PH))
    c.setTitle("Phiếu trả lời trắc nghiệm TLTN - BM08.TTKT&ĐBCL")
    Y = lambda y: VH_PH - y

    # khung bảng
    c.setStrokeGray(0)
    c.setLineWidth(0.5)
    for y, x0, x1 in VH_HLINES:
        c.line(x0, Y(y), x1, Y(y))
    for x, y0, y1 in VH_VLINES:
        c.line(x, Y(y0), x, Y(y1))

    # ô vuông + thanh đen định vị
    c.setFillGray(0)
    for cx, cy in VH_SQUARES:
        c.rect(cx - VH_SQ_SIZE / 2, Y(cy) - VH_SQ_SIZE / 2, VH_SQ_SIZE, VH_SQ_SIZE, stroke=0, fill=1)
    for cx, cy in VH_DASHES:
        h = 2.8 if cy < 600 else 3.2
        c.rect(cx - 5.15, Y(cy) - h / 2, 10.3, h, stroke=0, fill=1)

    # chữ
    c.setFillGray(0)
    _vh_draw_texts(c, f, fscale, Y)
    c.setFont("ZapfDingbats", 16)                         # ✂
    c.drawString(54.1, Y(295.4), "\x22")
    if with_logo:
        c.drawImage(ImageReader(io.BytesIO(base64.b64decode(VH_LOGO_B64))), 119.4, Y(100.1), 39.5, 36.0)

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
        for letter, x in zip("ABCD", VH_BLOCK_X0[b]):                # căn giữa chữ A-D theo tâm ô
            c.drawCentredString(x + VH_BOX_W / 2, Y(542.9), letter)
    c.setFont(f["B"], 11)
    for b in range(5):
        for r in range(10):
            q = b * 10 + r + 1
            c.drawString(58.2 if q == 10 else VH_NUM_X[b], Y(565.1 + r * 19.86), str(q))

    # 200 ô đáp án: viền xám + chữ Ⓧ mờ (gợi ý) bên trong
    for q, boxes in _vh_box_rects():
        for x0, top in boxes:
            c.setStrokeGray(0.498)
            c.setLineWidth(0.96)
            c.rect(x0, Y(top + VH_BOX_H), VH_BOX_W, VH_BOX_H, stroke=1, fill=0)
            cx, cy = x0 + VH_BOX_W / 2, Y(top + VH_BOX_H / 2)
            c.setStrokeGray(0.949)
            c.setLineWidth(0.7)
            c.circle(cx, cy, 5.2, stroke=1, fill=0)
            c.line(cx - 2.6, cy - 2.6, cx + 2.6, cy + 2.6)
            c.line(cx - 2.6, cy + 2.6, cx + 2.6, cy - 2.6)
    c.showPage()
    c.save()
    return buf.getvalue()




def layout_vanhien(cut=False):
    """cut=False: ảnh cả tờ A4;  cut=True: ảnh chỉ còn phần dưới (đã cắt theo dòng kéo)."""
    y0 = VH_CUT_Y if cut else 0.0
    k = lambda x, y: (x * VH_S, (y - y0) * VH_S)
    pos = {}
    for q, boxes in _vh_box_rects():
        pos[q] = [k(x0 + VH_BOX_W / 2, top + VH_BOX_H / 2) for x0, top in boxes]
    marks = [m for m in VH_SQUARES + VH_DASHES if m[1] > y0]
    return {
        "name": "Phiếu TLTN Văn Hiến (50 câu, đánh dấu X) - " + ("đã cắt phần trên" if cut else "cả tờ A4"),
        "size": (round(VH_PW * VH_S), round((VH_PH - y0) * VH_S)),
        "align": "markers",
        "markers": [k(x, y) for x, y in marks],
        "marker_wh": ((20, 60), (5, 50)), "marker_tol": 70, "marker_kernel": 61,
        "channel": "gray",
        "mark": "x",                                # kiểu đánh dấu: X / Ⓧ / tô đen
        "n_q": 50,
        "pos": pos,
        "box": (VH_BOX_W * VH_S, VH_BOX_H * VH_S),
        "ring": (27, 29),
        "ids": {},                                   # phiếu không có ô tô số báo danh / mã đề
        "txt_score": (*k(64, 481), 2.0),            # ô "Số" (ĐIỂM)
        "txt_right": (*k(140, 470), 1.3),           # ô "Chữ": số câu đúng / tổng
    }


LAYOUTS = {}
if phieu_tn:
    for _n in phieu_tn.SIZES:
        LAYOUTS[f"tn{_n}"] = phieu_tn.grader_layout(_n)
LAYOUTS.update({"a4_120": layout_a4_120(), "a5_50": layout_a5_50(),
                "p120": layout_120(), "p40": layout_40(), "bgd": layout_bgd()})
if phieu_bgd:
    LAYOUTS["bgd26"] = phieu_bgd.grader_layout()
LAYOUTS["vh50"] = layout_vanhien(cut=False)       # phiếu Văn Hiến cả tờ A4
LAYOUTS["vh50c"] = layout_vanhien(cut=True)       # phiếu Văn Hiến đã cắt bỏ phần trên (theo dòng kéo cắt)


# ----------------------------------------------------------------------------
# 2. XỬ LÝ ẢNH
# ----------------------------------------------------------------------------
_ROT = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def rotate(img, deg):
    return cv2.rotate(img, _ROT[deg]) if deg in _ROT else img


def load_image(data, rotation=0):
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    arr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    return rotate(arr, rotation)


def to_gray(img, L):
    return img[:, :, 2].copy() if L["channel"] == "red" else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def normalize_gray(gray, k=35):
    """Loại bóng đổ / ánh sáng không đều (k phải lớn hơn nét/khối đen cần giữ lại)."""
    bg = cv2.dilate(gray, np.ones((k, k), np.uint8))
    bg = cv2.GaussianBlur(bg, (0, 0), 20)
    return np.clip(gray.astype(np.float32) / np.maximum(bg, 1) * 255, 0, 255).astype(np.uint8)


def _align_once(resized, L, tol):
    """Một lượt căn chỉnh: tìm ô định vị trong ảnh (đã đưa về khổ mẫu) và nắn bằng homography.
    tol = khoảng cách tối đa (px) từ ô tìm thấy tới vị trí lý tưởng. Trả về (ảnh đã nắn, số ô khớp)."""
    W, H = L["size"]
    norm = normalize_gray(cv2.GaussianBlur(to_gray(resized, L), (3, 3), 0), L.get("marker_kernel", 35))
    n, _, stats, cents = cv2.connectedComponentsWithStats((norm < 90).astype(np.uint8), connectivity=8)
    (wlo, whi), (hlo, hhi) = L.get("marker_wh", ((35, 80), (12, 45)))
    cands = [cents[i] for i in range(1, n)
             if wlo <= stats[i][2] <= whi and hlo <= stats[i][3] <= hhi
             and stats[i][4] / float(stats[i][2] * stats[i][3]) > 0.8]
    src, dst = [], []
    for mx, my in L["markers"]:
        best, bd = None, tol
        for c in cands:
            d = np.hypot(c[0] - mx, c[1] - my)
            if d < bd:
                best, bd = c, d
        if best is not None:
            src.append(best)
            dst.append((mx, my))
    if len(src) >= 4:
        M, mask = cv2.findHomography(np.float32(src), np.float32(dst), cv2.RANSAC, 6.0)
        if M is not None:
            inliers = int(mask.sum()) if mask is not None else len(src)
            return cv2.warpPerspective(resized, M, (W, H), borderValue=(255, 255, 255)), inliers
    return resized, 0


def _align_markers(img, L):
    """Nắn phiếu theo các ô vuông đen định vị. Trả về (ảnh đã nắn, số ô định vị khớp).

    Lượt 1 dùng dung sai thường (marker_tol). Nếu khớp chưa đủ tin cậy - hay gặp khi tờ giấy bị cong,
    chụp xéo hoặc in co lệch tỉ lệ làm các ô lệch xa vị trí lý tưởng - thì khớp thô với dung sai gấp đôi,
    nắn lại, rồi khớp tinh lần nữa với dung sai thường."""
    W, H = L["size"]
    resized = cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA)
    tol = L.get("marker_tol", 80)
    out, n = _align_once(resized, L, tol)
    if n < max(4, MIN_MARKER_RATIO * len(L["markers"])):
        rough, n1 = _align_once(resized, L, tol * 2)
        if n1 >= 4:
            fine, n2 = _align_once(rough, L, tol)
            if n2 > n:
                return fine, n2
    return out, n


def _order_pts(p):
    p = p.reshape(4, 2).astype(np.float32)
    s, d = p.sum(1), np.diff(p, axis=1).ravel()
    return np.float32([p[np.argmin(s)], p[np.argmin(d)], p[np.argmax(s)], p[np.argmax(d)]])


def _align_paper(img, L):
    """Tìm tờ giấy (tứ giác lớn nhất) rồi nắn thẳng. Nếu không thấy thì chỉ resize."""
    W, H = L["size"]
    h, w = img.shape[:2]
    scale = 800.0 / max(h, w)
    small = cv2.resize(img, None, fx=scale, fy=scale)
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (7, 7), 0)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    bw = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    cnts, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:3]:
        if cv2.contourArea(c) < 0.3 * small.shape[0] * small.shape[1]:
            break
        ap = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(ap) == 4:
            src = _order_pts(ap) / scale
            dst = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
            M = cv2.getPerspectiveTransform(src, dst)
            return cv2.warpPerspective(img, M, (W, H)), 4
    return cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA), 0


def align_sheet(img, L):
    return _align_markers(img, L) if L["align"] == "markers" else _align_paper(img, L)


# ---- Tự tìm, làm phẳng và cắt tờ phiếu trong ảnh chụp (iPhone, có nền xung quanh) ----
def _order_quad(p):
    """Sắp 4 đỉnh: trái-trên, phải-trên, phải-dưới, trái-dưới (theo chiều kim đồng hồ),
    đúng cả khi tờ giấy bị xoay nghiêng nhiều."""
    p = np.asarray(p, np.float32).reshape(4, 2)
    c = p.mean(0)
    p = p[np.argsort(np.arctan2(p[:, 1] - c[1], p[:, 0] - c[0]))]
    return np.roll(p, -int(np.argmin(p.sum(1))), axis=0)


def _quad_sides(q):
    wd = (np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2
    ht = (np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2
    return wd, ht


def _quad_ok(q, shape):
    """Tứ giác có giống một tờ giấy A4/A5 không: đủ lớn, gần lồi, các góc ~90°, tỉ lệ cạnh ~1,41
    (nới xuống ~1,03 cho phiếu cắt bỏ một phần, vd. phiếu Văn Hiến cắt phách có tỉ lệ ~1,10)."""
    h, w = shape[:2]
    if not (0.12 * w * h <= cv2.contourArea(q.reshape(-1, 1, 2)) <= 0.985 * w * h):
        return False
    for i in range(4):
        v1, v2 = q[i - 1] - q[i], q[(i + 1) % 4] - q[i]
        cosang = float(v1 @ v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-9)
        if not 50 <= np.degrees(np.arccos(np.clip(cosang, -1, 1))) <= 130:
            return False
    wd, ht = _quad_sides(q)
    return 1.03 <= max(wd, ht) / max(min(wd, ht), 1e-6) <= 1.8


def paper_quads(img, max_n=3):
    """Tìm các ứng viên tờ giấy trong ảnh. Trả về danh sách tứ giác (4x2, toạ độ ảnh gốc).

    Ba cách: (1) tách vùng sáng bằng ngưỡng Otsu (giấy trắng trên nền tối);
    (2) dùng đường biên (nền sáng gần màu giấy); (3) tách theo độ bão hòa màu (giấy trắng ít màu,
    nền có màu như thảm xanh / bàn gỗ thì nhiều màu - cách này cứu các ảnh mà nền cũng khá sáng). Mỗi cách lấy vài vùng lớn nhất,
    bao lồi rồi xấp xỉ thành tứ giác."""
    h, w = img.shape[:2]
    sc = min(1.0, 1000.0 / max(h, w))
    small = cv2.resize(img, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA) if sc < 1 else img
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (7, 7), 0)
    close = np.ones((15, 15), np.uint8)
    _, m1 = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    m2 = cv2.dilate(cv2.Canny(gray, 20, 60), np.ones((5, 5), np.uint8))
    sat = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[:, :, 1], (7, 7), 0)
    _, m3 = cv2.threshold(sat, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    m3 = cv2.bitwise_and(m3, (gray > 90).astype(np.uint8) * 255)          # giấy: ít màu và đủ sáng
    m3 = cv2.morphologyEx(m3, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))   # bỏ nhiễu nhỏ
    masks = [cv2.morphologyEx(m, cv2.MORPH_CLOSE, close) for m in (m1, m2, m3)]
    min_area = 0.12 * small.shape[0] * small.shape[1]
    quads = []
    for m in masks:
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:3]:
            if cv2.contourArea(c) < min_area:
                break
            hull = cv2.convexHull(c)
            peri, q = cv2.arcLength(hull, True), None
            for eps in (0.01, 0.02, 0.03, 0.045, 0.06):
                ap = cv2.approxPolyDP(hull, eps * peri, True)
                if len(ap) == 4:
                    q = ap.reshape(4, 2)
                    break
            if q is None:
                q = cv2.boxPoints(cv2.minAreaRect(hull))
            q = _order_quad(q) / sc
            if _quad_ok(q, img.shape) and not any(np.abs(q - o).max() < 0.02 * max(h, w) for o in quads):
                quads.append(q)
    return quads[:max_n]


def warp_paper(img, q, L):
    """Cắt tờ giấy theo tứ giác q và nắn thẳng về khổ của mẫu L (hoặc khổ xoay ngang/dọc
    nếu tờ giấy đang nằm xoay 90° trong ảnh; việc xoay lại do fit_sheet lo)."""
    W, H = L["size"]
    wd, ht = _quad_sides(q)
    tw, th = (W, H) if (wd >= ht) == (W >= H) else (H, W)
    f = min(1.0, 1.5 * max(tw, th) / max(wd, ht))        # thu nhỏ trước để khỏi răng cưa
    if f < 1.0:
        img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        q = q * f
    dst = np.float32([[0, 0], [tw, 0], [tw, th], [0, th]])
    M = cv2.getPerspectiveTransform(np.float32(q), dst)
    return cv2.warpPerspective(img, M, (tw, th), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _looks_like_photo(img, quads):
    """Tờ giấy chỉ chiếm phần nhỏ của khung ảnh -> ảnh chụp có nền; nên cắt trước khi căn chỉnh."""
    return bool(quads) and cv2.contourArea(quads[0].reshape(-1, 1, 2)) < 0.7 * img.shape[0] * img.shape[1]


def _fit_rot(img, L, rotation=AUTO):
    """Căn phiếu theo mẫu L và tự chọn góc xoay đúng.

    Ảnh có cùng hướng (dọc/ngang) với mẫu -> thử 0° và 180°;
    khác hướng -> thử 90° và 270°. Chọn góc cho nhiều ô định vị khớp nhất.
    Trả về (ảnh đã nắn, số ô định vị khớp, góc xoay đã dùng)."""
    if rotation != AUTO:
        out, n = align_sheet(rotate(img, rotation), L)
        return out, n, rotation
    W, H = L["size"]
    h, w = img.shape[:2]
    same_orient = (w >= h) == (W >= H)
    best = None
    for r in ((0, 180) if same_orient else (90, 270)):
        out, n = align_sheet(rotate(img, r), L)
        if best is None or n > best[1]:
            best = (out, n, r)
    return best


def marker_ok(n_mk, L):
    """Số ô định vị khớp có đủ tin cậy không."""
    if L["align"] == "markers":
        return n_mk >= max(4, MIN_MARKER_RATIO * len(L["markers"]))
    return n_mk >= 4


def fit_sheet(img, L, rotation=AUTO, prefer_crop=None):
    """Đưa ảnh về đúng khung chuẩn của mẫu L: (tự tìm và cắt tờ giấy nếu cần) + xoay + nắn.

    prefer_crop: None = tự đoán (ảnh có nền xung quanh thì cắt tờ giấy trước);
    True / False = thử có / không cắt trước (dùng kết quả của phiếu đáp án cho nhanh).
    Phương án thử trước mà chưa đủ ô định vị khớp thì thử tiếp phương án còn lại.
    Trả về (ảnh đã nắn, số ô định vị khớp, góc xoay, đã cắt tờ giấy hay chưa)."""
    if L["align"] != "markers":
        out, n, r = _fit_rot(img, L, rotation)
        return out, n, r, False
    cache = []

    def quads():
        if not cache:
            cache.append(paper_quads(img))
        return cache[0]

    if prefer_crop is None:
        prefer_crop = _looks_like_photo(img, quads())

    def raw():
        yield False, img

    def crops():
        for q in quads():
            yield True, warp_paper(img, q, L)

    best = None
    for gen in ((crops, raw) if prefer_crop else (raw, crops)):
        for cropped, cand in gen():
            out, n, r = _fit_rot(cand, L, rotation)
            if best is None or n > best[1]:
                best = (out, n, r, cropped)
            if marker_ok(best[1], L):
                return best
    return best


def detect_layout(img, rotation=AUTO):
    """Thử mọi mẫu có ô định vị, chọn mẫu khớp được nhiều ô định vị nhất (trong các mẫu có
    ít nhất 60% ô khớp). Trả về (id mẫu, ảnh đã nắn, số ô khớp, góc xoay, điểm 0..1,
    đã cắt tờ giấy) hoặc None.

    Chống nhận nhầm: phiếu nào cũng có 4 ô vuông ở góc, nên mẫu chỉ có 4 ô định vị (vd. phiếu 40
    câu) rất dễ 'khớp' khi mẫu thật bị lệch nhẹ. Nếu mẫu được chọn chỉ khớp 4 ô mà có mẫu khác
    khớp từ 5 ô trở lên thì coi là chưa đủ tin cậy."""
    quads = paper_quads(img)
    variants = [(False, lambda L: img)] + [(True, lambda L, q=q: warp_paper(img, q, L)) for q in quads]
    if _looks_like_photo(img, quads):
        variants = variants[1:] + variants[:1]            # ảnh có nền: thử cắt tờ giấy trước
    for cropped, get in variants:
        results = []
        for lid, L in LAYOUTS.items():
            if L["align"] != "markers":
                continue
            out, n, r = _fit_rot(get(L), L, rotation)
            results.append((lid, out, n, r, n / len(L["markers"]), cropped))
        valid = [x for x in results if marker_ok(x[2], LAYOUTS[x[0]])]
        if not valid:
            continue
        best = max(valid, key=lambda x: (x[2], x[4]))
        if best[2] <= 4 and any(x[2] >= 5 for x in results):
            continue                                       # bằng chứng yếu và có mẫu khác khớp nhiều hơn
        return best
    return None


@st.cache_data(show_spinner="Đang nhận diện mẫu phiếu...")
def detect_cached(data, rotation):
    """Bản có nhớ kết quả của detect_layout (nhận diện mất vài giây, không cần chạy lại
    mỗi khi chỉnh thanh trượt). Chỉ lưu (id mẫu, góc xoay, đã cắt tờ giấy)."""
    found = detect_layout(load_image(data), rotation)
    return None if found is None else (found[0], found[3], found[5])


_MASKS = {}


def fill_ratio(dark, cx, cy, rx, ry, shift):
    """Tỉ lệ điểm tối trong ô; thử dịch vài pixel để chịu sai lệch nhỏ."""
    if (rx, ry) not in _MASKS:
        m = np.zeros((2 * ry + 1, 2 * rx + 1), np.uint8)
        cv2.ellipse(m, (rx, ry), (rx, ry), 0, 0, 360, 1, -1)
        _MASKS[(rx, ry)] = m.astype(bool)
    m = _MASKS[(rx, ry)]
    sx, sy, st_ = shift
    best = 0.0
    for dx in range(-sx, sx + 1, st_):
        for dy in range(-sy, sy + 1, st_):
            x0, y0 = int(round(cx + dx)) - rx, int(round(cy + dy)) - ry
            x1, y1 = x0 + 2 * rx + 1, y0 + 2 * ry + 1
            if x0 < 0 or y0 < 0 or x1 > dark.shape[1] or y1 > dark.shape[0]:
                continue
            best = max(best, float(dark[y0:y1, x0:x1][m].mean()))
    return best


_XM = {}


def _x_masks(iw, ih):
    """Mặt nạ trong ô: đường chéo (nét X) và vành tròn ngoài đường chéo (nét khoanh Ⓧ)."""
    if (iw, ih) not in _XM:
        yy, xx = np.mgrid[0:ih, 0:iw]
        u, v = (xx + 0.5) / iw, (yy + 0.5) / ih
        diag = (np.abs(v - u) < 0.16) | (np.abs(v - (1 - u)) < 0.16)
        r = np.hypot((u - 0.5) / 0.5, (v - 0.5) / 0.5)
        _XM[(iw, ih)] = (diag, (r > 0.72) & (r < 1.05) & ~diag)
    return _XM[(iw, ih)]


def read_sheet_x(warped, L, dark_level=150, ink_thr=0.07):
    """Phiếu đánh dấu X:  X = chọn;  Ⓧ (khoanh tròn) = bỏ chọn;  tô đen ● = chọn lại.
    Mỗi ô được xếp vào: none / mark (X) / black (tô đen) / cancel (Ⓧ).
    Câu được tính là đã chọn ở các ô mark hoặc black; ô cancel bị loại."""
    dark = normalize_gray(to_gray(warped, L)) < (dark_level - 45)   # mực bút đậm hơn viền ô xám
    bw, bh = L["box"]
    iw, ih = int(round(bw)) - 12, int(round(bh)) - 12
    diag, ring = _x_masks(iw, ih)
    H_, W_ = dark.shape
    qs = range(1, L["n_q"] + 1)

    def patch(x0, y0, x1, y1):
        x0, y0, x1, y1 = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
        if x0 < 0 or y0 < 0 or x1 > W_ or y1 > H_ or x1 <= x0 or y1 <= y0:
            return None
        return dark[y0:y1, x0:x1]

    feat = {}
    for q in qs:
        for i, (cx, cy) in enumerate(L["pos"][q]):
            ix, iy = int(round(cx - iw / 2)), int(round(cy - ih / 2))
            inner = patch(ix, iy, ix + iw, iy + ih)                      # kích thước cố định iw x ih
            if inner is None or inner.shape != (ih, iw):
                feat[(q, i)] = (0.0, 0.0, [0.0] * 4)
                continue
            sides = []
            for sx, sy in ((-1, 0), (1, 0), (0, -1), (0, 1)):          # 4 cạnh: giữa mỗi cạnh, bề ngang +-5 px
                if sx:
                    p = patch(cx + sx * bw / 2 - 5, cy - 0.2 * bh, cx + sx * bw / 2 + 5, cy + 0.2 * bh)
                else:
                    p = patch(cx - 0.2 * bw, cy + sy * bh / 2 - 5, cx + 0.2 * bw, cy + sy * bh / 2 + 5)
                sides.append(0.0 if p is None else float(p.mean()))
            feat[(q, i)] = (float(inner.mean()), float(inner[ring].mean()), sides)

    # mức "nền" của cả phiếu (viền in, lệch căn chỉnh) -> trừ đi để không nhận nhầm
    ink0 = float(np.median([f[0] for f in feat.values()]))
    side0 = float(np.median([s for f in feat.values() for s in f[2]]))
    ring0 = float(np.median([f[1] for f in feat.values()]))

    fills, marks, cancel, states = {}, {}, [], {}
    for q in qs:
        fq, mq, sq = [], [], []
        for i in range(4):
            ink, rg, sides = feat[(q, i)]
            ink, rg = ink - ink0, rg - ring0
            n_sides = sum(1 for s_ in sides if s_ - side0 > 0.20)
            # Ngưỡng đo trên phiếu thật: X nét thường ink <= ~0,16; Ⓧ (vòng tròn + X) ink ~0,22-0,26 và có mực
            # trên vành ngoài; tô đen ink >= ~0,45.
            if ink >= 0.40:
                st_ = "black"
            elif n_sides >= 3 or (rg >= 0.40 and ink >= ink_thr) or (ink >= 0.19 and rg >= 0.05):
                st_ = "cancel"
            elif ink >= ink_thr:
                st_ = "mark"
            else:
                st_ = "none"
            sq.append(st_)
            active = st_ in ("mark", "black")
            fq.append(ink if active else 0.0)
            if active:
                mq.append(LETTERS[i])
        fills[q], marks[q], states[q] = fq, mq, sq
        if "cancel" in sq:
            cancel.append(q)
    return {"fills": fills, "marks": marks, "made": "", "sbd": "", "states": states, "cancel": cancel, "feat": feat}


def read_sheet(warped, L, dark_level=150, fill_thr=0.5):
    if L.get("mark") == "x":                    # phiếu Văn Hiến: ở đây fill_thr là độ nhạy dấu X
        return read_sheet_x(warped, L, dark_level, fill_thr)
    dark = normalize_gray(to_gray(warped, L)) < dark_level
    rx, ry = L["bubble"]
    fills = {q: [fill_ratio(dark, x, y, rx, ry, L["shift"]) for (x, y) in L["pos"][q]]
             for q in range(1, L["n_q"] + 1)}
    marks = {q: [LETTERS[i] for i, f in enumerate(fills[q]) if f >= fill_thr] for q in fills}

    def digits(xs, ys, rx_, ry_):
        out = ""
        if L.get("ids_transposed"):            # mỗi HÀNG là một chữ số, các cột là 0..9
            groups = [[fill_ratio(dark, x, y, rx_, ry_, L["shift"]) for x in xs] for y in ys]
        else:                                   # mỗi CỘT là một chữ số, các hàng là 0..9
            groups = [[fill_ratio(dark, x, y, rx_, ry_, L["shift"]) for y in ys] for x in xs]
        for f in groups:
            out += str(int(np.argmax(f))) if max(f) >= max(fill_thr, L.get("id_min", 0.0)) else "?"
        return out

    ids = L["ids"]
    res = {"fills": fills, "marks": marks,
           "made": digits(*ids["made"]) if "made" in ids else "",
           "sbd": digits(*ids["sbd"]) if "sbd" in ids else ""}
    if L.get("kind") == "bgd":                   # phiếu 3 phần: đọc thêm Phần II và Phần III
        res["p2"] = read_part2(dark, L, fill_thr)
        res["p3"] = read_part3(dark, L, fill_thr)
    return res


def answer_key(sheet, L):
    return {q: (LETTERS[int(np.argmax(sheet["fills"][q]))] if sheet["marks"][q] else None)
            for q in range(1, L["n_q"] + 1)}


# ---- Đọc Phần II (Đúng/Sai) và Phần III (trả lời số) của phiếu TLTN 3 phần ----
_NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")
P2_TABLE = (0.0, 0.1, 0.25, 0.5, 1.0)       # tỉ lệ điểm theo số ý đúng 0-4 của một câu Phần II


def p3_value(text):
    """'-1,5' -> Decimal('-1.5'); chuỗi không phải số hợp lệ -> None."""
    t = (text or "").replace(",", ".")
    if not _NUM_RE.match(t):
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def read_part2(dark, L, fill_thr):
    """{câu: {'a': ['D'], 'b': ['S'], 'c': [], 'd': ['D','S']}} - các lựa chọn Đúng (D)/Sai (S) đã tô."""
    rx, ry = L["bubble"]
    return {q: {l: [name for name, (x, y) in zip("DS", pts)
                    if fill_ratio(dark, x, y, rx, ry, L["shift"]) >= fill_thr]
                for l, pts in rows.items()}
            for q, rows in L["part2"].items()}


def read_part3(dark, L, fill_thr):
    """Mỗi câu gồm 4 cột; mỗi cột tô tối đa 1 ký tự (chữ số 0-9; cột 1 có thể là dấu '-'; cột 2-3 có thể
    là dấu ','). Trả về {câu: {'cells': [4 ký tự hoặc ''], 'text': chuỗi, 'status': ok|blank|multi, 'gap': bool}}."""
    rx, ry = L["bubble"]
    out = {}
    for q, g in L["part3"].items():
        cells, multi, gap, seen_blank = [], False, False, False
        for c in range(4):
            cand = [(str(d), g["digits"][c][d]) for d in range(10)]
            if c == 0:
                cand.append(("-", g["minus"]))
            if c in (1, 2):
                cand.append((",", g["comma"][c - 1]))
            hit = [ch for ch, (x, y) in cand if fill_ratio(dark, x, y, rx, ry, L["shift"]) >= fill_thr]
            if len(hit) > 1:
                multi = True
                cells.append("?")
            elif hit:
                gap = gap or seen_blank                    # có ô trống ở giữa rồi lại tô tiếp
                cells.append(hit[0])
            else:
                seen_blank = True
                cells.append("")
        text = "".join(cells)
        out[q] = {"cells": cells, "text": text, "gap": gap,
                  "status": "multi" if multi else ("blank" if not text else "ok")}
    return out


def bgd_key(sheet):
    """Đáp án Phần II / III đọc từ phiếu đáp án. Câu chưa tô đủ -> None (không tính điểm)."""
    k2 = {}
    for q, rows in sheet["p2"].items():
        ans = {l: (m[0] if len(m) == 1 else None) for l, m in rows.items()}
        k2[q] = ans if all(ans.values()) else None
    k3 = {q: (r if r["status"] != "multi" and p3_value(r["text"]) is not None else None)
          for q, r in sheet["p3"].items()}
    return k2, k3


# ----------------------------------------------------------------------------
# 3. CHẤM ĐIỂM + GHI KẾT QUẢ LÊN PHIẾU
# ----------------------------------------------------------------------------
GREEN, RED, PURPLE = (0, 200, 0), (0, 0, 255), (200, 0, 200)


def circle(img, L, q, letter, color):
    x, y = L["pos"][q][LETTERS.index(letter)]
    cv2.ellipse(img, (int(x), int(y)), L["ring"], 0, 0, 360, color, 2 if L["ring"][0] < 18 else 3)


def grade(warped, L, student, key, n_q=None):
    n_q = n_q or L["n_q"]
    out = warped.copy()
    correct = wrong = 0
    for q in range(1, n_q + 1):
        k, s = key[q], student["marks"][q]
        if k is None:
            for l in s:
                circle(out, L, q, l, PURPLE)
        elif s == [k]:
            correct += 1
            circle(out, L, q, k, GREEN)
        else:
            wrong += 1
            circle(out, L, q, k, RED)          # khoanh đỏ đáp án đúng
    for q in range(n_q + 1, L["n_q"] + 1):     # tô ngoài phạm vi đề: khoanh tím
        for l in student["marks"][q]:
            circle(out, L, q, l, PURPLE)
    total = correct + wrong
    score = round(correct / total * 10, 2) if total else 0.0

    f, red = cv2.FONT_HERSHEY_SIMPLEX, (0, 0, 255)
    th = 2 if L["size"][0] > 1500 else 1

    def put(key, text, thick=None):
        if L.get(key) and text:
            x, y, sc = L[key]
            cv2.putText(out, text, (int(x), int(y)), f, sc, red, thick or th)

    put("txt_made", student["made"])
    put("txt_sbd", student["sbd"])
    put("txt_sum", f"Diem : {score} (Ti le cau dung: {correct}/{total})")
    put("txt_right", f"{correct}/{total}", 2)
    put("txt_wrong", str(wrong), 2)
    put("txt_score", f"{score:g}", 4 if L["size"][0] > 1500 else 2)
    return out, correct, wrong, total, score


# ---- Chấm phiếu TLTN 3 phần ----
def _ring(img, L, pt, color):
    cv2.ellipse(img, (int(pt[0]), int(pt[1])), L["ring"], 0, 0, 360, color, 2)


def p3_points(L, q, cells):
    """Toạ độ các ô tương ứng với 4 ký tự (cells) của một câu Phần III."""
    g, pts = L["part3"][q], []
    for i, ch in enumerate(cells):
        if ch.isdigit():
            pts.append(g["digits"][i][int(ch)])
        elif ch == "-" and i == 0:
            pts.append(g["minus"])
        elif ch == "," and i in (1, 2):
            pts.append(g["comma"][i - 1])
    return pts


def grade_bgd(warped, L, stu, key, cfg, n1):
    """Chấm phiếu 3 phần. Quy tắc điểm (có thể đổi ở thanh bên):
      - Phần I : mỗi câu đúng được cfg['pt1'] điểm.
      - Phần II: mỗi câu có 4 ý Đúng/Sai; đúng 1/2/3/4 ý được 10%/25%/50%/100% của cfg['max2'].
      - Phần III: mỗi câu đúng (so sánh theo giá trị số, '1,5' = '1,50') được cfg['pt3'] điểm.
    Trả về (ảnh kết quả, dòng bảng điểm, các dòng tóm tắt, điểm cuối)."""
    out = warped.copy()
    # ---- Phần I ----
    c1 = w1 = 0
    for q in range(1, n1 + 1):
        k, s = key[q], stu["marks"][q]
        if k is None:
            for l in s:
                circle(out, L, q, l, PURPLE)
        elif s == [k]:
            c1 += 1
            circle(out, L, q, k, GREEN)
        else:
            w1 += 1
            circle(out, L, q, k, RED)
    for q in range(n1 + 1, L["n_q"] + 1):
        for l in stu["marks"][q]:
            circle(out, L, q, l, PURPLE)
    t1 = c1 + w1
    # ---- Phần II ----
    pts2, t2, right2 = 0.0, 0, {}
    for q in range(1, cfg["n2"] + 1):
        k = key["p2"].get(q)
        if k is None:
            continue
        t2 += 1
        right = 0
        for l, kv in k.items():
            pt = L["part2"][q][l][0 if kv == "D" else 1]
            if stu["p2"][q][l] == [kv]:
                right += 1
                _ring(out, L, pt, GREEN)
            else:
                _ring(out, L, pt, RED)
        right2[q] = right
        pts2 += P2_TABLE[right] * cfg["max2"]
    # ---- Phần III ----
    c3 = t3 = 0
    for q in range(1, cfg["n3"] + 1):
        k = key["p3"].get(q)
        if k is None:
            continue
        t3 += 1
        s = stu["p3"][q]
        sv, kv = p3_value(s["text"]) if s["status"] != "multi" else None, p3_value(k["text"])
        good = sv is not None and sv == kv
        c3 += good
        for pt in p3_points(L, q, k["cells"]):
            _ring(out, L, pt, GREEN if good else RED)
    # ---- điểm ----
    total = c1 * cfg["pt1"] + pts2 + c3 * cfg["pt3"]
    max_total = t1 * cfg["pt1"] + t2 * cfg["max2"] + t3 * cfg["pt3"]
    score = round(total / max_total * 10, 2) if (cfg["scale10"] and max_total > 0) else round(total, 2)

    f, red = cv2.FONT_HERSHEY_SIMPLEX, (0, 0, 255)
    x, y, sc = L["txt_score"]
    cv2.putText(out, f"{score:g}", (int(x), int(y)), f, sc, red, 3)
    for key_t, text in (("txt_l1", f"P.I: {c1}/{t1}"), ("txt_l2", f"P.II: {pts2:g}  P.III: {c3}/{t3}")):
        x, y, sc = L[key_t]
        cv2.putText(out, text, (int(x), int(y)), f, sc, red, 2)
    for boxes, text in ((L["box_sbd"], stu["sbd"]), (L["box_made"], stu["made"])):
        for (x, y), ch in zip(boxes, text):
            if ch != "?":
                cv2.putText(out, ch, (int(x), int(y)), f, 1.0, red, 2)

    row = {"P.I đúng": f"{c1}/{t1}", "P.II điểm": round(pts2, 2), "P.III đúng": f"{c3}/{t3}",
           "Tổng điểm": round(total, 2), "Điểm": score}
    summary = [f"Phần I: **{c1}/{t1}** câu đúng",
               f"Phần II: **{pts2:g}** điểm" + (f" (số ý đúng mỗi câu: {', '.join(f'{q}:{r}' for q, r in right2.items())})"
                                                 if right2 else ""),
               f"Phần III: **{c3}/{t3}** câu đúng",
               f"Tổng điểm: **{total:g}** / {max_total:g}"]
    return out, row, summary, score


def bgd_notes(stu, key, cfg, n1, L):
    """Các cảnh báo cần giáo viên xem lại cho một phiếu 3 phần."""
    notes = []
    blank = [q for q in range(1, n1 + 1) if key[q] and not stu["marks"][q]]
    multi = [q for q in range(1, n1 + 1) if len(stu["marks"][q]) > 1]
    stray = [q for q in range(n1 + 1, L["n_q"] + 1) if stu["marks"][q]]
    if blank:
        notes.append(("info", "Phần I bỏ trống câu: " + fmt_q(blank)))
    if multi:
        notes.append(("warning", "Phần I tô nhiều ô ở câu: " + fmt_q(multi)))
    if stray:
        notes.append(("warning", f"Phần I tô ngoài phạm vi đề ({n1} câu): " + fmt_q(stray)))
    bad2 = []
    for q in range(1, cfg["n2"] + 1):
        if key["p2"].get(q) is None:
            continue
        for l in "abcd":
            m = stu["p2"][q][l]
            if len(m) > 1:
                bad2.append(f"câu {q} ý {l} (tô cả Đúng và Sai)")
            elif not m:
                bad2.append(f"câu {q} ý {l} (bỏ trống)")
    if bad2:
        notes.append(("warning", "Phần II cần xem lại: " + "; ".join(bad2[:8]) + (" ..." if len(bad2) > 8 else "")))
    stray2 = [q for q in range(cfg["n2"] + 1, L["n_q2"] + 1) if any(stu["p2"][q].values())]
    if stray2:
        notes.append(("warning", "Phần II tô ngoài phạm vi đề, không tính điểm: câu " + fmt_q(stray2)))
    multi3 = [q for q in range(1, cfg["n3"] + 1) if stu["p3"][q]["status"] == "multi"]
    gap3 = [q for q in range(1, cfg["n3"] + 1) if stu["p3"][q]["gap"] and stu["p3"][q]["status"] != "multi"]
    blank3 = [q for q in range(1, cfg["n3"] + 1) if key["p3"].get(q) and stu["p3"][q]["status"] == "blank"]
    bad3 = [q for q in range(1, cfg["n3"] + 1) if stu["p3"][q]["status"] == "ok"
            and p3_value(stu["p3"][q]["text"]) is None]
    if multi3:
        notes.append(("warning", "Phần III tô nhiều ô trong một cột ở câu: " + fmt_q(multi3)))
    if gap3:
        notes.append(("warning", "Phần III tô cách quãng (có cột trống ở giữa) ở câu: " + fmt_q(gap3)))
    if bad3:
        notes.append(("warning", "Phần III đáp án không phải số hợp lệ ở câu: " + fmt_q(bad3)))
    if blank3:
        notes.append(("info", "Phần III bỏ trống câu: " + fmt_q(blank3)))
    stray3 = [q for q in range(cfg["n3"] + 1, L["n_q3"] + 1) if stu["p3"][q]["status"] != "blank"]
    if stray3:
        notes.append(("warning", "Phần III tô ngoài phạm vi đề, không tính điểm: câu " + fmt_q(stray3)))
    for name, v in (("Số báo danh", stu["sbd"]), ("Mã đề", stu["made"])):
        if "?" in v:
            notes.append(("warning", f"{name} có chữ số chưa tô rõ: {v}"))
    return notes


def to_jpg(img):
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


def show(img, caption=None):
    st.image(cv2.cvtColor(img, cv2.COLOR_BGR2RGB), caption=caption, use_container_width=True)


def overlay_grid(img, L):
    """Vẽ tâm các ô theo cấu hình để kiểm tra toạ độ có khớp phiếu không."""
    vis = img.copy()
    for q in L["pos"]:
        for x, y in L["pos"][q]:
            cv2.circle(vis, (int(x), int(y)), 3, (255, 160, 0), -1)
            if L.get("box"):                                  # phiếu ô vuông: vẽ cả khung ô
                bw, bh = L["box"]
                cv2.rectangle(vis, (int(x - bw / 2), int(y - bh / 2)), (int(x + bw / 2), int(y + bh / 2)),
                              (255, 160, 0), 1)
    for xs, ys, _, _ in L["ids"].values():
        for x in xs:
            for y in ys:
                cv2.circle(vis, (int(x), int(y)), 3, (255, 160, 0), -1)
    if L.get("kind") == "bgd":
        for rows in L["part2"].values():
            for pts in rows.values():
                for x, y in pts:
                    cv2.circle(vis, (int(x), int(y)), 3, (255, 0, 0), -1)
        for g in L["part3"].values():
            for col in g["digits"]:
                for x, y in col:
                    cv2.circle(vis, (int(x), int(y)), 3, (0, 160, 0), -1)
            for x, y in [g["minus"]] + g["comma"]:
                cv2.circle(vis, (int(x), int(y)), 3, (0, 140, 255), -1)
    return vis


# ----------------------------------------------------------------------------
# 4. GIAO DIỆN STREAMLIT
# ----------------------------------------------------------------------------
def fmt_q(qs):
    """[1,2,3,7,9,10] -> '1-3, 7, 9-10'"""
    out, i = [], 0
    while i < len(qs):
        j = i
        while j + 1 < len(qs) and qs[j + 1] == qs[j] + 1:
            j += 1
        out.append(str(qs[i]) if i == j else f"{qs[i]}-{qs[j]}")
        i = j + 1
    return ", ".join(out)


def print_panel(current):
    """Mục tạo và tải phiếu trắng (PDF) để in, nằm trong sidebar."""
    st.subheader("🖨️ In phiếu trắc nghiệm")
    forms = {}
    if phieu_tn:
        for n in phieu_tn.SIZES:
            forms[f"tn{n}"] = f"TN-{n}: {n} câu ({'1/2 A4' if n <= 50 else '1 tờ A4'})"
    if phieu_bgd:
        forms["bgd26"] = "TLTN 2026 đen trắng: I 40 câu A-D • II 8 câu Đúng/Sai • III 6 câu trả lời số (1 tờ A4)"
    forms["vh50"] = "TLTN Văn Hiến: 50 câu, đánh dấu X (1 tờ A4)"
    if phieu_pdf:
        forms["a4_120"] = "A4-120-BGD: 120 câu (mẫu cũ, 1 tờ A4)"
    if not forms:
        st.error("Không tìm thấy phieu_tn.py / phieu_bgd.py / tao_phieu_120.py. "
                 "Hãy để các file này cùng thư mục với app.py.")
        return
    keys = list(forms)
    current = "vh50" if current == "vh50c" else current          # phiếu cắt và phiếu cả tờ in cùng 1 file
    fid = st.selectbox("Loại phiếu cần in", keys, index=keys.index(current) if current in keys else 0,
                       format_func=forms.get)
    is_tn, is_bgd, is_vh = fid.startswith("tn"), fid == "bgd26", fid == "vh50"
    n = int(fid[2:]) if is_tn else 120
    half = is_tn and n <= 50
    two_up = st.checkbox("In 2 phiếu trên 1 tờ A4 (cắt đôi)", value=True) if half else False
    if half:
        st.caption("Phiếu 1/2 A4 có khổ A5 ngang. Tích ô trên để in 2 phiếu/tờ A4 rồi cắt theo đường nét đứt.")
    if is_vh:
        st.caption("Phiếu Văn Hiến khổ A4, 50 câu. Học sinh đánh dấu X vào ô chọn, Ⓧ để bỏ, tô đen để chọn lại. "
                   "Cần reportlab; font dùng chung với các phiếu khác (tao_phieu_120.register_fonts).")
    if is_bgd:
        st.caption("Phiếu 3 phần khổ A4, toàn bộ nét đen (không dùng mực màu). Mặt trước ghi 'đọc hướng dẫn "
                   "ở mặt sau', hãy in kèm hướng dẫn của nhà trường nếu cần.")
    sig = (fid, two_up)
    if st.button("Tạo phiếu để in"):
        try:
            if is_tn:
                data = phieu_tn.make_pdf_bytes(n, two_up)
            elif is_bgd:
                data = phieu_bgd.make_pdf_bytes()
            elif is_vh:
                data = vh_make_pdf_bytes()
            else:
                data = phieu_pdf.make_pdf_bytes("A4-120-BGD")
            st.session_state["pdf_phieu"] = (sig, data)
        except (Exception, SystemExit) as e:
            st.session_state.pop("pdf_phieu", None)
            st.error(f"Không tạo được PDF: {e}")
    saved = st.session_state.get("pdf_phieu")
    if saved and saved[0] == sig:
        st.download_button("⬇️ Tải phiếu (PDF)", saved[1],
                           file_name=f"phieu_{'TN-' + str(n) if is_tn else 'TLTN-2026' if is_bgd else 'TLTN_VanHien' if is_vh else 'A4-120-BGD'}"
                                     f"{'_2phieu' if two_up else ''}.pdf",
                           mime="application/pdf")
        st.caption("Khi in chọn **Kích thước thực (100%)**, không chọn 'Vừa trang'.")


def n_q_input(slot, L, lid):
    """Các ô nhập số câu / thang điểm trong sidebar (tạo sau khi đã biết mẫu phiếu).
    Trả về (số câu Phần I hoặc số câu của đề, cấu hình thang điểm - None nếu không phải phiếu 3 phần)."""
    with slot:
        if L.get("kind") != "bgd":
            return int(st.number_input("Số câu của đề", min_value=1, max_value=L["n_q"],
                                       value=L["n_q"], step=1, key=f"nq_{lid}",
                                       help="Chỉ chấm các câu từ 1 đến số này.")), None
        st.markdown("**Số câu của đề**")
        n1 = int(st.number_input("Phần I (nhiều lựa chọn A-D)", min_value=0, max_value=L["n_q"],
                                 value=L["n_q"], step=1, key=f"n1_{lid}"))
        n2 = int(st.number_input("Phần II (Đúng/Sai)", min_value=0, max_value=L["n_q2"],
                                 value=L["n_q2"], step=1, key=f"n2_{lid}"))
        n3 = int(st.number_input("Phần III (trả lời số)", min_value=0, max_value=L["n_q3"],
                                 value=L["n_q3"], step=1, key=f"n3_{lid}"))
        st.markdown("**Thang điểm**")
        pt1 = float(st.number_input("Điểm mỗi câu Phần I", min_value=0.0, max_value=10.0, value=0.25,
                                    step=0.05, key=f"pt1_{lid}"))
        max2 = float(st.number_input("Điểm tối đa mỗi câu Phần II", min_value=0.0, max_value=10.0,
                                     value=1.0, step=0.25, key=f"max2_{lid}",
                                     help="Đúng 1 ý = 10%, 2 ý = 25%, 3 ý = 50%, 4 ý = 100% mức này."))
        pt3 = float(st.number_input("Điểm mỗi câu Phần III", min_value=0.0, max_value=10.0, value=0.25,
                                    step=0.05, key=f"pt3_{lid}"))
        scale10 = st.checkbox("Quy về thang 10", value=True, key=f"s10_{lid}",
                              help="Điểm = tổng điểm đạt được / tổng điểm tối đa x 10. "
                                   "Bỏ chọn để hiện tổng điểm thô.")
        return n1, dict(n2=n2, n3=n3, pt1=pt1, max2=max2, pt3=pt3, scale10=scale10)


def thr_input(slot, L, lid):
    """Thanh trượt ngưỡng nhận ô (tạo sau khi đã biết mẫu phiếu vì phiếu X dùng thang khác phiếu tô tròn)."""
    with slot:
        if L.get("mark") == "x":
            v = st.slider("Độ nhạy nhận dấu X (tỉ lệ mực tối thiểu trong ô)", 0.02, 0.30, 0.07, 0.01,
                          key=f"thr_{lid}", help="Giảm nếu bỏ sót dấu X nhạt; tăng nếu nhận nhầm vết bẩn.")
            st.caption("Phiếu đánh dấu: **X** = chọn • **Ⓧ** (khoanh tròn) = bỏ chọn • **tô đen** = chọn lại.")
            return float(v)
        return float(st.slider("Ngưỡng nhận ô đã tô", 0.20, 0.90, 0.50, 0.05, key=f"thr_{lid}"))


def file_sig(data):
    return hashlib.md5(data).hexdigest()


def grade_batch(files, L, key, key_sheet, n_q, rotation, dark_level, fill_thr, key_crop=False, cfg=None):
    """Chấm lần lượt các phiếu học sinh, có thanh tiến trình.

    Mỗi phiếu chỉ giữ ảnh kết quả dạng JPG nén (~0,5 MB) thay vì ảnh nguyên kích thước
    (~6-12 MB) để 50 phiếu không làm đầy bộ nhớ."""
    bgd = L.get("kind") == "bgd"
    total_files = len(files)
    bar = st.progress(0.0, text=f"Đang chấm 0/{total_files} phiếu...")
    sheets = []
    for i, f in enumerate(files):
        bar.progress(i / total_files, text=f"Đang chấm {i + 1}/{total_files}: {f.name}")
        img, n_mk, _, _ = fit_sheet(load_image(f.getvalue()), L, rotation,
                                    prefer_crop=key_crop)               # đúng mẫu của phiếu đáp án
        stu = read_sheet(img, L, dark_level, fill_thr)
        notes = []
        if bgd:
            out, row, summary, score = grade_bgd(img, L, stu, key, cfg, n_q)
            notes += bgd_notes(stu, key, cfg, n_q, L)
        else:
            out, ok, bad, total, score = grade(img, L, stu, key, n_q)
            row = {"Đúng": ok, "Sai": bad, "Tổng": total, "Điểm": score}
            summary = [f"✅ Đúng: **{ok}**", f"❌ Sai: **{bad}**", f"📋 Tổng: **{total}**"]
            blank = [q for q in range(1, n_q + 1) if key[q] and not stu["marks"][q]]
            multi = [q for q in range(1, n_q + 1) if len(stu["marks"][q]) > 1]
            stray = [q for q in range(n_q + 1, L["n_q"] + 1) if stu["marks"][q]]
            if stu.get("cancel"):
                notes.append(("info", "Có ô đã bỏ chọn (Ⓧ) ở câu: " + fmt_q(stu["cancel"])))
            if blank:
                notes.append(("info", "Bỏ trống câu: " + fmt_q(blank)))
            if multi:
                notes.append(("warning", "Tô nhiều ô ở câu: " + fmt_q(multi)))
            if stray:
                notes.append(("warning", f"Tô ngoài phạm vi đề ({n_q} câu), không tính điểm: " + fmt_q(stray)))
        if key_sheet["made"] and stu["made"] != key_sheet["made"]:
            notes.insert(0, ("warning", "Mã đề của học sinh khác mã đề của phiếu đáp án!"))
        if not marker_ok(n_mk, L):
            notes.insert(0, ("info", "Không căn chỉnh được phiếu (hoặc phiếu khác mẫu với phiếu đáp án), "
                                     "kết quả có thể kém chính xác."))
        sheets.append({"name": f.name, "jpg": to_jpg(out), "row": row, "summary": summary,
                       "score": score, "sbd": stu["sbd"], "made": stu["made"], "notes": notes})
    bar.progress(1.0, text=f"Đã chấm xong {total_files} phiếu")
    bar.empty()

    df = pd.DataFrame([{"Tệp": s["name"], "Số báo danh": s["sbd"], "Mã đề": s["made"], **s["row"]}
                       for s in sheets])
    csv = df.to_csv(index=False).encode("utf-8-sig")
    buf, seen = io.BytesIO(), {}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:           # JPG đã nén sẵn nên không nén lại
        for s in sheets:
            base = s["name"].rsplit(".", 1)[0]
            seen[base] = seen.get(base, 0) + 1                          # trùng tên thì thêm số, khỏi ghi đè
            z.writestr(f"da_cham_{base}.jpg" if seen[base] == 1 else f"da_cham_{base}_{seen[base]}.jpg",
                       s["jpg"])
        z.writestr("bang_diem.csv", csv)
    return {"sheets": sheets, "df": df, "csv": csv, "zip": buf.getvalue(),
            "score_label": "Điểm (thang 10)" if (cfg is None or cfg["scale10"]) else "Tổng điểm"}


def _step(delta, n):
    """Nút ◀ ▶: chuyển sang phiếu trước / sau (chạy dạng callback)."""
    st.session_state["view_idx"] = (st.session_state.get("view_idx", 0) + delta) % n


def render_batch(batch):
    sheets, n = batch["sheets"], len(batch["sheets"])

    st.divider()
    st.subheader("Bước 3 : Tải xuống Phiếu Trả Lời Trắc Nghiệm vừa chấm")
    st.dataframe(batch["df"], use_container_width=True, hide_index=True)
    if n == 1:
        st.download_button("⬇️ Tải xuống phiếu đã chấm", sheets[0]["jpg"],
                           file_name=f"da_cham_{sheets[0]['name'].rsplit('.', 1)[0]}.jpg",
                           mime="image/jpeg")
    else:
        st.download_button("⬇️ Tải xuống tất cả phiếu đã chấm (ZIP)", batch["zip"],
                           file_name="phieu_da_cham.zip", mime="application/zip")
    st.download_button("⬇️ Tải bảng điểm (CSV)", batch["csv"],
                       file_name="bang_diem.csv", mime="text/csv")

    # ---- xem từng phiếu ----
    st.divider()
    st.subheader(f"Xem từng phiếu ({n} phiếu)")
    if st.session_state.get("view_idx", 0) >= n:
        st.session_state["view_idx"] = 0
    c_prev, c_sel, c_next = st.columns([1, 5, 1])
    c_prev.button("◀ Trước", on_click=_step, args=(-1, n), disabled=n == 1, use_container_width=True)
    c_next.button("Sau ▶", on_click=_step, args=(1, n), disabled=n == 1, use_container_width=True)
    idx = c_sel.selectbox("Chọn phiếu", range(n), key="view_idx", label_visibility="collapsed",
                          format_func=lambda i: f"{i + 1}/{n}  •  {sheets[i]['name']}  •  "
                                                f"{sheets[i]['score']:g} điểm")
    s = sheets[idx]
    c1, c2 = st.columns([3, 1])
    with c1:
        st.image(s["jpg"], caption=f"{idx + 1}/{n}: {s['name']}", use_container_width=True)
    with c2:
        st.metric(batch["score_label"], f"{s['score']:g}")
        st.write("  \n".join(s["summary"]))
        if s["sbd"] or s["made"]:
            st.write(f"Số báo danh: `{s['sbd']}`  \nMã đề: `{s['made']}`")
        for level, text in s["notes"]:
            getattr(st, level)(text)


def main():
    st.set_page_config(page_title="Chấm Phiếu Trả Lời Trắc Nghiệm", page_icon="📝", layout="wide")
    st.title("📝 Chấm Phiếu Trả Lời Trắc Nghiệm")

    with st.sidebar:
        st.header("Cài đặt")
        mode = st.selectbox("Mẫu phiếu", [AUTO] + list(LAYOUTS),
                            format_func=lambda k: "🔍 Tự nhận diện mẫu phiếu" if k == AUTO
                            else LAYOUTS[k]["name"],
                            help="Để 'Tự nhận diện' thì app tự chọn mẫu theo các ô vuông đen định vị "
                                 "trên phiếu đáp án.")
        nq_slot = st.container()                      # ô "Số câu của đề" sẽ được điền sau
        rot_opt = st.selectbox("Xoay ảnh", ["Tự động", 0, 90, 180, 270],
                               help="'Tự động' sẽ tự xoay ảnh về đúng chiều. "
                                    "Chỉ chọn góc cụ thể nếu tự động bị sai.")
        rotation = AUTO if rot_opt == "Tự động" else rot_opt
        thr_slot = st.container()                     # thanh ngưỡng sẽ được điền sau (tuỳ mẫu phiếu)
        dark_level = st.slider("Độ đậm nét bút", 100, 200, 150, 5,
                               help="Tăng nếu học sinh tô nhạt (bút chì).")
        st.divider()
        print_panel(None if mode == AUTO else mode)

    # mẫu phiếu: chọn tay thì biết ngay, chọn tự động thì biết sau khi đọc phiếu đáp án
    lid = mode
    L = LAYOUTS.get(mode)
    n_q, cfg = n_q_input(nq_slot, L, lid) if L else (None, None)
    fill_thr = thr_input(thr_slot, L, lid) if L else None
    hint = hint_thr = None
    if L is None:
        with nq_slot:
            hint = st.empty()
            hint.caption("Số câu của đề: sẽ hiện sau khi tải phiếu đáp án.")
        with thr_slot:
            hint_thr = st.empty()
            hint_thr.caption("Ngưỡng nhận ô đã tô: sẽ hiện sau khi tải phiếu đáp án.")

    # ---------------- Bước 1 ----------------
    st.subheader("Bước 1 : Tải lên Phiếu Trả Lời Trắc Nghiệm Đáp Án")
    st.caption("Phiếu mẫu đã được giáo viên tô đậm các ô đúng với đáp án.")
    key_file = st.file_uploader("Phiếu đáp án", type=["jpg", "jpeg", "png"], key="key")

    key = key_sheet = None
    key_crop = False
    if key_file:
        raw = load_image(key_file.getvalue())
        if L is None:                                            # tự nhận diện
            found = detect_cached(key_file.getvalue(), rotation)
            if found is None:
                st.error("Không nhận diện được mẫu phiếu. Hãy chụp thẳng, thấy rõ cả 4 ô vuông đen ở "
                         "4 góc phiếu, hoặc chọn mẫu phiếu thủ công ở thanh bên.")
                return
            lid, rot_found, key_crop = found
            L = LAYOUTS[lid]
            hint.empty()
            hint_thr.empty()
            n_q, cfg = n_q_input(nq_slot, L, lid)
            fill_thr = thr_input(thr_slot, L, lid)
            key_img, n_mk, rot_used, key_crop = fit_sheet(raw, L, rot_found, prefer_crop=key_crop)
        else:
            key_img, n_mk, rot_used, key_crop = fit_sheet(raw, L, rotation)
        st.info(f"Mẫu phiếu: **{L['name']}**  •  "
                + ("đã tự tìm và làm phẳng tờ phiếu  •  " if key_crop else "")
                + f"ảnh đã tự xoay {rot_used}°  •  khớp {n_mk}/{len(L['markers'])} ô định vị"
                if L["markers"] else f"Mẫu phiếu: **{L['name']}**")

        key_sheet = read_sheet(key_img, L, dark_level, fill_thr)
        key = answer_key(key_sheet, L)
        missing = [q for q in range(1, n_q + 1) if key[q] is None]
        extra = [q for q in range(n_q + 1, L["n_q"] + 1) if key[q] is not None]
        if cfg:                                                  # phiếu 3 phần: thêm đáp án Phần II, III
            key["p2"], key["p3"] = bgd_key(key_sheet)
            miss2 = [q for q in range(1, cfg["n2"] + 1) if key["p2"][q] is None]
            miss3 = [q for q in range(1, cfg["n3"] + 1) if key["p3"][q] is None]
            st.success(f"Đã đọc đáp án: Phần I {n_q - len(missing)}/{n_q} • Phần II {cfg['n2'] - len(miss2)}/{cfg['n2']} "
                       f"• Phần III {cfg['n3'] - len(miss3)}/{cfg['n3']} • Mã đề: {key_sheet['made'] or '–'}")
            if miss2:
                st.warning(f"Phần II chưa tô đủ 4 ý ở câu: {fmt_q(miss2)}. Các câu này không được tính vào điểm.")
            if miss3:
                st.warning(f"Phần III chưa tô (hoặc tô sai quy cách) ở câu: {fmt_q(miss3)}. "
                           "Các câu này không được tính vào điểm.")
        else:
            st.success(f"Đã đọc đáp án: {n_q - len(missing)}/{n_q} câu • Mã đề: {key_sheet['made'] or '–'}")
        if missing:
            st.warning(f"Phiếu đáp án chưa tô câu: {fmt_q(missing)}. "
                       "Các câu này sẽ không được tính vào điểm.")
        if extra:
            st.warning(f"Phiếu đáp án có tô các câu ngoài phạm vi đề ({n_q} câu): {fmt_q(extra)}. "
                       "Các câu này bị bỏ qua.")
        if not marker_ok(n_mk, L):
            st.warning("⚠️ Không căn chỉnh được phiếu (thiếu ô định vị / cạnh giấy), "
                       "ảnh chỉ được co giãn. Hãy chụp thẳng, rõ 4 góc tờ giấy.")
        with st.expander("Kiểm tra căn chỉnh (chấm xanh phải nằm đúng tâm các ô)"):
            show(overlay_grid(key_img, L))
        with st.expander("Xem đáp án đã đọc được"):
            st.write("  |  ".join(f"**{q}**: {key[q] or '–'}" for q in range(1, n_q + 1)))
            vis = key_img.copy()
            for q in range(1, n_q + 1):
                if key[q]:
                    circle(vis, L, q, key[q], GREEN)
            if cfg:
                st.write("**Phần II:** " + "  |  ".join(
                    f"**{q}**: " + (" ".join(f"{l}-{'Đ' if v == 'D' else 'S'}" for l, v in key["p2"][q].items())
                                    if key["p2"][q] else "–") for q in range(1, cfg["n2"] + 1)))
                st.write("**Phần III:** " + "  |  ".join(
                    f"**{q}**: {key['p3'][q]['text'] if key['p3'][q] else '–'}" for q in range(1, cfg["n3"] + 1)))
                for q in range(1, cfg["n2"] + 1):
                    for l, v in (key["p2"][q] or {}).items():
                        _ring(vis, L, L["part2"][q][l][0 if v == "D" else 1], GREEN)
                for q in range(1, cfg["n3"] + 1):
                    if key["p3"][q]:
                        for pt in p3_points(L, q, key["p3"][q]["cells"]):
                            _ring(vis, L, pt, GREEN)
            show(vis)

    # ---------------- Bước 2 ----------------
    st.subheader("Bước 2 : Tải lên Phiếu Trả Lời Trắc Nghiệm của Học sinh")
    st.caption("App sẽ đối chiếu với phiếu đáp án, ghi số câu đúng / sai và điểm lên phiếu.")
    stu_files = st.file_uploader("Phiếu học sinh", type=["jpg", "jpeg", "png"],
                                 accept_multiple_files=True, key="stu")
    if stu_files and key is None:
        st.warning("Hãy tải lên phiếu đáp án ở Bước 1 trước.")
        return
    if not stu_files:
        st.session_state.pop("batch", None)
        return

    # Chỉ chấm lại khi dữ liệu hoặc cài đặt thay đổi. Bấm xem phiếu khác (◀ ▶) không chấm lại.
    sig = (file_sig(key_file.getvalue()), lid, n_q, tuple(sorted(cfg.items())) if cfg else None,
           rotation, dark_level, fill_thr, tuple((f.name, file_sig(f.getvalue())) for f in stu_files))
    batch = st.session_state.get("batch")
    if batch is None or batch["sig"] != sig:
        batch = grade_batch(stu_files, L, key, key_sheet, n_q, rotation, dark_level, fill_thr, key_crop, cfg)
        batch["sig"] = sig
        st.session_state["batch"] = batch
        st.session_state["view_idx"] = 0

    # ---------------- Bước 3 ----------------
    render_batch(batch)


if __name__ == "__main__":
    main()
    