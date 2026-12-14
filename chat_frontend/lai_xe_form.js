/* Khung chọn tiêu chí của bot lái xe (thiết kế "Phương án A — mỗi tiêu chí một hàng chip").
 * Chạy trên trang lái xe; trên trang gói khám chỉ phần nút "Xem số điện thoại". Form gốc của Dify bị ẩn; bấm "Tìm gói" thì soạn tin dạng
 * "Khu vực: Hà Nội" (mỗi ý một dòng, như form Dify vẫn gửi) rồi gửi qua ô chat.
 * Nạp vào an_avatar.conf bằng build_lai_xe_form.py — không dùng ký tự $ ' \ trong file này.
 */
(function () {
  var P = location.pathname;
  // Trang lái xe: khung chọn + nút số điện thoại. Trang gói khám: chỉ nút số điện thoại (nhánh khám lái xe).
  var LAI_XE = P.indexOf("2SRQSFcWYtvqzkT8") !== -1 || P.indexOf("sHb1Wm4ZenewL7Tn") !== -1;
  var GOI_KHAM = P.indexOf("88bzHBhVwM7eR49V") !== -1;
  if (!LAI_XE && !GOI_KHAM) return;

  var SP = " "; // dấu cách thường (U+FFA0 chỉ cần cho form gốc của Dify; iOS hiện nó thành rỗng)
  var R = ["Hà Nội", "TP.HCM"];
  var L = ["Xe máy", "Ô tô cá nhân", "Hành nghề (xe tải, xe khách)"];
  var G = ["Dưới 500.000đ", "500.000đ – 1 triệu", "Trên 1 triệu"];
  var GM = ["Dưới 500k", "500k – 1 triệu", "Trên 1 triệu"];
  var MQ = window.matchMedia("(max-width:640px)");
  var ICON_CHECK = "<svg width=\"14\" height=\"14\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"3\" stroke-linecap=\"round\" aria-hidden=\"true\"><path d=\"M5 12l5 5L20 7\"></path></svg>";
  var ICON_PLUS = "<svg width=\"14\" height=\"14\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2.4\" stroke-linecap=\"round\" aria-hidden=\"true\"><path d=\"M12 5v14M5 12h14\"></path></svg>";
  var ICON_SEARCH = "<svg width=\"16\" height=\"16\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2.4\" stroke-linecap=\"round\" aria-hidden=\"true\"><circle cx=\"11\" cy=\"11\" r=\"7\"></circle><path d=\"M20 20l-3.5-3.5\"></path></svg>";

  var CSS = [
    ".bcf{--bcf-bg:#F9FAFB;--bcf-bd:#EAECF0;--bcf-sep:#EAECF0;--bcf-lb:#344054;--bcf-tx:#344054;--bcf-mut:#667085;--bcf-chip:#D0D5DD;--bcf-dash:#B0B7C3;--bcf-on-bg:#EAF1FF;--bcf-on-bd:#4D8DFF;--bcf-on-tx:#0646C6;--bcf-in-bg:#F5F8FF;--bcf-strong:#101828;",
    "background:var(--bcf-bg);border:1px solid var(--bcf-bd);border-radius:14px;padding:6px 18px 14px;margin:12px 0 4px;font-family:inherit;}",
    "html.dark .bcf-req,html[data-theme=dark] .bcf-req{color:#FF8A65;}",
    "html.dark .bcf,html[data-theme=dark] .bcf{--bcf-bg:#26262B;--bcf-bd:rgba(255,255,255,0.08);--bcf-sep:rgba(255,255,255,0.07);--bcf-lb:#E4E4E7;--bcf-tx:#E4E4E7;--bcf-mut:#A1A1AA;--bcf-chip:rgba(255,255,255,0.18);--bcf-dash:rgba(255,255,255,0.28);--bcf-on-bg:rgba(8,90,252,0.22);--bcf-on-bd:#4D8DFF;--bcf-on-tx:#FFFFFF;--bcf-in-bg:rgba(8,90,252,0.12);--bcf-strong:#F4F4F5;}",
    ".bcf-row{display:grid;grid-template-columns:116px minmax(0,1fr);align-items:start;column-gap:12px;padding:12px 0;}",
    ".bcf-row+.bcf-row{border-top:1px solid var(--bcf-sep);}",
    ".bcf-lb{font-size:13px;font-weight:600;color:var(--bcf-lb);line-height:36px;}",
    ".bcf-req{color:#F04438;}",
    ".bcf-col{display:flex;flex-direction:column;gap:8px;min-width:0;}",
    ".bcf-chips{display:flex;flex-wrap:wrap;align-items:center;gap:8px;}",
    ".bcf-chip{display:inline-flex;align-items:center;gap:6px;height:36px;padding:0 14px;border-radius:999px;font-size:14px;font-family:inherit;white-space:nowrap;cursor:pointer;border:1px solid var(--bcf-chip);background:transparent;color:var(--bcf-tx);transition:all .15s;}",
    ".bcf-chip:hover{border-color:var(--bcf-on-bd);}",
    ".bcf-chip.on{background:var(--bcf-on-bg);border-color:var(--bcf-on-bd);color:var(--bcf-on-tx);font-weight:600;}",
    ".bcf-chip.dash{border-style:dashed;border-color:var(--bcf-dash);color:var(--bcf-mut);}",
    ".bcf-chip.dash.on{border-style:solid;border-color:var(--bcf-on-bd);background:var(--bcf-on-bg);color:var(--bcf-on-tx);}",
    ".bcf-in{height:38px;box-sizing:border-box;padding:0 14px;border-radius:10px;border:1px solid var(--bcf-on-bd);outline:0;background:var(--bcf-in-bg);color:var(--bcf-strong);font-size:14px;font-family:inherit;width:100%;}",
    ".bcf-foot{display:flex;flex-wrap:wrap;align-items:center;gap:12px;padding-top:14px;border-top:1px solid var(--bcf-sep);}",
    ".bcf-sum{flex:1 1 240px;font-size:13px;color:var(--bcf-mut);}",
    ".bcf-sum b{color:var(--bcf-strong);font-weight:500;}",
    ".bcf-clear{white-space:nowrap;height:40px;padding:0 12px;border:0;background:transparent;color:var(--bcf-mut);font-size:14px;font-family:inherit;cursor:pointer;}",
    ".bcf-go{display:inline-flex;align-items:center;justify-content:center;gap:8px;height:40px;padding:0 22px;border:0;border-radius:10px;background:#085AFC;color:#FFFFFF;font-size:14px;font-weight:600;font-family:inherit;cursor:pointer;}",
    ".bcf-go:hover{background:#0648CA;}",
    ".bcf-in.err{border-color:#F04438;background:transparent;}",
    ".bcf-err{display:none;font-size:13px;color:#D92D20;}",
    ".bcf-err.on{display:block;}",
    "html.dark .bcf-err,html[data-theme=dark] .bcf-err{color:#FF8A65;}",
    ".bcf.sent{opacity:.7;}",
    ".bcf.sent .bcf-chip,.bcf.sent .bcf-go,.bcf.sent .bcf-clear{cursor:default;pointer-events:none;}",
    "@media (max-width:640px){.bcf{padding:4px 14px 14px;}.bcf-row{display:flex;flex-direction:column;gap:8px;}.bcf-lb{font-size:12px;line-height:1.4;text-transform:uppercase;letter-spacing:.04em;}.bcf-chip{height:40px;padding:0 12px;}.bcf-in{height:40px;padding:0 12px;}.bcf-foot{flex-direction:column;align-items:stretch;gap:10px;padding-top:12px;}.bcf-sumrow{display:flex;align-items:center;justify-content:space-between;gap:8px;}.bcf-sum{flex:1 1 auto;color:var(--bcf-strong);}.bcf-clear{height:32px;padding:0 4px;font-size:13px;}.bcf-go{height:44px;font-size:15px;}}",
    ".bcf-sumrow{display:contents;}",
    ".bcf-m{display:none;}",
    "@media (max-width:640px){.bcf-m{display:inline;}.bcf-d{display:none;}}",
    "@media (max-width:640px){.bcf-sumrow{display:flex;}}"
  ].join("");

  function addStyle() {
    if (document.getElementById("bcf-style")) return;
    var st = document.createElement("style");
    st.id = "bcf-style";
    st.textContent = CSS;
    document.head.appendChild(st);
  }

  function el(tag, cls, html) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html) e.innerHTML = html;
    return e;
  }

  function sendChat(text) {
    var ta = document.querySelector("textarea");
    if (!ta) return false;
    var setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
    setter.call(ta, text);
    ta.dispatchEvent(new Event("input", { bubbles: true }));
    setTimeout(function () {
      var ic = document.querySelector(".i-ri-send-plane-2-fill");
      var btn = ic ? ic.closest("button") : null;
      if (btn && !btn.disabled) {
        btn.click();
      } else {
        ta.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true }));
      }
    }, 60);
    return true;
  }

  function build(form) {
    var s = { r: 0, l: 1, g: -1, rc: false, lc: false, gc: false, sent: false };
    var card = el("section", "bcf");
    card.setAttribute("aria-label", "Tiêu chí tìm gói khám");

    function row(label, req) {
      var r = el("div", "bcf-row");
      r.appendChild(el("span", "bcf-lb", label + (req ? " <span class=\"bcf-req\">*</span>" : "")));
      var col = el("div", "bcf-col");
      var chips = el("div", "bcf-chips");
      col.appendChild(chips);
      r.appendChild(col);
      card.appendChild(r);
      return { col: col, chips: chips };
    }
    function input(col, ph, label) {
      var i = el("input", "bcf-in");
      i.type = "text";
      i.placeholder = ph;
      i.setAttribute("aria-label", label);
      i.style.display = "none";
      i.addEventListener("input", render);
      i.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); go(); } });
      col.appendChild(i);
      return i;
    }
    function chipList(box, arr, key, extraBtn, mobArr, extraMob) {
      var out = arr.map(function (label, idx) {
        var b = el("button", "bcf-chip");
        b.type = "button";
        b.addEventListener("click", function () {
          if (s.sent) return;
          if (key === "r") {
            s.r = idx;
            s.rc = false;
          } else {
            s[key] = s[key] === idx ? -1 : idx;
            if (key === "l") s.lc = false;
            if (key === "g") s.gc = false;
          }
          render();
        });
        b._label = mobArr ? "<span class=\"bcf-d\">" + label + "</span><span class=\"bcf-m\">" + mobArr[idx] + "</span>" : label;
        box.chips.appendChild(b);
        return b;
      });
      var d = el("button", "bcf-chip dash", ICON_PLUS + (extraMob ? "<span class=\"bcf-d\">" + extraBtn + "</span><span class=\"bcf-m\">" + extraMob + "</span>" : extraBtn));
      d.type = "button";
      box.chips.appendChild(d);
      return { chips: out, extra: d };
    }

    var rowR = row("Khu vực", true);
    var cR = chipList(rowR, R, "r", "Khu vực khác");
    var inR = input(rowR.col, "Khu vực bạn muốn tìm kiếm", "Quận, phường hoặc tên tỉnh");
    var errR = el("div", "bcf-err", "Nhập khu vực bạn muốn tìm");
    errR.setAttribute("role", "alert");
    rowR.col.appendChild(errR);
    function showErrR(on) { inR.classList.toggle("err", on); errR.classList.toggle("on", on); }
    inR.addEventListener("input", function () { if (inR.value.trim()) showErrR(false); });
    var rowL = row("Hạng bằng", false);
    var cL = chipList(rowL, L, "l", "Nhu cầu khác", null, "Khác");
    var inL = input(rowL.col, "Ví dụ: đổi bằng B2", "Nhu cầu khác");
    var rowG = row("Khoảng giá", false);
    var cG = chipList(rowG, G, "g", "Nhập giá", GM);
    var inG = input(rowG.col, "Ví dụ: dưới 300.000đ", "Giá tự nhập");

    cR.extra.addEventListener("click", function () { if (s.sent) return; if (s.rc) { s.rc = false; s.r = 0; } else { s.rc = true; s.r = -1; } render(); if (s.rc) inR.focus(); });
    cL.extra.addEventListener("click", function () { if (s.sent) return; s.lc = !s.lc; s.l = -1; render(); if (s.lc) inL.focus(); });
    cG.extra.addEventListener("click", function () { if (s.sent) return; s.gc = !s.gc; s.g = -1; render(); if (s.gc) inG.focus(); });

    var foot = el("div", "bcf-foot");
    var sumRow = el("div", "bcf-sumrow");
    var sum = el("span", "bcf-sum");
    var clear = el("button", "bcf-clear", "Xoá chọn");
    clear.type = "button";
    sumRow.appendChild(sum);
    sumRow.appendChild(clear);
    var goBtn = el("button", "bcf-go", ICON_SEARCH + "Tìm gói");
    goBtn.type = "button";
    foot.appendChild(sumRow);
    foot.appendChild(goBtn);
    card.appendChild(foot);

    clear.addEventListener("click", function () {
      if (s.sent) return;
      if (s.rc) s.r = 0;
      s.l = -1; s.g = -1; s.rc = false; s.lc = false; s.gc = false;
      inR.value = ""; inL.value = ""; inG.value = "";
      render();
    });
    goBtn.addEventListener("click", go);

    function paint(list, sel, extraOn) {
      list.chips.forEach(function (b, i) {
        var on = sel === i;
        b.className = "bcf-chip" + (on ? " on" : "");
        b.innerHTML = (on ? ICON_CHECK : "") + b._label;
      });
      list.extra.className = "bcf-chip dash" + (extraOn ? " on" : "");
    }

    function render() {
      paint(cR, s.r, s.rc);
      paint(cL, s.l, s.lc);
      paint(cG, s.g, s.gc);
      inR.style.display = s.rc ? "" : "none";
      if (!s.rc) showErrR(false);
      inL.style.display = s.lc ? "" : "none";
      inG.style.display = s.gc ? "" : "none";
      var reg = s.rc ? (inR.value.trim() || "Khu vực khác") : R[s.r];
      var lic = s.l >= 0 ? L[s.l] : (s.lc ? (inL.value.trim() || "Nhu cầu riêng") : "Mọi hạng bằng");
      var pri = s.g >= 0 ? (MQ.matches ? GM : G)[s.g] : (s.gc ? (inG.value.trim() || "Giá tự nhập") : "Mọi mức giá");
      sum.innerHTML = (MQ.matches ? "" : "Đang chọn: ") + "<b></b>";
      sum.querySelector("b").textContent = [reg, lic, pri].join(" · ");
    }

    function go() {
      if (s.sent) return;
      if (s.rc && !inR.value.trim()) { showErrR(true); inR.focus(); return; }
      var lines = ["Khu" + SP + "vực: " + (s.rc ? inR.value.trim() : R[s.r])];
      if (s.l >= 0) lines.push("Hạng" + SP + "bằng: " + L[s.l]);
      if (s.lc && inL.value.trim()) lines.push("Nhu" + SP + "cầu: " + inL.value.trim());
      if (s.g >= 0) lines.push("Khoảng" + SP + "giá: " + G[s.g]);
      if (s.gc && inG.value.trim()) lines.push("Giá: " + inG.value.trim());
      if (!sendChat(lines.join("\n"))) return;
      s.sent = true;
      card.classList.add("sent");
      [inR, inL, inG].forEach(function (i) { i.disabled = true; });
    }

    render();
    if (MQ.addEventListener) MQ.addEventListener("change", render);
    form.parentNode.insertBefore(card, form);
    form.style.setProperty("display", "none", "important");
  }

  function isLaiXeForm(form) {
    var t = form.textContent || "";
    return t.indexOf("Khu vực") !== -1 && t.indexOf("Hạng bằng") !== -1 && t.indexOf("Tìm gói") !== -1;
  }

  function hideIcons() {
    var ics = document.querySelectorAll("div.flex-col.items-center.justify-center > span.border-divider-regular.size-12, div.grow.items-center.justify-center > span.border-divider-regular.size-6");
    for (var i = 0; i < ics.length; i++) ics[i].style.setProperty("display", "none", "important");
  }

  // Nút "Xem số điện thoại" (nơi chưa đặt lịch được qua BookingCare): bấm thì catalog ghi lại lượt bấm rồi trả số,
  // số hiện ngay trên đúng nút được bấm (các nút khác, kể cả của cùng nơi, giữ nguyên) và nút thành link gọi.
  // Nút không bao giờ mở trang: link /sdt của catalog được gỡ khỏi nút ngay khi nút hiện ra (cả tab mới, nhấn giữ).
  var SDT = "a[href*=\"/sdt?ma=\"]";
  function prepSdt(a) {
    if (a.dataset.bcfSdtUrl) return;
    a.dataset.bcfSdtUrl = a.getAttribute("href");
    a.setAttribute("href", "#");
    a.removeAttribute("target");
    a.setAttribute("role", "button");
  }
  function prepAllSdt() {
    var as = document.querySelectorAll(SDT);
    for (var i = 0; i < as.length; i++) prepSdt(as[i]);
  }
  function setLabel(a, text) {
    var lb = a.querySelector("span") || a;
    lb.textContent = text;
  }
  function showSdt(a, so) {
    var list = String(so).split(/\s*[\/;]\s*/).filter(function (x) { return x; });
    setLabel(a, "📞 " + list.join(" / "));
    var tel = (list[0] || "").replace(/[^0-9+]/g, "");
    if (tel.length >= 6) a.setAttribute("href", "tel:" + tel);
    a.dataset.bcfSdt = "done";
  }
  function sdtClick(e) {
    var a = e.target && e.target.closest ? e.target.closest(SDT + ", a[data-bcf-sdt-url]") : null;
    if (!a || a.dataset.bcfSdt === "done") return;
    e.preventDefault();
    e.stopPropagation();
    if (a.dataset.bcfSdt === "wait") return;
    prepSdt(a);
    a.dataset.bcfSdt = "wait";
    var url = a.dataset.bcfSdtUrl + "&json=1&trang=" + encodeURIComponent(location.origin + location.pathname);
    fetch(url).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }).then(function (d) {
      showSdt(a, d.dien_thoai);
    }).catch(function () {
      a.dataset.bcfSdt = "";
      setLabel(a, "Chưa tải được số, bấm lại");
    });
  }
  document.addEventListener("click", sdtClick, true);
  document.addEventListener("auxclick", sdtClick, true);
  function tick() {
    prepAllSdt();
    if (!LAI_XE) return;
    addStyle();
    hideIcons();
    var forms = document.querySelectorAll("form");
    for (var f = 0; f < forms.length; f++) {
      var form = forms[f];
      if (form.dataset.bcf === "1" || !isLaiXeForm(form)) continue;
      form.dataset.bcf = "1";
      build(form);
    }
  }

  setInterval(tick, 300);
})();
