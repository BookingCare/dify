"""Choosing the places of the work / school / visa check-up bot's answer (called by giay_kham.py for POST /giay_kham).

The same blocks as the driving-licence bot (lai_xe_chon.py, whose helpers it reuses), with the customer's document
(đi làm, đi học, visa, work permit), age and visa country in place of the licence class:
  noi_kham: the places that meet every condition chosen (province, gender, price, age, visa country): bookable
            packages first, then reference places by how they were checked (confirmed by the facility, then its
            official website, then the rest), then in the customer's area, then a known price before none; one package
            per facility, at most MAX_NOI places, after the exact first sentence of the answer. The customer's gender
            picks the price compared and shown (a reference package's gia_nam / gia_nu) and leaves out booked packages
            for the other gender. When nothing fits, which condition cannot be met; or a line telling the answer step
            to ask for the province (the choice panel FORM follows the answer). No document chosen means đi làm /
            đi học.
            Booking, "how long does it take" and "what is examined" get the blocks of lai_xe_chon.py.
  quy_dinh: the general notes of the document and the regulation chunks.
"""
import json
import re

from lai_xe_chon import (TIN_CAY, dong, khoang_gia, khoi_danh_muc, khoi_dat_lich, khoi_thoi_gian, mot_goi_moi_noi, norm,
                         parse, ten_noi, unique)

MAX_NOI = 5
# the customer's document, as the chatflow's "Gộp nhu cầu" step writes it -> how the answer names it
LOAI = {"di_lam": "đi làm", "di_hoc": "đi học", "visa": "visa", "work_permit": "Work Permit"}
GIOI = {"nam": "nam", "nu": "nữ"}
# visa countries: the words a package names a country with (normalized)
NUOC = {"my": ["my", "hoa ky", "usa", "us"], "uc": ["uc", "australia"], "canada": ["canada"],
        "new zealand": ["new zealand", "nz"], "anh": ["anh", "uk", "vuong quoc anh"], "han quoc": ["han quoc", "han", "korea"],
        "nhat": ["nhat", "nhat ban", "japan"], "dai loan": ["dai loan", "taiwan"], "duc": ["duc", "germany"]}
MOI_NUOC = re.compile(r" (moi nuoc|cac nuoc|nhieu nuoc|moi quoc gia|cac quoc gia) ")


def tuoi_goi(it):
    """(lowest, highest) age a package states in its name or "Đối tượng" line; None where it does not say."""
    t = " " + " ".join(norm(dong(it, "Tên gói") + " " + dong(it, "Đối tượng")).split()) + " "
    if re.search(r" (du |tu |tren )?18 tuoi tro len | tu du 18 | nguoi lon | tren 18 ", t):
        return 18, None
    if re.search(r" duoi 18 | tre em | hoc sinh | tu 6 den duoi 18 | duoi 6 ", t):
        return None, 17
    return None, None


def ten_nuoc(nuoc):
    n = " ".join(norm(nuoc).split())
    return next((k for k, v in NUOC.items() if n in v or n == k), n)


def hop_nuoc_goi(it, nuoc):
    """A visa package fits the country asked for when it names it or says every country; one naming no country is
    left out (visa check-ups are done where the embassy designates)."""
    t = " " + " ".join(norm(it["text"]).split()) + " "
    return bool(MOI_NUOC.search(t)) or any(f" {w} " in t for w in NUOC.get(nuoc, [nuoc]))


def main(nhu_cau: str, tim_noi_kham: str, dat_lich: list, tham_khao: list, theo_ten: list, quy_dinh: list,
         luu_y_chung: list, da_neu_truoc: str = "", noi_khac: str = "false", muon_dat_lich: bool = False,
         hoi_thoi_gian: bool = False, hoi_danh_muc: bool = False, doi_nhu_cau: bool = False, tat_ca: list = (),
         co_du_lieu: bool = True) -> dict:
    """dat_lich / tham_khao: every package of the document in the province (any price); theo_ten: every package of the
    document (a facility named); tat_ca: every package, to look up the ones shown before (da_neu_truoc)."""
    if not co_du_lieu:  # the regulation files are always there: none means the data did not load
        return {"noi_kham": "LỖI TRA CỨU: theo mục 0.", "quy_dinh": "LỖI TRA CỨU: theo mục 0.", "da_neu": da_neu_truoc or "",
                "form": ""}
    nhu = json.loads(nhu_cau or "{}")
    tinh, kv, co_so = nhu.get("tinh", ""), nhu.get("khu_vuc", ""), nhu.get("co_so", "")
    loai, tuoi, nuoc = nhu.get("loai_giay", ""), int(nhu.get("do_tuoi") or 0), ten_nuoc(nhu.get("nuoc", ""))
    gioi = nhu.get("gioi_tinh", "") if nhu.get("gioi_tinh") in GIOI else ""
    lo, hi = nhu.get("gia_toi_thieu") or 0, nhu.get("gia_toi_da") or 0
    kv_n = norm(kv)
    if loai != "visa":
        nuoc = ""

    def o_khu_vuc(it):
        return bool(kv_n) and f" {kv_n} " in f" {norm(it['dia_chi'])} "

    def hop_tuoi(it):
        if not tuoi:
            return True
        tu, den = tuoi_goi(it)
        return not (tu and tuoi < tu) and not (den and tuoi > den)

    def hop_nuoc(it):
        return not nuoc or hop_nuoc_goi(it, nuoc)

    def gia(it):  # the price for the customer's gender when the package states it, else its lowest price
        return gia_gt(it) or it["gia"]

    def gia_gt(it):  # the price the package states for the customer's gender, 0 if none
        return int((it.get("head") or {}).get("gia_" + gioi) or 0) if gioi else 0

    def hop_gioi(it):  # a booked package for the other gender only
        d = norm(dong(it, "Dành cho"))
        return not gioi or not d or d == norm(GIOI[gioi])

    def hop_gia(it):
        g = gia(it)
        return not (lo or hi) or (g and g >= lo and (not hi or g <= hi))

    def key(it):  # (asked for a quick place) a known duration first, then bookable before reference, how the
        # reference place was checked, in the customer's area, a known price before none; otherwise the sheet's order
        return (hoi_thoi_gian and not dong(it, "Thời gian khám"), it["loai"] != "DAT_LICH",
                TIN_CAY.get(it["tin_cay"], 2), not o_khu_vuc(it), it["gia"] == 0)

    named = []
    if co_so:
        words = set(norm(co_so).split()) - {"benh", "vien", "phong", "kham", "da", "khoa", "bv", "pk"}
        for it in parse(theo_ten):
            m = re.search(r"Nơi khám: (.*)", it["text"])
            if m and words and words <= set(norm(m.group(1)).split()):
                named.append(it)

    notes, lines, chosen, form = [], [], [], ""
    shown_before = [m for m in (da_neu_truoc or "").split(",") if m]
    khac = str(noi_khac).lower() == "true"
    tat_ca = unique(parse(tat_ca))
    vua_xem = [] if co_so or doi_nhu_cau or khac else [x for m in shown_before for x in tat_ca if x["ma"] == m]
    co_tg = [x for x in unique(parse(dat_lich) + parse(tham_khao)) if dong(x, "Thời gian khám")]
    hoi_tg = mot_goi_moi_noi(named or vua_xem)
    tim = str(tim_noi_kham).lower() == "true"
    rieng = ""
    if muon_dat_lich and not khac:
        chosen = [x for x in unique(named) or vua_xem if x["loai"] == "DAT_LICH"][:MAX_NOI]
        ghi = ""
        if not chosen and (tinh or named):
            goi = sorted((x for x in parse(dat_lich) if hop_tuoi(x) and hop_nuoc(x) and hop_gioi(x)), key=key)
            chosen = mot_goi_moi_noi([x for x in goi if hop_gia(x)] or goi)[:MAX_NOI]
            if chosen and co_so:
                ghi += f"Khách nêu nơi khám: {co_so}. Các gói dưới đây là ở NƠI KHÁC: nói rõ điều này.\n"
            if chosen and not hop_gia(chosen[0]):
                ghi += f"Các gói dưới đây KHÔNG có giá {khoang_gia(lo, hi)} như khách muốn: nói rõ điều này.\n"
            if chosen and kv and not any(o_khu_vuc(x) for x in chosen):
                ghi += f"Các gói dưới đây KHÔNG ở {kv} mà ở khu vực khác cùng tỉnh/thành: nói rõ điều này.\n"
        if chosen or tinh or named:
            rieng = khoi_dat_lich(chosen, ghi)
    elif hoi_thoi_gian and not khac and (hoi_tg or not tim):
        chosen = hoi_tg
        them = [] if any(dong(x, "Thời gian khám") for x in hoi_tg) else mot_goi_moi_noi(
            sorted(co_tg, key=key), {ten_noi(x) for x in hoi_tg})[:MAX_NOI]
        rieng = khoi_thoi_gian(hoi_tg, them)
    elif hoi_danh_muc and not khac and (named or vua_xem):  # none: the regulation says what the check-up includes
        chosen = (unique(named) or vua_xem)[:MAX_NOI]
        rieng = khoi_danh_muc(chosen)
    if rieng:
        qd = [str((r or {}).get("content", "")).strip() for r in list(quy_dinh or [])]
        codes = [x["ma"] for x in chosen]
        return {"noi_kham": rieng, "quy_dinh": "\n\n".join(q for q in qd if q) or "(không tìm thấy)", "form": "",
                "da_neu": ",".join(shown_before if set(codes) <= set(shown_before) else codes)}

    if named:
        notes.append(f"Khách hỏi về cơ sở: {co_so}. Các gói của cơ sở này đứng đầu danh sách.")
    thieu = [] if tinh else ["TỈNH/THÀNH"]
    if thieu and not named:
        noi = f"CHƯA BIẾT {' VÀ '.join(thieu)}: theo mục 2 (bảng lựa chọn được thêm tự động sau câu trả lời)."
        form = FORM
    elif not tim and not named:
        noi = "(Lượt này khách không hỏi nơi khám: không liệt kê nơi khám.)"
    else:
        all_ = unique(parse(dat_lich) + parse(tham_khao))
        places = sorted([x for x in all_ if hop_tuoi(x) and hop_nuoc(x) and hop_gioi(x) and hop_gia(x)], key=key)
        pool = unique(named) if named and not khac else mot_goi_moi_noi(unique(named + places))
        if khac:
            da_thay = {ten_noi(x) for x in all_ + named if x["ma"] in shown_before}
            pool = [x for x in pool if x["ma"] not in shown_before and ten_noi(x) not in da_thay]
            notes.append("Khách hỏi nơi khác: các nơi dưới đây là nơi CHƯA nêu ở lượt trước. Các nơi đã nêu trước vẫn đúng; "
                         "không nhắc lại, không đính chính." if pool else
                         "Khách hỏi nơi khác: không còn nơi nào khác thỏa điều kiện ngoài các nơi đã nêu ở lượt trước "
                         "(theo mục 4: gợi ý khách nới điều kiện).")
        chosen = pool[:MAX_NOI]
        noi_o = "TP.HCM" if tinh == "Thành phố Hồ Chí Minh" else tinh
        ten_loai = LOAI.get(loai, "đi làm, đi học")
        dk = ("visa " + nhu.get("nuoc", "").strip() if nuoc else ten_loai).strip()
        dk_tuoi = (f"cho người {tuoi} tuổi" if tuoi else "") + (" cho " + GIOI[gioi] if gioi else "")
        dk_gia = khoang_gia(lo, hi)
        if kv and all_:
            notes.append(f"Khu vực khách muốn: {kv}. "
                         + ("Có nơi ngay tại khu vực này (ghi rõ ở từng nơi)." if any(o_khu_vuc(x) for x in chosen)
                            else f"Không có nơi nào ngay tại {kv}: các nơi dưới đây cùng tỉnh/thành, nêu rõ địa chỉ."))
        if loai == "visa" and not nuoc:
            notes.append("Khách CHƯA nêu nước xin visa: sau danh sách hỏi khách xin visa nước nào (mỗi nước có quy định "
                         "và nơi khám chỉ định riêng).")
        if not all_ and not named:
            noi = (f"KHÔNG CÓ NƠI KHÁM PHÙ HỢP: mình chưa có thông tin nơi khám sức khỏe {dk or 'theo nhu cầu này'}"
                   + (f" ở {noi_o}" if tinh and tinh != "khác" else " ở tỉnh/thành khách nêu")
                   + (f", khu vực {kv}" if kv else "") + ". Theo mục 4.")
        elif not chosen and not khac:
            noi = "KHÔNG CÓ GÓI THỎA ĐIỀU KIỆN: " + khong_dat(
                [x for x in all_ if hop_gioi(x)], hop_tuoi, hop_nuoc, hop_gia, noi_o, dk_tuoi, nhu.get("nuoc", ""),
                dk_gia, gia) + " Theo mục 4."
        elif chosen:
            for i, it in enumerate(chosen, 1):
                kind = "GÓI ĐẶT LỊCH ĐƯỢC (có nút đặt lịch)" if it["loai"] == "DAT_LICH" else "NƠI THAM KHẢO (không có nút)"
                where = ("" if not kv else " – ngay tại khu vực khách muốn" if o_khu_vuc(it)
                         else f" – KHÔNG ở {kv}, ở khu vực khác cùng tỉnh/thành (nói rõ khi giới thiệu)")
                chua_xn = (" – THÔNG TIN CHƯA ĐƯỢC XÁC NHẬN (thêm dòng lưu ý theo mục 3)"
                           if it["loai"] == "THAM_KHAO" and it["tin_cay"] == "thap" else "")
                g = gia_gt(it)
                gia_kh = (f"\nGIÁ CHO KHÁCH ({GIOI[gioi]}): {g:,}đ".replace(",", ".") if g else "")
                lines.append(f"--- {i}. {kind}{where}{chua_xn}\n{it['text']}{gia_kh}")
            mo_dau = ("Gói khám sức khỏe " + (dk or "") + (f" {dk_tuoi}" if dk_tuoi else "")
                      + (f" ở {noi_o}" if not named and tinh != "khác" else "") + (f", {dk_gia}" if dk_gia else "")
                      + (" (gói đặt lịch được qua BookingCare trước)" if len({x["loai"] for x in chosen}) == 2
                         and chosen[0]["loai"] == "DAT_LICH" else "") + ":")
            noi = ("Các nơi dưới đây là kết quả tìm của lượt này; nơi đã nêu ở lượt trước mà không có ở đây vẫn đúng, "
                   "KHÔNG đính chính hay bảo khách bỏ qua câu trả lời trước.\n"
                   f"CÂU MỞ ĐẦU (chép NGUYÊN VĂN làm câu đầu tiên của câu trả lời): {' '.join(mo_dau.split()).replace(' :', ':')}\n"
                   f"Có {len(chosen)} nơi dưới đây: trình bày ĐỦ cả {len(chosen)} nơi, đúng thứ tự, không bỏ nơi nào.\n\n"
                   + "\n\n".join(lines))
        else:
            noi = "(Không còn nơi nào khác để liệt kê.)"
    qd = [str((r or {}).get("content", "")).strip() for r in list(luu_y_chung or []) + list(quy_dinh or [])]
    qd = list(dict.fromkeys(q for q in qd if q))
    codes = [x["ma"] for x in chosen]
    da_neu = ",".join(dict.fromkeys((shown_before if khac else []) + codes)) if codes else (da_neu_truoc or "")
    return {"noi_kham": ("\n".join(notes) + "\n\n" if notes else "") + noi, "da_neu": da_neu,
            "quy_dinh": "\n\n".join(qd) or "(không tìm thấy)", "form": form}


def khong_dat(all_, hop_tuoi, hop_nuoc, hop_gia, noi_o, dk_tuoi, nuoc, dk_gia, gia=lambda x: x["gia"]):
    """Which condition no package meets, and what loosening would find."""
    if nuoc and not any(hop_nuoc(x) for x in all_):
        return (f"ở {noi_o} chưa có gói nào ghi rõ khám visa {nuoc} (khám visa phải làm ở nơi đại sứ quán chỉ định). "
                "Không gợi ý nới điều kiện: kết thúc bằng KHỐI LIÊN HỆ.")
    if dk_tuoi and not any(hop_tuoi(x) for x in all_):
        return f"ở {noi_o} chưa có gói nào {dk_tuoi}. Không gợi ý nới điều kiện: kết thúc bằng KHỐI LIÊN HỆ."
    fit = [x for x in all_ if hop_tuoi(x) and hop_nuoc(x)]
    gias = sorted(gia(x) for x in fit if gia(x))
    return (f"ở {noi_o} không có gói nào {dk_tuoi + ' ' if dk_tuoi else ''}có giá {dk_gia}. Gói ở đây có giá "
            + (f"từ {gias[0]:,}đ đến {gias[-1]:,}đ".replace(",", ".") if gias else "chưa rõ")
            + ". Gợi ý khách nới khoảng giá.")


# The choice panel, shown in the opening message and after an answer while the province is not known: the chat page
# draws it as chips (chat_frontend/chat.html, "Giới tính") and sends the choices as the customer's next message, one line
# per field, "<field name>: <value>". U+FFA0 stands for the space Dify forbids in field names.
SPACE = "\uffa0"
TEN_O = {k: k.replace(" ", SPACE) for k in ("Khu vực", "Nơi ở", "Giới tính", "Nhu cầu", "Khoảng giá", "Giá")}
FORM = """

<form data-format="text">
<label for="{Khu vực}">Khu vực (bắt buộc)</label>
<input type="select" name="{Khu vực}" data-options='["Hà Nội", "TP.HCM", "Tỉnh khác"]' />
<label for="{Nơi ở}">Quận / phường bạn ở, hoặc tên tỉnh nếu chọn Tỉnh khác (không bắt buộc)</label>
<input type="text" name="{Nơi ở}" placeholder="Ví dụ: Cầu Giấy" />
<label for="{Giới tính}">Giới tính</label>
<input type="select" name="{Giới tính}" data-options='["Nam", "Nữ"]' />
<label for="{Nhu cầu}">Hoặc nhập nhu cầu</label>
<input type="text" name="{Nhu cầu}" placeholder="Ví dụ: xin visa đi Úc, con 10 tuổi nhập học" />
<label for="{Khoảng giá}">Khoảng giá (không bắt buộc)</label>
<input type="select" name="{Khoảng giá}" data-options='["Dưới 1 triệu", "Trên 1 triệu"]' />
<label for="{Giá}">Hoặc nhập giá</label>
<input type="text" name="{Giá}" placeholder="Ví dụ: dưới 300k" />
<button data-size="small" data-variant="primary">Tìm gói</button>
</form>"""
for _k, _v in TEN_O.items():
    FORM = FORM.replace("{" + _k + "}", _v)
