"""Usage: python3 he_thong/scripts/nhap_giay_kham_csv.py SHEET.csv du_lieu/giay_kham/goi_tham_khao.csv

Convert the team's 'Gói khám sức khỏe xin việc' sheet into du_lieu/giay_kham/goi_tham_khao.csv."""
import csv, re, sys, unicodedata

src, dst = sys.argv[1], sys.argv[2]
COLS = "ma,chi_dung_cho,tinh,co_so,ten_goi,doi_tuong,danh_muc,luu_y,gia_tu,gia_den,gia_ghi,nguon_gia,dia_chi,dien_thoai,gio_lam_viec,link_nguon,do_tin_cay,ghi_chu,thoi_gian_kham,gia_nam,gia_nu".split(",")
TIN = {"Đã xác nhận từ pk": "cao", "Trang web chính thức mới cập nhật": "tb", "Đang hỏi": "thap"}
NGUON = {"cao": "Phòng khám/bệnh viện xác nhận", "tb": "Trang web chính thức của cơ sở", "thap": ""}
# corrections checked against the row's own address
TINH_SUA = {"Bệnh viện Đại học Phenikaa": "Hà Nội"}  # sheet says TP.HCM, address is Xuân Phương, Hà Nội


def clean(s):
    s = unicodedata.normalize("NFKC", s or "")
    s = re.sub(r"[\u200b-\u200d\u2060\ufeff]", "", s)
    s = "\n".join(l.strip() for l in s.replace("\r", "").split("\n"))
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def strip_label(s, *labels):
    for lb in labels:
        s = re.sub(rf"(?im)^\s*{lb}\s*:?\s*", "", s)
    return s.strip()


def so(s):
    """'1.230.000' -> 1230000; '1.190.00' (typo for 1.190.000) -> 1190000."""
    nums = [int(x.replace(".", "").replace(",", "")) for x in re.findall(r"\d{1,3}(?:[.,]\d{2,3})+|\d{4,}", s)]
    return [n * 10 if n < 200000 and n > 100000 and "1.190.00" in s else n for n in nums]


rows = list(csv.DictReader(open(src, encoding="utf-8-sig")))
out = []
for i, r in enumerate(rows, 1):
    r = {k: clean(v) for k, v in r.items()}
    nam, nu = r["Giá nam (đ)"], r["Giá nữ (đ)"]
    gia = sorted(set(so(nam) + so(nu)))
    gia_tu, gia_den = (gia[0], gia[-1]) if gia else ("", "")
    if gia_den == gia_tu:
        gia_den = ""
    if nam and nu and nam != nu:
        ghi = f"Nam: {nam}; nữ: {nu}" if so(nam) and len(nam) < 15 else (nu if nam in nu else f"Nam: {nam}\nNữ: {nu}")
    elif nam and not re.fullmatch(r"[\d.,]+", nam):
        ghi = nam
    else:
        ghi = ""
    if "Nữ độc thân" in nu:
        ghi = f"Nam: {nam}; nữ độc thân: 1.040.000; nữ có gia đình: 1.190.000 (thêm Pap smear)"
    if "giảm 50%" in r["Lưu ý"]:
        ghi += "; đang giảm 50%: nam còn 787.500, nữ còn 887.500 (giá ưu đãi có thể thay đổi, gọi bệnh viện xác nhận)"
    tc = TIN.get(r["Mức kiểm tra"], "thap")
    tinh = TINH_SUA.get(r["Cơ sở"]) or ("Thành phố Hồ Chí Minh" if r["Khu vực"] == "TP.HCM" else r["Khu vực"])
    dm = re.sub(r"(phụ khoa)(1\. )", r"\1\n\2", r["Danh mục chính"])
    dia = strip_label(r["Địa chỉ"], "Địa chỉ").replace("Tp. Hồ Chí Min\n", "Tp. Hồ Chí Minh").replace("Tp. Hồ Chí Min", "Tp. Hồ Chí Minh")
    dia = re.sub(r"Tp\. Hồ Chí Minhh", "Tp. Hồ Chí Minh", dia)
    sdt = strip_label(r["Điện thoại"], "Hotline", "Liên hệ", "Điện thoại", "Tổng đài tư vấn và đặt lịch khám",
                      "Tư vấn khám sức khỏe")
    sdt = re.sub(r"\s*\n\s*\(phím", " (phím", sdt)
    sdt = re.sub(r"-\s*Hot line:\s*\n?", "Hotline: ", sdt)
    sdt = re.sub(r"-\s*Tư vấn:\s*\n?", "Tư vấn: ", sdt)
    sdt = re.sub(r"-\s*Đặt lịch khám:\s*\n?", "Đặt lịch: ", sdt)
    gio = strip_label(r["Giờ làm việc"], "Thời gian làm việc", "Thời gian hoạt động")
    luu = r["Lưu ý"]
    out.append({
        "ma": f"GK{i:03d}", "chi_dung_cho": "di_lam_di_hoc", "tinh": tinh, "co_so": r["Cơ sở"],
        "ten_goi": re.sub(r"\s+", " ", r["Gói khám"]),
        "doi_tuong": "Người từ đủ 18 tuổi trở lên (Mẫu số 03, Thông tư 25): đi làm, xin việc, đi học",
        "danh_muc": dm, "luu_y": f"RIÊNG CƠ SỞ: {luu}" if luu else "",
        "gia_tu": gia_tu, "gia_den": gia_den, "gia_ghi": ghi, "nguon_gia": NGUON[tc],
        "dia_chi": dia, "dien_thoai": sdt, "gio_lam_viec": gio, "link_nguon": r["Trang nguồn"],
        "do_tin_cay": tc, "ghi_chu": "",
        "thoi_gian_kham": r["Trả kết quả"],
        # price for men / women: the sheet's own number; a range or a note (Hạnh Phúc) leaves it to gia_tu
        "gia_nam": so(nam)[0] if len(so(nam)) == 1 else "",
        "gia_nu": so(nu)[0] if so(nu) and (len(so(nu)) == 1 or "Nữ độc thân" in nu) else "",
    })

with open(dst, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, COLS)
    w.writeheader()
    w.writerows(out)
for o in out:
    print(o["ma"], o["tinh"][:7], o["co_so"][:32].ljust(32), o["gia_tu"], o["gia_den"], o["do_tin_cay"], "|", o["dien_thoai"].replace("\n", " / ")[:60], "|", o["gia_ghi"].replace("\n", " / ")[:70])
