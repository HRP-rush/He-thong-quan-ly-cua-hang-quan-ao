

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
from decimal import InvalidOperation
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

try:
    from dotenv import dotenv_values
except ImportError as exc:
    raise SystemExit(
        "Thiếu thư viện python-dotenv. Hãy chạy: python -m pip install -r requirements.txt"
    ) from exc

try:
    from bson import ObjectId
    from bson.decimal128 import Decimal128
    from gridfs import GridFS
    from pymongo import ASCENDING, DESCENDING, TEXT, MongoClient
    from pymongo.errors import DuplicateKeyError, PyMongoError, ServerSelectionTimeoutError
except ImportError as exc:
    raise SystemExit(
        "Thiếu thư viện kết nối MongoDB. Hãy chạy: python -m pip install -r requirements.txt"
    ) from exc

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

# Đọc trực tiếp từ file .env, không dùng giá trị dự phòng trong mã Python
# và không lấy cấu hình MongoDB từ biến môi trường của Windows.
if not ENV_PATH.is_file():
    raise SystemExit(
        f"Không tìm thấy file cấu hình: {ENV_PATH}\n"
        "Hãy đặt file .env cùng thư mục với file Python đang chạy."
    )

CAU_HINH_ENV = dotenv_values(ENV_PATH)

def doc_env_bat_buoc(ten: str) -> str:
    gia_tri = CAU_HINH_ENV.get(ten)
    if gia_tri is None or not str(gia_tri).strip():
        raise SystemExit(f"Thiếu {ten} trong file .env. Hãy bổ sung cấu hình rồi chạy lại.")
    return str(gia_tri).strip()

TEN_HE_THONG = "HỆ THỐNG QUẢN LÝ CHUỖI CỬA HÀNG THỜI TRANG"
MONGO_URI = doc_env_bat_buoc("MONGODB_URI")
TEN_DATABASE = doc_env_bat_buoc("MONGODB_DATABASE")

SO_VONG_HASH = 310_000

MAU = {
    "xanh_dam": "#155D86", "xanh": "#176B96", "xanh_sang": "#EAF3F9",
    "xanh_nhat": "#F3F7FB", "nen": "#F4F5F9", "trang": "#FFFFFF",
    "chu": "#263746", "chu_phu": "#7A8792", "vien": "#E1E6EB",
    "xanh_la": "#23866B", "cam": "#D58A2A", "do": "#C65353",
}

# Mỗi trường: (tên_trường_trong_MongoDB, nhãn, kiểu_dữ_liệu, bắt_buộc)
# Các mã liên kết (maCN, maSKU, maKH...) được lưu dưới dạng chuỗi tham chiếu.
def truong(ma: str, nhan: str, kieu: str = "text", bat_buoc: bool = False):
    return (ma, nhan, kieu, bat_buoc)

# Mô hình đúng theo báo cáo Chương 3: 18 bảng nguồn -> 13 collection đích.
# 5 cặp cha-chi tiết được nhúng (Embedded): SanPham.bienThe, HoaDon.chiTiet,
# PhieuNhap.chiTiet, PhieuChuyenKho.chiTiet, PhieuKiemKe.chiTiet.
# Các collection dùng chung giữ riêng và liên kết bằng mã tham chiếu (Reference).
# TonKhoChiNhanh giữ độc lập (cặp chi nhánh - SKU).
MODULES: dict[str, dict[str, Any]] = {
        "hoa_don": {
        "nhom": "BÁN HÀNG", "ten": "Hóa đơn", "collection": "HoaDon", "ma": "maHD",
        "mo_ta": "Quản lý hóa đơn bán hàng (nhúng chi tiết dòng hàng theo báo cáo).", "nut_them": "Thêm hóa đơn",
        "fields": [truong("maHD", "Mã hóa đơn", "text", True), truong("maCN", "Mã chi nhánh", "text", True),
                   truong("maNV", "Mã nhân viên", "text", True), truong("maKH", "Mã khách hàng"),
                   truong("maHDGoc", "Mã hóa đơn gốc / đổi trả"), truong("ngayLap", "Ngày lập (YYYY-MM-DD)", "date", True),
                   truong("tongTienHang", "Tổng tiền hàng", "decimal"), truong("chietKhau", "Chiết khấu", "decimal"),
                   truong("tongThanhToan", "Tổng thanh toán", "decimal"), truong("phuongThucTT", "Phương thức thanh toán"),
                   truong("trangThai", "Trạng thái (mã số)", "int"),
                   truong("ghiChu", "Ghi chú đơn hàng / đổi trả"),
                   truong("chiTiet", "Chi tiết hóa đơn (JSON mảng: maSKU,soLuong,donGiaBan,giamGiaDong)", "json_list")],
        "hien": ["maHD", "maKH", "maNV", "maCN", "tongThanhToan", "trangThai"],
    },
    "khach_hang": {
        "nhom": "BÁN HÀNG", "ten": "Khách hàng", "collection": "KhachHang", "ma": "maKH",
        "mo_ta": "Thông tin khách hàng và điểm tích lũy.", "nut_them": "Thêm khách hàng",
        "fields": [truong("maKH", "Mã khách hàng", "text", True), truong("maHang", "Mã hạng thành viên"),
                   truong("hoTen", "Họ tên", "text", True), truong("sdt", "Số điện thoại", "text", True),
                   truong("diemTichLuy", "Điểm tích lũy", "int"),
                   truong("ghiChuSoThich", "Ghi chú / Sở thích")],
        "hien": ["maKH", "hoTen", "sdt", "maHang", "diemTichLuy"],
    },
    "hang_thanh_vien": {
        "nhom": "BÁN HÀNG", "ten": "Hạng thành viên", "collection": "HangThanhVien", "ma": "maHang",
        "mo_ta": "Cấu hình hạng thành viên, điểm và tỷ lệ giảm giá.", "nut_them": "Thêm hạng thành viên",
        "fields": [truong("maHang", "Mã hạng", "text", True), truong("tenHang", "Tên hạng", "text", True),
                   truong("diemToiThieu", "Điểm tối thiểu", "int"), truong("phanTramGiam", "Phần trăm giảm", "decimal")],
        "hien": ["maHang", "tenHang", "diemToiThieu", "phanTramGiam"],
    },
    "san_pham": {
        "nhom": "SẢN PHẨM", "ten": "Sản phẩm", "collection": "SanPham", "ma": "maSP",
        "mo_ta": "Thông tin sản phẩm (nhúng biến thể SKU theo báo cáo).", "nut_them": "Thêm sản phẩm",
        "fields": [truong("maSP", "Mã sản phẩm", "text", True), truong("maDanhMuc", "Mã danh mục", "int", True),
                   truong("tenSP", "Tên sản phẩm", "text", True), truong("chatLieu", "Chất liệu"),
                   truong("trangThai", "Trạng thái (true/false)", "bool"),
                   truong("moTaChiTiet", "Mô tả chi tiết"),
                   truong("tags", "Từ khóa / Tags (cách nhau dấu phẩy)", "tags"),
                   truong("ghiChuBaoQuan", "Hướng dẫn bảo quản"),
                   truong("bienThe", "Biến thể SKU (JSON mảng: maSKU,maVach,mauSac,size,giaVonChuan,giaNiemYet)", "json_list")],
        "hien": ["maSP", "tenSP", "maDanhMuc", "chatLieu", "tags", "trangThai"],
    },
    "danh_muc": {
        "nhom": "SẢN PHẨM", "ten": "Danh mục sản phẩm", "collection": "DanhMuc", "ma": "maDanhMuc",
        "mo_ta": "Danh mục và danh mục cha của sản phẩm.", "nut_them": "Thêm danh mục",
        "fields": [truong("maDanhMuc", "Mã danh mục", "int", True), truong("maDanhMucCha", "Mã danh mục cha", "int"),
                   truong("tenDanhMuc", "Tên danh mục", "text", True)],
        "hien": ["maDanhMuc", "maDanhMucCha", "tenDanhMuc"],
    },
    "ton_kho": {
        "nhom": "KHO VẬN", "ten": "Tồn kho chi nhánh", "collection": "TonKhoChiNhanh", "ma": None,
        "mo_ta": "Theo dõi số lượng từng SKU tại mỗi chi nhánh (collection độc lập theo báo cáo).", "nut_them": "Thêm dòng tồn kho",
        "fields": [truong("maCN", "Mã chi nhánh", "text", True), truong("maSKU", "Mã SKU", "text", True),
                   truong("soLuongTon", "Số lượng tồn", "int", True), truong("soLuongDangChuyen", "Số lượng đang chuyển", "int"),
                   truong("dinhMucMin", "Định mức tối thiểu", "int"), truong("giaVonBinhQuan", "Giá vốn bình quân", "decimal")],
        "hien": ["maCN", "maSKU", "soLuongTon", "soLuongDangChuyen", "dinhMucMin", "giaVonBinhQuan"],
    },
    "phieu_nhap": {
        "nhom": "KHO VẬN", "ten": "Phiếu nhập hàng", "collection": "PhieuNhap", "ma": "maPhieuNhap",
        "mo_ta": "Phiếu nhập hàng từ nhà cung cấp (nhúng chi tiết theo báo cáo).", "nut_them": "Thêm phiếu nhập",
        "fields": [truong("maPhieuNhap", "Mã phiếu nhập", "text", True), truong("maCN", "Mã chi nhánh", "text", True),
                   truong("maNCC", "Mã nhà cung cấp", "text", True), truong("maNV", "Mã nhân viên", "text", True),
                   truong("ngayNhap", "Ngày nhập (YYYY-MM-DD)", "date", True), truong("tongTienNhap", "Tổng tiền nhập", "decimal"),
                   truong("trangThai", "Trạng thái (mã số)", "int"),
                   truong("chiTiet", "Chi tiết phiếu nhập (JSON mảng: maSKU,soLuongNhap,donGiaNhap)", "json_list")],
        "hien": ["maPhieuNhap", "maCN", "maNCC", "maNV", "ngayNhap", "tongTienNhap", "trangThai"],
    },
    "chuyen_kho": {
        "nhom": "KHO VẬN", "ten": "Phiếu chuyển kho", "collection": "PhieuChuyenKho", "ma": "maPhieuChuyen",
        "mo_ta": "Phiếu chuyển hàng giữa các chi nhánh (nhúng chi tiết theo báo cáo).", "nut_them": "Thêm phiếu chuyển kho",
        "fields": [truong("maPhieuChuyen", "Mã phiếu chuyển", "text", True), truong("maCNXuat", "Mã chi nhánh xuất", "text", True),
                   truong("maCNNhap", "Mã chi nhánh nhận", "text", True), truong("maNVXuat", "Mã nhân viên xuất", "text", True),
                   truong("maNVNhan", "Mã nhân viên nhận"), truong("ngayXuat", "Ngày xuất (YYYY-MM-DD)", "date", True),
                   truong("ngayNhan", "Ngày nhận (YYYY-MM-DD)", "date"), truong("trangThai", "Trạng thái (mã số)", "int"),
                   truong("chiTiet", "Chi tiết chuyển kho (JSON mảng: maSKU,soLuongXuat,soLuongThucNhan,ghiChuLech)", "json_list")],
        "hien": ["maPhieuChuyen", "maCNXuat", "maCNNhap", "maNVXuat", "ngayXuat", "trangThai"],
    },
    "kiem_ke": {
        "nhom": "KHO VẬN", "ten": "Phiếu kiểm kê", "collection": "PhieuKiemKe", "ma": "maPhieuKK",
        "mo_ta": "Phiếu kiểm kê tại chi nhánh (nhúng chi tiết theo báo cáo).", "nut_them": "Thêm phiếu kiểm kê",
        "fields": [truong("maPhieuKK", "Mã phiếu kiểm kê", "text", True), truong("maCN", "Mã chi nhánh", "text", True),
                   truong("maNV", "Mã nhân viên", "text", True), truong("ngayKiemKe", "Ngày kiểm kê (YYYY-MM-DD)", "date", True),
                   truong("trangThai", "Trạng thái (mã số)", "int"),
                   truong("ghiChu", "Ghi chú đợt kiểm kê"),
                   truong("chiTiet", "Chi tiết kiểm kê (JSON mảng: maSKU,tonHeThong,tonThucTe,lyDoLech)", "json_list")],
        "hien": ["maPhieuKK", "maCN", "maNV", "ngayKiemKe", "trangThai"],
    },
    "nhan_vien": {
        "nhom": "DANH MỤC HỆ THỐNG", "ten": "Nhân viên", "collection": "NhanVien", "ma": "maNV",
        "mo_ta": "Thông tin nhân viên, chi nhánh và chức vụ.", "nut_them": "Thêm nhân viên",
        "fields": [truong("maNV", "Mã nhân viên", "text", True), truong("maCN", "Mã chi nhánh", "text", True),
                   truong("maCV", "Mã chức vụ", "text", True), truong("hoTen", "Họ tên", "text", True),
                   truong("cccd", "CCCD", "text"), truong("luongThucTe", "Lương thực tế", "decimal"),
                   truong("trangThai", "Trạng thái (true/false)", "bool")],
        "hien": ["maNV", "hoTen", "maCN", "maCV", "cccd", "luongThucTe", "trangThai"],
    },
    "chuc_vu": {
        "nhom": "DANH MỤC HỆ THỐNG", "ten": "Chức vụ", "collection": "ChucVu", "ma": "maCV",
        "mo_ta": "Danh mục chức vụ và chính sách lương.", "nut_them": "Thêm chức vụ",
        "fields": [truong("maCV", "Mã chức vụ", "text", True), truong("tenCV", "Tên chức vụ", "text", True),
                   truong("luongCB", "Lương cơ bản", "decimal"), truong("phuCap", "Phụ cấp", "decimal")],
        "hien": ["maCV", "tenCV", "luongCB", "phuCap"],
    },
    "chi_nhanh": {
        "nhom": "DANH MỤC HỆ THỐNG", "ten": "Chi nhánh", "collection": "ChiNhanh", "ma": "maCN",
        "mo_ta": "Thông tin các cửa hàng/chi nhánh trong hệ thống.", "nut_them": "Thêm chi nhánh",
        "fields": [truong("maCN", "Mã chi nhánh", "text", True), truong("tenCN", "Tên chi nhánh", "text", True),
                   truong("diaChi", "Địa chỉ", "text", True), truong("loaiCN", "Loại chi nhánh (mã số)", "int"),
                   truong("trangThai", "Trạng thái (true/false)", "bool")],
        "hien": ["maCN", "tenCN", "diaChi", "loaiCN", "trangThai"],
    },
    "nha_cung_cap": {
        "nhom": "DANH MỤC HỆ THỐNG", "ten": "Nhà cung cấp", "collection": "NhaCungCap", "ma": "maNCC",
        "mo_ta": "Thông tin liên hệ các nhà cung cấp.", "nut_them": "Thêm nhà cung cấp",
        "fields": [truong("maNCC", "Mã nhà cung cấp", "text", True), truong("tenNCC", "Tên nhà cung cấp", "text", True),
                   truong("sdt", "Số điện thoại", "text"), truong("diaChi", "Địa chỉ", "text")],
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
    ("TỔNG QUAN", [("home", "Trang chủ")]),
    ("BÁN HÀNG", [(k, v["ten"]) for k, v in MODULES.items() if v["nhom"] == "BÁN HÀNG"]),
    ("SẢN PHẨM", [(k, v["ten"]) for k, v in MODULES.items() if v["nhom"] == "SẢN PHẨM"]),
    ("KHO VẬN", [(k, v["ten"]) for k, v in MODULES.items() if v["nhom"] == "KHO VẬN"]),
    ("DANH MỤC HỆ THỐNG", [(k, v["ten"]) for k, v in MODULES.items() if v["nhom"] == "DANH MỤC HỆ THỐNG"]),
    ("DỮ LIỆU PHI CẤU TRÚC", [(k, v["ten"]) for k, v in MODULES.items() if v["nhom"] == "DỮ LIỆU PHI CẤU TRÚC"]),
]


def utc_now() -> datetime:
    # Lưu timestamp dạng UTC-naive để PyMongo không tự diễn giải giờ local thành UTC.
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
    key, label, kind, required = field_def
    value = raw.strip()
    if not value:
        if required:
            raise ValueError(f"Trường '{label}' không được để trống.")
        return None
    try:
        if kind == "int":
            return int(value)
        if kind == "decimal":
            try:
                return Decimal128(value.replace(",", "."))
            except (InvalidOperation, ValueError) as exc:
                raise ValueError(f"'{label}' phải là số thập phân hợp lệ.") from exc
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


class UngDungThoiTrang(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TEN_HE_THONG)
        self.geometry("1366x768")
        self.minsize(1120, 680)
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
        self.module_hien_tai = None
        self.tai_khoan_hien_tai = None
        self.documents_by_iid: dict[str, dict] = {}
        self.da_ket_noi = False

        try:
            self.mongo_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
            self.mongo_client.admin.command("ping")
            self.db = self.mongo_client[TEN_DATABASE]
            self.fs = GridFS(self.db)  # lưu file phi cấu trúc
            self.tao_index()
            self.bo_sung_truong_phi_cau_truc()
            self.da_ket_noi = True
        except (ServerSelectionTimeoutError, PyMongoError, ValueError) as exc:
            messagebox.showerror(
                "Không kết nối được MongoDB",
                "Không thể kết nối MongoDB Community Server.\n\n"
                f"Database: {TEN_DATABASE}\n\n"
                "Hãy kiểm tra MongoDB Server đang chạy và MONGODB_URI trong file .env.\n\n"
                f"Chi tiết: {exc}",
            )
            self.destroy()
            return

        if self.db["TaiKhoan"].count_documents({}) == 0:
            self.hien_trang_tao_quan_tri_dau_tien()
        else:
            self.hien_trang_dang_nhap()

    def cau_hinh_style(self):
        self.style.configure("Treeview", background=MAU["trang"], foreground=MAU["chu"],
                             rowheight=34, fieldbackground=MAU["trang"], font=("Segoe UI", 9))
        self.style.configure("Treeview.Heading", background=MAU["xanh_sang"], foreground=MAU["chu"],
                             font=("Segoe UI", 9, "bold"), padding=(8, 9), relief="flat")
        self.style.map("Treeview", background=[("selected", "#DCECF6")],
                       foreground=[("selected", MAU["chu"])])
        self.style.configure("TEntry", padding=7, font=("Segoe UI", 10))

    def tao_index(self):
        """Tạo index theo báo cáo Ch.3.11 (4 loại: đơn/hỗn hợp/thưa thớt/duy nhất) + index phục vụ app."""
        db = self.db
        index_specs = [
            # 3.11.3.1 NhanVien
            ("NhanVien", [("maCN", ASCENDING), ("trangThai", ASCENDING)], {}),
            ("NhanVien", [("cccd", ASCENDING)], {"unique": True, "sparse": True}),
            # DanhMuc / SanPham
            ("DanhMuc", [("maDanhMucCha", ASCENDING)], {}),
            ("SanPham", [("maDanhMuc", ASCENDING), ("trangThai", ASCENDING)], {}),
            # 3.11.3.3 KhachHang
            ("KhachHang", [("maHang", ASCENDING)], {}),
            ("KhachHang", [("sdt", ASCENDING)], {"unique": True, "sparse": True}),
            # 3.11.3.4 HoaDon
            ("HoaDon", [("maCN", ASCENDING), ("ngayLap", DESCENDING)], {}),
            ("HoaDon", [("maNV", ASCENDING), ("ngayLap", DESCENDING)], {}),
            ("HoaDon", [("maKH", ASCENDING), ("ngayLap", DESCENDING)], {}),
            # 3.11.3.5 PhieuChuyenKho
            ("PhieuChuyenKho", [("maCNXuat", ASCENDING), ("ngayXuat", DESCENDING)], {}),
            ("PhieuChuyenKho", [("maCNNhap", ASCENDING), ("ngayXuat", DESCENDING)], {}),
            ("PhieuChuyenKho", [("maNVNhan", ASCENDING)], {"sparse": True}),
            # 3.11.3.6 PhieuNhap
            ("PhieuNhap", [("maCN", ASCENDING), ("ngayNhap", DESCENDING)], {}),
            ("PhieuNhap", [("maNCC", ASCENDING), ("ngayNhap", DESCENDING)], {}),
            # 3.11.3.7 PhieuKiemKe
            ("PhieuKiemKe", [("maCN", ASCENDING), ("ngayKiemKe", DESCENDING)], {}),
            # 3.11.3.8 TonKhoChiNhanh
            ("TonKhoChiNhanh", [("maCN", ASCENDING), ("maSKU", ASCENDING)], {"unique": True}),
            ("TonKhoChiNhanh", [("maSKU", ASCENDING), ("maCN", ASCENDING)], {}),
            # Phục vụ tra cứu theo mã nghiệp vụ (khớp _id/mã trong báo cáo + UI)
            ("ChiNhanh", [("maCN", ASCENDING)], {"unique": True, "sparse": True}),
            ("ChucVu", [("maCV", ASCENDING)], {"unique": True, "sparse": True}),
            ("NhanVien", [("maNV", ASCENDING)], {"unique": True, "sparse": True}),
            ("DanhMuc", [("maDanhMuc", ASCENDING)], {"unique": True, "sparse": True}),
            ("SanPham", [("maSP", ASCENDING)], {"unique": True, "sparse": True}),
            ("HangThanhVien", [("maHang", ASCENDING)], {"unique": True, "sparse": True}),
            ("KhachHang", [("maKH", ASCENDING)], {"unique": True, "sparse": True}),
            ("NhaCungCap", [("maNCC", ASCENDING)], {"unique": True, "sparse": True}),
            ("HoaDon", [("maHD", ASCENDING)], {"unique": True, "sparse": True}),
            ("PhieuChuyenKho", [("maPhieuChuyen", ASCENDING)], {"unique": True, "sparse": True}),
            ("PhieuNhap", [("maPhieuNhap", ASCENDING)], {"unique": True, "sparse": True}),
            ("PhieuKiemKe", [("maPhieuKK", ASCENDING)], {"unique": True, "sparse": True}),
            # Index trên khóa trong mảng nhúng (theo báo cáo: có thể tạo index trên khóa trong document nhúng/mảng)
            ("SanPham", [("bienThe.maSKU", ASCENDING)], {"sparse": True}),
            ("HoaDon", [("chiTiet.maSKU", ASCENDING)], {"sparse": True}),
            ("PhieuNhap", [("chiTiet.maSKU", ASCENDING)], {"sparse": True}),
            ("PhieuChuyenKho", [("chiTiet.maSKU", ASCENDING)], {"sparse": True}),
            ("PhieuKiemKe", [("chiTiet.maSKU", ASCENDING)], {"sparse": True}),
            # Tài khoản hệ thống (phục vụ ứng dụng)
            ("TaiKhoan", [("tenDangNhap", ASCENDING)], {"unique": True}),
            ("TaiKhoan", [("email", ASCENDING)], {"unique": True}),
            # Hợp nhất phi cấu trúc (metadata TaiLieu) liên kết dữ liệu có cấu trúc
            ("TaiLieu", [("maTaiLieu", ASCENDING)], {"unique": True, "sparse": True}),
            ("TaiLieu", [("loaiDoiTuong", ASCENDING), ("maDoiTuong", ASCENDING), ("createdAt", DESCENDING)], {}),
            ("TaiLieu", [("loaiNoiDung", ASCENDING)], {}),
            ("TaiLieu", [("tags", ASCENDING)], {}),
            ("TaiLieu", [("gridFsId", ASCENDING)], {}),
        ]
        for coll, keys, opts in index_specs:
            try:
                db[coll].create_index(keys, **opts)
            except PyMongoError as exc:
                print(f"Không tạo được index cho {coll} {keys}: {exc}")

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
                [("tieuDe", TEXT), ("tenFile", TEXT), ("noiDungText", TEXT), ("tags", TEXT),
                 ("loaiDoiTuong", TEXT), ("maDoiTuong", TEXT), ("searchKhongDau", TEXT)],
                {"tieuDe": 10, "noiDungText": 6, "tenFile": 5, "tags": 4, "maDoiTuong": 3, "searchKhongDau": 2},
            ),
        }
        for col_name, (fields_idx, weights_idx) in text_indexes.items():
            try:
                self.db[col_name].create_index(
                    fields_idx,
                    name=f"idx_{col_name.lower()}_fulltext",
                    default_language="none",
                    weights=weights_idx,
                )
            except PyMongoError as exc:
                print(f"Không tạo được Text Index cho {col_name}: {exc}")

    def bo_sung_truong_phi_cau_truc(self):
        """Đảm bảo các document cũ trong MongoDB có đủ trường phi cấu trúc và searchKhongDau."""
        try:
            for doc in self.db["SanPham"].find({"searchKhongDau": {"$exists": False}}):
                cap_nhat = {
                    "moTaChiTiet": doc.get("moTaChiTiet", ""),
                    "tags": doc.get("tags", []),
                    "ghiChuBaoQuan": doc.get("ghiChuBaoQuan", ""),
                }
                doc_tam = {**doc, **cap_nhat}
                cap_nhat["searchKhongDau"] = tao_search_khong_dau(
                    "san_pham", doc_tam
                ) or ""
                self.db["SanPham"].update_one({"_id": doc["_id"]}, {"$set": cap_nhat})

            for doc in self.db["KhachHang"].find({"searchKhongDau": {"$exists": False}}):
                cap_nhat = {"ghiChuSoThich": doc.get("ghiChuSoThich", "")}
                doc_tam = {**doc, **cap_nhat}
                cap_nhat["searchKhongDau"] = tao_search_khong_dau(
                    "khach_hang", doc_tam
                ) or ""
                self.db["KhachHang"].update_one({"_id": doc["_id"]}, {"$set": cap_nhat})

            self.db["HoaDon"].update_many(
                {"ghiChu": {"$exists": False}}, {"$set": {"ghiChu": ""}}
            )
            self.db["PhieuKiemKe"].update_many(
                {"ghiChu": {"$exists": False}}, {"$set": {"ghiChu": ""}}
            )

            # Bổ sung searchKhongDau cho TaiLieu (phi cấu trúc) để tra cứu hợp nhất.
            for doc in self.db["TaiLieu"].find({"searchKhongDau": {"$exists": False}}):
                cap_nhat = {
                    "tieuDe": doc.get("tieuDe", ""),
                    "noiDungText": doc.get("noiDungText", ""),
                    "tags": doc.get("tags", []),
                }
                doc_tam = {**doc, **cap_nhat}
                cap_nhat["searchKhongDau"] = tao_search_khong_dau("tai_lieu", doc_tam) or ""
                self.db["TaiLieu"].update_one({"_id": doc["_id"]}, {"$set": cap_nhat})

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
        }
        for col_name, (fields_idx, weights_idx) in text_indexes.items():
            try:
                self.db[col_name].create_index(
                    fields_idx,
                    name=f"idx_{col_name.lower()}_fulltext",
                    default_language="none",
                    weights=weights_idx,
                )
            except PyMongoError as exc:
                print(f"Không tạo được Text Index cho {col_name}: {exc}")

    def bo_sung_truong_phi_cau_truc(self):
        """Đảm bảo các document cũ trong MongoDB có đủ trường phi cấu trúc và searchKhongDau."""
        try:
            for doc in self.db["SanPham"].find({"searchKhongDau": {"$exists": False}}):
                cap_nhat = {
                    "moTaChiTiet": doc.get("moTaChiTiet", ""),
                    "tags": doc.get("tags", []),
                    "ghiChuBaoQuan": doc.get("ghiChuBaoQuan", ""),
                }
                doc_tam = {**doc, **cap_nhat}
                cap_nhat["searchKhongDau"] = tao_search_khong_dau(
                    "san_pham", doc_tam
                ) or ""
                self.db["SanPham"].update_one({"_id": doc["_id"]}, {"$set": cap_nhat})

            for doc in self.db["KhachHang"].find({"searchKhongDau": {"$exists": False}}):
                cap_nhat = {"ghiChuSoThich": doc.get("ghiChuSoThich", "")}
                doc_tam = {**doc, **cap_nhat}
                cap_nhat["searchKhongDau"] = tao_search_khong_dau(
                    "khach_hang", doc_tam
                ) or ""
                self.db["KhachHang"].update_one({"_id": doc["_id"]}, {"$set": cap_nhat})

            self.db["HoaDon"].update_many(
                {"ghiChu": {"$exists": False}}, {"$set": {"ghiChu": ""}}
            )
            self.db["PhieuKiemKe"].update_many(
                {"ghiChu": {"$exists": False}}, {"$set": {"ghiChu": ""}}
            )
        except PyMongoError as exc:
            print(f"Không bổ sung được trường phi cấu trúc: {exc}")
    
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
        tk.Frame(trai, bg="#B9D7E8", height=3, width=76).pack(anchor="w", pady=(30, 42))
        tk.Label(trai, text="Dữ liệu được lưu trực tiếp trên MongoDB Community Server.",
                 bg=MAU["xanh_dam"], fg="#DCEAF2", font=("Segoe UI", 8),
                 wraplength=350, justify="left").pack(side="bottom", anchor="w", pady=(20, 0))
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
                 font=("Segoe UI", 10), wraplength=480, justify="left").grid(
                     row=1, column=0, sticky="w", pady=(7, 26))
        tk.Label(phai, text="UniFashion • MongoDB: " + TEN_DATABASE, bg=MAU["trang"],
                 fg="#929BA2", font=("Segoe UI", 8)).grid(row=2, column=0, pady=(0, 24))
        return form

    def hien_trang_tao_quan_tri_dau_tien(self):
        form = self.tao_khung_dang_nhap_chung(
            "KHỞI TẠO QUẢN TRỊ VIÊN", "Database chưa có tài khoản. Hãy tạo tài khoản quản trị đầu tiên để bắt đầu sử dụng hệ thống."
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
                self.db["TaiKhoan"].insert_one({
                    "tenDangNhap": username, "hoTen": fullname, "email": email,
                    "salt": salt, "passwordHash": hash_pw, "vaiTro": "QuanTri",
                    "trangThai": True, "createdAt": utc_now(),
                })
            except DuplicateKeyError:
                messagebox.showerror("Trùng tài khoản", "Tên đăng nhập hoặc email đã tồn tại.", parent=self)
                return
            except PyMongoError as exc:
                messagebox.showerror("Lỗi MongoDB", str(exc), parent=self)
                return
            messagebox.showinfo("Hoàn tất", "Đã tạo tài khoản quản trị. Hãy đăng nhập.", parent=self)
            self.hien_trang_dang_nhap()

        tk.Button(form, text="Tạo tài khoản quản trị", command=tao_tai_khoan,
                  bg=MAU["xanh"], fg="white", activebackground=MAU["xanh_dam"],
                  relief="flat", cursor="hand2", font=("Segoe UI", 10, "bold"),
                  padx=22, pady=11).grid(row=row, column=0, sticky="w", pady=(22, 0))

    def hien_trang_dang_nhap(self):
        form = self.tao_khung_dang_nhap_chung(
            "ĐĂNG NHẬP HỆ THỐNG", "Dành cho quản trị viên, quản lý và nhân viên cửa hàng."
        )
        tk.Label(form, text="Tên đăng nhập", bg=MAU["trang"], fg=MAU["chu"],
                 font=("Segoe UI", 9, "bold")).grid(row=2, column=0, sticky="w", pady=(0, 7))
        self.o_tai_khoan = ttk.Entry(form)
        self.o_tai_khoan.grid(row=3, column=0, sticky="ew", ipady=5)
        tk.Label(form, text="Mật khẩu", bg=MAU["trang"], fg=MAU["chu"],
                 font=("Segoe UI", 9, "bold")).grid(row=4, column=0, sticky="w", pady=(20, 7))
        self.o_mat_khau = ttk.Entry(form, show="•")
        self.o_mat_khau.grid(row=5, column=0, sticky="ew", ipady=5)
        self.o_mat_khau.bind("<Return>", lambda _event: self.dang_nhap())
        dong = tk.Frame(form, bg=MAU["trang"])
        dong.grid(row=6, column=0, sticky="ew", pady=(9, 24))
        tk.Button(dong, text="Quên mật khẩu?", command=self.hien_hop_quen_mat_khau,
                  bg=MAU["trang"], fg=MAU["xanh"], activebackground=MAU["trang"],
                  relief="flat", cursor="hand2", font=("Segoe UI", 9)).pack(side="right")
        tk.Button(form, text="Đăng nhập", command=self.dang_nhap, bg=MAU["xanh"], fg="white",
                  activebackground=MAU["xanh_dam"], activeforeground="white", relief="flat",
                  cursor="hand2", font=("Segoe UI", 10, "bold"), padx=35, pady=12).grid(
                      row=7, column=0, sticky="w")
        tk.Label(form, text="Tài khoản được tạo và xác thực trong MongoDB.", bg=MAU["trang"],
                 fg=MAU["chu_phu"], font=("Segoe UI", 9)).grid(row=8, column=0, sticky="w", pady=(20, 0))
        self.o_tai_khoan.focus_set()

    def dang_nhap(self):
        username = self.o_tai_khoan.get().strip()
        password = self.o_mat_khau.get()
        if not username or not password:
            messagebox.showwarning("Thiếu thông tin", "Vui lòng nhập tên đăng nhập và mật khẩu.")
            return
        try:
            account = self.db["TaiKhoan"].find_one({"tenDangNhap": username})
        except PyMongoError as exc:
            messagebox.showerror("Lỗi MongoDB", str(exc))
            return
        if not account or not kiem_tra_mat_khau(password, account.get("salt", ""), account.get("passwordHash", "")):
            messagebox.showerror("Đăng nhập thất bại", "Tên đăng nhập hoặc mật khẩu không chính xác.")
            return
        if account.get("trangThai") is False:
            messagebox.showwarning("Tài khoản bị khóa", "Tài khoản của bạn hiện không hoạt động. Hãy liên hệ quản trị viên.")
            return
        self.tai_khoan_hien_tai = account
        self.hien_trang_tong_quan()

    def hien_hop_quen_mat_khau(self):
        """Khôi phục mật khẩu bằng cách đối chiếu tên đăng nhập và email đã đăng ký.

        Lưu ý: Cách này không an toàn bằng OTP. Chỉ nên dùng cho ứng dụng demo
        hoặc hệ thống nội bộ có kiểm soát quyền truy cập.
        """
        hop = tk.Toplevel(self)
        hop.title("Quên mật khẩu")
        hop.geometry("560x610")
        hop.minsize(540, 580)
        hop.resizable(False, False)
        hop.configure(bg=MAU["trang"])
        hop.transient(self)
        hop.grab_set()

        tk.Label(
            hop, text="KHÔI PHỤC MẬT KHẨU", bg=MAU["trang"], fg=MAU["chu"],
            font=("Segoe UI", 17, "bold")
        ).pack(anchor="w", padx=25, pady=(24, 5))
        tk.Label(
            hop,
            text="Nhập tên đăng nhập và email đã đăng ký. Nếu thông tin khớp, bạn có thể đặt mật khẩu mới.",
            bg=MAU["trang"], fg=MAU["chu_phu"], font=("Segoe UI", 9),
            wraplength=500, justify="left"
        ).pack(anchor="w", padx=25, pady=(0, 18))

        khung_thong_tin = tk.Frame(hop, bg=MAU["trang"])
        khung_thong_tin.pack(fill="x", padx=25)

        def tao_truong(parent, nhan, an=False):
            tk.Label(
                parent, text=nhan, bg=MAU["trang"], fg=MAU["chu"],
                font=("Segoe UI", 9, "bold")
            ).pack(anchor="w", pady=(7, 4))
            entry = ttk.Entry(parent, show="•" if an else "")
            entry.pack(fill="x", ipady=4)
            return entry

        o_tai_khoan = tao_truong(khung_thong_tin, "Tên đăng nhập")
        o_email = tao_truong(khung_thong_tin, "Email đã đăng ký")

        khung_mat_khau = tk.Frame(hop, bg=MAU["trang"])
        o_mat_khau_moi = tao_truong(khung_mat_khau, "Mật khẩu mới", an=True)
        o_xac_nhan = tao_truong(khung_mat_khau, "Xác nhận mật khẩu mới", an=True)

        tk.Label(
            khung_mat_khau,
            text="Mật khẩu cần có ít nhất 8 ký tự.",
            bg=MAU["trang"], fg=MAU["chu_phu"], font=("Segoe UI", 8)
        ).pack(anchor="w", pady=(6, 0))

        khung_nut = tk.Frame(hop, bg=MAU["trang"])
        khung_nut.pack(fill="x", padx=25, pady=(20, 24))

        nut_dong = tk.Button(
            khung_nut, text="Đóng", command=hop.destroy,
            bg="#EEF1F4", fg=MAU["chu"], activebackground="#DDE5EB",
            relief="flat", bd=0, width=12, pady=10,
            font=("Segoe UI", 9, "bold"), cursor="hand2"
        )
        nut_dong.pack(side="right", padx=(10, 0))

        tai_khoan_da_xac_nhan = {"id": None, "username": None, "email": None}

        def doi_mat_khau():
            password = o_mat_khau_moi.get()
            confirm = o_xac_nhan.get()
            if not password or not confirm:
                messagebox.showwarning(
                    "Thiếu thông tin", "Vui lòng nhập mật khẩu mới và xác nhận mật khẩu.", parent=hop
                )
                return
            if len(password) < 8:
                messagebox.showwarning(
                    "Mật khẩu yếu", "Mật khẩu mới phải có ít nhất 8 ký tự.", parent=hop
                )
                return
            if password != confirm:
                messagebox.showwarning(
                    "Không khớp", "Hai mật khẩu mới không trùng nhau.", parent=hop
                )
                return

            salt, hash_pw = tao_mat_khau_hash(password)
            try:
                ket_qua = self.db["TaiKhoan"].update_one(
                    {
                        "_id": tai_khoan_da_xac_nhan["id"],
                        "tenDangNhap": tai_khoan_da_xac_nhan["username"],
                        "email": tai_khoan_da_xac_nhan["email"],
                        "trangThai": {"$ne": False},
                    },
                    {
                        "$set": {
                            "salt": salt,
                            "passwordHash": hash_pw,
                            "passwordUpdatedAt": utc_now(),
                        },
                        # Xóa các trường OTP cũ còn sót lại từ phiên bản trước (nếu có).
                        "$unset": {"otpHash": "", "otpExpiresAt": ""},
                    },
                )
            except PyMongoError as exc:
                messagebox.showerror("Lỗi MongoDB", str(exc), parent=hop)
                return

            if ket_qua.matched_count != 1:
                messagebox.showerror(
                    "Không thể đổi mật khẩu",
                    "Tài khoản không còn hợp lệ hoặc đã bị khóa. Vui lòng đóng cửa sổ và thử lại.",
                    parent=hop,
                )
                return

            messagebox.showinfo(
                "Thành công", "Mật khẩu đã được thay đổi. Hãy đăng nhập lại bằng mật khẩu mới.", parent=hop
            )
            hop.destroy()

        def xac_nhan_tai_khoan():
            username = o_tai_khoan.get().strip()
            email = o_email.get().strip().lower()
            if not username or not email:
                messagebox.showwarning(
                    "Thiếu thông tin", "Vui lòng nhập tên đăng nhập và email đã đăng ký.", parent=hop
                )
                return
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                messagebox.showwarning("Email không hợp lệ", "Vui lòng kiểm tra lại địa chỉ email.", parent=hop)
                return

            try:
                account = self.db["TaiKhoan"].find_one({
                    "tenDangNhap": username,
                    "email": email,
                    "trangThai": {"$ne": False},
                })
            except PyMongoError as exc:
                messagebox.showerror("Lỗi MongoDB", str(exc), parent=hop)
                return

            if not account:
                messagebox.showerror(
                    "Không xác nhận được",
                    "Tên đăng nhập hoặc email không khớp tài khoản đã đăng ký.",
                    parent=hop,
                )
                return

            tai_khoan_da_xac_nhan["id"] = account["_id"]
            tai_khoan_da_xac_nhan["username"] = username
            tai_khoan_da_xac_nhan["email"] = email

            # Khóa hai trường định danh sau khi xác nhận thành công.
            o_tai_khoan.configure(state="readonly")
            o_email.configure(state="readonly")
            khung_mat_khau.pack(fill="x", padx=25, pady=(8, 0), before=khung_nut)
            nut_hanh_dong.configure(text="Đổi mật khẩu", command=doi_mat_khau)
            o_mat_khau_moi.focus_set()

        nut_hanh_dong = tk.Button(
            khung_nut, text="Xác nhận tài khoản", command=xac_nhan_tai_khoan,
            bg=MAU["xanh"], fg="white", activebackground=MAU["xanh_dam"],
            activeforeground="white", relief="flat", bd=0, width=19, pady=10,
            font=("Segoe UI", 9, "bold"), cursor="hand2"
        )
        nut_hanh_dong.pack(side="right")
        o_tai_khoan.focus_set()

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
        thanh_tren = tk.Frame(phan_chinh, bg=MAU["trang"], height=62,
                              highlightbackground=MAU["vien"], highlightthickness=1)
        thanh_tren.grid(row=0, column=0, sticky="ew")
        thanh_tren.grid_propagate(False)
        tk.Label(thanh_tren, text="UniFashion   /   Quản lý chuỗi cửa hàng", bg=MAU["trang"],
                 fg=MAU["chu_phu"], font=("Segoe UI", 9)).pack(side="left", padx=25)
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
                ket_qua = self.db["TaiKhoan"].update_one({"_id": account["_id"]}, {"$set": cap_nhat})
                if ket_qua.matched_count == 0:
                    messagebox.showerror("Lỗi", "Không tìm thấy tài khoản trong MongoDB.", parent=hop)
                    return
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
        ben = tk.Frame(parent, bg=MAU["trang"], width=248)
        ben.grid(row=0, column=0, sticky="nsw")
        ben.grid_propagate(False)
        ben.grid_rowconfigure(1, weight=1)
        dau = tk.Frame(ben, bg=MAU["xanh_dam"], height=78)
        dau.grid(row=0, column=0, sticky="ew")
        dau.grid_propagate(False)
        tk.Label(dau, text="UniFashion", bg=MAU["xanh_dam"], fg="white",
                 font=("Segoe UI", 19, "bold")).pack(anchor="w", padx=20, pady=(12, 0))
        tk.Label(dau, text="QUẢN LÝ CHUỖI CỬA HÀNG", bg=MAU["xanh_dam"], fg="#E2F0F8",
                 font=("Segoe UI", 7, "bold")).pack(anchor="w", padx=21)
        vung_cuon = tk.Frame(ben, bg=MAU["trang"])
        vung_cuon.grid(row=1, column=0, sticky="nsew")
        canvas = tk.Canvas(vung_cuon, bg=MAU["trang"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(vung_cuon, orient="vertical", command=canvas.yview)
        menu = tk.Frame(canvas, bg=MAU["trang"])
        window_id = canvas.create_window((0, 0), window=menu, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        def _cap_nhat_menu(_event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
            canvas.itemconfigure(window_id, width=canvas.winfo_width())

        menu.bind("<Configure>", _cap_nhat_menu)
        canvas.bind("<Configure>", _cap_nhat_menu)

        def _cuon_chuot(event):
            bbox = canvas.bbox("all")
            if not bbox or bbox[3] <= canvas.winfo_height():
                return
            delta = event.delta
            if delta == 0:
                return
            # Windows: delta là bội số của 120
            steps = int(-delta / 120) if abs(delta) >= 120 else (-1 if delta > 0 else 1)
            canvas.yview_scroll(steps, "units")

        def _cuon_chuot_sidebar(event):
            x, y = self.winfo_pointerxy()
            widget = self.winfo_containing(x, y)
            cur = widget
            while cur is not None:
                if cur == ben:
                    _cuon_chuot(event)
                    return
                cur = getattr(cur, "master", None)

        # bind_all để cuộn được cả khi con trỏ đang nằm trên nút/label trong menu
        canvas.bind_all("<MouseWheel>", _cuon_chuot_sidebar, add="+")

        for nhom, mucs in NHOM_HIEN_THI:
            tk.Label(menu, text=nhom, bg=MAU["trang"], fg="#89949D",
                     font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=20, pady=(17, 6))
            for ma, ten in mucs:
                self.tao_nut_menu(menu, ma, ten)
    def tao_nut_menu(self, parent, ma, ten):
        nut = tk.Button(parent, text="  " + ten, anchor="w", padx=13, pady=9,
                        bg=MAU["trang"], fg=MAU["chu"], activebackground=MAU["xanh_sang"],
                        activeforeground=MAU["xanh_dam"], relief="flat", bd=0,
                        font=("Segoe UI", 9), cursor="hand2", command=lambda m=ma: self.mo_module(m))
        nut.pack(fill="x", padx=9, pady=1)
        nut.bind("<Enter>", lambda _e, w=nut: w.configure(bg=MAU["xanh_sang"]))
        nut.bind("<Leave>", lambda _e, w=nut: w.configure(bg=MAU["trang"]))

    def dang_xuat(self):
        if not messagebox.askyesno("Đăng xuất", "Bạn có chắc chắn muốn đăng xuất không?"):
            return
        self.tai_khoan_hien_tai = None
        self.module_hien_tai = None
        self.hien_trang_dang_nhap()

    def mo_module(self, ma):
        if ma == "home":
            self.hien_trang_home()
        elif ma in MODULES:
            self.hien_trang_module(ma)

    # ------------------------------- TỔNG QUAN -------------------------------
    def hien_trang_home(self):
        self.don_noi_dung()
        vung = self.khung_noi_dung
        vung.configure(bg=MAU["nen"])
        tk.Label(vung, text="Tổng quan hệ thống", bg=MAU["nen"], fg=MAU["chu"],
                 font=("Segoe UI", 21, "bold")).pack(anchor="w", padx=34, pady=(25, 4))
        tk.Label(vung, text="Số liệu được lấy trực tiếp từ MongoDB, không sử dụng dữ liệu minh họa.",
                 bg=MAU["nen"], fg=MAU["chu_phu"], font=("Segoe UI", 9)).pack(anchor="w", padx=34, pady=(0, 18))

        try:
            so_sp = self.db["SanPham"].count_documents({})
            so_hd = self.db["HoaDon"].count_documents({})
            so_kh = self.db["KhachHang"].count_documents({})
            canh_bao = 0
            for item in self.db["TonKhoChiNhanh"].find({}, {"soLuongTon": 1, "dinhMucMin": 1}):
                ton = item.get("soLuongTon")
                min_ton = item.get("dinhMucMin")
                if isinstance(ton, (int, float)) and isinstance(min_ton, (int, float)) and ton <= min_ton:
                    canh_bao += 1
        except PyMongoError as exc:
            messagebox.showerror("Lỗi đọc MongoDB", str(exc))
            return

        the = tk.Frame(vung, bg=MAU["nen"])
        the.pack(fill="x", padx=27, pady=(0, 18))
        for i in range(4):
            the.grid_columnconfigure(i, weight=1, uniform="stat")
        self.tao_the_thong_ke(the, 0, str(so_sp), "Sản phẩm", "Số document trong SanPham", MAU["xanh"])
        self.tao_the_thong_ke(the, 1, str(so_hd), "Hóa đơn", "Số document trong HoaDon", MAU["xanh_la"])
        self.tao_the_thong_ke(the, 2, str(so_kh), "Khách hàng", "Số document trong KhachHang", MAU["cam"])
        self.tao_the_thong_ke(the, 3, str(canh_bao), "SKU cần kiểm tra", "Tồn kho ≤ định mức tối thiểu", MAU["do"])

        bar = tk.Frame(vung, bg=MAU["nen"])
        bar.pack(fill="x", padx=34, pady=(0, 8))
        tk.Label(bar, text="Hóa đơn mới nhất", bg=MAU["nen"], fg=MAU["chu"],
                 font=("Segoe UI", 12, "bold")).pack(side="left")
        tk.Button(bar, text="Mở danh sách hóa đơn  ›", command=lambda: self.hien_trang_module("hoa_don"),
                  bg=MAU["nen"], fg=MAU["xanh"], relief="flat", cursor="hand2",
                  font=("Segoe UI", 9, "bold")).pack(side="right")
        khung_bang = tk.Frame(vung, bg=MAU["trang"], highlightbackground=MAU["vien"], highlightthickness=1)
        khung_bang.pack(fill="both", expand=True, padx=34, pady=(0, 18))
        cot = ("Mã hóa đơn", "Mã khách hàng", "Mã nhân viên", "Mã chi nhánh", "Tổng thanh toán", "Trạng thái")
        tree = ttk.Treeview(khung_bang, columns=cot, show="headings", height=8)
        for c, width in zip(cot, (140, 150, 150, 140, 170, 150)):
            tree.heading(c, text=c)
            tree.column(c, width=width, minwidth=90, anchor="w")
        try:
            for doc in self.db["HoaDon"].find().sort("ngayLap", DESCENDING).limit(10):
                tree.insert("", "end", values=(doc.get("maHD", ""), doc.get("maKH", ""),
                                                 doc.get("maNV", ""), doc.get("maCN", ""),
                                                 hien_thi_gia_tri(doc.get("tongThanhToan")),
                                                 doc.get("trangThai", "")))
        except PyMongoError as exc:
            messagebox.showerror("Lỗi đọc hóa đơn", str(exc))
        tree.pack(fill="both", expand=True, padx=12, pady=12)
        if not tree.get_children():
            tk.Label(khung_bang, text="Chưa có hóa đơn. Hãy thêm dữ liệu trong mục Hóa đơn.",
                     bg=MAU["trang"], fg=MAU["chu_phu"], font=("Segoe UI", 9)).place(relx=0.5, rely=0.55, anchor="center")

    def tao_the_thong_ke(self, parent, col, value, title, description, color):
        card = tk.Frame(parent, bg=MAU["trang"], highlightbackground=MAU["vien"], highlightthickness=1)
        card.grid(row=0, column=col, sticky="nsew", padx=7, ipadx=8, ipady=9)
        tk.Frame(card, bg=color, height=4).pack(fill="x")
        tk.Label(card, text=value, bg=MAU["trang"], fg=color,
                 font=("Segoe UI", 24, "bold")).pack(anchor="w", padx=17, pady=(12, 2))
        tk.Label(card, text=title, bg=MAU["trang"], fg=MAU["chu"],
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=17)
        tk.Label(card, text=description, bg=MAU["trang"], fg=MAU["chu_phu"],
                 font=("Segoe UI", 8), wraplength=220, justify="left").pack(anchor="w", padx=17, pady=(5, 10))

    # --------------------------- TRANG QUẢN LÝ DỮ LIỆU ---------------------------
    def hien_trang_module(self, ma):
        self.don_noi_dung()
        self.module_hien_tai = ma
        cfg = MODULES[ma]
        vung = self.khung_noi_dung
        vung.configure(bg=MAU["nen"])
        tk.Label(vung, text=cfg["ten"], bg=MAU["nen"], fg=MAU["chu"],
                 font=("Segoe UI", 20, "bold")).pack(anchor="w", padx=30, pady=(22, 4))
        tk.Label(vung, text=cfg["mo_ta"] + f"  •  Collection: {cfg['collection']}",
                 bg=MAU["nen"], fg=MAU["chu_phu"], font=("Segoe UI", 9)).pack(anchor="w", padx=30, pady=(0, 14))

        khung_bang = tk.Frame(vung, bg=MAU["trang"], highlightbackground=MAU["vien"], highlightthickness=1)
        khung_bang.pack(fill="both", expand=True, padx=30, pady=(0, 14))
        toolbar = tk.Frame(khung_bang, bg=MAU["trang"])
        toolbar.pack(fill="x", padx=14, pady=13)
        tim = ttk.Entry(toolbar, width=38)
        tim.pack(side="left", ipady=4)
        tim.insert(0, "Tìm trong dữ liệu...")
        tim.bind("<FocusIn>", lambda _e: tim.delete(0, "end") if tim.get() == "Tìm trong dữ liệu..." else None)
        nut_tim_db = tk.Button(
            toolbar, text="Tìm MongoDB",
            command=lambda: self.tim_kiem_mongo_module(ma, tree, tim.get()),
            bg=MAU["xanh_sang"], fg=MAU["xanh_dam"], relief="flat", cursor="hand2",
            font=("Segoe UI", 9, "bold"), padx=12, pady=7,
        )
        nut_tim_db.pack(side="left", padx=(8, 0))

        nut_them = tk.Button(
            toolbar, text="＋  " + cfg["nut_them"],
            command=(lambda: self.mo_form_tai_lieu(None, None, on_saved=lambda: self.tai_du_lieu_module(ma, tree)))
            if ma == "tai_lieu" else (lambda: self.mo_form_du_lieu(ma, "them")),
            bg=MAU["xanh"], fg="white", activebackground=MAU["xanh_dam"],
            relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=12, pady=8)
        nut_them.pack(side="right", padx=(7, 0))
        if ma == "tai_lieu":
            tk.Button(toolbar, text="Mở file", command=lambda: self.mo_file_tai_lieu(tree),
                      bg="#EEF7F1", fg=MAU["xanh_la"], relief="flat", cursor="hand2",
                      font=("Segoe UI", 9), padx=10, pady=8).pack(side="right", padx=5)
            tk.Button(toolbar, text="Tải về", command=lambda: self.tai_file_tai_lieu(tree),
                      bg="#EEF4FB", fg=MAU["xanh_dam"], relief="flat", cursor="hand2",
                      font=("Segoe UI", 9), padx=10, pady=8).pack(side="right", padx=5)
        else:
            tk.Button(toolbar, text="Tài liệu đính kèm", command=lambda: self.mo_tai_lieu_lien_ket(ma, tree),
                      bg="#FFF8EA", fg="#9A6A12", relief="flat", cursor="hand2",
                      font=("Segoe UI", 9), padx=10, pady=8).pack(side="right", padx=5)
        nut_sua = tk.Button(toolbar, text="Sửa", command=lambda: self.sua_ban_ghi(ma, tree),
                            bg=MAU["xanh_sang"], fg=MAU["xanh_dam"], relief="flat", cursor="hand2",
                            font=("Segoe UI", 9), padx=14, pady=8)
        nut_sua.pack(side="right", padx=7)
        nut_xoa = tk.Button(toolbar, text="Xóa", command=lambda: self.xoa_ban_ghi(ma, tree),
                            bg="#FCEEEE", fg=MAU["do"], relief="flat", cursor="hand2",
                            font=("Segoe UI", 9), padx=14, pady=8)
        nut_xoa.pack(side="right", padx=7)
        nut_lam_moi = tk.Button(toolbar, text="Làm mới", command=lambda: self.tai_du_lieu_module(ma, tree, tim.get()),
                                bg="#EEF1F4", fg=MAU["chu"], relief="flat", cursor="hand2",
                                font=("Segoe UI", 9), padx=12, pady=8)
        nut_lam_moi.pack(side="right", padx=7)

        cot = tuple(cfg["hien"])
        tree_frame = tk.Frame(khung_bang, bg=MAU["trang"])
        tree_frame.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        tree = ttk.Treeview(tree_frame, columns=cot, show="headings")
        xbar = ttk.Scrollbar(tree_frame, orient="horizontal", command=tree.xview)
        ybar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(xscrollcommand=xbar.set, yscrollcommand=ybar.set)
        for key in cot:
            label = next((f[1] for f in cfg["fields"] if f[0] == key), key)
            tree.heading(key, text=label)
            tree.column(key, width=max(115, min(220, int(1180 / max(1, len(cot))))), minwidth=90, anchor="w")
        tree.grid(row=0, column=0, sticky="nsew")
        ybar.grid(row=0, column=1, sticky="ns")
        xbar.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        tree.bind("<Double-1>", lambda _e: self.sua_ban_ghi(ma, tree))
        tim.bind("<KeyRelease>", lambda e: None if e.keysym in ("Return", "KP_Enter") else self.loc_tree(ma, tree, tim.get()))
        tim.bind("<Return>", lambda _e: self.tim_kiem_mongo_module(ma, tree, tim.get()))

        self.nhan_dem = tk.Label(vung, text="Đang tải dữ liệu từ MongoDB...", bg=MAU["nen"],
                                 fg=MAU["chu_phu"], font=("Segoe UI", 8))
        self.nhan_dem.pack(anchor="w", padx=30, pady=(0, 10))
        self.tai_du_lieu_module(ma, tree, "")
        self.tree_hien_tai = tree

    def tai_du_lieu_module(self, ma, tree, tu_khoa=""):
        cfg = MODULES[ma]
        try:
            docs = list(self.db[cfg["collection"]].find().sort("_id", DESCENDING).limit(3000))
        except PyMongoError as exc:
            messagebox.showerror("Lỗi đọc dữ liệu", str(exc))
            return
        self.documents_by_iid = {str(doc["_id"]): doc for doc in docs}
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
                docs = list(self.db[cfg["collection"]].aggregate(pipeline))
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
        for iid in tree.get_children():
            tree.delete(iid)
        count = 0
        for doc in docs:
            values = [hien_thi_gia_tri(doc.get(key)) for key in cfg["hien"]]
            if keyword and keyword not in " ".join(values).lower():
                continue
            iid = str(doc.get("_id", ""))
            if iid:
                tree.insert("", "end", iid=iid, values=values)
                count += 1
        # Cập nhật nhãn đếm nếu trang còn tồn tại.
        if hasattr(self, "nhan_dem") and self.nhan_dem.winfo_exists():
            self.nhan_dem.configure(text=f"Đang hiển thị {count} bản ghi • Đọc từ MongoDB")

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
        if not messagebox.askyesno("Xác nhận xóa", "Bạn có chắc chắn muốn xóa bản ghi đã chọn khỏi MongoDB?\nThao tác này không thể hoàn tác."):
            return
        doc = self.documents_by_iid.get(selected[0])
        if not doc:
            messagebox.showwarning("Không tìm thấy", "Không tìm thấy bản ghi đã chọn. Hãy làm mới danh sách.")
            return
        try:
            if ma == "tai_lieu":
                gid = self._gridfs_id_tu_doc(doc)
                if gid and self.fs.exists(gid):
                    self.fs.delete(gid)
            result = self.db[MODULES[ma]["collection"]].delete_one({"_id": doc["_id"]})
            if result.deleted_count:
                self.tai_du_lieu_module(ma, tree)
                messagebox.showinfo("Đã xóa", "Bản ghi đã được xóa khỏi MongoDB.")
            else:
                messagebox.showwarning("Không tìm thấy", "Bản ghi có thể đã bị xóa ở nơi khác.")
        except PyMongoError as exc:
            messagebox.showerror("Lỗi MongoDB", str(exc))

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

    def mo_file_tai_lieu(self, tree):
        doc = self._doc_dang_chon(tree)
        if not doc:
            return
        file_id = self._gridfs_id_tu_doc(doc)
        if not file_id:
            messagebox.showinfo("Không có file", "Bản ghi này chưa gắn file (có thể chỉ là ghi chú/log dạng text).")
            return
        try:
            grid_out = self.fs.get(file_id)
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
            grid_out = self.fs.get(file_id)
            Path(duong_dan_luu).write_bytes(grid_out.read())
            messagebox.showinfo("Đã tải về", f"Đã lưu file về:\n{duong_dan_luu}")
        except Exception as exc:
            messagebox.showerror("Lỗi tải file", str(exc))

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
                docs = list(self.db["TaiLieu"].find(
                    {"loaiDoiTuong": loai_doi_tuong, "maDoiTuong": ma_doi_tuong}
                ).sort("createdAt", DESCENDING).limit(500))
            except PyMongoError as exc:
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
            if not messagebox.askyesno("Xác nhận xóa", "Xóa metadata tài liệu và file GridFS (nếu có)?", parent=hop):
                return
            try:
                gid = self._gridfs_id_tu_doc(d)
                if gid and self.fs.exists(gid):
                    self.fs.delete(gid)
                self.db["TaiLieu"].delete_one({"_id": d["_id"]})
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
            try:
                if file_state.get("path"):
                    with open(file_state["path"], "rb") as fh:
                        gridfs_id = self.fs.put(
                            fh,
                            filename=file_state["name"],
                            contentType=file_state.get("mime"),
                            metadata={"loaiDoiTuong": loai_dt, "maDoiTuong": ma_dt, "maTaiLieu": ma_tl},
                        )
                    gridfs_id = str(gridfs_id)
                    if doc_cu and doc_cu.get("gridFsId") and str(doc_cu.get("gridFsId")) != str(gridfs_id):
                        old_id = self._gridfs_id_tu_doc(doc_cu)
                        if old_id and self.fs.exists(old_id):
                            self.fs.delete(old_id)
                elif gridfs_id is not None:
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
            du_lieu["searchKhongDau"] = tao_search_khong_dau("tai_lieu", du_lieu) or ""
            now = utc_now()
            try:
                col = self.db["TaiLieu"]
                if la_sua:
                    du_lieu["updatedAt"] = now
                    unset = {k: "" for k in ["tenFile", "mimeType", "kichThuoc", "gridFsId", "nguoiTao", "noiDungText"] if not du_lieu.get(k)}
                    cap_nhat = {"$set": du_lieu}
                    if unset:
                        cap_nhat["$unset"] = unset
                    col.update_one({"_id": doc_cu["_id"]}, cap_nhat)
                else:
                    du_lieu["createdAt"] = now
                    du_lieu["updatedAt"] = now
                    du_lieu["_id"] = ma_tl
                    col.insert_one(du_lieu)
            except DuplicateKeyError:
                messagebox.showerror("Trùng mã", "Mã tài liệu đã tồn tại.", parent=hop)
                return
            except PyMongoError as exc:
                messagebox.showerror("Lỗi MongoDB", str(exc), parent=hop)
                return
            hop.destroy()
            if on_saved:
                on_saved()
            messagebox.showinfo("Thành công", "Đã lưu dữ liệu phi cấu trúc và liên kết với dữ liệu nghiệp vụ.", parent=self)

        nut_duoi = tk.Frame(hop, bg=MAU["trang"])
        nut_duoi.pack(fill="x", padx=22, pady=14)
        tk.Button(nut_duoi, text="Hủy", command=hop.destroy, bg="#EEF1F4", fg=MAU["chu"], relief="flat", padx=18, pady=9, cursor="hand2").pack(side="right", padx=(8, 0))
        tk.Button(nut_duoi, text="Lưu tài liệu", command=luu, bg=MAU["xanh"], fg="white", activebackground=MAU["xanh_dam"], relief="flat", padx=18, pady=9, cursor="hand2").pack(side="right")

    def mo_form_du_lieu(self, ma, hanh_dong, doc_cu=None):
        cfg = MODULES[ma]
        la_sua = hanh_dong == "sua"
        hop = tk.Toplevel(self)
        hop.title(("Sửa " if la_sua else "Thêm ") + cfg["ten"])
        hop.geometry("570x690")
        hop.minsize(500, 520)
        hop.configure(bg=MAU["trang"])
        hop.transient(self)
        hop.grab_set()
        tk.Label(hop, text=("SỬA THÔNG TIN" if la_sua else cfg["nut_them"].upper()),
                 bg=MAU["trang"], fg=MAU["chu"], font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=22, pady=(20, 5))
        tk.Label(hop, text="Các trường có dấu * là bắt buộc. Ngày nhập theo YYYY-MM-DD.",
                 bg=MAU["trang"], fg=MAU["chu_phu"], font=("Segoe UI", 9)).pack(anchor="w", padx=22, pady=(0, 12))

        vung = tk.Frame(hop, bg=MAU["trang"])
        vung.pack(fill="both", expand=True, padx=22)
        canvas = tk.Canvas(vung, bg=MAU["trang"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(vung, orient="vertical", command=canvas.yview)
        form = tk.Frame(canvas, bg=MAU["trang"])
        form.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=form, anchor="nw", width=495)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        entries = {}
        for idx, field_def in enumerate(cfg["fields"]):
            key, label, kind, required = field_def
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
                elif isinstance(val, (list, dict)):
                    import json as _json
                    val = _json.dumps(val, ensure_ascii=False)
                ent.insert(0, str(val))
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
                messagebox.showwarning("Dữ liệu chưa hợp lệ", str(exc), parent=hop)
                return
            chuoi_khong_dau = tao_search_khong_dau(ma, du_lieu) 
            if chuoi_khong_dau is not None:                     
                du_lieu["searchKhongDau"] = chuoi_khong_dau
            now = utc_now()
            try:
                collection = self.db[cfg["collection"]]
                if la_sua:
                    du_lieu["updatedAt"] = now
                    cac_truong = {f[0] for f in cfg["fields"]}
                    can_xoa = {key: "" for key in cac_truong if key not in du_lieu}
                    cap_nhat = {"$set": du_lieu}
                    if can_xoa:
                        cap_nhat["$unset"] = can_xoa
                    ket_qua = collection.update_one({"_id": doc_cu["_id"]}, cap_nhat)
                    if ket_qua.matched_count == 0:
                        messagebox.showwarning("Không tìm thấy", "Bản ghi đã bị xóa hoặc thay đổi ở nơi khác.", parent=hop)
                        return
                    thong_bao = "Đã cập nhật bản ghi trong MongoDB."
                else:
                    du_lieu["createdAt"] = now
                    du_lieu["updatedAt"] = now
                    # Đúng báo cáo: _id dùng mã khóa nghiệp vụ (hoặc khóa ghép cho tồn kho).
                    key_field = cfg.get("ma")
                    if key_field and du_lieu.get(key_field) is not None:
                        du_lieu["_id"] = du_lieu[key_field]
                    elif cfg["collection"] == "TonKhoChiNhanh" and du_lieu.get("maCN") and du_lieu.get("maSKU"):
                        du_lieu["_id"] = f"{du_lieu['maCN']}_{du_lieu['maSKU']}"
                    collection.insert_one(du_lieu)
                    thong_bao = "Đã thêm bản ghi vào MongoDB."
            except DuplicateKeyError:
                messagebox.showerror("Mã đã tồn tại", "Mã định danh hoặc cặp mã này đã có trong collection.", parent=hop)
                return
            except PyMongoError as exc:
                messagebox.showerror("Lỗi lưu MongoDB", str(exc), parent=hop)
                return
            hop.destroy()
            if hasattr(self, "tree_hien_tai") and self.tree_hien_tai.winfo_exists():
                self.tai_du_lieu_module(ma, self.tree_hien_tai)
            messagebox.showinfo("Thành công", thong_bao, parent=self)

        nut_duoi = tk.Frame(hop, bg=MAU["trang"])
        nut_duoi.pack(fill="x", padx=22, pady=17)
        tk.Button(nut_duoi, text="Hủy", command=hop.destroy, bg="#EEF1F4", fg=MAU["chu"],
                  relief="flat", padx=18, pady=9, cursor="hand2").pack(side="right", padx=(8, 0))
        tk.Button(nut_duoi, text="Lưu vào MongoDB", command=luu, bg=MAU["xanh"], fg="white",
                  activebackground=MAU["xanh_dam"], relief="flat", padx=18, pady=9,
                  cursor="hand2").pack(side="right")

    def don_noi_dung(self):
        if self.khung_noi_dung is not None:
            for widget in self.khung_noi_dung.winfo_children():
                widget.destroy()

    def dong_ung_dung(self):
        try:
            if getattr(self, "mongo_client", None):
                self.mongo_client.close()
        finally:
            self.destroy()


if __name__ == "__main__":
    app = UngDungThoiTrang()
    if app.da_ket_noi:
        app.mainloop()
