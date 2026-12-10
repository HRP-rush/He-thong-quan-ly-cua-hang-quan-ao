from __future__ import annotations

import hashlib
import hmac
import mimetypes
import os
import re
import secrets
import subprocess
import sys
import unicodedata
import tkinter as tk
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

try:
    from dotenv import dotenv_values
except ImportError as exc:
    raise SystemExit(
        "Thiếu thư viện python-dotenv. Hãy chạy: python -m pip install python-dotenv pymongo"
    ) from exc

try:
    from bson import ObjectId
    from bson.decimal128 import Decimal128
    from gridfs import GridFS
    from pymongo import ASCENDING, DESCENDING, TEXT, MongoClient
    from pymongo.errors import DuplicateKeyError, PyMongoError, ServerSelectionTimeoutError
except ImportError as exc:
    raise SystemExit(
        "Thiếu thư viện kết nối MongoDB. Hãy chạy: python -m pip install python-dotenv pymongo"
    ) from exc

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

if not ENV_PATH.is_file():
    raise SystemExit(
        f"Không tìm thấy file cấu hình: {ENV_PATH}\n"
        "Hãy đặt file .env cùng thư mục với file Python đang chạy."
    )

CAU_HINH_ENV = dotenv_values(ENV_PATH)

TEN_HE_THONG = "HỆ THỐNG QUẢN LÝ CHUỖI CỬA HÀNG THỜI TRANG"
SO_VONG_HASH = 310_000

CAUHINH_SITES: dict[str, dict[str, str]] = {
    "CN_Q10": {"ten": "Site Quận 10", "uri_env": "SITE_Q10_URI", "db_env": "SITE_Q10_DB"},
    "CN_Q05": {"ten": "Site Quận 5", "uri_env": "SITE_Q05_URI", "db_env": "SITE_Q05_DB"},
    "CN_GOV": {"ten": "Site Gò Vấp", "uri_env": "SITE_GOV_URI", "db_env": "SITE_GOV_DB"},
}

# 1. Nhân bản toàn phần (Read-One / Write-All)
BANG_NHAN_BAN = {
    "SanPham", "BienTheSanPham", "DanhMuc", "ChiNhanh",
    "ChucVu", "HangThanhVien", "KhachHang", "NhaCungCap", "TaiKhoan", "TaiLieu",
}

# 2. Phân mảnh ngang chính theo mã chi nhánh
BANG_PHAN_MANH_CHINH = {
    "TonKhoChiNhanh": "maCN",
    "NhanVien": "maCN",
    "HoaDon": "maCN",
    "PhieuNhap": "maCN",
    "PhieuKiemKe": "maCN",
    "PhieuChuyenKho": "maCNXuat",
}

# 3. Phân mảnh ngang dẫn xuất theo phiếu cha
BANG_PHAN_MANH_DAN_XUAT = {
    "ChiTietHoaDon": ("HoaDon", "maHD"),
    "ChiTietPhieuNhap": ("PhieuNhap", "maPhieuNhap"),
    "ChiTietKiemKe": ("PhieuKiemKe", "maPhieuKK"),
    "ChiTietChuyenKho": ("PhieuChuyenKho", "maPhieuChuyen"),
}

# Ràng buộc khóa ngoại (FK): {collection: [(truong_fk, collection_cha, truong_cha)]}
RANG_BUOC_FK: dict[str, list[tuple[str, str, str]]] = {
    "NhanVien": [("maCN", "ChiNhanh", "maCN"), ("maCV", "ChucVu", "maCV")],
    "DanhMuc": [("maDanhMucCha", "DanhMuc", "maDanhMuc")],
    "SanPham": [("maDanhMuc", "DanhMuc", "maDanhMuc")],
    "BienTheSanPham": [("maSP", "SanPham", "maSP")],
    "KhachHang": [("maHang", "HangThanhVien", "maHang")],
    "HoaDon": [("maCN", "ChiNhanh", "maCN"), ("maKH", "KhachHang", "maKH")],
    "ChiTietHoaDon": [("maSKU", "BienTheSanPham", "maSKU")],
    "PhieuChuyenKho": [("maCNXuat", "ChiNhanh", "maCN"), ("maCNNhap", "ChiNhanh", "maCN")],
    "ChiTietChuyenKho": [("maSKU", "BienTheSanPham", "maSKU")],
    "PhieuNhap": [("maCN", "ChiNhanh", "maCN"), ("maNCC", "NhaCungCap", "maNCC")],
    "ChiTietPhieuNhap": [("maSKU", "BienTheSanPham", "maSKU")],
    "PhieuKiemKe": [("maCN", "ChiNhanh", "maCN")],
    "ChiTietKiemKe": [("maSKU", "BienTheSanPham", "maSKU")],
    "TonKhoChiNhanh": [("maCN", "ChiNhanh", "maCN"), ("maSKU", "BienTheSanPham", "maSKU")],
}

MAU = {
    "xanh_dam": "#155D86", "xanh": "#176B96", "xanh_sang": "#EAF3F9",
    "xanh_nhat": "#F3F7FB", "nen": "#F4F5F9", "trang": "#FFFFFF",
    "chu": "#263746", "chu_phu": "#7A8792", "vien": "#E1E6EB",
    "xanh_la": "#23866B", "cam": "#D58A2A", "do": "#C65353",
}


def truong(
    ma: str,
    nhan: str,
    kieu: str = "text",
    bat_buoc: bool = False,
    rang_buoc_so: str | None = None,
    mac_dinh: Any = None,
):
    """Định nghĩa trường theo đúng ERD: (ma, nhan, kieu, bat_buoc, rang_buoc_so, mac_dinh)."""
    return (ma, nhan, kieu, bat_buoc, rang_buoc_so, mac_dinh)


# Mô hình đúng theo báo cáo Chương 3: 18 bảng nguồn -> 13 collection đích.
# 5 cặp cha-chi tiết được nhúng (Embedded): SanPham.bienThe, HoaDon.chiTiet,
# PhieuNhap.chiTiet, PhieuChuyenKho.chiTiet, PhieuKiemKe.chiTiet.
# Các collection dùng chung giữ riêng và liên kết bằng mã tham chiếu (Reference).
# TonKhoChiNhanh giữ độc lập (cặp chi nhánh - SKU).
MODULES: dict[str, dict[str, Any]] = {
    "ton_kho": {
        "nhom": "KHO VẬN & PHÂN TÁN", "ten": "Tồn kho chi nhánh", "collection": "TonKhoChiNhanh", "ma": None,
        "mo_ta": "Phân mảnh ngang theo MaCN (CN_Q10, CN_Q05, CN_GOV).", "nut_them": "Thêm dòng tồn kho",
        "fields": [
            truong("maCN", "Mã chi nhánh (CN_Q10/CN_Q05/CN_GOV)", "text", True),
            truong("maSKU", "Mã SKU", "text", True),
            truong("soLuongTon", "Số lượng tồn (>= 0)", "int", True, ">=", 0),
            truong("soLuongDangChuyen", "Số lượng đang chuyển (>= 0)", "int", False, ">=", 0),
            truong("dinhMucMin", "Định mức tối thiểu (>= 0)", "int", False, ">=", 5),
            truong("giaVonBinhQuan", "Giá vốn bình quân (>= 0)", "decimal", False, ">=", "0"),
        ],
        "hien": ["maCN", "maSKU", "soLuongTon", "soLuongDangChuyen", "dinhMucMin", "giaVonBinhQuan"],
    },
    "san_pham": {
        "nhom": "SẢN PHẨM (NHÂN BẢN)", "ten": "Sản phẩm", "collection": "SanPham", "ma": "maSP",
        "mo_ta": "Nhân bản toàn phần (Replica) tại cả 3 Site.", "nut_them": "Thêm sản phẩm",
        "fields": [
            truong("maSP", "Mã sản phẩm", "text", True),
            truong("maDanhMuc", "Mã danh mục", "int", True),
            truong("tenSP", "Tên sản phẩm", "text", True),
            truong("chatLieu", "Chất liệu"),
            truong("trangThai", "Trạng thái (true/false)", "bool", False, None, True),
        ],
        "hien": ["maSP", "tenSP", "maDanhMuc", "chatLieu", "trangThai"],
    },
    "bien_the": {
        "nhom": "SẢN PHẨM (NHÂN BẢN)", "ten": "Biến thể sản phẩm (SKU)", "collection": "BienTheSanPham", "ma": "maSKU",
        "mo_ta": "Nhân bản toàn phần (Replica) tại cả 3 Site.", "nut_them": "Thêm biến thể",
        "fields": [
            truong("maSKU", "Mã SKU", "text", True),
            truong("maSP", "Mã sản phẩm", "text", True),
            truong("maVach", "Mã vạch (duy nhất)", "text", True),
            truong("mauSac", "Màu sắc", "text", True),
            truong("size", "Kích cỡ (S/M/L/XL)", "text", True),
            truong("giaVonChuan", "Giá vốn chuẩn (>= 0)", "decimal", True, ">=", "0"),
            truong("giaNiemYet", "Giá niêm yết (> 0)", "decimal", True, ">"),
        ],
        "hien": ["maSKU", "maSP", "maVach", "mauSac", "size", "giaNiemYet"],
    },
    "danh_muc": {
        "nhom": "SẢN PHẨM (NHÂN BẢN)", "ten": "Danh mục sản phẩm", "collection": "DanhMuc", "ma": "maDanhMuc",
        "mo_ta": "Nhân bản toàn phần tại 3 Site (hỗ trợ danh mục cha - con).", "nut_them": "Thêm danh mục",
        "fields": [
            truong("maDanhMuc", "Mã danh mục", "int", True),
            truong("maDanhMucCha", "Mã danh mục cha (để trống nếu là gốc)", "int"),
            truong("tenDanhMuc", "Tên danh mục", "text", True),
        ],
        "hien": ["maDanhMuc", "maDanhMucCha", "tenDanhMuc"],
    },
    "hoa_don": {
        "nhom": "BÁN HÀNG", "ten": "Hóa đơn", "collection": "HoaDon", "ma": "maHD",
        "mo_ta": "Phân mảnh ngang theo MaCN phát sinh hóa đơn.", "nut_them": "Thêm hóa đơn",
        "fields": [
            truong("maHD", "Mã hóa đơn", "text", True),
            truong("maCN", "Mã chi nhánh", "text", True),
            truong("maNV", "Mã nhân viên", "text", True),
            truong("maKH", "Mã khách hàng (để trống nếu khách lẻ)"),
            truong("maHDGoc", "Mã hóa đơn gốc / đổi trả"),
            truong("ngayLap", "Ngày lập (YYYY-MM-DD)", "date", True),
            truong("tongTienHang", "Tổng tiền hàng (>= 0)", "decimal", True, ">=", "0"),
            truong("chietKhau", "Chiết khấu (>= 0)", "decimal", False, ">=", "0"),
            truong("tongThanhToan", "Tổng thanh toán (>= 0)", "decimal", True, ">=", "0"),
            truong("phuongThucTT", "Phương thức TT (Tiền mặt/CK/Thẻ)", "text", True),
            truong("trangThai", "Trạng thái (1:OK, 2:Đổi trả, 3:Hủy)", "int", True, ">=", 1),
            truong("ghiChu", "Ghi chú đơn hàng / đổi trả"),
        ],

        "hien": ["maHD", "maKH", "maNV", "maCN", "tongThanhToan", "trangThai"],
    },
    "chi_tiet_hoa_don": {
        "nhom": "BÁN HÀNG", "ten": "Chi tiết hóa đơn", "collection": "ChiTietHoaDon", "ma": None,
        "mo_ta": "Phân mảnh dẫn xuất cùng Site với HoaDon cha.", "nut_them": "Thêm chi tiết hóa đơn",
        "fields": [
            truong("maHD", "Mã hóa đơn", "text", True),
            truong("maSKU", "Mã SKU", "text", True),
            truong("soLuong", "Số lượng (> 0)", "int", True, ">"),
            truong("donGiaBan", "Đơn giá bán (>= 0)", "decimal", True, ">="),
            truong("giamGiaDong", "Giảm giá dòng (>= 0)", "decimal", False, ">=", "0"),
        ],
        "hien": ["maHD", "maSKU", "soLuong", "donGiaBan", "giamGiaDong"],
    },
    "khach_hang": {
        "nhom": "BÁN HÀNG", "ten": "Khách hàng", "collection": "KhachHang", "ma": "maKH",
        "mo_ta": "Nhân bản toàn phần để tích điểm tại mọi chi nhánh.", "nut_them": "Thêm khách hàng",
        "fields": [
            truong("maKH", "Mã khách hàng", "text", True),
            truong("maHang", "Mã hạng thành viên", "text", True),
            truong("hoTen", "Họ tên", "text", True),
            truong("sdt", "Số điện thoại (duy nhất)", "text", True),
            truong("diemTichLuy", "Điểm tích lũy (>= 0)", "int", False, ">=", 0),
            truong("ghiChuSoThich", "Ghi chú / Sở thích"),
        ],
        "hien": ["maKH", "hoTen", "sdt", "maHang", "diemTichLuy"],
    },
    "hang_thanh_vien": {
        "nhom": "BÁN HÀNG", "ten": "Hạng thành viên", "collection": "HangThanhVien", "ma": "maHang",
        "mo_ta": "Nhân bản toàn phần tại cả 3 Site.", "nut_them": "Thêm hạng thành viên",
        "fields": [
            truong("maHang", "Mã hạng", "text", True),
            truong("tenHang", "Tên hạng", "text", True),
            truong("diemToiThieu", "Điểm tối thiểu (>= 0)", "int", True, ">=", 0),
            truong("phanTramGiam", "Phần trăm giảm (>= 0)", "decimal", False, ">=", "0"),
        ],
        "hien": ["maHang", "tenHang", "diemToiThieu", "phanTramGiam"],
    },
    "phieu_nhap": {
        "nhom": "KHO VẬN & PHÂN TÁN", "ten": "Phiếu nhập hàng", "collection": "PhieuNhap", "ma": "maPhieuNhap",
        "mo_ta": "Phân mảnh ngang theo MaCN nhận hàng.", "nut_them": "Thêm phiếu nhập",
        "fields": [
            truong("maPhieuNhap", "Mã phiếu nhập", "text", True),
            truong("maCN", "Mã chi nhánh", "text", True),
            truong("maNCC", "Mã nhà cung cấp", "text", True),
            truong("maNV", "Mã nhân viên", "text", True),
            truong("ngayNhap", "Ngày nhập (YYYY-MM-DD)", "date", True),
            truong("tongTienNhap", "Tổng tiền nhập (>= 0)", "decimal", True, ">=", "0"),
            truong("trangThai", "Trạng thái (0:Nhập, 1:Hoàn tất, 2:Hủy)", "int", True, ">=", 0),
        ],
        "hien": ["maPhieuNhap", "maCN", "maNCC", "maNV", "ngayNhap", "tongTienNhap", "trangThai"],
    },
    "chi_tiet_phieu_nhap": {
        "nhom": "KHO VẬN & PHÂN TÁN", "ten": "Chi tiết phiếu nhập", "collection": "ChiTietPhieuNhap", "ma": None,
        "mo_ta": "Phân mảnh dẫn xuất cùng Site với PhieuNhap cha.", "nut_them": "Thêm chi tiết phiếu nhập",
        "fields": [
            truong("maPhieuNhap", "Mã phiếu nhập", "text", True),
            truong("maSKU", "Mã SKU", "text", True),
            truong("soLuongNhap", "Số lượng nhập (> 0)", "int", True, ">"),
            truong("donGiaNhap", "Đơn giá nhập (>= 0)", "decimal", True, ">="),
        ],
        "hien": ["maPhieuNhap", "maSKU", "soLuongNhap", "donGiaNhap"],
    },
    "chuyen_kho": {
        "nhom": "KHO VẬN & PHÂN TÁN", "ten": "Phiếu chuyển kho", "collection": "PhieuChuyenKho", "ma": "maPhieuChuyen",
        "mo_ta": "Phân mảnh ngang theo MaCNXuat (ràng buộc MaCNNhap <> MaCNXuat).", "nut_them": "Thêm phiếu chuyển kho",
        "fields": [
            truong("maPhieuChuyen", "Mã phiếu chuyển", "text", True),
            truong("maCNXuat", "Mã chi nhánh xuất", "text", True),
            truong("maCNNhap", "Mã chi nhánh nhận (khác CN xuất)", "text", True),
            truong("maNVXuat", "Mã nhân viên xuất", "text", True),
            truong("maNVNhan", "Mã nhân viên nhận (để trống khi đang chuyển)"),
            truong("ngayXuat", "Ngày xuất (YYYY-MM-DD)", "date", True),
            truong("ngayNhan", "Ngày nhận (YYYY-MM-DD)", "date"),
            truong("trangThai", "Trạng thái (1:Đang chuyển, 2:Đã nhận)", "int", True, ">=", 1),
        ],
        "hien": ["maPhieuChuyen", "maCNXuat", "maCNNhap", "maNVXuat", "ngayXuat", "trangThai"],
    },
    "chi_tiet_chuyen_kho": {
        "nhom": "KHO VẬN & PHÂN TÁN", "ten": "Chi tiết chuyển kho", "collection": "ChiTietChuyenKho", "ma": None,
        "mo_ta": "Phân mảnh dẫn xuất cùng Site với PhieuChuyenKho cha.", "nut_them": "Thêm chi tiết chuyển kho",
        "fields": [
            truong("maPhieuChuyen", "Mã phiếu chuyển", "text", True),
            truong("maSKU", "Mã SKU", "text", True),
            truong("soLuongXuat", "Số lượng xuất (> 0)", "int", True, ">"),
            truong("soLuongThucNhan", "Số lượng thực nhận (>= 0)", "int", False, ">=", 0),
            truong("ghiChuLech", "Ghi chú chênh lệch"),
        ],
        "hien": ["maPhieuChuyen", "maSKU", "soLuongXuat", "soLuongThucNhan", "ghiChuLech"],
    },
    "kiem_ke": {
        "nhom": "KHO VẬN & PHÂN TÁN", "ten": "Phiếu kiểm kê", "collection": "PhieuKiemKe", "ma": "maPhieuKK",
        "mo_ta": "Phân mảnh ngang theo MaCN kiểm kê.", "nut_them": "Thêm phiếu kiểm kê",
        "fields": [
            truong("maPhieuKK", "Mã phiếu kiểm kê", "text", True),
            truong("maCN", "Mã chi nhánh", "text", True),
            truong("maNV", "Mã nhân viên", "text", True),
            truong("ngayKiemKe", "Ngày kiểm kê (YYYY-MM-DD)", "date", True),
            truong("trangThai", "Trạng thái (0:Đang kiểm, 1:Đã cân)", "int", True, ">=", 0),
            truong("ghiChu", "Ghi chú đợt kiểm kê"),
        ],
        "hien": ["maPhieuKK", "maCN", "maNV", "ngayKiemKe", "trangThai"],
    },
    "chi_tiet_kiem_ke": {
        "nhom": "KHO VẬN & PHÂN TÁN", "ten": "Chi tiết kiểm kê", "collection": "ChiTietKiemKe", "ma": None,
        "mo_ta": "Phân mảnh dẫn xuất cùng Site với PhieuKiemKe cha.", "nut_them": "Thêm chi tiết kiểm kê",
        "fields": [
            truong("maPhieuKK", "Mã phiếu kiểm kê", "text", True),
            truong("maSKU", "Mã SKU", "text", True),
            truong("tonHeThong", "Tồn hệ thống", "int", True),
            truong("tonThucTe", "Tồn thực tế (>= 0)", "int", True, ">="),
            truong("lyDoLech", "Lý do chênh lệch"),
        ],
        "hien": ["maPhieuKK", "maSKU", "tonHeThong", "tonThucTe", "lyDoLech"],
    },
    "nhan_vien": {
        "nhom": "DANH MỤC HỆ THỐNG", "ten": "Nhân viên", "collection": "NhanVien", "ma": "maNV",
        "mo_ta": "Phân mảnh ngang theo MaCN làm việc.", "nut_them": "Thêm nhân viên",
        "fields": [
            truong("maNV", "Mã nhân viên", "text", True),
            truong("maCN", "Mã chi nhánh", "text", True),
            truong("maCV", "Mã chức vụ", "text", True),
            truong("hoTen", "Họ tên", "text", True),
            truong("cccd", "CCCD (duy nhất)", "text", True),
            truong("luongThucTe", "Lương thực tế (>= 0)", "decimal", True, ">="),
            truong("trangThai", "Trạng thái (true/false)", "bool", False, None, True),
        ],
        "hien": ["maNV", "hoTen", "maCN", "maCV", "cccd", "luongThucTe", "trangThai"],
    },
    "chuc_vu": {
        "nhom": "DANH MỤC HỆ THỐNG", "ten": "Chức vụ", "collection": "ChucVu", "ma": "maCV",
        "mo_ta": "Nhân bản toàn phần tại cả 3 Site.", "nut_them": "Thêm chức vụ",
        "fields": [
            truong("maCV", "Mã chức vụ", "text", True),
            truong("tenCV", "Tên chức vụ", "text", True),
            truong("luongCB", "Lương cơ bản (> 0)", "decimal", True, ">"),
            truong("phuCap", "Phụ cấp (>= 0)", "decimal", False, ">=", "0"),
        ],
        "hien": ["maCV", "tenCV", "luongCB", "phuCap"],
    },
    "chi_nhanh": {
        "nhom": "DANH MỤC HỆ THỐNG", "ten": "Chi nhánh", "collection": "ChiNhanh", "ma": "maCN",
        "mo_ta": "Nhân bản toàn phần tại cả 3 Site.", "nut_them": "Thêm chi nhánh",
        "fields": [
            truong("maCN", "Mã chi nhánh", "text", True),
            truong("tenCN", "Tên chi nhánh", "text", True),
            truong("diaChi", "Địa chỉ", "text", True),
            truong("loaiCN", "Loại CN (1:HQ, 2:Store, 3:Kho)", "int", True, ">=", 2),
            truong("trangThai", "Trạng thái (true/false)", "bool", False, None, True),
        ],
        "hien": ["maCN", "tenCN", "diaChi", "loaiCN", "trangThai"],
    },
    "nha_cung_cap": {
        "nhom": "DANH MỤC HỆ THỐNG", "ten": "Nhà cung cấp", "collection": "NhaCungCap", "ma": "maNCC",
        "mo_ta": "Nhân bản toàn phần tại cả 3 Site.", "nut_them": "Thêm nhà cung cấp",
        "fields": [
            truong("maNCC", "Mã nhà cung cấp", "text", True),
            truong("tenNCC", "Tên nhà cung cấp", "text", True),
            truong("sdt", "Số điện thoại", "text", True),
            truong("diaChi", "Địa chỉ"),
        ],
        "hien": ["maNCC", "tenNCC", "sdt", "diaChi"],
    },
    # Phần hợp nhất dữ liệu phi cấu trúc (MongoDB): metadata + file (GridFS) liên kết bản ghi nghiệp vụ.
    "tai_lieu": {
        "nhom": "DỮ LIỆU PHI CẤU TRÚC", "ten": "Tài liệu / ghi chú / log", "collection": "TaiLieu", "ma": "maTaiLieu",
        "mo_ta": "Lưu dữ liệu phi cấu trúc (ghi chú/log/file/ảnh) và liên kết với dữ liệu có cấu trúc qua loaiDoiTuong + maDoiTuong.",
        "nut_them": "Thêm tài liệu",
        "fields": [
            truong("maTaiLieu", "Mã tài liệu", "text", True),
            truong("loaiDoiTuong", "Loại đối tượng nghiệp vụ (SanPham/HoaDon/...)", "text", True),
            truong("maDoiTuong", "Mã đối tượng nghiệp vụ", "text", True),
            truong("loaiNoiDung", "Loại nội dung (text/note/log/image/pdf/file)", "text", True),
            truong("tieuDe", "Tiêu đề / mô tả", "text", True),
            truong("noiDungText", "Nội dung text / ghi chú / log"),
            truong("tenFile", "Tên file"),
            truong("mimeType", "MIME type"),
            truong("kichThuoc", "Kích thước (bytes)", "int"),
            truong("gridFsId", "GridFS file ID"),
            truong("tags", "Tags (phân cách dấu phẩy)", "tags"),
            truong("nguoiTao", "Người tạo / nguồn"),
        ],
        "hien": ["maTaiLieu", "loaiDoiTuong", "maDoiTuong", "loaiNoiDung", "tieuDe", "tenFile", "updatedAt"],
    },
}

NHOM_HIEN_THI = [
    ("TỔNG QUAN & PHÂN TÁN", [
        ("home", "Trang chủ (3 Site)"),
        ("tra_cuu_phan_tan", "Tra cứu SP & Điều chuyển"),
    ]),
    ("SẢN PHẨM (NHÂN BẢN)", [(k, v["ten"]) for k, v in MODULES.items() if v["nhom"] == "SẢN PHẨM (NHÂN BẢN)"]),
    ("KHO VẬN & PHÂN TÁN", [(k, v["ten"]) for k, v in MODULES.items() if v["nhom"] == "KHO VẬN & PHÂN TÁN"]),
    ("BÁN HÀNG", [(k, v["ten"]) for k, v in MODULES.items() if v["nhom"] == "BÁN HÀNG"]),
    ("DANH MỤC HỆ THỐNG", [(k, v["ten"]) for k, v in MODULES.items() if v["nhom"] == "DANH MỤC HỆ THỐNG"]),
    ("DỮ LIỆU PHI CẤU TRÚC", [(k, v["ten"]) for k, v in MODULES.items() if v["nhom"] == "DỮ LIỆU PHI CẤU TRÚC"]),
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def tao_mat_khau_hash(mat_khau: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    ma_hash = hashlib.pbkdf2_hmac("sha256", mat_khau.encode("utf-8"), salt, SO_VONG_HASH)
    return salt.hex(), ma_hash.hex()


def kiem_tra_mat_khau(mat_khau: str, salt_hex: str, hash_luu: str) -> bool:
    _, hash_moi = tao_mat_khau_hash(mat_khau, salt_hex)
    return hmac.compare_digest(hash_moi, hash_luu)

def bo_dau_tieng_viet(text: str) -> str:
    if not text:
        return ""
    text = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower().strip()


def tao_ma_tai_lieu() -> str:
    return "TL" + datetime.now().strftime("%Y%m%d%H%M%S") + secrets.token_hex(2).upper()


def xac_dinh_loai_noi_dung(path: str, mime_type: str | None = None) -> str:
    mime = (mime_type or "").lower()
    ext = Path(path).suffix.lower()
    if mime.startswith("image/") or ext in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}:
        return "image"
    if mime == "application/pdf" or ext == ".pdf":
        return "pdf"
    if mime.startswith("text/") or ext in {".txt", ".log", ".md", ".csv", ".json", ".xml"}:
        return "text"
    return "file"


def mo_file_he_thong(path: str) -> None:
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def tao_search_khong_dau(ma_module: str, du_lieu: dict[str, Any]) -> str | None:
    """Tạo chuỗi tìm kiếm không dấu từ các trường văn bản/bán cấu trúc."""
    truong_nguon = {
        "san_pham": ("tenSP", "chatLieu", "moTaChiTiet", "tags", "ghiChuBaoQuan"),
        "khach_hang": ("hoTen", "ghiChuSoThich"),
        "hoa_don": ("maHD", "ghiChu"),
        "kiem_ke": ("maPhieuKK", "ghiChu"),
        "tai_lieu": ("tieuDe", "tenFile", "noiDungText", "tags", "loaiDoiTuong", "maDoiTuong", "nguoiTao"),
    }.get(ma_module)
    if not truong_nguon:
        return None
    cac_phan = []
    for k in truong_nguon:
        val = du_lieu.get(k)
        if isinstance(val, list):
            cac_phan.extend(str(x) for x in val if x)
        elif val:
            cac_phan.append(str(val))
    return bo_dau_tieng_viet(" ".join(cac_phan))

def chuyen_gia_tri(field_def, raw: str):
    key, label, kind, required, rang_buoc_so, mac_dinh = field_def
    value = raw.strip()
    if not value:
        if mac_dinh is not None:
            if kind == "decimal":
                return Decimal128(str(mac_dinh))
            return mac_dinh
        if required:
            raise ValueError(f"Trường '{label}' không được để trống (NOT NULL).")
        return None

    try:
        if kind == "int":
            num = int(value)
            if rang_buoc_so == ">" and num <= 0:
                raise ValueError(f"'{label}' phải lớn hơn 0 (CHECK > 0).")
            if rang_buoc_so == ">=" and num < 0:
                raise ValueError(f"'{label}' không được nhỏ hơn 0 (CHECK >= 0).")
            return num
        if kind == "decimal":
            try:
                dec = Decimal(value.replace(",", "."))
            except (InvalidOperation, ValueError) as exc:
                raise ValueError(f"'{label}' phải là số thập phân hợp lệ.") from exc
            if rang_buoc_so == ">" and dec <= 0:
                raise ValueError(f"'{label}' phải lớn hơn 0 (CHECK > 0).")
            if rang_buoc_so == ">=" and dec < 0:
                raise ValueError(f"'{label}' không được nhỏ hơn 0 (CHECK >= 0).")
            return Decimal128(dec)
        if kind == "bool":
            v = value.lower()
            if v in ("true", "1", "co", "có", "yes", "hoat dong", "hoạt động"):
                return True
            if v in ("false", "0", "khong", "không", "no", "ngung", "ngừng hoạt động"):
                return False
            raise ValueError(f"'{label}' chỉ nhận true/false hoặc có/không.")
        if kind == "date":
            for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
                try:
                    return datetime.strptime(value, fmt)
                except ValueError:
                    continue
            raise ValueError(f"'{label}' phải có dạng YYYY-MM-DD hoặc DD/MM/YYYY.")
        if kind == "tags":
            return [t.strip().lower() for t in value.split(",") if t.strip()]
        if kind == "json_list":
            import json as _json
            try:
                parsed = _json.loads(value)
            except Exception as exc:
                raise ValueError(f"'{label}' phải là JSON array hợp lệ. Ví dụ: [{{\"maSKU\":\"SKU0001\",\"soLuong\":1}}]") from exc
            if not isinstance(parsed, list):
                raise ValueError(f"'{label}' phải là JSON array (bắt đầu bằng [ ... ]).")
            return parsed
        return value
    except ValueError as exc:
        if str(exc).startswith("'") or str(exc).startswith("Trường"):
            raise
        raise ValueError(f"'{label}' không đúng kiểu dữ liệu ({kind}).") from exc


def hien_thi_gia_tri(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, bool):
        return "Có" if value else "Không"
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, list):
        # Mảng nhúng (bienThe/chiTiet) hiển thị gọn, đúng tinh thần document nhúng báo cáo.
        if len(value) == 0:
            return "[] (0)"
        if isinstance(value[0], dict):
            return f"[{len(value)} mục]"
        return ", ".join(str(x) for x in value)
    if isinstance(value, dict):
        return "{...}"
    return str(value)


class BoDieuPhoiPhanTan:
    """Tầng DDBMS quản lý 3 Site vật lý: Phân mảnh ngang + Nhân bản Read-One / Write-All."""

    def __init__(self, env_dict: dict[str, str | None]):
        self.clients: dict[str, MongoClient] = {}
        self.dbs: dict[str, Any] = {}
        self.trang_thai_site: dict[str, bool] = {}
        self.site_hien_tai: str = "CN_Q10"

        for ma_cn, info in CAUHINH_SITES.items():
            uri = (env_dict.get(info["uri_env"]) or "").strip()
            db_name = (env_dict.get(info["db_env"]) or "").strip()
            if not uri or not db_name:
                raise ValueError(
                    f"Thiếu {info['uri_env']} hoặc {info['db_env']} trong file .env.\n"
                    "Hãy cấu hình đủ 3 Site: CN_Q10, CN_Q05, CN_GOV."
                )
            client = MongoClient(uri, serverSelectionTimeoutMS=3000)
            self.clients[ma_cn] = client
            self.dbs[ma_cn] = client[db_name]
            self.trang_thai_site[ma_cn] = self.kiem_tra_site(ma_cn)

        if not any(self.trang_thai_site.values()):
            raise ConnectionError("Không kết nối được tới bất kỳ Site MongoDB nào!")

        for ma_cn, ok in self.trang_thai_site.items():
            if ok:
                self.site_hien_tai = ma_cn
                break

    def kiem_tra_site(self, ma_cn: str) -> bool:
        try:
            self.clients[ma_cn].admin.command("ping")
            self.trang_thai_site[ma_cn] = True
            return True
        except (ServerSelectionTimeoutError, PyMongoError):
            self.trang_thai_site[ma_cn] = False
            return False

    def chon_site(self, ma_cn: str):
        if ma_cn != "ALL" and ma_cn not in CAUHINH_SITES:
            raise ValueError(f"Mã Site không hợp lệ: {ma_cn}")
        self.site_hien_tai = ma_cn

    def lay_site_online_dau_tien(self) -> str:
        if self.site_hien_tai != "ALL" and self.kiem_tra_site(self.site_hien_tai):
            return self.site_hien_tai
        for ma_cn in CAUHINH_SITES:
            if self.kiem_tra_site(ma_cn):
                return ma_cn
        raise ConnectionError("Tất cả 3 Site đều đang mất kết nối!")

    def lay_db_site(self, ma_cn: str):
        if ma_cn not in self.dbs:
            raise ValueError(f"Mã chi nhánh '{ma_cn}' không thuộc hệ thống 3 Site {list(CAUHINH_SITES)}.")
        if not self.kiem_tra_site(ma_cn):
            raise ConnectionError(f"{CAUHINH_SITES[ma_cn]['ten']} ({ma_cn}) đang ngoại tuyến (OFFLINE).")
        return self.dbs[ma_cn]
    def tao_index_tat_ca_site(self):
        for ma_cn in CAUHINH_SITES:
            if not self.kiem_tra_site(ma_cn):
                continue
            db = self.dbs[ma_cn]

            # Index chính cho từng collection
            for cfg in MODULES.values():
                col = db[cfg["collection"]]
                key = cfg.get("ma")
                try:
                    if key:
                        col.create_index([(key, ASCENDING)], unique=True, sparse=True)
                    elif cfg["collection"] == "TonKhoChiNhanh":
                        col.create_index([("maCN", ASCENDING), ("maSKU", ASCENDING)], unique=True)
                        col.create_index([("maSKU", ASCENDING), ("maCN", ASCENDING)])
                    else:
                        keys = {
                            "ChiTietHoaDon": ("maHD", "maSKU"),
                            "ChiTietPhieuNhap": ("maPhieuNhap", "maSKU"),
                            "ChiTietChuyenKho": ("maPhieuChuyen", "maSKU"),
                            "ChiTietKiemKe": ("maPhieuKK", "maSKU"),
                        }.get(cfg["collection"])
                        if keys:
                            col.create_index([(keys[0], ASCENDING), (keys[1], ASCENDING)], unique=True)
                except PyMongoError as exc:
                    print(f"[{ma_cn}] Lỗi tạo index {cfg['collection']}: {exc}")

            # Index phụ
            for col_name, idx_spec, kwargs in (
                ("BienTheSanPham", [("maVach", ASCENDING)], {"unique": True, "sparse": True}),
                ("NhanVien", [("cccd", ASCENDING)], {"unique": True, "sparse": True}),
                ("KhachHang", [("sdt", ASCENDING)], {"unique": True, "sparse": True}),
                ("HoaDon", [("maCN", ASCENDING), ("ngayLap", DESCENDING)], {}),
                ("PhieuChuyenKho", [("maNVNhan", ASCENDING)], {"sparse": True}),
                ("TaiKhoan", [("tenDangNhap", ASCENDING)], {"unique": True}),
                ("TaiKhoan", [("email", ASCENDING)], {"unique": True}),
            ):
                try:
                    db[col_name].create_index(idx_spec, **kwargs)
                except PyMongoError as exc:
                    print(f"[{ma_cn}] Lỗi index phụ {col_name}: {exc}")

            # Text Index cho Full-Text Search (đặt CUỐI CÙNG, vẫn trong for ma_cn)
            text_indexes = {
                "SanPham": (
                    [("tenSP", TEXT), ("tags", TEXT), ("moTaChiTiet", TEXT),
                     ("chatLieu", TEXT), ("ghiChuBaoQuan", TEXT), ("searchKhongDau", TEXT)],
                    {"tenSP": 10, "tags": 6, "chatLieu": 4, "moTaChiTiet": 3, "searchKhongDau": 2},
                ),
                "KhachHang": (
                    [("hoTen", TEXT), ("ghiChuSoThich", TEXT), ("searchKhongDau", TEXT)],
                    {"hoTen": 8, "ghiChuSoThich": 5, "searchKhongDau": 2},
                ),
                "HoaDon": (
                    [("maHD", TEXT), ("ghiChu", TEXT)],
                    {"maHD": 8, "ghiChu": 4},
                ),
                "PhieuKiemKe": (
                    [("maPhieuKK", TEXT), ("ghiChu", TEXT)],
                    {"maPhieuKK": 8, "ghiChu": 4},
                ),
                "TaiLieu": (
                    [("tieuDe", TEXT), ("tenFile", TEXT), ("noiDungText", TEXT),
                     ("tags", TEXT), ("loaiDoiTuong", TEXT), ("maDoiTuong", TEXT), ("nguoiTao", TEXT),("searchKhongDau", TEXT)],
                    {"tieuDe": 10, "tenFile": 8, "noiDungText": 6, "tags": 4, "loaiDoiTuong": 3, "maDoiTuong": 2, "nguoiTao": 1, "searchKhongDau": 2},
                ),
            }
            for col_name, (fields_idx, weights_idx) in text_indexes.items():
                try:
                    db[col_name].create_index(
                        fields_idx,
                        name=f"idx_{col_name.lower()}_fulltext",
                        default_language="none",
                        weights=weights_idx,
                    )
                except PyMongoError as exc:
                    print(f"[{ma_cn}] Lỗi Text Index {col_name}: {exc}")
    def bo_sung_truong_phi_cau_truc(self):
        """Bổ sung trường phi cấu trúc và searchKhongDau cho document cũ trên tất cả Site."""
        for ma_cn in CAUHINH_SITES:
            if not self.kiem_tra_site(ma_cn):
                continue
            db = self.dbs[ma_cn]
            try:
                for doc in db["SanPham"].find({"searchKhongDau": {"$exists": False}}):
                    cap_nhat = {
                        "moTaChiTiet": doc.get("moTaChiTiet", ""),
                        "tags": doc.get("tags", []),
                        "ghiChuBaoQuan": doc.get("ghiChuBaoQuan", ""),
                    }
                    doc_tam = {**doc, **cap_nhat}
                    cap_nhat["searchKhongDau"] = tao_search_khong_dau(
                        "san_pham", doc_tam
                    ) or ""
                    db["SanPham"].update_one({"_id": doc["_id"]}, {"$set": cap_nhat})

                for doc in db["KhachHang"].find({"searchKhongDau": {"$exists": False}}):
                    cap_nhat = {"ghiChuSoThich": doc.get("ghiChuSoThich", "")}
                    doc_tam = {**doc, **cap_nhat}
                    cap_nhat["searchKhongDau"] = tao_search_khong_dau(
                        "khach_hang", doc_tam
                    ) or ""
                    db["KhachHang"].update_one({"_id": doc["_id"]}, {"$set": cap_nhat})

                db["HoaDon"].update_many(
                    {"ghiChu": {"$exists": False}}, {"$set": {"ghiChu": ""}}
                )
                db["PhieuKiemKe"].update_many(
                    {"ghiChu": {"$exists": False}}, {"$set": {"ghiChu": ""}}
                )
            except PyMongoError as exc:
                print(f"[{ma_cn}] Không bổ sung được trường phi cấu trúc: {exc}")
    def kiem_tra_fk_va_nghiep_vu(self, collection_name: str, doc: dict[str, Any]):
        if collection_name == "PhieuChuyenKho":
            if doc.get("maCNXuat") == doc.get("maCNNhap"):
                raise ValueError("Mã chi nhánh nhận phải khác mã chi nhánh xuất (CHECK MaCNNhap <> MaCNXuat).")

        db_tra_cuu = self.lay_db_site(self.lay_site_online_dau_tien())
        for truong_fk, col_cha, truong_cha in RANG_BUOC_FK.get(collection_name, []):
            val = doc.get(truong_fk)
            if val is None or val == "":
                continue
            if col_cha in BANG_NHAN_BAN:
                if not db_tra_cuu[col_cha].find_one({truong_cha: val}):
                    raise ValueError(
                        f"Khóa ngoại không hợp lệ: '{truong_fk}={val}' chưa tồn tại trong {col_cha}."
                    )

    def xac_dinh_site_cho_ban_ghi(self, collection_name: str, doc: dict[str, Any]) -> list[str]:
        if collection_name in BANG_NHAN_BAN:
            return list(CAUHINH_SITES.keys())

        if collection_name in BANG_PHAN_MANH_CHINH:
            cot_cn = BANG_PHAN_MANH_CHINH[collection_name]
            ma_cn = str(doc.get(cot_cn, "")).strip()
            if ma_cn not in CAUHINH_SITES:
                raise ValueError(
                    f"Trường '{cot_cn}' phải thuộc 1 trong 3 Site phân tán: {list(CAUHINH_SITES.keys())}."
                )
            return [ma_cn]

        if collection_name in BANG_PHAN_MANH_DAN_XUAT:
            bang_cha, khoa_ket = BANG_PHAN_MANH_DAN_XUAT[collection_name]
            gia_tri = doc.get(khoa_ket)
            for ma_cn in CAUHINH_SITES:
                if self.kiem_tra_site(ma_cn) and self.dbs[ma_cn][bang_cha].find_one({khoa_ket: gia_tri}):
                    return [ma_cn]
            raise ValueError(
                f"Không tìm thấy phiếu cha {bang_cha}({khoa_ket}='{gia_tri}') trên cả 3 Site!"
            )

        return [self.lay_site_online_dau_tien()]

    def doc_danh_sach(self, collection_name: str, bo_loc: dict | None = None, limit: int = 3000) -> tuple[list[dict], str]:
        query = bo_loc or {}
        if collection_name in BANG_NHAN_BAN:
            target = self.lay_site_online_dau_tien()
            docs = list(self.dbs[target][collection_name].find(query).sort("_id", DESCENDING).limit(limit))
            for d in docs:
                d["_siteNguon"] = target
            return docs, f"Read-One tại {CAUHINH_SITES[target]['ten']} (Bản sao Replica)"

        if self.site_hien_tai != "ALL":
            db = self.lay_db_site(self.site_hien_tai)
            docs = list(db[collection_name].find(query).sort("_id", DESCENDING).limit(limit))
            for d in docs:
                d["_siteNguon"] = self.site_hien_tai
            return docs, f"Local Read tại {CAUHINH_SITES[self.site_hien_tai]['ten']}"

        ket_qua: list[dict] = []
        sites_ok: list[str] = []
        for ma_cn in CAUHINH_SITES:
            if self.kiem_tra_site(ma_cn):
                part = list(self.dbs[ma_cn][collection_name].find(query).sort("_id", DESCENDING).limit(limit))
                for d in part:
                    d["_siteNguon"] = ma_cn
                ket_qua.extend(part)
                sites_ok.append(ma_cn)
        return ket_qua, f"Global Union từ {len(sites_ok)} Site ({', '.join(sites_ok)})"

    def them_ban_ghi(self, collection_name: str, doc: dict[str, Any]) -> str:
        self.kiem_tra_fk_va_nghiep_vu(collection_name, doc)
        sites_dich = self.xac_dinh_site_cho_ban_ghi(collection_name, doc)
        now = utc_now()
        doc_ghi = {**doc, "createdAt": now, "updatedAt": now}

        if collection_name in BANG_NHAN_BAN:
            offline = [s for s in sites_dich if not self.kiem_tra_site(s)]
            if offline:
                raise ConnectionError(f"Không thể ghi Write-All vì các Site sau đang OFFLINE: {offline}")
            da_ghi: list[tuple[str, Any]] = []
            try:
                for s in sites_dich:
                    res = self.dbs[s][collection_name].insert_one(dict(doc_ghi))
                    da_ghi.append((s, res.inserted_id))
                    doc_ghi["_id"] = res.inserted_id
            except Exception:
                for s_done, oid in da_ghi:
                    self.dbs[s_done][collection_name].delete_one({"_id": oid})
                raise
            return f"Đã nhân bản (Write-All) đồng bộ xuống cả 3 Site: {', '.join(sites_dich)}."

        site = sites_dich[0]
        self.lay_db_site(site)[collection_name].insert_one(doc_ghi)
        return f"Đã định tuyến lưu phân mảnh vào {CAUHINH_SITES[site]['ten']} ({site})."

    def cap_nhat_ban_ghi(
        self, collection_name: str, doc_cu: dict[str, Any], du_lieu_moi: dict[str, Any], can_xoa: dict | None = None
    ) -> str:
        self.kiem_tra_fk_va_nghiep_vu(collection_name, du_lieu_moi)
        du_lieu_moi["updatedAt"] = utc_now()
        update_ops: dict[str, Any] = {"$set": du_lieu_moi}
        if can_xoa:
            update_ops["$unset"] = can_xoa

        if collection_name in BANG_NHAN_BAN:
            offline = [s for s in CAUHINH_SITES if not self.kiem_tra_site(s)]
            if offline:
                raise ConnectionError(f"Không thể cập nhật Write-All vì Site đang OFFLINE: {offline}")
            for s in CAUHINH_SITES:
                self.dbs[s][collection_name].update_one({"_id": doc_cu["_id"]}, update_ops)
            return "Đã cập nhật đồng bộ (Write-All) trên cả 3 Site."

        site_cu = doc_cu.get("_siteNguon") or self.xac_dinh_site_cho_ban_ghi(collection_name, doc_cu)[0]
        site_moi = self.xac_dinh_site_cho_ban_ghi(collection_name, du_lieu_moi)[0]

        if site_cu == site_moi:
            res = self.lay_db_site(site_cu)[collection_name].update_one({"_id": doc_cu["_id"]}, update_ops)
            if res.matched_count == 0:
                raise ValueError("Bản ghi không còn tồn tại tại Site gốc.")
            return f"Đã cập nhật cục bộ tại {CAUHINH_SITES[site_cu]['ten']}."

        # Đổi chi nhánh -> Di chuyển bản ghi sang Site mới (Insert mới + Delete cũ)
        ban_ghi_moi = {**du_lieu_moi, "_id": doc_cu["_id"], "createdAt": doc_cu.get("createdAt", utc_now())}
        self.lay_db_site(site_moi)[collection_name].insert_one(ban_ghi_moi)
        self.lay_db_site(site_cu)[collection_name].delete_one({"_id": doc_cu["_id"]})
        return f"Đã di chuyển phân mảnh từ {site_cu} sang {site_moi} (Fragment Migration)."

    def xoa_ban_ghi(self, collection_name: str, doc_cu: dict[str, Any]) -> str:
        if collection_name in BANG_NHAN_BAN:
            offline = [s for s in CAUHINH_SITES if not self.kiem_tra_site(s)]
            if offline:
                raise ConnectionError(f"Không thể xóa Write-All vì Site đang OFFLINE: {offline}")
            for s in CAUHINH_SITES:
                self.dbs[s][collection_name].delete_one({"_id": doc_cu["_id"]})
            return "Đã xóa đồng bộ trên cả 3 Site (Write-All)."

        site = doc_cu.get("_siteNguon") or self.xac_dinh_site_cho_ban_ghi(collection_name, doc_cu)[0]
        res = self.lay_db_site(site)[collection_name].delete_one({"_id": doc_cu["_id"]})
        if res.deleted_count == 0:
            raise ValueError("Không tìm thấy bản ghi để xóa.")
        return f"Đã xóa phân mảnh tại {CAUHINH_SITES[site]['ten']}."

    def tra_cuu_san_pham_toan_chuoi(self, ma_sku: str) -> dict[str, Any]:
        """Đọc thông tin sản phẩm cục bộ (Read-One) và quét tồn kho trên cả 3 Site (Global Read)."""
        site_goc = self.lay_site_online_dau_tien()
        db_goc = self.lay_db_site(site_goc)
        bien_the = db_goc["BienTheSanPham"].find_one({"maSKU": ma_sku})
        if not bien_the:
            raise ValueError(f"Không tìm thấy SKU '{ma_sku}' trong bản sao tại {site_goc}.")
        san_pham = db_goc["SanPham"].find_one({"maSP": bien_the.get("maSP")})

        ton_3_site = []
        for ma_cn, info in CAUHINH_SITES.items():
            if not self.kiem_tra_site(ma_cn):
                ton_3_site.append({
                    "maCN": ma_cn, "tenSite": info["ten"], "cheDo": "OFFLINE",
                    "soLuongTon": None, "soLuongDangChuyen": None, "dinhMucMin": None,
                })
                continue
            tk = self.dbs[ma_cn]["TonKhoChiNhanh"].find_one({"maCN": ma_cn, "maSKU": ma_sku})
            ton_3_site.append({
                "maCN": ma_cn,
                "tenSite": info["ten"],
                "cheDo": "Cục bộ (Local)" if ma_cn == site_goc else "Từ xa (Remote)",
                "soLuongTon": tk.get("soLuongTon", 0) if tk else 0,
                "soLuongDangChuyen": tk.get("soLuongDangChuyen", 0) if tk else 0,
                "dinhMucMin": tk.get("dinhMucMin", 5) if tk else 5,
            })
        return {"siteDoc": site_goc, "sanPham": san_pham, "bienThe": bien_the, "ton3Site": ton_3_site}

    def ban_nhanh_tai_site(self, ma_cn: str, ma_sku: str, so_luong: int) -> str:
        """Giao tác cục bộ tại 1 Site: Trừ tồn kho khi khách mua trực tiếp."""
        if so_luong <= 0:
            raise ValueError("Số lượng bán phải lớn hơn 0.")
        db = self.lay_db_site(ma_cn)
        res = db["TonKhoChiNhanh"].update_one(
            {"maCN": ma_cn, "maSKU": ma_sku, "soLuongTon": {"$gte": so_luong}},
            {"$inc": {"soLuongTon": -so_luong}, "$set": {"updatedAt": utc_now()}},
        )
        if res.modified_count != 1:
            raise ValueError(
                f"{CAUHINH_SITES[ma_cn]['ten']} không đủ {so_luong} sản phẩm '{ma_sku}'.\n"
                "Hãy xem bảng tồn kho 3 Site bên trên để điều chuyển từ chi nhánh còn hàng!"
            )
        return f"Bán cục bộ thành công {so_luong} x '{ma_sku}' tại {CAUHINH_SITES[ma_cn]['ten']} (Local Write)."

    def dieu_chuyen_lien_site(self, ma_cn_xuat: str, ma_cn_nhap: str, ma_sku: str, so_luong: int) -> str:
        """Giao tác phân tán 2 Site có hoàn tác (Rollback): Trừ Site xuất -> Cộng Site nhận."""
        if ma_cn_xuat == ma_cn_nhap:
            raise ValueError("Chi nhánh xuất và nhận phải khác nhau (CHECK MaCNNhap <> MaCNXuat).")
        if so_luong <= 0:
            raise ValueError("Số lượng điều chuyển phải lớn hơn 0.")

        db_xuat = self.lay_db_site(ma_cn_xuat)
        db_nhap = self.lay_db_site(ma_cn_nhap)

        res_xuat = db_xuat["TonKhoChiNhanh"].update_one(
            {"maCN": ma_cn_xuat, "maSKU": ma_sku, "soLuongTon": {"$gte": so_luong}},
            {"$inc": {"soLuongTon": -so_luong}, "$set": {"updatedAt": utc_now()}},
        )
        if res_xuat.modified_count != 1:
            raise ValueError(f"{CAUHINH_SITES[ma_cn_xuat]['ten']} không đủ {so_luong} sản phẩm '{ma_sku}' để xuất.")

        try:
            db_nhap["TonKhoChiNhanh"].update_one(
                {"maCN": ma_cn_nhap, "maSKU": ma_sku},
                {
                    "$inc": {"soLuongTon": so_luong},
                    "$set": {"updatedAt": utc_now()},
                    "$setOnInsert": {"soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("0"), "createdAt": utc_now()},
                },
                upsert=True,
            )
        except Exception:
            db_xuat["TonKhoChiNhanh"].update_one(
                {"maCN": ma_cn_xuat, "maSKU": ma_sku},
                {"$inc": {"soLuongTon": so_luong}},
            )
            raise

        return (
            f"Điều chuyển phân tán thành công {so_luong} x '{ma_sku}'\n"
            f"từ {CAUHINH_SITES[ma_cn_xuat]['ten']} ({ma_cn_xuat}) → {CAUHINH_SITES[ma_cn_nhap]['ten']} ({ma_cn_nhap})."
        )

    def dong_tat_ca(self):
        for client in self.clients.values():
            client.close()


class UngDungThoiTrang(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TEN_HE_THONG)
        self.geometry("1380x780")
        self.minsize(1140, 680)
        self.configure(bg=MAU["nen"])
        self.protocol("WM_DELETE_WINDOW", self.dong_ung_dung)

        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass
        self.cau_hinh_style()

        self.khung_hien_tai = None
        self.khung_noi_dung = None
        self.module_hien_tai = "home"
        self.tai_khoan_hien_tai = None
        self.documents_by_iid: dict[str, dict] = {}
        self.da_ket_noi = False
        self.ddb: BoDieuPhoiPhanTan | None = None

        try:
            self.ddb = BoDieuPhoiPhanTan(CAU_HINH_ENV)
            self.ddb.tao_index_tat_ca_site()
            self.ddb.bo_sung_truong_phi_cau_truc()
            self.da_ket_noi = True
        except (ServerSelectionTimeoutError, PyMongoError, ConnectionError, ValueError) as exc:
            messagebox.showerror(
                "Không kết nối được hệ thống 3 Site",
                f"Không thể khởi động tầng phân tán MongoDB.\n\nChi tiết: {exc}",
            )
            self.destroy()
            return

        site_dau = self.ddb.lay_site_online_dau_tien()
        if self.ddb.dbs[site_dau]["TaiKhoan"].count_documents({}) == 0:
            self.hien_trang_tao_quan_tri_dau_tien()
        else:
            self.hien_trang_dang_nhap()

    def cau_hinh_style(self):
        self.style.configure("Treeview", background=MAU["trang"], foreground=MAU["chu"],
                             rowheight=34, fieldbackground=MAU["trang"], font=("Segoe UI", 9))
        self.style.configure("Treeview.Heading", background=MAU["xanh_sang"], foreground=MAU["chu"],
                             font=("Segoe UI", 9, "bold"), padding=(8, 9), relief="flat")
        self.style.map("Treeview", background=[("selected", "#DCECF6")], foreground=[("selected", MAU["chu"])])
        self.style.configure("TEntry", padding=7, font=("Segoe UI", 10))
        self.style.configure("TCombobox", padding=5, font=("Segoe UI", 9))
    
    def xoa_man_hinh(self):
        if self.khung_hien_tai is not None:
            self.khung_hien_tai.destroy()
        self.khung_hien_tai = tk.Frame(self, bg=MAU["nen"])
        self.khung_hien_tai.pack(fill="both", expand=True)

    def tao_khung_dang_nhap_chung(self, tieu_de: str, mo_ta: str):
        self.xoa_man_hinh()
        khung = self.khung_hien_tai
        khung.grid_rowconfigure(0, weight=1)
        khung.grid_columnconfigure(0, weight=38)
        khung.grid_columnconfigure(1, weight=62)
        trai = tk.Frame(khung, bg=MAU["xanh_dam"], padx=58, pady=54)
        trai.grid(row=0, column=0, sticky="nsew")
        tk.Label(trai, text="UniFashion", bg=MAU["xanh_dam"], fg="white",
                 font=("Segoe UI", 29, "bold")).pack(anchor="w", pady=(40, 8))
        tk.Label(trai, text=TEN_HE_THONG, bg=MAU["xanh_dam"], fg="#EAF4FA",
                 font=("Segoe UI", 11, "bold"), wraplength=390, justify="left").pack(anchor="w")
        tk.Frame(trai, bg="#B9D7E8", height=3, width=76).pack(anchor="w", pady=(26, 26))

        sites_online = [f"• {CAUHINH_SITES[s]['ten']} ({s}): {'ONLINE' if ok else 'OFFLINE'}"
                        for s, ok in self.ddb.trang_thai_site.items()]
        tk.Label(trai, text="TRẠNG THÁI 3 SITE PHÂN TÁN:\n" + "\n".join(sites_online),
                 bg=MAU["xanh_dam"], fg="#DCEAF2", font=("Segoe UI", 9),
                 justify="left").pack(anchor="w")

        phai = tk.Frame(khung, bg=MAU["trang"])
        phai.grid(row=0, column=1, sticky="nsew")
        phai.grid_columnconfigure(0, weight=1)
        phai.grid_rowconfigure(0, weight=1)
        phai.grid_rowconfigure(2, weight=1)
        form = tk.Frame(phai, bg=MAU["trang"], width=520)
        form.grid(row=1, column=0, sticky="n", padx=55, pady=(38, 20))
        form.grid_columnconfigure(0, weight=1)
        tk.Label(form, text=tieu_de, bg=MAU["trang"], fg=MAU["chu"],
                 font=("Segoe UI", 20, "bold")).grid(row=0, column=0, sticky="w")
        tk.Label(form, text=mo_ta, bg=MAU["trang"], fg=MAU["chu_phu"],
                 font=("Segoe UI", 10), wraplength=480, justify="left").grid(row=1, column=0, sticky="w", pady=(7, 26))
        return form

    def hien_trang_tao_quan_tri_dau_tien(self):
        form = self.tao_khung_dang_nhap_chung(
            "KHỞI TẠO QUẢN TRỊ VIÊN",
            "Tài khoản quản trị sẽ được nhân bản đồng bộ (Write-All) tới cả 3 Site Quận 10, Quận 5 và Gò Vấp."
        )
        fields = [
            ("Tên đăng nhập", "username", False), ("Họ tên", "fullname", False),
            ("Email khôi phục mật khẩu", "email", False), ("Mật khẩu", "password", True),
            ("Xác nhận mật khẩu", "confirm", True),
        ]
        entries = {}
        row = 2
        for label, key, hidden in fields:
            tk.Label(form, text=label, bg=MAU["trang"], fg=MAU["chu"],
                     font=("Segoe UI", 9, "bold")).grid(row=row, column=0, sticky="w", pady=(8, 5))
            entry = ttk.Entry(form, show="•" if hidden else "")
            entry.grid(row=row + 1, column=0, sticky="ew", ipady=4)
            entries[key] = entry
            row += 2

        def tao_tai_khoan():
            username = entries["username"].get().strip()
            fullname = entries["fullname"].get().strip()
            email = entries["email"].get().strip().lower()
            password = entries["password"].get()
            confirm = entries["confirm"].get()
            if not username or not fullname or not email or not password:
                messagebox.showwarning("Thiếu thông tin", "Vui lòng nhập đầy đủ thông tin.", parent=self)
                return
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                messagebox.showwarning("Email không hợp lệ", "Vui lòng nhập địa chỉ email hợp lệ.", parent=self)
                return
            if len(password) < 8:
                messagebox.showwarning("Mật khẩu yếu", "Mật khẩu phải có ít nhất 8 ký tự.", parent=self)
                return
            if password != confirm:
                messagebox.showwarning("Không khớp", "Mật khẩu xác nhận không trùng khớp.", parent=self)
                return
            salt, hash_pw = tao_mat_khau_hash(password)
            try:
                msg = self.ddb.them_ban_ghi("TaiKhoan", {
                    "tenDangNhap": username, "hoTen": fullname, "email": email,
                    "salt": salt, "passwordHash": hash_pw, "vaiTro": "QuanTri", "trangThai": True,
                })
            except DuplicateKeyError:
                messagebox.showerror("Trùng tài khoản", "Tên đăng nhập hoặc email đã tồn tại.", parent=self)
                return
            except (PyMongoError, ConnectionError, ValueError) as exc:
                messagebox.showerror("Lỗi hệ thống", str(exc), parent=self)
                return
            messagebox.showinfo("Hoàn tất", f"Đã tạo tài khoản quản trị.\n{msg}", parent=self)
            self.hien_trang_dang_nhap()

        tk.Button(form, text="Tạo tài khoản quản trị (Write-All)", command=tao_tai_khoan,
                  bg=MAU["xanh"], fg="white", activebackground=MAU["xanh_dam"],
                  relief="flat", cursor="hand2", font=("Segoe UI", 10, "bold"),
                  padx=22, pady=11).grid(row=row, column=0, sticky="w", pady=(22, 0))

    def hien_trang_dang_nhap(self):
        form = self.tao_khung_dang_nhap_chung(
            "ĐĂNG NHẬP HỆ THỐNG PHÂN TÁN",
            "Chọn Site chi nhánh làm việc và xác thực tài khoản cục bộ."
        )
        tk.Label(form, text="Site chi nhánh làm việc", bg=MAU["trang"], fg=MAU["chu"],
                 font=("Segoe UI", 9, "bold")).grid(row=2, column=0, sticky="w", pady=(0, 7))
        self.chon_site_dn = ttk.Combobox(
            form, state="readonly",
            values=[f"{k} - {v['ten']}" for k, v in CAUHINH_SITES.items()] + ["ALL - Toàn chuỗi (Global Union)"],
        )
        self.chon_site_dn.current(0)
        self.chon_site_dn.grid(row=3, column=0, sticky="ew", pady=(0, 14))

        tk.Label(form, text="Tên đăng nhập", bg=MAU["trang"], fg=MAU["chu"],
                 font=("Segoe UI", 9, "bold")).grid(row=4, column=0, sticky="w", pady=(0, 7))
        self.o_tai_khoan = ttk.Entry(form)
        self.o_tai_khoan.grid(row=5, column=0, sticky="ew", ipady=5)

        tk.Label(form, text="Mật khẩu", bg=MAU["trang"], fg=MAU["chu"],
                 font=("Segoe UI", 9, "bold")).grid(row=6, column=0, sticky="w", pady=(16, 7))
        self.o_mat_khau = ttk.Entry(form, show="•")
        self.o_mat_khau.grid(row=7, column=0, sticky="ew", ipady=5)
        self.o_mat_khau.bind("<Return>", lambda _event: self.dang_nhap())

        tk.Button(form, text="Đăng nhập", command=self.dang_nhap, bg=MAU["xanh"], fg="white",
                  activebackground=MAU["xanh_dam"], activeforeground="white", relief="flat",
                  cursor="hand2", font=("Segoe UI", 10, "bold"), padx=35, pady=12).grid(
                      row=8, column=0, sticky="w", pady=(22, 0))
        self.o_tai_khoan.focus_set()

    def dang_nhap(self):
        username = self.o_tai_khoan.get().strip()
        password = self.o_mat_khau.get()
        if not username or not password:
            messagebox.showwarning("Thiếu thông tin", "Vui lòng nhập tên đăng nhập và mật khẩu.")
            return
        ma_site = self.chon_site_dn.get().split(" - ")[0].strip()
        self.ddb.chon_site(ma_site)
        try:
            site_doc = self.ddb.lay_site_online_dau_tien()
            account = self.ddb.dbs[site_doc]["TaiKhoan"].find_one({"tenDangNhap": username})
        except (PyMongoError, ConnectionError) as exc:
            messagebox.showerror("Lỗi MongoDB", str(exc))
            return
        if not account or not kiem_tra_mat_khau(password, account.get("salt", ""), account.get("passwordHash", "")):
            messagebox.showerror("Đăng nhập thất bại", "Tên đăng nhập hoặc mật khẩu không chính xác.")
            return
        if account.get("trangThai") is False:
            messagebox.showwarning("Tài khoản bị khóa", "Tài khoản hiện không hoạt động.")
            return
        self.tai_khoan_hien_tai = account
        self.hien_trang_tong_quan()

    # ----------------------- KHUNG CHUNG SAU ĐĂNG NHẬP -----------------------
    def hien_trang_tong_quan(self):
        self.xoa_man_hinh()
        khung = self.khung_hien_tai
        khung.grid_rowconfigure(0, weight=1)
        khung.grid_columnconfigure(0, weight=0)
        khung.grid_columnconfigure(1, weight=1)
        self.tao_thanh_ben(khung)

        phan_chinh = tk.Frame(khung, bg=MAU["nen"])
        phan_chinh.grid(row=0, column=1, sticky="nsew")
        phan_chinh.grid_rowconfigure(1, weight=1)
        phan_chinh.grid_columnconfigure(0, weight=1)

        thanh_tren = tk.Frame(phan_chinh, bg=MAU["trang"], height=64,
                              highlightbackground=MAU["vien"], highlightthickness=1)
        thanh_tren.grid(row=0, column=0, sticky="ew")
        thanh_tren.grid_propagate(False)

        tk.Label(thanh_tren, text="Site đang làm việc:", bg=MAU["trang"],
                 fg=MAU["chu"], font=("Segoe UI", 9, "bold")).pack(side="left", padx=(20, 8))

        cac_lua_chon_site = [f"{k} - {v['ten']}" for k, v in CAUHINH_SITES.items()] + ["ALL - Toàn chuỗi (Global Union)"]
        self.cb_site = ttk.Combobox(thanh_tren, state="readonly", width=30, values=cac_lua_chon_site)
        idx_hien_tai = next((i for i, v in enumerate(cac_lua_chon_site) if v.startswith(self.ddb.site_hien_tai + " -")), 0)
        self.cb_site.current(idx_hien_tai)
        self.cb_site.pack(side="left", padx=(0, 14))
        self.cb_site.bind("<<ComboboxSelected>>", self.xu_ly_doi_site)

        account = self.tai_khoan_hien_tai or {}
        ten_hien_thi = account.get("hoTen") or account.get("tenDangNhap", "Người dùng")
        self.nhan_tai_khoan = tk.Label(
            thanh_tren,
            text=f"{ten_hien_thi}  •  {account.get('vaiTro', 'NhanVien')}",
            bg=MAU["trang"], fg=MAU["chu"], font=("Segoe UI", 9, "bold"),
        )
        self.nhan_tai_khoan.pack(side="right", padx=18)
        tk.Button(
            thanh_tren, text="Đăng xuất", command=self.dang_xuat, bg="#FCEEEE", fg=MAU["do"],
            activebackground="#F7DDDD", relief="flat", cursor="hand2",
            font=("Segoe UI", 9, "bold"), padx=12, pady=7,
        ).pack(side="right", padx=(6, 10))
        tk.Button(
            thanh_tren, text="Đổi thông tin", command=self.mo_form_sua_tai_khoan,
            bg=MAU["xanh_sang"], fg=MAU["xanh_dam"], activebackground="#D6E8F3",
            relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=12, pady=7,
        ).pack(side="right", padx=4)

        self.khung_noi_dung = tk.Frame(phan_chinh, bg=MAU["nen"])
        self.khung_noi_dung.grid(row=1, column=0, sticky="nsew")
        self.hien_trang_home()

    def xu_ly_doi_site(self, _event=None):
        ma_site = self.cb_site.get().split(" - ")[0].strip()
        self.ddb.chon_site(ma_site)
        if hasattr(self, "nhan_site_ben") and self.nhan_site_ben.winfo_exists():
            self.nhan_site_ben.configure(text=self.cb_site.get())
        self.mo_module(self.module_hien_tai or "home")
    def mo_form_sua_tai_khoan(self):
        account = self.tai_khoan_hien_tai
        if not account:
            return
        hop = tk.Toplevel(self)
        hop.title("Chỉnh sửa thông tin quản trị")
        hop.geometry("500x540")
        hop.resizable(False, False)
        hop.configure(bg=MAU["trang"])
        hop.transient(self)
        hop.grab_set()
        tk.Label(
            hop, text="CẬP NHẬT THÔNG TIN TÀI KHOẢN", bg=MAU["trang"], fg=MAU["chu"],
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=24, pady=(20, 4))
        tk.Label(
            hop, text="Dùng khi thay đổi người quản lý hoặc cập nhật thông tin đăng nhập.",
            bg=MAU["trang"], fg=MAU["chu_phu"], font=("Segoe UI", 9),
        ).pack(anchor="w", padx=24, pady=(0, 14))
        form = tk.Frame(hop, bg=MAU["trang"])
        form.pack(fill="x", padx=24)
        def tao_o(nhan, gia_tri="", an=False):
            tk.Label(
                form, text=nhan, bg=MAU["trang"], fg=MAU["chu"], font=("Segoe UI", 9, "bold")
            ).pack(anchor="w", pady=(8, 4))
            ent = ttk.Entry(form, show="•" if an else "")
            ent.pack(fill="x", ipady=4)
            if gia_tri:
                ent.insert(0, gia_tri)
            return ent
        o_ho_ten = tao_o("Họ tên người quản trị *", account.get("hoTen", ""))
        o_username = tao_o("Tên đăng nhập *", account.get("tenDangNhap", ""))
        o_email = tao_o("Email khôi phục *", account.get("email", ""))
        o_mat_khau = tao_o("Mật khẩu mới (để trống nếu giữ nguyên)", an=True)
        o_xac_nhan = tao_o("Xác nhận mật khẩu mới", an=True)
        def luu_thong_tin():
            ho_ten = o_ho_ten.get().strip()
            username = o_username.get().strip()
            email = o_email.get().strip().lower()
            mat_khau = o_mat_khau.get()
            xac_nhan = o_xac_nhan.get()
            if not ho_ten or not username or not email:
                messagebox.showwarning("Thiếu thông tin", "Vui lòng nhập đầy đủ Họ tên, Tên đăng nhập và Email.", parent=hop)
                return
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                messagebox.showwarning("Email không hợp lệ", "Vui lòng nhập địa chỉ email hợp lệ.", parent=hop)
                return
            cap_nhat: dict[str, Any] = {
                "hoTen": ho_ten,
                "tenDangNhap": username,
                "email": email,
                "updatedAt": utc_now(),
            }
            if mat_khau or xac_nhan:
                if len(mat_khau) < 8:
                    messagebox.showwarning("Mật khẩu yếu", "Mật khẩu mới phải có ít nhất 8 ký tự.", parent=hop)
                    return
                if mat_khau != xac_nhan:
                    messagebox.showwarning("Không khớp", "Mật khẩu xác nhận không trùng khớp.", parent=hop)
                    return
                salt, hash_pw = tao_mat_khau_hash(mat_khau)
                cap_nhat["salt"] = salt
                cap_nhat["passwordHash"] = hash_pw
                cap_nhat["passwordUpdatedAt"] = utc_now()
            try:
                offline = [s for s in CAUHINH_SITES if not self.ddb.kiem_tra_site(s)]
                if offline:
                      messagebox.showerror("Offline", f"Không thể cập nhật: {offline}", parent=hop)
                      return
                for s in CAUHINH_SITES:
                       self.ddb.dbs[s]["TaiKhoan"].update_one({"_id": account["_id"]}, {"$set": cap_nhat})        
            except DuplicateKeyError:
                messagebox.showerror("Trùng dữ liệu", "Tên đăng nhập hoặc email đã được tài khoản khác sử dụng.", parent=hop)
                return
            except PyMongoError as exc:
                messagebox.showerror("Lỗi MongoDB", str(exc), parent=hop)
                return
            # Cập nhật lại session hiện tại và chữ hiển thị trên thanh trên
            account.update(cap_nhat)
            if hasattr(self, "nhan_tai_khoan") and self.nhan_tai_khoan.winfo_exists():
                self.nhan_tai_khoan.configure(
                    text=f"{ho_ten}  •  {account.get('vaiTro', 'NhanVien')}"
                )
            hop.destroy()
            messagebox.showinfo("Thành công", "Đã cập nhật thông tin quản trị viên vào MongoDB.", parent=self)
        khung_nut = tk.Frame(hop, bg=MAU["trang"])
        khung_nut.pack(fill="x", padx=24, pady=20)
        tk.Button(
            khung_nut, text="Hủy", command=hop.destroy, bg="#EEF1F4", fg=MAU["chu"],
            relief="flat", padx=18, pady=9, cursor="hand2",
        ).pack(side="right", padx=(8, 0))
        tk.Button(
            khung_nut, text="Lưu thay đổi", command=luu_thong_tin, bg=MAU["xanh"], fg="white",
            activebackground=MAU["xanh_dam"], relief="flat", padx=18, pady=9,
            font=("Segoe UI", 9, "bold"), cursor="hand2",
        ).pack(side="right")

    def tao_thanh_ben(self, parent):
        ben = tk.Frame(parent, bg=MAU["trang"], width=258)
        ben.grid(row=0, column=0, sticky="nsw")
        ben.grid_propagate(False)
        ben.grid_rowconfigure(1, weight=1)
        dau = tk.Frame(ben, bg=MAU["xanh_dam"], height=78)
        dau.grid(row=0, column=0, sticky="ew")
        dau.grid_propagate(False)
        dau.grid_rowconfigure(0, weight=1)
        dau.grid_columnconfigure(0, weight=1)
        tk.Label(dau, text="UniFashion", bg=MAU["xanh_dam"], fg="white",
                 font=("Segoe UI", 19, "bold")).grid(row=0, column=0, sticky="")
        

        vung_cuon = tk.Frame(ben, bg=MAU["trang"])
        vung_cuon.grid(row=1, column=0, sticky="nsew")
        canvas = tk.Canvas(vung_cuon, bg=MAU["trang"], highlightthickness=0, width=258)
        scrollbar = ttk.Scrollbar(vung_cuon, orient="vertical", command=canvas.yview)
        menu = tk.Frame(canvas, bg=MAU["trang"])
        menu.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=menu, anchor="nw", width=240)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        def _cuon_chuot(event):
            if event.delta:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            elif event.num == 4:
                canvas.yview_scroll(-3, "units")
            elif event.num == 5:
                canvas.yview_scroll(3, "units")
        def _bat_cuon(_event=None):
            canvas.bind_all("<MouseWheel>", _cuon_chuot)       
            canvas.bind_all("<Button-4>", _cuon_chuot)         
            canvas.bind_all("<Button-5>", _cuon_chuot)     
        def _tat_cuon(_event=None): 
            canvas.unbind_all("<MouseWheel>")
            canvas.unbind_all("<Button-4>")
            canvas.unbind_all("<Button-5>")
        canvas.bind("<Enter>", _bat_cuon)
        canvas.bind("<Leave>", _tat_cuon)     
        
        for nhom, mucs in NHOM_HIEN_THI:
            tk.Label(menu, text=nhom, bg=MAU["trang"], fg="#89949D",
                     font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=18, pady=(15, 5))
            for ma, ten in mucs:
                self.tao_nut_menu(menu, ma, ten)

        self.nhan_site_ben = tk.Label(ben)

    def tao_nut_menu(self, parent, ma, ten):
        nut = tk.Button(parent, text="  " + ten, anchor="w", padx=12, pady=8,
                        bg=MAU["trang"], fg=MAU["chu"], activebackground=MAU["xanh_sang"],
                        activeforeground=MAU["xanh_dam"], relief="flat", bd=0,
                        font=("Segoe UI", 9), cursor="hand2", command=lambda m=ma: self.mo_module(m))
        nut.pack(fill="x", padx=8, pady=1)
        nut.bind("<Enter>", lambda _e, w=nut: w.configure(bg=MAU["xanh_sang"]))
        nut.bind("<Leave>", lambda _e, w=nut: w.configure(bg=MAU["trang"]))

    def dang_xuat(self):
        if not messagebox.askyesno("Đăng xuất", "Bạn có chắc chắn muốn đăng xuất không?"):
            return
        self.tai_khoan_hien_tai = None
        self.module_hien_tai = "home"
        self.hien_trang_dang_nhap()

    def mo_module(self, ma):
        self.module_hien_tai = ma
        if ma == "home":
            self.hien_trang_home()
        elif ma == "tra_cuu_phan_tan":
            self.hien_trang_tra_cuu_phan_tan()
        elif ma in MODULES:
            self.hien_trang_module(ma)

    # ------------------------------- TỔNG QUAN 3 SITE -------------------------------
    def hien_trang_home(self):
        self.don_noi_dung()
        vung = self.khung_noi_dung
        vung.configure(bg=MAU["nen"])

        tk.Label(vung, text="Tổng quan hệ thống phân tán 3 Site", bg=MAU["nen"], fg=MAU["chu"],
                 font=("Segoe UI", 20, "bold")).pack(anchor="w", padx=30, pady=(22, 4))
        

        hang_site = tk.Frame(vung, bg=MAU["nen"])
        hang_site.pack(fill="x", padx=23, pady=(0, 18))
        for i in range(3):
            hang_site.grid_columnconfigure(i, weight=1, uniform="site")

        mau_site = {"CN_Q10": MAU["xanh_la"], "CN_Q05": MAU["xanh"], "CN_GOV": MAU["cam"]}
        for idx, (ma_cn, info) in enumerate(CAUHINH_SITES.items()):
            online = self.ddb.kiem_tra_site(ma_cn)
            if online:
                db = self.ddb.dbs[ma_cn]
                tong_sl = sum(int(d.get("soLuongTon", 0)) for d in db["TonKhoChiNhanh"].find({}, {"soLuongTon": 1}))
                chi_so = f"{tong_sl} sp tồn"
                mo_ta = ""
                mau = mau_site[ma_cn]
            else:
                chi_so = "OFFLINE"
                mo_ta = "Mất kết nối"
                mau = MAU["do"]
            self.tao_the_thong_ke(hang_site, idx, chi_so, f"{info['ten']} ({ma_cn})", mo_ta, mau)

        bar = tk.Frame(vung, bg=MAU["nen"])
        bar.pack(fill="x", padx=30, pady=(0, 8))
        tk.Label(bar, text=f"Tồn kho theo ngữ cảnh đang chọn ({self.ddb.site_hien_tai})",
                 bg=MAU["nen"], fg=MAU["chu"], font=("Segoe UI", 12, "bold")).pack(side="left")
        tk.Button(bar, text="Mở Tra cứu & Điều chuyển đa Site  ›",
                  command=lambda: self.mo_module("tra_cuu_phan_tan"),
                  bg=MAU["nen"], fg=MAU["xanh"], relief="flat", cursor="hand2",
                  font=("Segoe UI", 9, "bold")).pack(side="right")

        khung_bang = tk.Frame(vung, bg=MAU["trang"], highlightbackground=MAU["vien"], highlightthickness=1)
        khung_bang.pack(fill="both", expand=True, padx=30, pady=(0, 18))
        cot = ("Site nguồn", "Mã CN", "Mã SKU", "Số lượng tồn", "Đang chuyển", "Định mức min")
        tree = ttk.Treeview(khung_bang, columns=cot, show="headings", height=9)
        cot_cfg = [
            ("Site nguồn",    130, "center"),
            ("Mã CN",         110, "center"),
            ("Mã SKU",        180, "center"),
            ("Số lượng tồn",  140, "center"),
            ("Đang chuyển",   140, "center"),
            ("Định mức min",  140, "center"),
        ]
        for ten_cot, rong, canh in cot_cfg:
            tree.heading(ten_cot, text=ten_cot, anchor="center")
            tree.column(ten_cot, width=rong, anchor=canh, minwidth=80)
        try:
            docs, nguon = self.ddb.doc_danh_sach("TonKhoChiNhanh", limit=30)
            for doc in docs:
                tree.insert("", "end", values=(
                    doc.get("_siteNguon", ""), doc.get("maCN", ""), doc.get("maSKU", ""),
                    doc.get("soLuongTon", 0), doc.get("soLuongDangChuyen", 0), doc.get("dinhMucMin", 5),
                ))
        except (PyMongoError, ConnectionError) as exc:
            nguon = f"Lỗi: {exc}"
        tree.pack(fill="both", expand=True, padx=12, pady=(12, 6))
        tk.Label(khung_bang, text=f"Chế độ truy xuất: {nguon}", bg=MAU["trang"],
                 fg=MAU["chu_phu"], font=("Segoe UI", 8)).pack(anchor="w", padx=12, pady=(0, 10))

    def tao_the_thong_ke(self, parent, col, value, title, description, color):
        card = tk.Frame(parent, bg=MAU["trang"], highlightbackground=MAU["vien"], highlightthickness=1)
        card.grid(row=0, column=col, sticky="nsew", padx=7, ipadx=8, ipady=9)
        tk.Frame(card, bg=color, height=4).pack(fill="x")
        tk.Label(card, text=value, bg=MAU["trang"], fg=color,
                 font=("Segoe UI", 22, "bold")).pack(anchor="w", padx=17, pady=(12, 2))
        tk.Label(card, text=title, bg=MAU["trang"], fg=MAU["chu"],
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=17)
        tk.Label(card, text=description, bg=MAU["trang"], fg=MAU["chu_phu"],
                 font=("Segoe UI", 8), wraplength=330, justify="left").pack(anchor="w", padx=17, pady=(5, 10))

    # ------------------ TRA CỨU SẢN PHẨM & ĐIỀU CHUYỂN ĐA SITE ------------------
    def hien_trang_tra_cuu_phan_tan(self):
        self.don_noi_dung()
        vung = self.khung_noi_dung
        vung.configure(bg=MAU["nen"])

        tk.Label(vung, text="Tra cứu Sản phẩm & Điều chuyển liên Site", bg=MAU["nen"], fg=MAU["chu"],
                 font=("Segoe UI", 20, "bold")).pack(anchor="w", padx=30, pady=(20, 4))
        tk.Label(
            vung,
            text="Đọc thông tin sản phẩm tại chỗ (Read-One) • Kiểm tra tồn kho xuyên 3 Site (Global Read) • Bán cục bộ / Điều chuyển liên Site (Global Write).",
            bg=MAU["nen"], fg=MAU["chu_phu"], font=("Segoe UI", 9),
        ).pack(anchor="w", padx=30, pady=(0, 14))

        khung_tim = tk.Frame(vung, bg=MAU["trang"], highlightbackground=MAU["vien"], highlightthickness=1, padx=16, pady=14)
        khung_tim.pack(fill="x", padx=30, pady=(0, 12))

        tk.Label(khung_tim, text="Chọn hoặc nhập Mã SKU:", bg=MAU["trang"], fg=MAU["chu"],
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 10))

        ds_sku = []
        try:
            bthe_docs, _ = self.ddb.doc_danh_sach("BienTheSanPham", limit=500)
            ds_sku = [d.get("maSKU", "") for d in bthe_docs if d.get("maSKU")]
        except Exception:
            pass

        cb_sku = ttk.Combobox(khung_tim, width=32, values=ds_sku)
        if ds_sku:
            cb_sku.current(0)
        cb_sku.pack(side="left", padx=(0, 10))

        nhan_sp = tk.Label(vung, text="Chọn một mã SKU và bấm 'Tra cứu 3 Site' để xem tồn kho toàn chuỗi.",
                           bg=MAU["xanh_sang"], fg=MAU["xanh_dam"], font=("Segoe UI", 10, "bold"),
                           padx=14, pady=10, anchor="w", justify="left")
        nhan_sp.pack(fill="x", padx=30, pady=(0, 12))

        khung_bang = tk.Frame(vung, bg=MAU["trang"], highlightbackground=MAU["vien"], highlightthickness=1)
        khung_bang.pack(fill="both", expand=True, padx=30, pady=(0, 12))
        cot = ("Mã CN", "Tên Site Vật Lý", "Chế độ đọc", "Số lượng tồn", "Đang chuyển", "Định mức min", "Tình trạng")
        tree = ttk.Treeview(khung_bang, columns=cot, show="headings", height=5)
        cot_cfg = [
            ("Mã CN",          100, "center"),
            ("Tên Site Vật Lý", 160, "center"),
            ("Chế độ đọc",     150, "center"),
            ("Số lượng tồn",   120, "center"),
            ("Đang chuyển",    120, "center"),
            ("Định mức min",   120, "center"),
            ("Tình trạng",     220, "w"),
        ]
        for ten_cot, rong, canh in cot_cfg:
            tree.heading(ten_cot, text=ten_cot, anchor="center")
            tree.column(ten_cot, width=rong, anchor=canh, minwidth=80)
        tree.pack(fill="both", expand=True, padx=14, pady=14)

        def thuc_hien_tra_cuu():
            ma_sku = cb_sku.get().strip()
            if not ma_sku:
                messagebox.showwarning("Thiếu SKU", "Vui lòng nhập hoặc chọn mã SKU.")
                return
            try:
                kq = self.ddb.tra_cuu_san_pham_toan_chuoi(ma_sku)
            except (ValueError, ConnectionError, PyMongoError) as exc:
                messagebox.showerror("Lỗi tra cứu", str(exc))
                return

            sp = kq["sanPham"] or {}
            bt = kq["bienThe"] or {}
            nhan_sp.configure(
                text=(
                    f"Sản phẩm (Read-One từ {kq['siteDoc']}): {sp.get('tenSP', 'N/A')}  |  "
                    f"SKU: {bt.get('maSKU')}  |  Màu: {bt.get('mauSac')}  |  Size: {bt.get('size')}  |  "
                    f"Giá niêm yết: {hien_thi_gia_tri(bt.get('giaNiemYet'))} VNĐ"
                )
            )
            for iid in tree.get_children():
                tree.delete(iid)
            for row in kq["ton3Site"]:
                sl = row["soLuongTon"]
                if sl is None:
                    tt = "Site mất kết nối"
                elif sl == 0:
                    tt = "HẾT HÀNG (Cần điều chuyển)"
                elif sl <= (row["dinhMucMin"] or 5):
                    tt = "Sắp hết hàng"
                else:
                    tt = "Còn hàng sẵn bán"
                tree.insert("", "end", values=(
                    row["maCN"], row["tenSite"], row["cheDo"],
                    "N/A" if sl is None else sl,
                    "N/A" if row["soLuongDangChuyen"] is None else row["soLuongDangChuyen"],
                    "N/A" if row["dinhMucMin"] is None else row["dinhMucMin"],
                    tt,
                ))

        tk.Button(khung_tim, text="Tra cứu 3 Site (Global Read)", command=thuc_hien_tra_cuu,
                  bg=MAU["xanh"], fg="white", activebackground=MAU["xanh_dam"],
                  relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"),
                  padx=14, pady=7).pack(side="left")

        khung_tac_vu = tk.Frame(vung, bg=MAU["trang"], highlightbackground=MAU["vien"], highlightthickness=1, padx=16, pady=14)
        khung_tac_vu.pack(fill="x", padx=30, pady=(0, 18))

        sites_list = list(CAUHINH_SITES.keys())
        tk.Label(khung_tac_vu, text="Từ Site xuất:", bg=MAU["trang"], fg=MAU["chu"], font=("Segoe UI", 9, "bold")).grid(row=0, column=0, padx=(0, 6))
        cb_xuat = ttk.Combobox(khung_tac_vu, state="readonly", width=12, values=sites_list)
        cb_xuat.set("CN_Q05")
        cb_xuat.grid(row=0, column=1, padx=(0, 12))

        tk.Label(khung_tac_vu, text="Đến Site nhận:", bg=MAU["trang"], fg=MAU["chu"], font=("Segoe UI", 9, "bold")).grid(row=0, column=2, padx=(0, 6))
        cb_nhap = ttk.Combobox(khung_tac_vu, state="readonly", width=12, values=sites_list)
        cb_nhap.set("CN_Q10")
        cb_nhap.grid(row=0, column=3, padx=(0, 12))

        tk.Label(khung_tac_vu, text="Số lượng:", bg=MAU["trang"], fg=MAU["chu"], font=("Segoe UI", 9, "bold")).grid(row=0, column=4, padx=(0, 6))
        ent_sl = ttk.Entry(khung_tac_vu, width=8)
        ent_sl.insert(0, "2")
        ent_sl.grid(row=0, column=5, padx=(0, 16))

        def xu_ly_chuyen_kho():
            ma_sku = cb_sku.get().strip()
            try:
                sl = int(ent_sl.get().strip())
                msg = self.ddb.dieu_chuyen_lien_site(cb_xuat.get(), cb_nhap.get(), ma_sku, sl)
            except (ValueError, ConnectionError, PyMongoError) as exc:
                messagebox.showerror("Không thể điều chuyển", str(exc))
                return
            thuc_hien_tra_cuu()
            messagebox.showinfo("Điều chuyển thành công", msg)

        def xu_ly_ban_cuc_bo():
            ma_sku = cb_sku.get().strip()
            site_ban = self.ddb.site_hien_tai if self.ddb.site_hien_tai != "ALL" else cb_nhap.get()
            try:
                sl = int(ent_sl.get().strip())
                msg = self.ddb.ban_nhanh_tai_site(site_ban, ma_sku, sl)
            except (ValueError, ConnectionError, PyMongoError) as exc:
                messagebox.showwarning("Chưa thể bán tại chỗ", str(exc))
                return
            thuc_hien_tra_cuu()
            messagebox.showinfo("Bán hàng cục bộ", msg)

        tk.Button(khung_tac_vu, text="Điều chuyển liên Site (Global Write)", command=xu_ly_chuyen_kho,
                  bg=MAU["xanh_la"], fg="white", relief="flat", cursor="hand2",
                  font=("Segoe UI", 9, "bold"), padx=14, pady=8).grid(row=0, column=6, padx=(0, 10))
        tk.Button(khung_tac_vu, text="Bán nhanh tại Site đang chọn (Local Write)", command=xu_ly_ban_cuc_bo,
                  bg=MAU["cam"], fg="white", relief="flat", cursor="hand2",
                  font=("Segoe UI", 9, "bold"), padx=14, pady=8).grid(row=0, column=7)

        if ds_sku:
            thuc_hien_tra_cuu()

    # --------------------------- TRANG QUẢN LÝ DỮ LIỆU ---------------------------
    def hien_trang_module(self, ma):
        self.don_noi_dung()
        self.module_hien_tai = ma
        cfg = MODULES[ma]
        vung = self.khung_noi_dung
        vung.configure(bg=MAU["nen"])

        loai_pt = (
            "Nhân bản toàn phần (Replica)" if cfg["collection"] in BANG_NHAN_BAN
            else ("Phân mảnh ngang chính" if cfg["collection"] in BANG_PHAN_MANH_CHINH else "Phân mảnh dẫn xuất")
        )
        tk.Label(vung, text=cfg["ten"], bg=MAU["nen"], fg=MAU["chu"],
                 font=("Segoe UI", 20, "bold")).pack(anchor="w", padx=30, pady=(20, 4))
        tk.Label(vung, text=f"{cfg['mo_ta']}  •  Collection: {cfg['collection']}  •  Chiến lược: {loai_pt}",
                 bg=MAU["nen"], fg=MAU["chu_phu"], font=("Segoe UI", 9)).pack(anchor="w", padx=30, pady=(0, 14))

        khung_bang = tk.Frame(vung, bg=MAU["trang"], highlightbackground=MAU["vien"], highlightthickness=1)
        khung_bang.pack(fill="both", expand=True, padx=30, pady=(0, 14))
        toolbar = tk.Frame(khung_bang, bg=MAU["trang"])
        toolbar.pack(fill="x", padx=14, pady=13)
        tim = ttk.Entry(toolbar, width=36)
        tim.pack(side="left", ipady=4)
        tim.insert(0, "Tìm trong dữ liệu...")
        tim.bind("<FocusIn>", lambda _e: tim.delete(0, "end") if tim.get() == "Tìm trong dữ liệu..." else None)
# Nút Thêm: module tai_lieu dùng form riêng
        if ma == "tai_lieu":
            tk.Button(toolbar, text="＋  " + cfg["nut_them"],
                      command=lambda: self.mo_form_tai_lieu(None, None, on_saved=lambda: self.tai_du_lieu_module(ma, tree)),
                      bg=MAU["xanh"], fg="white", activebackground=MAU["xanh_dam"],
                      relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=12, pady=8).pack(side="right", padx=(7, 0))
            tk.Button(toolbar, text="Mở file", command=lambda: self.mo_file_tai_lieu(tree),
                      bg="#EEF7F1", fg=MAU["xanh_la"], relief="flat", cursor="hand2",
                      font=("Segoe UI", 9), padx=10, pady=8).pack(side="right", padx=5)
            tk.Button(toolbar, text="Tải về", command=lambda: self.tai_file_tai_lieu(tree),
                      bg="#EEF4FB", fg=MAU["xanh_dam"], relief="flat", cursor="hand2",
                      font=("Segoe UI", 9), padx=10, pady=8).pack(side="right", padx=5)
        else:
            tk.Button(toolbar, text="＋  " + cfg["nut_them"], command=lambda: self.mo_form_du_lieu(ma, "them"),
                      bg=MAU["xanh"], fg="white", activebackground=MAU["xanh_dam"],
                      relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=12, pady=8).pack(side="right", padx=(7, 0))
            tk.Button(toolbar, text="Tài liệu đính kèm", command=lambda: self.mo_tai_lieu_lien_ket(ma, tree),
                      bg="#FFF8EA", fg="#9A6A12", relief="flat", cursor="hand2",
                      font=("Segoe UI", 9), padx=10, pady=8).pack(side="right", padx=5)
        tk.Button(toolbar, text="Sửa", command=lambda: self.sua_ban_ghi(ma, tree),
                  bg=MAU["xanh_sang"], fg=MAU["xanh_dam"], relief="flat", cursor="hand2",
                  font=("Segoe UI", 9), padx=14, pady=8).pack(side="right", padx=7)
        tk.Button(toolbar, text="Xóa", command=lambda: self.xoa_ban_ghi(ma, tree),
                  bg="#FCEEEE", fg=MAU["do"], relief="flat", cursor="hand2",
                  font=("Segoe UI", 9), padx=14, pady=8).pack(side="right", padx=7)
        tk.Button(toolbar, text="Làm mới", command=lambda: self.tai_du_lieu_module(ma, tree, tim.get()),
                  bg="#EEF1F4", fg=MAU["chu"], relief="flat", cursor="hand2",
                  font=("Segoe UI", 9), padx=12, pady=8).pack(side="right", padx=7)

        cot = ("_siteNguon",) + tuple(cfg["hien"])
        tree_frame = tk.Frame(khung_bang, bg=MAU["trang"])
        tree_frame.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        tree = ttk.Treeview(tree_frame, columns=cot, show="headings")
        xbar = ttk.Scrollbar(tree_frame, orient="horizontal", command=tree.xview)
        ybar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(xscrollcommand=xbar.set, yscrollcommand=ybar.set)
        cot_can_giua = {
            "_siteNguon", "maCN", "maSP", "maSKU", "maCV", "maNV", "maKH",
            "maHang", "maNCC", "maHD", "maPhieuNhap", "maPhieuChuyen", "maPhieuKK",
            "maDanhMuc", "maDanhMucCha", "maVach", "maCNXuat", "maCNNhap",
            "soLuongTon", "soLuongDangChuyen", "dinhMucMin", "soLuong",
            "soLuongNhap", "soLuongXuat", "soLuongThucNhan",
            "tonHeThong", "tonThucTe", "diemTichLuy", "diemToiThieu",
            "loaiCN", "trangThai", "size",
            "tongTienHang", "tongThanhToan", "chietKhau", "tongTienNhap",
            "donGiaBan", "donGiaNhap", "giamGiaDong",
            "giaNiemYet", "giaVonChuan", "giaVonBinhQuan",
            "luongCB", "phuCap", "luongThucTe", "phanTramGiam",
            "ngayLap", "ngayNhap", "ngayKiemKe", "ngayXuat", "ngayNhan",
            "kichThuoc", "loaiNoiDung", "updatedAt",
        }

        for key in cot:
            label = "Site lưu trữ" if key == "_siteNguon" else next(
                (f[1] for f in cfg["fields"] if f[0] == key), key
            )
            rong = 105 if key == "_siteNguon" else max(
                115, min(210, int(1050 / max(1, len(cot) - 1)))
            )
            canh = "center" if key in cot_can_giua else "w"
            tree.heading(key, text=label, anchor="center")
            tree.column(key, width=rong, minwidth=85, anchor=canh)

        tree.grid(row=0, column=0, sticky="nsew")
        ybar.grid(row=0, column=1, sticky="ns")
        xbar.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        tree.bind("<Double-1>", lambda _e: self.sua_ban_ghi(ma, tree))
        tim.bind("<KeyRelease>", lambda e: None if e.keysym in ("Return", "KP_Enter") else self.loc_tree(ma, tree, tim.get()))
        tim.bind("<Return>", lambda _e: self.tim_kiem_mongo_module(ma, tree, tim.get()))

        self.nhan_dem = tk.Label(vung, text="Đang tải dữ liệu...", bg=MAU["nen"],
                                 fg=MAU["chu_phu"], font=("Segoe UI", 8))
        self.nhan_dem.pack(anchor="w", padx=30, pady=(0, 10))
        self.nguon_doc_cuoi = ""
        self.tai_du_lieu_module(ma, tree, "")
        self.tree_hien_tai = tree

    def tai_du_lieu_module(self, ma, tree, tu_khoa=""):
        cfg = MODULES[ma]
        try:
            docs, nguon = self.ddb.doc_danh_sach(cfg["collection"])
        except (PyMongoError, ConnectionError) as exc:
            messagebox.showerror("Lỗi đọc dữ liệu phân tán", str(exc))
            return
        self.nguon_doc_cuoi = nguon
        self.documents_by_iid = {f"{doc.get('_siteNguon', '')}__{doc['_id']}": doc for doc in docs}
        self.loc_tree(ma, tree, tu_khoa, docs)

    def tim_kiem_mongo_module(self, ma, tree, tu_khoa=""):
        cfg = MODULES[ma]
        keyword = "" if tu_khoa == "Tìm trong dữ liệu..." else tu_khoa.strip()
        if not keyword:
            self.tai_du_lieu_module(ma, tree, "")
            return
        # Nếu collection có Text Index thì dùng MongoDB $text Search + xếp hạng textScore
        co_text_index = cfg["collection"] in ("SanPham", "KhachHang", "HoaDon", "PhieuKiemKe", "TaiLieu")
        try:
            if co_text_index:
                chuoi_tim = f"{keyword} {bo_dau_tieng_viet(keyword)}".strip()
                pipeline = [
                    {"$match": {"$text": {"$search": chuoi_tim}}},
                    {"$addFields": {"diemPhuHop": {"$meta": "textScore"}}},
                    {"$sort": {"diemPhuHop": -1}},
                    {"$limit": 200},
                ]
                site = self.ddb.lay_site_online_dau_tien()
                docs = list(self.ddb.dbs[site][cfg["collection"]].aggregate(pipeline))
                for d in docs:
                 d["_siteNguon"] = site
                che_do = "MongoDB Full-Text ($text)"
            else:
                self.loc_tree(ma, tree, keyword)
                return
        except PyMongoError as exc:
            messagebox.showerror("Lỗi tra cứu MongoDB", str(exc))
            return
        self.documents_by_iid = {str(doc["_id"]): doc for doc in docs}
        for iid in tree.get_children():
            tree.delete(iid)
        for doc in docs:
            values = [hien_thi_gia_tri(doc.get(key)) for key in cfg["hien"]]
            tree.insert("", "end", iid=str(doc["_id"]), values=values)
        if hasattr(self, "nhan_dem") and self.nhan_dem.winfo_exists():
            self.nhan_dem.configure(text=f"Tìm thấy {len(docs)} bản ghi • {che_do}")
    def loc_tree(self, ma, tree, tu_khoa, docs=None):
        cfg = MODULES[ma]
        if docs is None:
            docs = list(self.documents_by_iid.values())
        keyword = "" if tu_khoa == "Tìm trong dữ liệu..." else tu_khoa.strip().lower()
        keyword_khong_dau = bo_dau_tieng_viet(keyword) if keyword else ""
        for iid in tree.get_children():
            tree.delete(iid)
        count = 0
        for doc in docs:
            site_tag = doc.get("_siteNguon", "")
            values = [site_tag] + [hien_thi_gia_tri(doc.get(key)) for key in cfg["hien"]]
            if keyword:
                dong_text = " ".join(values).lower()
                dong_text_khong_dau = bo_dau_tieng_viet(dong_text)
                search_field = str(doc.get("searchKhongDau", "")).lower()
                if (keyword not in dong_text
                    and keyword_khong_dau not in dong_text_khong_dau
                    and keyword_khong_dau not in search_field
                    and keyword not in search_field):
                    continue
            iid = f"{site_tag}__{doc.get('_id', '')}"
            tree.insert("", "end", iid=iid, values=values)
            count += 1
        if hasattr(self, "nhan_dem") and self.nhan_dem.winfo_exists():
            self.nhan_dem.configure(text=f"Đang hiển thị {count} bản ghi • {self.nguon_doc_cuoi}")

    def sua_ban_ghi(self, ma, tree):
        selected = tree.selection()
        if not selected:
            messagebox.showinfo("Chưa chọn bản ghi", "Chọn một dòng trong bảng để sửa.")
            return
        doc = self.documents_by_iid.get(selected[0])
        if not doc:
            return
        if ma == "tai_lieu":
            self.mo_form_tai_lieu(None, None, doc_cu=doc, on_saved=lambda: self.tai_du_lieu_module(ma, tree))
        else:
            self.mo_form_du_lieu(ma, "sua", doc)

    def xoa_ban_ghi(self, ma, tree):
        selected = tree.selection()
        if not selected:
            messagebox.showinfo("Chưa chọn bản ghi", "Chọn một dòng trong bảng để xóa.")
            return
        if not messagebox.askyesno("Xác nhận xóa", "Bạn có chắc chắn muốn xóa bản ghi này?"):
            return
        doc = self.documents_by_iid.get(selected[0])
        if not doc:
            return
        try:
# Xóa file GridFS nếu là tài liệu phi cấu trúc
            if ma == "tai_lieu":
                gid = self._gridfs_id_tu_doc(doc)
                site_file = doc.get("gridFsSite") or doc.get("_siteNguon")
                if gid and site_file:
                    try:
                        fs = GridFS(self.ddb.lay_db_site(site_file))
                        if fs.exists(gid):
                            fs.delete(gid)
                    except Exception:
                        pass
            msg = self.ddb.xoa_ban_ghi(MODULES[ma]["collection"], doc)
            self.tai_du_lieu_module(ma, tree)
            messagebox.showinfo("Đã xóa", msg)
        except (PyMongoError, ConnectionError, ValueError) as exc:
            messagebox.showerror("Lỗi xóa dữ liệu", str(exc))

    # --------------------------- HỢP NHẤT CẤU TRÚC + PHI CẤU TRÚC (MONGODB) ---------------------------
    def _doc_dang_chon(self, tree):
        selected = tree.selection()
        if not selected:
            messagebox.showinfo("Chưa chọn bản ghi", "Chọn một dòng trong bảng.")
            return None
        doc = self.documents_by_iid.get(selected[0])
        if not doc:
            messagebox.showwarning("Không tìm thấy", "Không tìm thấy bản ghi. Hãy làm mới danh sách.")
        return doc

    def _gridfs_id_tu_doc(self, doc):
        value = doc.get("gridFsId")
        if not value:
            return None
        if isinstance(value, ObjectId):
            return value
        try:
            return ObjectId(str(value))
        except Exception:
            return None

    def tai_file_tai_lieu(self, tree):
        doc = self._doc_dang_chon(tree)
        if not doc:
            return
        file_id = self._gridfs_id_tu_doc(doc)
        if not file_id:
            messagebox.showinfo("Không có file", "Bản ghi này chưa gắn file GridFS.")
            return
        ten_mac_dinh = str(doc.get("tenFile") or f"tailieu_{file_id}")
        duong_dan_luu = filedialog.asksaveasfilename(title="Lưu file đính kèm", initialfile=ten_mac_dinh)
        if not duong_dan_luu:
            return
        try:
            site = doc.get("gridFsSite") or doc.get("_siteNguon") or self.ddb.lay_site_online_dau_tien()
            fs = GridFS(self.ddb.lay_db_site(site))
            grid_out = fs.get(file_id)
            Path(duong_dan_luu).write_bytes(grid_out.read())
            messagebox.showinfo("Đã tải về", f"Đã lưu file về:\n{duong_dan_luu}")
        except Exception as exc:
            messagebox.showerror("Lỗi tải file", str(exc))
    def mo_file_tai_lieu(self, tree):
        doc = self._doc_dang_chon(tree)
        if not doc:
            return
        file_id = self._gridfs_id_tu_doc(doc)
        if not file_id:
            messagebox.showinfo("Không có file", "Bản ghi này chưa gắn file.")
            return
        try:
            site = doc.get("gridFsSite") or doc.get("_siteNguon") or self.ddb.lay_site_online_dau_tien()
            fs = GridFS(self.ddb.lay_db_site(site))
            grid_out = fs.get(file_id)
            data = grid_out.read()
            ten_file = doc.get("tenFile") or getattr(grid_out, "filename", None) or f"tailieu_{file_id}"
        except Exception as exc:
            messagebox.showerror("Lỗi đọc GridFS", str(exc))
            return
        thu_muc = Path(os.environ.get("TEMP", str(Path.cwd()))) / "opencode" / "tailieu_preview"
        thu_muc.mkdir(parents=True, exist_ok=True)
        duong_dan = thu_muc / str(ten_file)
        try:
            duong_dan.write_bytes(data)
            mo_file_he_thong(str(duong_dan))
        except Exception as exc:
            messagebox.showerror("Không mở được file", str(exc))
   
    def mo_tai_lieu_lien_ket(self, ma, tree):
        """Mở danh sách dữ liệu phi cấu trúc liên kết với bản ghi có cấu trúc đang chọn."""
        cfg = MODULES[ma]
        doc = self._doc_dang_chon(tree)
        if not doc:
            return
        key_field = cfg.get("ma")
        ma_doi_tuong = str(doc.get(key_field, "")).strip() if key_field else ""
        if not ma_doi_tuong:
            parts = []
            for k in ("maCN", "maSKU", "maHD", "maPhieuNhap", "maPhieuChuyen", "maPhieuKK"):
                v = doc.get(k)
                if v is not None and str(v).strip():
                    parts.append(str(v).strip())
            ma_doi_tuong = "_".join(parts[:2])
        if not ma_doi_tuong:
            messagebox.showwarning("Thiếu mã", "Bản ghi chưa có mã định danh để liên kết tài liệu.")
            return
        loai_doi_tuong = cfg["collection"]

        hop = tk.Toplevel(self)
        hop.title(f"Tài liệu đính kèm - {cfg['ten']} {ma_doi_tuong}")
        hop.geometry("1000x560")
        hop.minsize(860, 460)
        hop.configure(bg=MAU["nen"])
        hop.transient(self)

        tk.Label(hop, text=f"Dữ liệu hợp nhất: {loai_doi_tuong} / {ma_doi_tuong}", bg=MAU["nen"], fg=MAU["chu"],
                 font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=18, pady=(16, 4))
        tk.Label(hop, text="Bản ghi có cấu trúc (collection nghiệp vụ) liên kết với dữ liệu phi cấu trúc (TaiLieu + GridFS) qua loaiDoiTuong + maDoiTuong.",
                 bg=MAU["nen"], fg=MAU["chu_phu"], font=("Segoe UI", 9), wraplength=940, justify="left").pack(anchor="w", padx=18, pady=(0, 10))

        khung = tk.Frame(hop, bg=MAU["trang"], highlightbackground=MAU["vien"], highlightthickness=1)
        khung.pack(fill="both", expand=True, padx=18, pady=(0, 14))
        toolbar = tk.Frame(khung, bg=MAU["trang"])
        toolbar.pack(fill="x", padx=10, pady=10)

        xem = tk.Frame(khung, bg=MAU["trang"])
        xem.pack(fill="x", padx=10, pady=(0, 8))
        tk.Label(xem, text="Nội dung text/ghi chú/log (phi cấu trúc):", bg=MAU["trang"], fg=MAU["chu_phu"],
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        txt_noi_dung = tk.Text(xem, height=5, wrap="word", font=("Segoe UI", 9), bg="#FBFCFD", fg=MAU["chu"],
                               highlightbackground=MAU["vien"], highlightthickness=1)
        txt_noi_dung.pack(fill="x", pady=(4, 0))
        txt_noi_dung.configure(state="disabled")

        cot = ("maTaiLieu", "loaiNoiDung", "tieuDe", "tenFile", "kichThuoc", "gridFsId", "createdAt")
        tree_tl = ttk.Treeview(khung, columns=cot, show="headings")
        for c, w in zip(cot, (150, 100, 260, 180, 90, 180, 130)):
            tree_tl.heading(c, text=c)
            tree_tl.column(c, width=w, minwidth=80, anchor="w")
        tree_tl.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        local_docs = {}

        def chon_doc():
            sel = tree_tl.selection()
            if not sel:
                messagebox.showinfo("Chưa chọn", "Chọn một tài liệu.", parent=hop)
                return None
            return local_docs.get(sel[0])

        def hien_noi_dung(_event=None):
            d = chon_doc()
            noi_dung = ""
            if d:
                noi_dung = str(d.get("noiDungText") or "")
                if not noi_dung and d.get("gridFsId"):
                    noi_dung = "(File lưu trong GridFS - dùng Mở file/Tải về để xem)"
            txt_noi_dung.configure(state="normal")
            txt_noi_dung.delete("1.0", "end")
            txt_noi_dung.insert("1.0", noi_dung)
            txt_noi_dung.configure(state="disabled")

        tree_tl.bind("<<TreeviewSelect>>", hien_noi_dung)

        def tai():
            for iid in tree_tl.get_children():
                tree_tl.delete(iid)
            local_docs.clear()
            try:
                site = self.ddb.lay_site_online_dau_tien()
                docs = list(self.ddb.lay_db_site(site)["TaiLieu"].find(
                    {"loaiDoiTuong": loai_doi_tuong, "maDoiTuong": ma_doi_tuong}
                ).sort("createdAt", DESCENDING).limit(500))
            except (PyMongoError, ConnectionError) as exc:
                messagebox.showerror("Lỗi đọc tài liệu", str(exc), parent=hop)
                return
            for d in docs:
                iid = str(d.get("_id"))
                local_docs[iid] = d
                tree_tl.insert("", "end", iid=iid, values=(
                    hien_thi_gia_tri(d.get("maTaiLieu")), hien_thi_gia_tri(d.get("loaiNoiDung")),
                    hien_thi_gia_tri(d.get("tieuDe")), hien_thi_gia_tri(d.get("tenFile")),
                    hien_thi_gia_tri(d.get("kichThuoc")), hien_thi_gia_tri(d.get("gridFsId")),
                    hien_thi_gia_tri(d.get("createdAt")),
                ))
            hien_noi_dung()

        def mo_file():
            d = chon_doc()
            if not d:
                return
            self.documents_by_iid[str(d["_id"])] = d
            fake = ttk.Treeview(hop)
            fake.insert("", "end", iid=str(d["_id"]), values=())
            fake.selection_set(str(d["_id"]))
            self.mo_file_tai_lieu(fake)
            fake.destroy()

        def tai_ve():
            d = chon_doc()
            if not d:
                return
            self.documents_by_iid[str(d["_id"])] = d
            fake = ttk.Treeview(hop)
            fake.insert("", "end", iid=str(d["_id"]), values=())
            fake.selection_set(str(d["_id"]))
            self.tai_file_tai_lieu(fake)
            fake.destroy()

        def xoa():
            d = chon_doc()
            if not d:
                return
            if not messagebox.askyesno("Xác nhận xóa", "Xóa metadata và file GridFS?", parent=hop):
                return
            try:
                gid = self._gridfs_id_tu_doc(d)
                site = d.get("gridFsSite") or d.get("_siteNguon") or self.ddb.lay_site_online_dau_tien()
                if gid:
                    fs = GridFS(self.ddb.lay_db_site(site))
                    if fs.exists(gid):
                        fs.delete(gid)
                self.ddb.xoa_ban_ghi("TaiLieu", d)
                tai()
            except Exception as exc:
                messagebox.showerror("Lỗi xóa", str(exc), parent=hop)

        tk.Button(toolbar, text="+ Thêm tài liệu", command=lambda: self.mo_form_tai_lieu(loai_doi_tuong, ma_doi_tuong, on_saved=tai),
                  bg=MAU["xanh"], fg="white", relief="flat", padx=10, pady=7, cursor="hand2").pack(side="left")
        tk.Button(toolbar, text="Mở file", command=mo_file, bg="#EEF7F1", fg=MAU["xanh_la"], relief="flat",
                  padx=10, pady=7, cursor="hand2").pack(side="left", padx=6)
        tk.Button(toolbar, text="Tải về", command=tai_ve, bg="#EEF4FB", fg=MAU["xanh_dam"], relief="flat",
                  padx=10, pady=7, cursor="hand2").pack(side="left", padx=6)
        tk.Button(toolbar, text="Xóa", command=xoa, bg="#FCEEEE", fg=MAU["do"], relief="flat",
                  padx=10, pady=7, cursor="hand2").pack(side="left", padx=6)
        tk.Button(toolbar, text="Làm mới", command=tai, bg="#EEF1F4", fg=MAU["chu"], relief="flat",
                  padx=10, pady=7, cursor="hand2").pack(side="left", padx=6)
        tai()

    def mo_form_tai_lieu(self, loai_doi_tuong=None, ma_doi_tuong=None, doc_cu=None, on_saved=None):
        hop = tk.Toplevel(self)
        la_sua = doc_cu is not None
        hop.title(("Sửa" if la_sua else "Thêm") + " tài liệu phi cấu trúc")
        hop.geometry("660x700")
        hop.minsize(580, 560)
        hop.configure(bg=MAU["trang"])
        hop.transient(self)
        hop.grab_set()

        tk.Label(hop, text=("SỬA TÀI LIỆU PHI CẤU TRÚC" if la_sua else "THÊM TÀI LIỆU PHI CẤU TRÚC"),
                 bg=MAU["trang"], fg=MAU["chu"], font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=22, pady=(18, 4))
        tk.Label(hop, text="Lưu metadata trong TaiLieu (MongoDB) và file (nếu có) trong GridFS. Liên kết với dữ liệu có cấu trúc bằng loaiDoiTuong + maDoiTuong.",
                 bg=MAU["trang"], fg=MAU["chu_phu"], font=("Segoe UI", 9), wraplength=600, justify="left").pack(anchor="w", padx=22, pady=(0, 10))

        form = tk.Frame(hop, bg=MAU["trang"])
        form.pack(fill="both", expand=True, padx=22)
        form.grid_columnconfigure(0, weight=1)

        def row(label, r, value=""):
            tk.Label(form, text=label, bg=MAU["trang"], fg=MAU["chu"], font=("Segoe UI", 9, "bold")).grid(row=r*2, column=0, sticky="w", pady=(6, 3))
            e = ttk.Entry(form)
            e.grid(row=r*2+1, column=0, sticky="ew", ipady=3)
            if value:
                e.insert(0, str(value))
            return e

        loai_dt_mac_dinh = loai_doi_tuong or (doc_cu.get("loaiDoiTuong", "") if doc_cu else "")
        ma_dt_mac_dinh = ma_doi_tuong or (doc_cu.get("maDoiTuong", "") if doc_cu else "")
        e_ma = row("Mã tài liệu *", 0, (doc_cu.get("maTaiLieu") if doc_cu else tao_ma_tai_lieu()))
        e_loai_dt = row("Loại đối tượng nghiệp vụ (SanPham/HoaDon/...) *", 1, loai_dt_mac_dinh)
        e_ma_dt = row("Mã đối tượng nghiệp vụ *", 2, ma_dt_mac_dinh)
        e_tieu_de = row("Tiêu đề / mô tả *", 3, (doc_cu.get("tieuDe", "") if doc_cu else ""))
        e_loai = row("Loại nội dung (text/note/log/image/pdf/file)", 4, (doc_cu.get("loaiNoiDung", "note") if doc_cu else "note"))
        e_tags = row("Tags (phân cách dấu phẩy)", 5, (", ".join(doc_cu.get("tags", [])) if doc_cu and isinstance(doc_cu.get("tags"), list) else ""))
        e_nguoi = row("Người tạo / nguồn", 6, (doc_cu.get("nguoiTao", "") if doc_cu else ""))
        e_ghi_chu = row("Nội dung text / ghi chú / log (tùy chọn)", 7, (doc_cu.get("noiDungText", "") if doc_cu else ""))

        file_state = {"path": None, "name": doc_cu.get("tenFile") if doc_cu else None, "mime": doc_cu.get("mimeType") if doc_cu else None, "size": doc_cu.get("kichThuoc") if doc_cu else None}
        file_label = "Chưa chọn file mới." if not doc_cu or not doc_cu.get("gridFsId") else f"Đang gắn GridFS: {doc_cu.get('tenFile') or doc_cu.get('gridFsId')}"
        lbl_file = tk.Label(form, text=file_label, bg=MAU["trang"], fg=MAU["chu_phu"], font=("Segoe UI", 9))
        lbl_file.grid(row=16, column=0, sticky="w", pady=(10, 4))

        def chon_file():
            p = filedialog.askopenfilename(title="Chọn file đính kèm")
            if not p:
                return
            pth = Path(p)
            mime = mimetypes.guess_type(pth.name)[0] or "application/octet-stream"
            file_state.update({"path": str(pth), "name": pth.name, "mime": mime, "size": pth.stat().st_size})
            lbl_file.configure(text=f"File mới: {pth.name} ({file_state['size']} bytes, {mime})", fg=MAU["xanh_la"])
            if not e_tieu_de.get().strip():
                e_tieu_de.insert(0, pth.stem)
            e_loai.delete(0, "end")
            e_loai.insert(0, xac_dinh_loai_noi_dung(pth.name, mime))

        tk.Button(form, text="Chọn file...", command=chon_file, bg=MAU["xanh_sang"], fg=MAU["xanh_dam"], relief="flat",
                  padx=12, pady=7, cursor="hand2").grid(row=17, column=0, sticky="w", pady=(0, 8))

        def luu():
            ma_tl = e_ma.get().strip()
            loai_dt = e_loai_dt.get().strip()
            ma_dt = e_ma_dt.get().strip()
            tieu_de = e_tieu_de.get().strip()
            if not ma_tl or not loai_dt or not ma_dt or not tieu_de:
                messagebox.showwarning("Thiếu thông tin", "Mã tài liệu, Loại đối tượng, Mã đối tượng và Tiêu đề là bắt buộc.", parent=hop)
                return
            tags = [t.strip().lower() for t in e_tags.get().split(",") if t.strip()]
            gridfs_id = doc_cu.get("gridFsId") if doc_cu else None
            ten_file = file_state.get("name") or (doc_cu.get("tenFile") if doc_cu else None)
            mime_type = file_state.get("mime") or (doc_cu.get("mimeType") if doc_cu else None)
            kich_thuoc = file_state.get("size") or (doc_cu.get("kichThuoc") if doc_cu else None)
            gridfs_site = doc_cu.get("gridFsSite") if doc_cu else None
            try:
                if file_state.get("path"):
                    site = self.ddb.lay_site_online_dau_tien()
                    fs = GridFS(self.ddb.lay_db_site(site))
                    with open(file_state["path"], "rb") as fh:
                        gridfs_id = fs.put(
                            fh,
                            filename=file_state["name"],
                            contentType=file_state.get("mime"),
                            metadata={"loaiDoiTuong": loai_dt, "maDoiTuong": ma_dt, "maTaiLieu": ma_tl},
                        )
                    gridfs_id = str(gridfs_id)
                    du_lieu_them = {"gridFsSite": site}  # lưu site chứa file
                    if doc_cu and doc_cu.get("gridFsId") and str(doc_cu.get("gridFsId")) != str(gridfs_id):
                        old_id = self._gridfs_id_tu_doc(doc_cu)
                        old_site = doc_cu.get("gridFsSite") or doc_cu.get("_siteNguon") or site
                        if old_id:
                            old_fs = GridFS(self.ddb.lay_db_site(old_site))
                            if old_fs.exists(old_id):
                                old_fs.delete(old_id)
                else: 
                    du_lieu_them = {}
                    if gridfs_id is not None:
                        gridfs_id = str(gridfs_id)
            except Exception as exc:
                messagebox.showerror("Lỗi lưu file GridFS", str(exc), parent=hop)
                return

            du_lieu = {
                "maTaiLieu": ma_tl,
                "loaiDoiTuong": loai_dt,
                "maDoiTuong": ma_dt,
                "loaiNoiDung": e_loai.get().strip() or xac_dinh_loai_noi_dung(str(ten_file or ""), mime_type),
                "tieuDe": tieu_de,
                "tags": tags,
                "nguoiTao": e_nguoi.get().strip(),
                "noiDungText": e_ghi_chu.get().strip(),
            }
            if ten_file:
                du_lieu["tenFile"] = ten_file
            if mime_type:
                du_lieu["mimeType"] = mime_type
            if kich_thuoc is not None:
                du_lieu["kichThuoc"] = int(kich_thuoc)
            if gridfs_id:
                du_lieu["gridFsId"] = str(gridfs_id)
            # Thêm gridFsSite nếu có upload file mới
            if 'du_lieu_them' in dir() and du_lieu_them:
                du_lieu.update(du_lieu_them)
            du_lieu["searchKhongDau"] = tao_search_khong_dau("tai_lieu", du_lieu) or ""
            now = utc_now()
            try:
                if la_sua:
                    du_lieu["updatedAt"] = now
                    unset = {k: "" for k in ["tenFile", "mimeType", "kichThuoc", "gridFsId", "nguoiTao", "noiDungText"] if not du_lieu.get(k)}
                    self.ddb.cap_nhat_ban_ghi("TaiLieu", doc_cu, du_lieu, unset)
                else:
                    self.ddb.them_ban_ghi("TaiLieu", du_lieu)
            except DuplicateKeyError:
                messagebox.showerror("Trùng mã", "Mã tài liệu đã tồn tại.", parent=hop)
                return
            except (PyMongoError, ConnectionError, ValueError) as exc:
                messagebox.showerror("Lỗi MongoDB", str(exc), parent=hop)
                return
            hop.destroy()
            if on_saved:
                on_saved()
            messagebox.showinfo("Thành công", "Đã lưu dữ liệu phi cấu trúc.", parent=self)

        nut_duoi = tk.Frame(hop, bg=MAU["trang"])
        nut_duoi.pack(fill="x", padx=22, pady=14)
        tk.Button(nut_duoi, text="Hủy", command=hop.destroy, bg="#EEF1F4", fg=MAU["chu"], relief="flat", padx=18, pady=9, cursor="hand2").pack(side="right", padx=(8, 0))
        tk.Button(nut_duoi, text="Lưu tài liệu", command=luu, bg=MAU["xanh"], fg="white", activebackground=MAU["xanh_dam"], relief="flat", padx=18, pady=9, cursor="hand2").pack(side="right")

    def mo_form_du_lieu(self, ma, hanh_dong, doc_cu=None):
        cfg = MODULES[ma]
        la_sua = hanh_dong == "sua"
        hop = tk.Toplevel(self)
        hop.title(("Sửa " if la_sua else "Thêm ") + cfg["ten"])
        hop.geometry("580x690")
        hop.minsize(500, 520)
        hop.configure(bg=MAU["trang"])
        hop.transient(self)
        hop.grab_set()

        tk.Label(hop, text=("SỬA THÔNG TIN" if la_sua else cfg["nut_them"].upper()),
                 bg=MAU["trang"], fg=MAU["chu"], font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=22, pady=(20, 5))
        tk.Label(hop, text="Trường có dấu * là NOT NULL theo ERD. Để trống trường có mặc định sẽ tự gán giá trị.",
                 bg=MAU["trang"], fg=MAU["chu_phu"], font=("Segoe UI", 9)).pack(anchor="w", padx=22, pady=(0, 12))

        vung = tk.Frame(hop, bg=MAU["trang"])
        vung.pack(fill="both", expand=True, padx=22)
        canvas = tk.Canvas(vung, bg=MAU["trang"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(vung, orient="vertical", command=canvas.yview)
        form = tk.Frame(canvas, bg=MAU["trang"])
        form.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=form, anchor="nw", width=505)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        entries = {}
        for idx, field_def in enumerate(cfg["fields"]):
            key, label, kind, required, _rb, mac_dinh = field_def
            tk.Label(form, text=label + (" *" if required else ""), bg=MAU["trang"], fg=MAU["chu"],
                     font=("Segoe UI", 9, "bold")).grid(row=idx * 2, column=0, sticky="w", pady=(7, 4))
            ent = ttk.Entry(form)
            ent.grid(row=idx * 2 + 1, column=0, sticky="ew", ipady=3)
            form.grid_columnconfigure(0, weight=1)

            if doc_cu and doc_cu.get(key) is not None:
                val = doc_cu.get(key)
                if isinstance(val, datetime):
                    val = val.strftime("%Y-%m-%d")
                elif isinstance(val, bool):
                    val = "true" if val else "false"
                elif isinstance(val, dict):
                    import json as _json
                    val = _json.dumps(val, ensure_ascii=False)
                elif isinstance(val, list):                     
                    val = ", ".join(str(x) for x in val)
                ent.insert(0, str(val))
            elif not la_sua:
                if key in ("maCN", "maCNXuat") and self.ddb.site_hien_tai != "ALL":
                    ent.insert(0, self.ddb.site_hien_tai)
                elif mac_dinh is not None:
                    ent.insert(0, "true" if mac_dinh is True else ("false" if mac_dinh is False else str(mac_dinh)))
            entries[key] = ent

        def luu():
            du_lieu = {}
            try:
                for field_def in cfg["fields"]:
                    key = field_def[0]
                    value = chuyen_gia_tri(field_def, entries[key].get())
                    if value is not None:
                        du_lieu[key] = value
            except ValueError as exc:
                messagebox.showwarning("Vi phạm ràng buộc ERD", str(exc), parent=hop)
                return
            chuoi_khong_dau = tao_search_khong_dau(ma, du_lieu) 
            if chuoi_khong_dau is not None:                     
                du_lieu["searchKhongDau"] = chuoi_khong_dau
            now = utc_now()
            try:
                if la_sua:
                    cac_truong = {f[0] for f in cfg["fields"]}
                    can_xoa = {k: "" for k in cac_truong if k not in du_lieu}
                    thong_bao = self.ddb.cap_nhat_ban_ghi(cfg["collection"], doc_cu, du_lieu, can_xoa)
                else:
                    thong_bao = self.ddb.them_ban_ghi(cfg["collection"], du_lieu)
            except DuplicateKeyError:
                messagebox.showerror("Trùng khóa (PK/UK)", "Mã định danh hoặc trường duy nhất (CCCD/SĐT/Mã vạch) đã tồn tại.", parent=hop)
                return
            except (ValueError, ConnectionError, PyMongoError) as exc:
                messagebox.showerror("Lỗi lưu dữ liệu phân tán", str(exc), parent=hop)
                return

            hop.destroy()
            if hasattr(self, "tree_hien_tai") and self.tree_hien_tai.winfo_exists():
                self.tai_du_lieu_module(ma, self.tree_hien_tai)
            messagebox.showinfo("Thành công", thong_bao, parent=self)

        nut_duoi = tk.Frame(hop, bg=MAU["trang"])
        nut_duoi.pack(fill="x", padx=22, pady=17)
        tk.Button(nut_duoi, text="Hủy", command=hop.destroy, bg="#EEF1F4", fg=MAU["chu"],
                  relief="flat", padx=18, pady=9, cursor="hand2").pack(side="right", padx=(8, 0))
        tk.Button(nut_duoi, text="Lưu vào hệ thống phân tán", command=luu, bg=MAU["xanh"], fg="white",
                  activebackground=MAU["xanh_dam"], relief="flat", padx=18, pady=9, cursor="hand2").pack(side="right")

    def don_noi_dung(self):
        if self.khung_noi_dung is not None:
            for widget in self.khung_noi_dung.winfo_children():
                widget.destroy()

    def dong_ung_dung(self):
        try:
            if getattr(self, "ddb", None):
                self.ddb.dong_tat_ca()
        finally:
            self.destroy()


if __name__ == "__main__":
    app = UngDungThoiTrang()
    if app.da_ket_noi:
        app.mainloop()