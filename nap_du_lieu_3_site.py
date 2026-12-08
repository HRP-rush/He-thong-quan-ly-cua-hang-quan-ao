"""Nạp dữ liệu mẫu đồng bộ cho hệ thống phân tán 3 Site (Quận 10, Quận 5, Gò Vấp)."""

from datetime import datetime, timezone
from pathlib import Path

from bson.decimal128 import Decimal128
from dotenv import dotenv_values
from pymongo import MongoClient

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

if not ENV_PATH.is_file():
    raise SystemExit(f"Không tìm thấy file .env tại {ENV_PATH}")

ENV = dotenv_values(ENV_PATH)

SITES = {
    "CN_Q10": (ENV["SITE_Q10_URI"], ENV["SITE_Q10_DB"]),
    "CN_Q05": (ENV["SITE_Q05_URI"], ENV["SITE_Q05_DB"]),
    "CN_GOV": (ENV["SITE_GOV_URI"], ENV["SITE_GOV_DB"]),
}

NOW = datetime.now(timezone.utc).replace(tzinfo=None)

# 1. DỮ LIỆU NHÂN BẢN TOÀN PHẦN (Đặt bản sao giống hệt nhau tại cả 3 Site)
DU_LIEU_NHAN_BAN = {
    "ChiNhanh": [
        {"maCN": "CN_Q10", "tenCN": "Chi nhánh Quận 10", "diaChi": "250 Sư Vạn Hạnh, Q.10, TP.HCM", "loaiCN": 2, "trangThai": True},
        {"maCN": "CN_Q05", "tenCN": "Chi nhánh Quận 5", "diaChi": "280 An Dương Vương, Q.5, TP.HCM", "loaiCN": 2, "trangThai": True},
        {"maCN": "CN_GOV", "tenCN": "Chi nhánh Gò Vấp", "diaChi": "123 Quang Trung, Gò Vấp, TP.HCM", "loaiCN": 2, "trangThai": True},
    ],
    "ChucVu": [
        {"maCV": "CV_QL", "tenCV": "Quản lý chi nhánh", "luongCB": Decimal128("12000000"), "phuCap": Decimal128("2000000")},
        {"maCV": "CV_BH", "tenCV": "Nhân viên bán hàng", "luongCB": Decimal128("7500000"), "phuCap": Decimal128("500000")},
        {"maCV": "CV_KHO", "tenCV": "Nhân viên kho", "luongCB": Decimal128("8000000"), "phuCap": Decimal128("700000")},
    ],
    "DanhMuc": [
        {"maDanhMuc": 1, "maDanhMucCha": None, "tenDanhMuc": "Thời trang Nam"},
        {"maDanhMuc": 2, "maDanhMucCha": None, "tenDanhMuc": "Thời trang Nữ"},
        {"maDanhMuc": 3, "maDanhMucCha": None, "tenDanhMuc": "Unisex & Phụ kiện"},
        {"maDanhMuc": 11, "maDanhMucCha": 1, "tenDanhMuc": "Áo thun Nam"},
        {"maDanhMuc": 21, "maDanhMucCha": 2, "tenDanhMuc": "Váy đầm Nữ"},
    ],
    "SanPham": [
        {"maSP": "SP001", "maDanhMuc": 11, "tenSP": "Áo Thun Oversize Cotton", "chatLieu": "Cotton 100%", "trangThai": True},
        {"maSP": "SP002", "maDanhMuc": 1, "tenSP": "Quần Jean Slim Fit", "chatLieu": "Denim", "trangThai": True},
        {"maSP": "SP003", "maDanhMuc": 21, "tenSP": "Váy Midi Hoa Nhí", "chatLieu": "Voan lụa", "trangThai": True},
        {"maSP": "SP004", "maDanhMuc": 3, "tenSP": "Nón Lưỡi Trai Basic", "chatLieu": "Kaki", "trangThai": True},
    ],
    "BienTheSanPham": [
        {"maSKU": "SKU_AT_M_DEN", "maSP": "SP001", "maVach": "8930001001", "mauSac": "Đen", "size": "M", "giaVonChuan": Decimal128("120000"), "giaNiemYet": Decimal128("250000")},
        {"maSKU": "SKU_AT_L_DEN", "maSP": "SP001", "maVach": "8930001002", "mauSac": "Đen", "size": "L", "giaVonChuan": Decimal128("120000"), "giaNiemYet": Decimal128("250000")},
        {"maSKU": "SKU_QJ_30_XANH", "maSP": "SP002", "maVach": "8930002001", "mauSac": "Xanh đậm", "size": "30", "giaVonChuan": Decimal128("240000"), "giaNiemYet": Decimal128("450000")},
        {"maSKU": "SKU_VAY_M_TRANG", "maSP": "SP003", "maVach": "8930003001", "mauSac": "Trắng", "size": "M", "giaVonChuan": Decimal128("200000"), "giaNiemYet": Decimal128("390000")},
        {"maSKU": "SKU_NON_FS_BE", "maSP": "SP004", "maVach": "8930004001", "mauSac": "Be", "size": "FS", "giaVonChuan": Decimal128("60000"), "giaNiemYet": Decimal128("150000")},
    ],
    "HangThanhVien": [
        {"maHang": "BAC", "tenHang": "Thành viên Bạc", "diemToiThieu": 0, "phanTramGiam": Decimal128("0")},
        {"maHang": "VANG", "tenHang": "Thành viên Vàng", "diemToiThieu": 1000, "phanTramGiam": Decimal128("5")},
    ],
    "KhachHang": [
        {"maKH": "KH001", "maHang": "VANG", "hoTen": "Nguyễn Minh Anh", "sdt": "0901112221", "diemTichLuy": 1250},
        {"maKH": "KH002", "maHang": "BAC", "hoTen": "Trần Quốc Bảo", "sdt": "0901112222", "diemTichLuy": 300},
    ],
    "NhaCungCap": [
        {"maNCC": "NCC001", "tenNCC": "Xưởng May Việt Tiến", "sdt": "02838112233", "diaChi": "Quận Tân Bình, TP.HCM"},
    ],
}

# 2. DỮ LIỆU PHÂN MẢNH NGANG THEO SITE (Mỗi chi nhánh chỉ lưu dữ liệu của chính mình)
DU_LIEU_PHAN_MANH = {
    "CN_Q10": {
        "NhanVien": [
            {"maNV": "NV_Q10_01", "maCN": "CN_Q10", "maCV": "CV_QL", "hoTen": "Thạch Minh Dũng", "cccd": "079204000001", "luongThucTe": Decimal128("14000000"), "trangThai": True},
        ],
        "TonKhoChiNhanh": [
            {"maCN": "CN_Q10", "maSKU": "SKU_AT_M_DEN", "soLuongTon": 20, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_Q10", "maSKU": "SKU_AT_L_DEN", "soLuongTon": 0, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_Q10", "maSKU": "SKU_QJ_30_XANH", "soLuongTon": 12, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("240000")},
            {"maCN": "CN_Q10", "maSKU": "SKU_VAY_M_TRANG", "soLuongTon": 10, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("200000")},
            {"maCN": "CN_Q10", "maSKU": "SKU_NON_FS_BE", "soLuongTon": 25, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("60000")},
        ],
    },
    "CN_Q05": {
        "NhanVien": [
            {"maNV": "NV_Q05_01", "maCN": "CN_Q05", "maCV": "CV_QL", "hoTen": "Nguyễn Lê Đức Hoàng", "cccd": "079204000002", "luongThucTe": Decimal128("14000000"), "trangThai": True},
        ],
        "TonKhoChiNhanh": [
            {"maCN": "CN_Q05", "maSKU": "SKU_AT_M_DEN", "soLuongTon": 14, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_Q05", "maSKU": "SKU_AT_L_DEN", "soLuongTon": 18, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_Q05", "maSKU": "SKU_QJ_30_XANH", "soLuongTon": 9, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("240000")},
            {"maCN": "CN_Q05", "maSKU": "SKU_VAY_M_TRANG", "soLuongTon": 15, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("200000")},
            {"maCN": "CN_Q05", "maSKU": "SKU_NON_FS_BE", "soLuongTon": 30, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("60000")},
        ],
    },
    "CN_GOV": {
        "NhanVien": [
            {"maNV": "NV_GOV_01", "maCN": "CN_GOV", "maCV": "CV_QL", "hoTen": "Nguyễn Đức Thuận", "cccd": "079204000003", "luongThucTe": Decimal128("14000000"), "trangThai": True},
        ],
        "TonKhoChiNhanh": [
            {"maCN": "CN_GOV", "maSKU": "SKU_AT_M_DEN", "soLuongTon": 11, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_GOV", "maSKU": "SKU_AT_L_DEN", "soLuongTon": 7, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_GOV", "maSKU": "SKU_QJ_30_XANH", "soLuongTon": 0, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("240000")},
            {"maCN": "CN_GOV", "maSKU": "SKU_VAY_M_TRANG", "soLuongTon": 8, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("200000")},
            {"maCN": "CN_GOV", "maSKU": "SKU_NON_FS_BE", "soLuongTon": 19, "soLuongDangChuyen": 0, "dinhMucMin": 5, "giaVonBinhQuan": Decimal128("60000")},
        ],
    },
}


def nap_du_lieu():
    clients = {}
    try:
        for ma_cn, (uri, db_name) in SITES.items():
            client = MongoClient(uri, serverSelectionTimeoutMS=4000)
            client.admin.command("ping")
            clients[ma_cn] = client
            db = client[db_name]

            for col_name, docs in DU_LIEU_NHAN_BAN.items():
                db[col_name].delete_many({})
                db[col_name].insert_many([{**d, "createdAt": NOW, "updatedAt": NOW} for d in docs])

            for col_name, docs in DU_LIEU_PHAN_MANH[ma_cn].items():
                db[col_name].delete_many({})
                db[col_name].insert_many([{**d, "createdAt": NOW, "updatedAt": NOW} for d in docs])

            print(f"[OK] Đã nạp dữ liệu chuẩn cho {ma_cn} -> Database: {db_name}")
    finally:
        for c in clients.values():
            c.close()


if __name__ == "__main__":
    nap_du_lieu()
    print("\nHoàn tất! Hãy mở MongoDB Compass để thấy 3 Database phân tán (Q10, Q05, GOV).")