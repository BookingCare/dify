"""Code node "Gộp nhu cầu" of the driving-licence bot (the whole file is the node's code).

Merges what the latest question says (Parameter Extractor outputs) into the needs kept from earlier turns
(conversation.nhu_cau, JSON) and builds yeu_cau, the request the next step sends to the Catalog (POST /lai_xe,
he_thong/catalog/lai_xe.py).
Rules: a value the customer gives replaces the old one; a new price replaces both bounds; changing province
drops the old area; bo_gia / bo_khu_vuc drop them.
"""
import json



def main(truoc: str, tinh: str, khu_vuc: str, hang_bang: str, gia_toi_thieu, gia_toi_da, bo_gia,
         bo_khu_vuc, co_so: str, cau_hoi: str, tim_noi_kham, query: str, noi_khac=False, da_neu: str = "") -> dict:
    try:
        nhu = json.loads(truoc or "{}")
    except ValueError:
        nhu = {}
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
    if (hang_bang or "").strip():
        nhu["hang_bang"] = hang_bang.strip()
    lo, hi = int(float(gia_toi_thieu or 0)), int(float(gia_toi_da or 0))
    if lo or hi:
        nhu["gia_toi_thieu"], nhu["gia_toi_da"] = lo, hi
    if str(bo_gia).lower() == "true":
        nhu.pop("gia_toi_thieu", None)
        nhu.pop("gia_toi_da", None)
    co_so = (co_so or "").strip()
    nhu["co_so"] = co_so  # only this turn: the next question about places starts afresh
    khac = str(noi_khac).lower() == "true"
    tim = str(tim_noi_kham).lower() == "true" or bool(co_so) or khac
    hoi = (cau_hoi or "").strip() or (query or "").strip()
    yeu_cau = {
        "nhu_cau": json.dumps(nhu, ensure_ascii=False),
        "tinh": nhu.get("tinh", ""),
        "q_co_so": co_so,
        # the general "before you go" notes come along whenever places are listed
        "q_quy_dinh": hoi + (" Lưu ý chung khi đi khám, giấy tờ cần mang" if tim else ""),
        "tim_noi_kham": "true" if tim else "false",
        "noi_khac": "true" if khac else "false",
        "da_neu": da_neu or "",  # places shown in earlier turns (for "còn bên khác không")
    }
    return {"nhu_cau": yeu_cau["nhu_cau"], "yeu_cau": json.dumps(yeu_cau, ensure_ascii=False)}
