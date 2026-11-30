from pymongo import MongoClient

client = MongoClient("mongodb://localhost:27017/")

db = client["QuanLyChuoiCuaHangThoiTrang"]

# Kiểm tra kết nối
client.admin.command("ping")

print("Ket noi MongoDB thanh cong!")

# Truy cập collection
san_pham = db["SanPham"]