from datetime import datetime, timezone
from pathlib import Path

from bson.decimal128 import Decimal128
from dotenv import dotenv_values
from pymongo import MongoClient
from pymongo.errors import ServerSelectionTimeoutError

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

if not ENV_PATH.is_file():
    raise SystemExit(f"Không tìm thấy file .env tại {ENV_PATH}")

ENV = dotenv_values(ENV_PATH)

SITES = {
    "CN_Q10": (ENV.get("SITE_Q10_URI", ""), ENV.get("SITE_Q10_DB", "")),
    "CN_Q05": (ENV.get("SITE_Q05_URI", ""), ENV.get("SITE_Q05_DB", "")),
    "CN_GOV": (ENV.get("SITE_GOV_URI", ""), ENV.get("SITE_GOV_DB", "")),
}

NOW = datetime.now(timezone.utc).replace(tzinfo=None)

# =====================================================================
# 1. DỮ LIỆU NHÂN BẢN TOÀN PHẦN (Replica - giống hệt tại cả 3 Site)
# =====================================================================
DU_LIEU_NHAN_BAN = {
    "ChiNhanh": [
        {"maCN": "CN_Q10", "tenCN": "Chi nhánh Quận 10",
         "diaChi": "250 Sư Vạn Hạnh, Q.10, TP.HCM", "loaiCN": 2, "trangThai": True},
        {"maCN": "CN_Q05", "tenCN": "Chi nhánh Quận 5",
         "diaChi": "280 An Dương Vương, Q.5, TP.HCM", "loaiCN": 2, "trangThai": True},
        {"maCN": "CN_GOV", "tenCN": "Chi nhánh Gò Vấp",
         "diaChi": "123 Quang Trung, Gò Vấp, TP.HCM", "loaiCN": 2, "trangThai": True},
    ],
    "ChucVu": [
        {"maCV": "CV_QL", "tenCV": "Quản lý chi nhánh",
         "luongCB": Decimal128("12000000"), "phuCap": Decimal128("2000000")},
        {"maCV": "CV_BH", "tenCV": "Nhân viên bán hàng",
         "luongCB": Decimal128("7500000"), "phuCap": Decimal128("500000")},
        {"maCV": "CV_KHO", "tenCV": "Nhân viên kho",
         "luongCB": Decimal128("8000000"), "phuCap": Decimal128("700000")},
    ],
    "DanhMuc": [
        {"maDanhMuc": 1, "maDanhMucCha": None, "tenDanhMuc": "Thời trang Nam"},
        {"maDanhMuc": 2, "maDanhMucCha": None, "tenDanhMuc": "Thời trang Nữ"},
        {"maDanhMuc": 3, "maDanhMucCha": None, "tenDanhMuc": "Unisex & Phụ kiện"},
        {"maDanhMuc": 11, "maDanhMucCha": 1, "tenDanhMuc": "Áo thun Nam"},
        {"maDanhMuc": 21, "maDanhMucCha": 2, "tenDanhMuc": "Váy đầm Nữ"},
    ],
    "SanPham": [
        {"maSP": "SP001", "maDanhMuc": 11, "tenSP": "Áo Thun Oversize Cotton",
         "chatLieu": "Cotton 100%", "trangThai": True,
         "moTaChiTiet": "", "tags": [], "ghiChuBaoQuan": "",
         "searchKhongDau": "ao thun oversize cotton cotton 100%"},
        {"maSP": "SP002", "maDanhMuc": 1, "tenSP": "Quần Jean Slim Fit",
         "chatLieu": "Denim", "trangThai": True,
         "moTaChiTiet": "", "tags": [], "ghiChuBaoQuan": "",
         "searchKhongDau": "quan jean slim fit denim"},
        {"maSP": "SP003", "maDanhMuc": 21, "tenSP": "Váy Midi Hoa Nhí",
         "chatLieu": "Voan lụa", "trangThai": True,
         "moTaChiTiet": "", "tags": [], "ghiChuBaoQuan": "",
         "searchKhongDau": "vay midi hoa nhi voan lua"},
        {"maSP": "SP004", "maDanhMuc": 3, "tenSP": "Nón Lưỡi Trai Basic",
         "chatLieu": "Kaki", "trangThai": True,
         "moTaChiTiet": "", "tags": [], "ghiChuBaoQuan": "",
         "searchKhongDau": "non luoi trai basic kaki"},
    ],
    "BienTheSanPham": [
        {"maSKU": "SKU_AT_M_DEN", "maSP": "SP001", "maVach": "8930001001",
         "mauSac": "Đen", "size": "M",
         "giaVonChuan": Decimal128("120000"), "giaNiemYet": Decimal128("250000")},
        {"maSKU": "SKU_AT_L_DEN", "maSP": "SP001", "maVach": "8930001002",
         "mauSac": "Đen", "size": "L",
         "giaVonChuan": Decimal128("120000"), "giaNiemYet": Decimal128("250000")},
        {"maSKU": "SKU_QJ_30_XANH", "maSP": "SP002", "maVach": "8930002001",
         "mauSac": "Xanh đậm", "size": "30",
         "giaVonChuan": Decimal128("240000"), "giaNiemYet": Decimal128("450000")},
        {"maSKU": "SKU_VAY_M_TRANG", "maSP": "SP003", "maVach": "8930003001",
         "mauSac": "Trắng", "size": "M",
         "giaVonChuan": Decimal128("200000"), "giaNiemYet": Decimal128("390000")},
        {"maSKU": "SKU_NON_FS_BE", "maSP": "SP004", "maVach": "8930004001",
         "mauSac": "Be", "size": "FS",
         "giaVonChuan": Decimal128("60000"), "giaNiemYet": Decimal128("150000")},
    ],
    "HangThanhVien": [
        {"maHang": "BAC", "tenHang": "Thành viên Bạc",
         "diemToiThieu": 0, "phanTramGiam": Decimal128("0")},
        {"maHang": "VANG", "tenHang": "Thành viên Vàng",
         "diemToiThieu": 1000, "phanTramGiam": Decimal128("5")},
    ],
    "KhachHang": [
        {"maKH": "KH001", "maHang": "VANG", "hoTen": "Nguyễn Minh Anh",
         "sdt": "0901112221", "diemTichLuy": 1250,
         "ghiChuSoThich": "", "searchKhongDau": "nguyen minh anh"},
        {"maKH": "KH002", "maHang": "BAC", "hoTen": "Trần Quốc Bảo",
         "sdt": "0901112222", "diemTichLuy": 300,
         "ghiChuSoThich": "", "searchKhongDau": "tran quoc bao"},
    ],
    "NhaCungCap": [
        {"maNCC": "NCC001", "tenNCC": "Xưởng May Việt Tiến",
         "sdt": "02838112233", "diaChi": "Quận Tân Bình, TP.HCM"},
    ],
}

# =====================================================================
# 2. DỮ LIỆU PHÂN MẢNH NGANG THEO SITE
# =====================================================================
DU_LIEU_PHAN_MANH = {
    "CN_Q10": {
        "NhanVien": [
            {"maNV": "NV_Q10_01", "maCN": "CN_Q10", "maCV": "CV_QL",
             "hoTen": "Thạch Minh Dũng", "cccd": "079204000001",
             "luongThucTe": Decimal128("14000000"), "trangThai": True},
        ],
        "TonKhoChiNhanh": [
            {"maCN": "CN_Q10", "maSKU": "SKU_AT_M_DEN", "soLuongTon": 20,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_Q10", "maSKU": "SKU_AT_L_DEN", "soLuongTon": 0,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_Q10", "maSKU": "SKU_QJ_30_XANH", "soLuongTon": 12,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("240000")},
            {"maCN": "CN_Q10", "maSKU": "SKU_VAY_M_TRANG", "soLuongTon": 10,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("200000")},
            {"maCN": "CN_Q10", "maSKU": "SKU_NON_FS_BE", "soLuongTon": 25,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("60000")},
        ],
    },
    "CN_Q05": {
        "NhanVien": [
            {"maNV": "NV_Q05_01", "maCN": "CN_Q05", "maCV": "CV_QL",
             "hoTen": "Nguyễn Lê Đức Hoàng", "cccd": "079204000002",
             "luongThucTe": Decimal128("14000000"), "trangThai": True},
        ],
        "TonKhoChiNhanh": [
            {"maCN": "CN_Q05", "maSKU": "SKU_AT_M_DEN", "soLuongTon": 14,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_Q05", "maSKU": "SKU_AT_L_DEN", "soLuongTon": 18,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_Q05", "maSKU": "SKU_QJ_30_XANH", "soLuongTon": 9,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("240000")},
            {"maCN": "CN_Q05", "maSKU": "SKU_VAY_M_TRANG", "soLuongTon": 15,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("200000")},
            {"maCN": "CN_Q05", "maSKU": "SKU_NON_FS_BE", "soLuongTon": 30,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("60000")},
        ],
    },
    "CN_GOV": {
        "NhanVien": [
            {"maNV": "NV_GOV_01", "maCN": "CN_GOV", "maCV": "CV_QL",
             "hoTen": "Nguyễn Đức Thuận", "cccd": "079204000003",
             "luongThucTe": Decimal128("14000000"), "trangThai": True},
        ],
        "TonKhoChiNhanh": [
            {"maCN": "CN_GOV", "maSKU": "SKU_AT_M_DEN", "soLuongTon": 11,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_GOV", "maSKU": "SKU_AT_L_DEN", "soLuongTon": 7,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("120000")},
            {"maCN": "CN_GOV", "maSKU": "SKU_QJ_30_XANH", "soLuongTon": 0,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("240000")},
            {"maCN": "CN_GOV", "maSKU": "SKU_VAY_M_TRANG", "soLuongTon": 8,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("200000")},
            {"maCN": "CN_GOV", "maSKU": "SKU_NON_FS_BE", "soLuongTon": 19,
             "soLuongDangChuyen": 0, "dinhMucMin": 5,
             "giaVonBinhQuan": Decimal128("60000")},
        ],
    },
}

# Collection KHÔNG được xóa khi nạp lại dữ liệu
COLLECTIONS_BAO_VE = {"TaiKhoan", "TaiLieu", "fs.files", "fs.chunks"}


def nap_du_lieu():
    """Nạp dữ liệu mẫu vào cả 3 Site MongoDB."""
    clients = {}
    try:
        for ma_cn, (uri, db_name) in SITES.items():
            if not uri or not db_name:
                print(f"[❌] {ma_cn}: Thiếu URI hoặc DB trong .env")
                continue

            try:
                client = MongoClient(uri, serverSelectionTimeoutMS=4000)
                client.admin.command("ping")
            except ServerSelectionTimeoutError:
                print(f"[❌] {ma_cn}: Không thể kết nối tới {uri}")
                continue

            clients[ma_cn] = client
            db = client[db_name]

            # --- Nạp dữ liệu nhân bản (Replica) ---
            for col_name, docs in DU_LIEU_NHAN_BAN.items():
                if col_name in COLLECTIONS_BAO_VE:
                    continue
                db[col_name].delete_many({})
                prepared = [{**d, "createdAt": NOW, "updatedAt": NOW} for d in docs]
                db[col_name].insert_many(prepared)
                print(f"  [{ma_cn}] {col_name}: Nạp {len(prepared)} bản ghi (Replica)")

            # --- Nạp dữ liệu phân mảnh (chỉ dữ liệu thuộc site này) ---
            site_data = DU_LIEU_PHAN_MANH.get(ma_cn, {})
            for col_name, docs in site_data.items():
                if col_name in COLLECTIONS_BAO_VE:
                    continue
                db[col_name].delete_many({})
                prepared = [{**d, "createdAt": NOW, "updatedAt": NOW} for d in docs]
                db[col_name].insert_many(prepared)
                print(f"  [{ma_cn}] {col_name}: Nạp {len(prepared)} bản ghi (Phân mảnh)")

            print(f"\n[✅] Hoàn tất nạp dữ liệu cho {ma_cn} → Database: {db_name}\n")

    except Exception as exc:
        print(f"\n[❌] Lỗi không mong đợi: {exc}")
    finally:
        for c in clients.values():
            c.close()


if __name__ == "__main__":
    print("=" * 60)
    print("NẠP DỮ LIỆU MẪU CHO HỆ THỐNG PHÂN TÁN 3 SITE")
    print("=" * 60)
    print()
    nap_du_lieu()
    print("=" * 60)
    print("Hoàn tất! Mở MongoDB Compass để kiểm tra 3 Database:")
    print("  • UniFashion_Site_Q10")
    print("  • UniFashion_Site_Q05")
    print("  • UniFashion_Site_GOV")
    print("=" * 60)