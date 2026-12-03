(function () {
  "use strict";
  function fmt(n) {
    if (!n) return "—";
    if (n > 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + " MB";
    if (n > 1024) return (n / 1024).toFixed(0) + " KB";
    return n + " B";
  }
  function toast(msg) {
    var t = document.getElementById("toast");
    t.textContent = msg; t.classList.add("show");
    clearTimeout(toast._t); toast._t = setTimeout(function () { t.classList.remove("show"); }, 2200);
  }
  fetch("./latest.json", { cache: "no-store" }).then(function (r) {
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }).then(function (m) {
    document.getElementById("version-pill").textContent = "v" + m.version;
    document.getElementById("m-version").textContent = m.version;
    document.getElementById("m-size").textContent = fmt(m.size);
    document.getElementById("m-sha").textContent = (m.sha256 || "").slice(0, 16) + "…";
    var box = document.getElementById("changelog");
    var notesEl = document.getElementById("changelog-body");
    if (box && notesEl && m.notes) {
      notesEl.textContent = m.notes;
      box.hidden = false;
      if (m.notesUrl) {
        document.getElementById("changelog-url").href = m.notesUrl;
        document.getElementById("changelog-link").hidden = false;
      }
    }
    document.getElementById("copy-sha").addEventListener("click", function () {
      var text = m.sha256 || "";
      (navigator.clipboard && window.isSecureContext ? navigator.clipboard.writeText(text) : Promise.reject())
        .then(function () { toast("已复制 SHA256"); })
        .catch(function () { toast(text); });
    });
  }).catch(function () {
    document.getElementById("m-sha").textContent = "未发布";
  });

  /* ---------------- 主题（与 www / plugins 同一套） ---------------- */
  var themeBtn = document.getElementById("theme-toggle");
  function currentTheme() {
    return document.documentElement.dataset.theme || "dark";
  }
  function applyTheme(t) {
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem("xcx-theme", t); } catch (e) {}
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", t === "light" ? "#F4F6FA" : "#0B0C0E");
    if (themeBtn) themeBtn.title = t === "light" ? "切换到深色" : "切换到浅色";
  }
  applyTheme(currentTheme());
  if (themeBtn) {
    themeBtn.addEventListener("click", function () {
      applyTheme(currentTheme() === "light" ? "dark" : "light");
    });
  }
})();
