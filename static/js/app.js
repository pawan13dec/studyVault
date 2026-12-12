(function () {
  "use strict";
  var shell = document.getElementById("appShell");
  var toggle = document.getElementById("sidebarToggle");
  var backdrop = document.getElementById("sidebarBackdrop");
  if (!shell || !toggle) { return; }

  var STORAGE_KEY = "studyvault.sidebarCollapsed";
  function isMobile() { return window.matchMedia("(max-width: 991.98px)").matches; }

  // Desktop par pichli preference restore karo.
  try {
    if (!isMobile() && localStorage.getItem(STORAGE_KEY) === "1") {
      shell.classList.add("sidebar-collapsed");
    }
  } catch (e) { /* storage blocked: ignore */ }

  toggle.addEventListener("click", function () {
    if (isMobile()) {
      shell.classList.toggle("sidebar-open");
    } else {
      var collapsed = shell.classList.toggle("sidebar-collapsed");
      try { localStorage.setItem(STORAGE_KEY, collapsed ? "1" : "0"); } catch (e) {}
    }
  });

  if (backdrop) {
    backdrop.addEventListener("click", function () { shell.classList.remove("sidebar-open"); });
  }
})();