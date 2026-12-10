from pathlib import Path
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


def kiem_tra_ket_noi():
    print("=" * 60)
    print("KIỂM TRA KẾT NỐI 3 SITE MONGODB PHÂN TÁN")
    print("=" * 60)

    tat_ca_ok = True

    for ma_cn, (uri, db_name) in SITES.items():
        if not uri or not db_name:
            print(f"\n[❌] {ma_cn}: Thiếu URI hoặc DB trong .env")
            tat_ca_ok = False
            continue

        try:
            client = MongoClient(uri, serverSelectionTimeoutMS=3000)
            client.admin.command("ping")

            db = client[db_name]
            collections = db.list_collection_names()

            print(f"\n[✅] {ma_cn}: Kết nối thành công!")
            print(f"     URI: {uri}")
            print(f"     Database: {db_name}")
            print(f"     Collections ({len(collections)}): {', '.join(collections) if collections else '(trống)'}")

            # Đếm document trong các collection chính
            for col_name in ["SanPham", "BienTheSanPham", "TonKhoChiNhanh",
                             "NhanVien", "HoaDon", "TaiKhoan"]:
                if col_name in collections:
                    count = db[col_name].count_documents({})
                    print(f"     → {col_name}: {count} documents")

            client.close()

        except ServerSelectionTimeoutError:
            print(f"\n[❌] {ma_cn}: Không thể kết nối (timeout)")
            print(f"     URI: {uri}")
            tat_ca_ok = False
        except Exception as exc:
            print(f"\n[❌] {ma_cn}: Lỗi - {exc}")
            tat_ca_ok = False

    print("\n" + "=" * 60)
    if tat_ca_ok:
        print("KẾT QUẢ: Tất cả 3 Site đều ONLINE ✅")
    else:
        print("KẾT QUẢ: Có Site bị lỗi kết nối ❌")
    print("=" * 60)


if __name__ == "__main__":
    kiem_tra_ket_noi()