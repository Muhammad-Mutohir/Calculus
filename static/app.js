// M Company OS — kichik yordamchi skript (inline JS yo'q, CSP: script-src 'self')
document.addEventListener("DOMContentLoaded", function () {
  // MOS 2.0, 3-holat: Telegram tasdig'ini kutish - har 2 soniyada holat so'raladi
  var poll = document.querySelector("[data-approve-poll]");
  if (poll) {
    var stateEl = document.querySelector("[data-approve-state]"), leftEl = document.querySelector("[data-approve-left]");
    var tick = function () {
      fetch(poll.dataset.approvePoll, {credentials: "same-origin", cache: "no-store"}).then(function (r) { return r.json(); }).then(function (d) {
        if (leftEl) leftEl.textContent = d.left;
        if (d.status === "approved") { location.href = poll.dataset.approveDone; return; }
        if (d.status !== "pending") { location.href = d.fail || poll.dataset.approveFail; return; }
        setTimeout(tick, 2000);
      }).catch(function () { setTimeout(tick, 4000); });
    };
    setTimeout(tick, 2000);
  }
  // Onboarding: "Davom etish" ikkala belgi qo'yilmaguncha o'chiq
  document.querySelectorAll("form[data-require-checks]").forEach(function (f) {
    var btn = f.querySelector("[data-needs-checks]"), boxes = f.querySelectorAll('input[type="checkbox"][required]');
    var upd = function () { btn.disabled = !Array.prototype.every.call(boxes, function (b) { return b.checked; }); };
    boxes.forEach(function (b) { b.addEventListener("change", upd); });
    upd();
  });
  // Onboarding: rasm tanlanganda darhol ko'rsatish
  document.querySelectorAll('.onb-photo input[type="file"]').forEach(function (inp) {
    inp.addEventListener("change", function () {
      var f = inp.files && inp.files[0], av = document.querySelector(".onb-av");
      if (!f || !av) return;
      var url = URL.createObjectURL(f);
      if (av.tagName === "IMG") { av.src = url; } else { var im = document.createElement("img"); im.className = "onb-av"; im.src = url; im.alt = ""; av.replaceWith(im); }
    });
  });
  // Qorong'u / yorug' rejim: tanlov cookie'da saqlanadi (barcha subdomenlarda bir xil), server uni <html data-theme> ga yozadi
  document.querySelectorAll("[data-theme-toggle]").forEach(function (b) {
    b.addEventListener("click", function () {
      var root = document.documentElement;
      var cur = root.getAttribute("data-theme") ||
        (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
      var next = cur === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      var meta = document.querySelector('meta[name="color-scheme"]');
      if (meta) meta.setAttribute("content", next);
      var c = "mos_theme=" + next + "; path=/; max-age=31536000; SameSite=Lax";
      if (b.dataset.cd && location.hostname.slice(-b.dataset.cd.replace(/^\./, "").length) === b.dataset.cd.replace(/^\./, "")) c += "; domain=" + b.dataset.cd;
      if (location.protocol === "https:") c += "; Secure";
      document.cookie = c;
    });
  });
  // Filtrlar: tanlanganda forma o'zi yuboriladi
  // Messenger tablari: sahifani qayta yuklamasdan almashadi, joy (scroll) saqlanadi
  document.querySelectorAll(".mseg a[data-tab]").forEach(function (a) {
    a.addEventListener("click", function (e) {
      var k = a.getAttribute("data-tab"), panels = document.querySelectorAll(".mpanel[data-tab]");
      if (!panels.length) return;
      e.preventDefault();
      document.querySelectorAll(".mseg a[data-tab]").forEach(function (b) { b.classList.toggle("on", b === a); });
      panels.forEach(function (p) { p.hidden = p.getAttribute("data-tab") !== k; });
      try { history.replaceState(null, "", a.getAttribute("href")); } catch (_) {}
    });
  });
  document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form && el.form.submit(); });
  });
  // O'chirishdan oldin tasdiq
  document.querySelectorAll("form[data-confirm]").forEach(function (f) {
    f.addEventListener("submit", function (e) { if (!confirm(f.dataset.confirm)) e.preventDefault(); });
  });
  // Telefonda menyu
  document.querySelectorAll("[data-toggle]").forEach(function (b) {
    b.addEventListener("click", function () {
      var el = document.getElementById(b.dataset.toggle);
      var open = el.classList.toggle("open");
      b.setAttribute("aria-expanded", open ? "true" : "false");
      if (open && b.closest(".bnav")) window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });
  // Bir marta bosiladigan tugmalar (ikki marta yuborilmasin)
  document.querySelectorAll("form[method=post]").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      if (e.defaultPrevented) return;
      setTimeout(function () {
        f.querySelectorAll("button:not([name])").forEach(function (b) { b.disabled = true; });
      }, 0);
    });
  });
  // Vazifa doskasi: kartani sudrab boshqa ustunga yoki ustun ichida joyini o'zgartirish
  // Karta holati: server soat yoki sabab so'rasa - so'raymiz va qayta yuboramiz; taqiq bo'lsa - sababini ko'rsatamiz
  function flowPost(url, body) {
    fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/x-www-form-urlencoded", "X-Requested-With": "fetch" },
      body: body
    }).then(function (r) {
      if (r.ok) return;
      var ct = r.headers.get("Content-Type") || "";
      if (ct.indexOf("json") < 0) { location.reload(); return; }
      return r.json().then(function (d) {
        if (d.need === "hours") {
          var h = window.prompt(d.error, "");
          if (h && parseFloat(h.replace(",", ".")) > 0) { flowPost(url, body + "&hours=" + encodeURIComponent(h)); return; }
        } else if (d.need === "reason") {
          var why = window.prompt(d.error, "");
          if (why && why.trim().length >= 5) { flowPost(url, body + "&reason=" + encodeURIComponent(why)); return; }
        } else if (d.error) {
          window.alert(d.error);
        }
        location.reload();
      });
    }, function () { location.reload(); });
  }
  var board = document.querySelector("[data-board]");
  if (board) {
    var dragged = null, fromZone = null, dropped = false;
    function cardAfter(zone, y) {
      var cards = zone.querySelectorAll(".bcard:not(.dragging)");
      for (var i = 0; i < cards.length; i++) {
        var r = cards[i].getBoundingClientRect();
        if (y < r.top + r.height / 2) return cards[i];
      }
      return null;
    }
    function recount() {
      board.querySelectorAll(".bcol[data-col]").forEach(function (col) {
        var n = col.querySelector(".bc-n");
        if (n) n.textContent = col.querySelectorAll(".bcard").length;
      });
    }
    board.addEventListener("dragstart", function (e) {
      var c = e.target.closest && e.target.closest(".bcard[draggable]");
      if (!c) return;
      dragged = c; fromZone = c.parentNode; dropped = false;
      c.classList.add("dragging");
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", c.dataset.task);
    });
    board.addEventListener("dragend", function () {
      if (!dragged) return;
      dragged.classList.remove("dragging");
      board.querySelectorAll(".bcards.over").forEach(function (z) { z.classList.remove("over"); });
      if (!dropped) location.reload();  // bekor qilindi - asl holatga
      dragged = null;
    });
    board.querySelectorAll("[data-dropzone]").forEach(function (zone) {
      zone.addEventListener("dragover", function (e) {
        if (!dragged) return;
        e.preventDefault();
        zone.classList.add("over");
        var after = cardAfter(zone, e.clientY);
        if (after) zone.insertBefore(dragged, after); else zone.appendChild(dragged);
      });
      zone.addEventListener("dragleave", function (e) {
        if (!zone.contains(e.relatedTarget)) zone.classList.remove("over");
      });
      zone.addEventListener("drop", function (e) {
        if (!dragged) return;
        e.preventDefault();
        dropped = true;
        zone.classList.remove("over");
        var next = dragged.nextElementSibling;
        var body = "csrf=" + encodeURIComponent(board.dataset.csrf) + "&column=" + encodeURIComponent(zone.dataset.col) +
          "&before=" + encodeURIComponent(next && next.dataset.task ? next.dataset.task : "");
        var url = board.dataset.move.replace("/tasks/0/", "/tasks/" + dragged.dataset.task + "/");
        recount();
        flowPost(url, body);
      });
    });
  }
  // "Barcha vazifalar": kartani boshqa holat ustuniga sudrab o'tkazish
  var sboard = document.querySelector("[data-statusboard]");
  if (sboard) {
    var sdrag = null, sfrom = null, sdropped = false;
    var srecount = function () {
      sboard.querySelectorAll(".kcol").forEach(function (col) {
        var n = col.querySelector(".kc-n");
        if (n) n.textContent = col.querySelectorAll(".kc").length;
      });
    };
    sboard.addEventListener("dragstart", function (e) {
      var c = e.target.closest && e.target.closest(".kc[draggable]");
      if (!c) return;
      sdrag = c; sfrom = c.closest(".kcol"); sdropped = false;
      c.classList.add("dragging");
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", c.dataset.task);
    });
    sboard.addEventListener("dragend", function () {
      if (!sdrag) return;
      sdrag.classList.remove("dragging");
      sboard.querySelectorAll(".kcol.over").forEach(function (z) { z.classList.remove("over"); });
      if (!sdropped) location.reload();
      sdrag = null;
    });
    sboard.querySelectorAll(".kcol[data-status]").forEach(function (col) {
      var zone = col.querySelector("[data-kzone]");
      col.addEventListener("dragover", function (e) {
        if (!sdrag) return;
        e.preventDefault();
        col.classList.add("over");
        if (sdrag.parentNode !== zone) zone.insertBefore(sdrag, zone.firstChild);
      });
      col.addEventListener("dragleave", function (e) {
        if (!col.contains(e.relatedTarget)) col.classList.remove("over");
      });
      col.addEventListener("drop", function (e) {
        if (!sdrag) return;
        e.preventDefault();
        sdropped = true;
        col.classList.remove("over");
        if (col === sfrom) return;
        srecount();
        var url = sboard.dataset.move.replace("/tasks/0/", "/tasks/" + sdrag.dataset.task + "/");
        flowPost(url, "csrf=" + encodeURIComponent(sboard.dataset.csrf) + "&status=" + encodeURIComponent(col.dataset.status));
      });
    });
  }
  // ⋮ menyu ustun/doska ichida qisilib qolmasin: ochilganda ekranga nisbatan joylanadi
  function placeMenu(d) {
    var pop = d.querySelector(".kmenu-pop"), s = d.querySelector("summary");
    if (!pop || !s) return;
    pop.style.position = "fixed";
    var card = d.closest(".bcard,.kc,.pcard");
    if (card) { card.style.transition = "none"; card.style.transform = "none"; }   // hover siljishi "fixed" menyuni sakratmasin
    var r = s.getBoundingClientRect(), w = pop.offsetWidth, h = pop.offsetHeight;
    // Yon panel (desktop) menyuni yopib qo'ymasin: chapga sig'masa - o'ngga ochiladi
    var minLeft = 8, side = document.querySelector(".side");
    if (side && getComputedStyle(side).position !== "static" && window.innerWidth > 900) {
      var sr = side.getBoundingClientRect();
      if (sr.right > 0 && sr.left < 10) minLeft = sr.right + 8;
    }
    var left = r.right - w;
    if (left < minLeft) left = r.left;
    left = Math.min(Math.max(minLeft, left), window.innerWidth - w - 8);
    var top = r.bottom + 6;
    if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 6);
    // transform/filter qo'llangan ota-element "fixed" uchun koordinata boshini o'zgartiradi - shuni hisobga olamiz
    for (var a = d.parentElement; a && a !== document.body; a = a.parentElement) {
      if (a === card) continue;
      var cs = getComputedStyle(a);
      if (cs.transform !== "none" || cs.filter !== "none" || (cs.backdropFilter && cs.backdropFilter !== "none") || cs.contain.indexOf("paint") >= 0) {
        var ar = a.getBoundingClientRect();
        left -= ar.left; top -= ar.top;
        break;
      }
    }
    pop.style.left = left + "px";
    pop.style.top = top + "px";
    pop.style.right = "auto";
  }
  document.addEventListener("toggle", function (e) {
    var d = e.target;
    if (d.matches && d.matches("details.kmenu") && d.open) {
      document.querySelectorAll("details.kmenu[open]").forEach(function (o) { if (o !== d && !o.contains(d)) o.removeAttribute("open"); });
      placeMenu(d);
    } else if (d.matches && d.matches("details.ksub")) {
      var m = d.closest("details.kmenu");
      if (m) placeMenu(m);
    }
  }, true);
  function closeMenus() {
    document.querySelectorAll("details.kmenu[open]").forEach(function (d) { d.removeAttribute("open"); });
  }
  document.addEventListener("toggle", function (e) {
    var d = e.target;
    if (d.matches && d.matches("details.kmenu") && !d.open) {
      var card = d.closest(".bcard,.kc,.pcard");
      if (card) { card.style.transform = ""; card.style.transition = ""; }
    }
  }, true);
  window.addEventListener("resize", closeMenus);
  document.addEventListener("scroll", function (e) {
    if (!(e.target.closest && e.target.closest(".kmenu-pop"))) closeMenus();
  }, true);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeMenus(); });
  // Ochiq ⋮ menyu: tashqarida bosilganda yopiladi
  document.addEventListener("click", function (e) {
    document.querySelectorAll("details.kmenu[open]").forEach(function (d) {
      if (!d.contains(e.target)) d.removeAttribute("open");
    });
  });
  // Tanlovga qarab bo'lim ko'rsatish: data-showif="audience=chosen"
  document.querySelectorAll("[data-showif]").forEach(function (el) {
    var p = el.dataset.showif.split("=");
    var form = el.closest("form");
    var sel = form && form.querySelector('[name="' + p[0] + '"]');
    if (!sel) return;
    function upd() {
      var v = sel.type === "checkbox" ? (sel.checked ? sel.value : "") : sel.value;
      el.hidden = v !== p[1];
    }
    sel.addEventListener("change", upd);
    upd();
  });
  // Oynalar (dialog): data-open-dialog="id" ochadi, data-close-dialog yopadi; data-autoopen - sahifa ochilganda
  document.querySelectorAll("[data-open-dialog]").forEach(function (b) {
    var d = document.getElementById(b.dataset.openDialog);
    if (!d || !d.showModal) return;
    b.addEventListener("click", function (e) { e.preventDefault(); d.showModal(); var f = d.querySelector("input,select,textarea"); if (f) f.focus(); });
  });
  document.querySelectorAll("dialog").forEach(function (d) {
    d.querySelectorAll("[data-close-dialog]").forEach(function (b) { b.addEventListener("click", function () { d.close(); }); });
    d.addEventListener("click", function (e) { if (e.target === d) d.close(); });   // fonni bosganda yopiladi
    if (d.hasAttribute("data-autoopen") && d.showModal) d.showModal();
  });
  // Fayl tanlanganda nomi ko'rinadi
  document.querySelectorAll(".filepick input[type=file]").forEach(function (inp) {
    inp.addEventListener("change", function () {
      if (inp.files.length) inp.parentNode.firstChild.textContent = inp.files[0].name + " ";
    });
  });
  // Kalendar turi: mavjud qo'shilgan turni tanlasangiz, rangi ham o'zi qo'yiladi
  document.querySelectorAll("[data-kind-colors]").forEach(function (inp) {
    var map = {};
    try { map = JSON.parse(inp.dataset.kindColors); } catch (e) { return; }
    var color = inp.parentNode.querySelector("input[type=color]");
    var sw = inp.parentNode.parentNode.querySelector(".swatches");
    var btns = sw ? sw.querySelectorAll(".swatch") : [];
    function mark() {
      btns.forEach(function (b) { b.classList.toggle("on", b.dataset.color.toLowerCase() === color.value.toLowerCase()); });
    }
    function upd() {
      var v = inp.value.trim().toLowerCase(), fixed = map["!" + v];
      if (!color) return;
      color.disabled = !!fixed;                         // standart turning rangi o'zgarmaydi
      btns.forEach(function (b) { b.disabled = !!fixed; });
      if (fixed) color.value = fixed; else if (map[v]) color.value = map[v];
      mark();
    }
    btns.forEach(function (b) {
      b.addEventListener("click", function () { if (!color || color.disabled) return; color.value = b.dataset.color; mark(); });
    });
    if (color) color.addEventListener("input", mark);
    inp.addEventListener("input", upd);
    upd();
  });
  // "Karta qo'shish" ochilganda kursor darhol yozish maydoniga o'tadi; Enter - qo'shish, Shift+Enter - yangi qator
  document.querySelectorAll("details.addcard").forEach(function (d) {
    var ta = d.querySelector("textarea");
    if (!ta) return;
    d.addEventListener("toggle", function () { if (d.open) ta.focus(); });
    ta.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        if (ta.value.trim()) ta.form.requestSubmit ? ta.form.requestSubmit() : ta.form.submit();
      }
    });
  });
  // Ro'yxatni qidirish (masalan, davomatni ko'radiganlar)
  document.querySelectorAll("[data-filter-list]").forEach(function (inp) {
    var list = document.getElementById(inp.dataset.filterList);
    if (!list) return;
    inp.addEventListener("input", function () {
      var q = inp.value.trim().toLowerCase();
      list.querySelectorAll("[data-name]").forEach(function (el) {
        el.hidden = q && el.dataset.name.indexOf(q) < 0 && !el.querySelector("input:checked");
      });
    });
    inp.addEventListener("keydown", function (e) { if (e.key === "Enter") e.preventDefault(); });
  });
  // Avatar tanlanganda darhol ko'rsatish (data: URL - CSP img-src ruxsat etadi)
  document.querySelectorAll('.up-avatar input[type=file]').forEach(function (inp) {
    inp.addEventListener("change", function () {
      var f = inp.files && inp.files[0], box = inp.closest(".up-avatar");
      if (!f || !/^image\/(png|jpeg|gif|webp)$/.test(f.type)) return;
      var r = new FileReader();
      r.onload = function () {
        var img = box.querySelector("img");
        if (!img) {
          img = document.createElement("img");
          var empty = box.querySelector(".pav-empty");
          box.replaceChild(img, empty);
        }
        img.src = r.result;
      };
      r.readAsDataURL(f);
    });
  });
  // Parolni ko'rsatish / yashirish
  document.querySelectorAll("[data-pwtoggle]").forEach(function (b) {
    b.addEventListener("click", function () {
      var inp = b.parentNode.querySelector("input");
      var show = inp.type === "password";
      inp.type = show ? "text" : "password";
      b.setAttribute("aria-pressed", show ? "true" : "false");
    });
  });
  // Parol kuchi: serverdagi qoidalarga mos (10+ belgi, katta-kichik harf, raqam; belgi - qo'shimcha ball)
  document.querySelectorAll("[data-pwmeter]").forEach(function (inp) {
    var box = document.getElementById(inp.dataset.pwmeter);
    if (!box) return;
    var label = box.querySelector("span");
    function score(v) {
      if (!v) return 0;
      var ok = v.length >= 10 && /\p{Ll}/u.test(v) && /\p{Lu}/u.test(v) && /\d/.test(v) && new Set(v.toLowerCase()).size >= 5;
      if (!ok) return 1;
      return (v.length >= 14 || /[^\p{L}\d]/u.test(v)) ? 3 : 2;
    }
    inp.addEventListener("input", function () {
      var s = score(inp.value);
      box.dataset.s = String(s);
      label.textContent = s ? label.dataset["l" + s] : "";
    });
  });
  // Xabarlar 6 soniyadan keyin yo'qoladi
  document.querySelectorAll(".flash.ok").forEach(function (el) {
    setTimeout(function () { el.classList.add("hide"); }, 6000);
  });
});

// 2.33: Profil rasmini yuklashdan oldin kesish (suring + kattalashtiring), 512x512 JPEG bo'lib yuboriladi
(function () {
  var SIZE = 280, OUT = 512;
  document.addEventListener("change", function (e) {
    var inp = e.target;
    if (!inp || inp.type !== "file" || !inp.hasAttribute("data-crop")) return;
    var f = inp.files && inp.files[0];
    if (!f || !/^image\/(png|jpeg|webp|gif)$/.test(f.type)) return;
    e.stopImmediatePropagation();  // avtomatik yuborish va eski oldindan ko'rishni to'xtatamiz - avval kesish
    var tx = (inp.getAttribute("data-crop") || "").split("|");
    var rd = new FileReader();
    rd.onload = function () {
      var img = new Image();
      img.onload = function () { openCropper(inp, img, tx); };
      img.src = rd.result;
    };
    rd.readAsDataURL(f);
  }, true);

  function openCropper(inp, img, tx) {
    var wrap = document.createElement("div");
    wrap.className = "crop-modal";
    wrap.innerHTML = '<div class="crop-box" role="dialog" aria-modal="true"><h3></h3><small class="muted"></small>' +
      '<div class="crop-stage"><canvas width="' + SIZE * 2 + '" height="' + SIZE * 2 + '"></canvas></div>' +
      '<div class="crop-zoom"><span>−</span><input type="range" min="1" max="4" step="0.01" value="1"><span>+</span></div>' +
      '<div class="crop-acts"><button type="button" class="btn ghost" data-c="0"></button><button type="button" class="btn" data-c="1"></button></div></div>';
    wrap.querySelector("h3").textContent = tx[0] || "Crop";
    wrap.querySelector("small").textContent = tx[1] || "";
    wrap.querySelector('[data-c="0"]').textContent = tx[2] || "Cancel";
    wrap.querySelector('[data-c="1"]').textContent = tx[3] || "Save";
    document.body.appendChild(wrap);
    document.body.classList.add("crop-open");
    var cv = wrap.querySelector("canvas"), ctx = cv.getContext("2d"), range = wrap.querySelector("input[type=range]");
    var base = Math.max(SIZE / img.width, SIZE / img.height), zoom = 1, x = 0, y = 0;  // x,y - markazdan siljish (px, SIZE o'lchamida)
    function clamp() {
      var s = base * zoom, mx = Math.max(0, (img.width * s - SIZE) / 2), my = Math.max(0, (img.height * s - SIZE) / 2);
      x = Math.min(mx, Math.max(-mx, x)); y = Math.min(my, Math.max(-my, y));
    }
    function draw(c, out) {
      var k = out / SIZE, s = base * zoom * k, w = img.width * s, h = img.height * s;
      c.fillStyle = "#fff"; c.fillRect(0, 0, out, out);
      c.drawImage(img, out / 2 - w / 2 + x * k, out / 2 - h / 2 + y * k, w, h);
    }
    function render() { clamp(); draw(ctx, SIZE * 2); }
    render();
    var drag = null, pts = {}, pinch = null;
    cv.addEventListener("pointerdown", function (e) {
      cv.setPointerCapture(e.pointerId); pts[e.pointerId] = [e.clientX, e.clientY];
      var ids = Object.keys(pts);
      if (ids.length === 2) {
        var a = pts[ids[0]], b = pts[ids[1]];
        pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]), z: zoom }; drag = null;
      } else { drag = { cx: e.clientX, cy: e.clientY, x: x, y: y }; }
    });
    cv.addEventListener("pointermove", function (e) {
      if (!(e.pointerId in pts)) return;
      pts[e.pointerId] = [e.clientX, e.clientY];
      var ids = Object.keys(pts), r = SIZE / cv.getBoundingClientRect().width;
      if (pinch && ids.length === 2) {
        var a = pts[ids[0]], b = pts[ids[1]];
        zoom = Math.min(4, Math.max(1, pinch.z * Math.hypot(a[0] - b[0], a[1] - b[1]) / pinch.d)); range.value = zoom;
      } else if (drag) { x = drag.x + (e.clientX - drag.cx) * r; y = drag.y + (e.clientY - drag.cy) * r; }
      render();
    });
    function up(e) { delete pts[e.pointerId]; pinch = null; drag = null; }
    cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up);
    cv.addEventListener("wheel", function (e) {
      e.preventDefault(); zoom = Math.min(4, Math.max(1, zoom * (e.deltaY < 0 ? 1.08 : 0.926))); range.value = zoom; render();
    }, { passive: false });
    range.addEventListener("input", function () { zoom = parseFloat(range.value) || 1; render(); });
    function close() { wrap.remove(); document.body.classList.remove("crop-open"); }
    wrap.querySelector('[data-c="0"]').addEventListener("click", function () { inp.value = ""; close(); });
    wrap.addEventListener("keydown", function (e) { if (e.key === "Escape") { inp.value = ""; close(); } });
    wrap.querySelector('[data-c="1"]').addEventListener("click", function () {
      var btn = this; btn.disabled = true;
      var oc = document.createElement("canvas"); oc.width = oc.height = OUT;
      draw(oc.getContext("2d"), OUT);
      oc.toBlob(function (blob) {
        try {
          var dt = new DataTransfer();
          dt.items.add(new File([blob], "avatar.jpg", { type: "image/jpeg" }));
          inp.files = dt.files;
        } catch (_) { close(); return; }
        var url = oc.toDataURL("image/jpeg", 0.9);
        close();
        if (inp.hasAttribute("data-autosubmit") && inp.form) { inp.form.submit(); return; }
        var box = inp.closest(".up-avatar");
        if (box) {
          var im = box.querySelector("img");
          if (!im) { im = document.createElement("img"); var em = box.querySelector(".pav-empty"); if (em) box.replaceChild(im, em); else box.prepend(im); }
          im.src = url;
        }
      }, "image/jpeg", 0.9);
    });
    wrap.querySelector('[data-c="1"]').focus();
  }
})();

// 2.45: Yangi so'rov formasi - har bir qoida bajarilmaguncha "Yuborish" o'chiq, qoida maydon tagida yoziladi
(function () {
  var f = document.querySelector("form[data-rqform]");
  if (!f) return;
  var btn = f.querySelector("[data-send]");
  function ok(el) {
    if (el.dataset.if) {
      var c = f.querySelector('input[name="' + el.dataset.if + '"]');
      if (!c || !c.checked) return true;
    }
    if (el.dataset.rule === "req") return !!el.value;
    if (el.dataset.rule === "due") {
      if (!el.value) return false;
      var d = new Date(el.value);
      return d.getTime() >= Date.now() + 3600 * 1000 - 60000;
    }
    if (el.dataset.min) return el.value.trim().length >= parseInt(el.dataset.min, 10);
    return true;
  }
  var fields = Array.prototype.slice.call(f.querySelectorAll("[data-rule],[data-min]"));
  function check(show) {
    var all = true;
    fields.forEach(function (el) {
      var good = ok(el), wrap = el.closest(".fld");
      if (!good) all = false;
      if (wrap && (show || el.dataset.touched)) wrap.classList.toggle("bad", !good);
    });
    if (btn) btn.disabled = !all;
    return all;
  }
  fields.forEach(function (el) {
    ["input", "change"].forEach(function (ev) { el.addEventListener(ev, function () { check(false); }); });
    el.addEventListener("blur", function () { el.dataset.touched = "1"; check(false); });
  });
  f.addEventListener("change", function () { check(false); });
  f.addEventListener("submit", function (e) { if (!check(true)) e.preventDefault(); });
  check(false);
})();

// 2.45: So'rov tortmasi - Esc yopadi; ochiq qalqib chiquvchi forma tashqarida bosilganda yopiladi
(function () {
  // Tortma sahifa qatlamlaridan tashqarida bo'lsin (yuqori panel ustiga chiqishi uchun)
  document.querySelectorAll(".rq-scrim, .rq-drawer").forEach(function (el) { document.body.appendChild(el); });
  var x = document.querySelector(".rq-drawer .rq-x");
  if (x) document.addEventListener("keydown", function (e) { if (e.key === "Escape") location.href = x.getAttribute("href"); });
  document.addEventListener("click", function (e) {
    document.querySelectorAll("details.rq-pop[open]").forEach(function (d) { if (!d.contains(e.target)) d.removeAttribute("open"); });
  });
})();

// 2.46: Ochiladigan ro'yxatda hozir tanlangan qiymat takror ko'rinmaydi (u maydonning o'zida turibdi)
(function () {
  function sync(sel) {
    if (sel.multiple) return;
    Array.prototype.forEach.call(sel.options, function (o) { o.hidden = o.selected && sel.options.length > 1; });
  }
  document.querySelectorAll("select").forEach(function (sel) {
    sync(sel);
    sel.addEventListener("change", function () { sync(sel); });
  });
})();

// 2.48: Fayl tanlanganda nomi ko'rinadi (masalan, pasport nusxasi)
document.querySelectorAll("input[type=file][data-fname]").forEach(function (inp) {
  inp.addEventListener("change", function () {
    var box = inp.closest(".fld") || inp.parentNode.parentNode, out = box && box.querySelector(".pf-name");
    if (out) out.textContent = inp.files && inp.files[0] ? "✓ " + inp.files[0].name : "";
  });
});

/* Venture maxfiy ma'lumotlari: parolni ko'rsatish/yashirish va nusxa olish */
document.addEventListener("click", function (e) {
  var rev = e.target.closest("[data-reveal]");
  if (rev) {
    var inp = rev.parentNode.querySelector("input");
    if (inp) {
      inp.type = inp.type === "password" ? "text" : "password";
      rev.textContent = inp.type === "text" ? "🙈" : "👁";
    }
    return;
  }
  var cp = e.target.closest("[data-copy]");
  if (cp) {
    var i = cp.parentNode.querySelector("input");
    if (!i) return;
    var done = function () { var o = cp.textContent; cp.textContent = "✓"; setTimeout(function () { cp.textContent = o; }, 1200); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(i.value).then(done).catch(function () {});
    } else {
      var wasPw = i.type === "password"; i.type = "text"; i.select();
      try { document.execCommand("copy"); done(); } catch (_) {}
      if (wasPw) i.type = "password";
    }
  }
});

/* Shaxsiy vazifa: "Faqat men" tanlansa maqsad (goal) majburiy emas */
(function () {
  var vis = document.querySelector("select[data-vis]");
  var goal = document.querySelector("select[name=goal]");
  if (!vis || !goal) return;
  var req0 = goal.hasAttribute("required");
  function sync() {
    if (vis.value === "private" || !req0) goal.removeAttribute("required");
    else goal.setAttribute("required", "required");
  }
  vis.addEventListener("change", sync); sync();
})();
