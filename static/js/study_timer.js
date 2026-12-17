(function () {
  "use strict";
  var elements = document.querySelectorAll("[data-elapsed]");
  if (!elements.length) { return; }

  // Server ne page banate waqt jitne second guzre bataye, usme page khulne ke baad ka waqt jodte hain
  // (browser ki clock galat ho to bhi sahi chalega).
  var loadedAt = Date.now();
  function pad(n) { return (n < 10 ? "0" : "") + n; }

  function tick() {
    var extra = Math.floor((Date.now() - loadedAt) / 1000);
    Array.prototype.forEach.call(elements, function (element) {
      var total = (parseInt(element.dataset.elapsed, 10) || 0) + extra;
      element.textContent =
        pad(Math.floor(total / 3600)) + ":" + pad(Math.floor((total % 3600) / 60)) + ":" + pad(total % 60);
    });
  }

  tick();
  setInterval(tick, 1000);
})();