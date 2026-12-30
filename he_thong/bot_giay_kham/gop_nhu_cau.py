"""Code node "Gộp nhu cầu" of the work check-up bot (the whole file is the node's code).

Merges what the latest question says (Parameter Extractor outputs) into the needs kept from earlier turns
(conversation.nhu_cau, JSON) and builds yeu_cau, the request the next step sends to the Catalog (POST /giay_kham,
he_thong/catalog/giay_kham.py). The same rules as the driving-licence bot (bot_lai_xe/gop_nhu_cau.py): a value the
customer gives replaces the old one; a new price replaces both bounds; changing province drops the old area;
gender (Nam / Nữ) is kept like the rest; the document is always đi làm (the bot serves only work check-ups); bo_gia / bo_khu_vuc drop them. doi_nhu_cau: the conditions changed this turn; a changed area, gender, price or age
with the province known always searches the places again (tim_noi_kham).
"""
import json

GIOI = {"nam": "nam", "nữ": "nu", "nu": "nu"}


def main(truoc: str, tinh: str, khu_vuc: str, do_tuoi, gia_toi_thieu, gia_toi_da, bo_gia,
         bo_khu_vuc, co_so: str, cau_hoi: str, tim_noi_kham, query: str, noi_khac=False, da_neu: str = "",
         muon_dat_lich=False, hoi_thoi_gian=False, hoi_danh_muc=False, gioi_tinh: str = "") -> dict:
    try:
        nhu = json.loads(truoc or "{}")
    except ValueError:
        nhu = {}
    cu = {k: v for k, v in nhu.items() if k != "co_so"}
    tinh = (tinh or "").strip()
    if tinh in ("Tỉnh khác", "Khác"):
        tinh = "khác"
    if tinh and tinh != nhu.get("tinh"):
        nhu["tinh"] = tinh
        nhu.pop("khu_vuc", None)
    if (khu_vuc or "").strip():
        nhu["khu_vuc"] = khu_vuc.strip()
    if str(bo_khu_vuc).lower() == "true":
        nhu.pop("khu_vuc", None)
    nhu["loai_giay"] = "di_lam"
    nhu.pop("nuoc", None)
    gioi = GIOI.get((gioi_tinh or "").strip().lower(), "")
    if gioi:
        nhu["gioi_tinh"] = gioi
    t = int(float(do_tuoi or 0))
    if 0 < t < 120:
        nhu["do_tuoi"] = t
    lo, hi = int(float(gia_toi_thieu or 0)), int(float(gia_toi_da or 0))
    if lo or hi:
        nhu["gia_toi_thieu"], nhu["gia_toi_da"] = lo, hi
    if str(bo_gia).lower() == "true":
        nhu.pop("gia_toi_thieu", None)
        nhu.pop("gia_toi_da", None)
    doi = nhu.keys() - {"co_so"} != cu.keys() or any(nhu[k] != v for k, v in cu.items())
    co_so = (co_so or "").strip()
    nhu["co_so"] = co_so  # only this turn
    khac = str(noi_khac).lower() == "true"
    # a condition of the search changed (area, gender, price, age) and the province is known: list the places again,
    # whatever the extractor said (it sometimes misses tim_noi_kham for "khám xin việc ở Hà Nội" or "mình là nam")
    doi_dk = any(nhu.get(k) != cu.get(k) for k in ("tinh", "khu_vuc", "gioi_tinh", "gia_toi_thieu", "gia_toi_da", "do_tuoi"))
    tim = str(tim_noi_kham).lower() == "true" or bool(co_so) or khac or (doi_dk and bool(nhu.get("tinh")))
    dat, tg = str(muon_dat_lich).lower() == "true", str(hoi_thoi_gian).lower() == "true"
    hoi = (cau_hoi or "").strip() or (query or "").strip()
    yeu_cau = {
        "nhu_cau": json.dumps(nhu, ensure_ascii=False),
        "tinh": nhu.get("tinh", ""),
        "loai_giay": nhu.get("loai_giay", ""),
        "q_co_so": co_so,
        "q_quy_dinh": hoi + (" Lưu ý chung khi đi khám, giấy tờ cần mang" if tim and not dat else "")
                      + (" Thời gian trả giấy khám" if tg else ""),
        "tim_noi_kham": "true" if tim else "false",
        "noi_khac": "true" if khac else "false",
        "muon_dat_lich": "true" if dat else "false",
        "hoi_thoi_gian": "true" if tg else "false",
        "hoi_danh_muc": "true" if str(hoi_danh_muc).lower() == "true" else "false",
        "doi_nhu_cau": "true" if doi else "false",
        "da_neu": da_neu or "",
    }
    return {"nhu_cau": yeu_cau["nhu_cau"], "yeu_cau": json.dumps(yeu_cau, ensure_ascii=False)}
