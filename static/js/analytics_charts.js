(function () {
  "use strict";
  var dataElement = document.getElementById("chartData");
  var canvases = document.querySelectorAll("canvas[data-chart]");
  if (!dataElement || !canvases.length) { return; }

  if (!window.Chart) {
    Array.prototype.forEach.call(canvases, function (canvas) {
      var note = document.createElement("div");
      note.className = "alert alert-warning small mb-0";
      note.textContent = "Charts could not load (are you offline?). Your numbers are still shown elsewhere on this page.";
      canvas.parentNode.replaceChild(note, canvas);
    });
    return;
  }

  var data = JSON.parse(dataElement.textContent);
  var PRIMARY = "#2563EB";
  var SUCCESS = "#16A34A";
  var WARNING = "#F59E0B";
  var PALETTE = ["#2563EB", "#16A34A", "#F59E0B", "#DC2626", "#7C3AED", "#0891B2", "#DB2777", "#65A30D", "#EA580C", "#64748B"];

  var base = { responsive: true, maintainAspectRatio: false };
  function countAxis(extra) {
    return Object.assign({ beginAtZero: true, ticks: { precision: 0 } }, extra || {});
  }

  var builders = {
    daily: function (d) {
      return {
        type: "bar",
        data: { labels: d.labels, datasets: [{ label: "Minutes", data: d.minutes, backgroundColor: PRIMARY, borderRadius: 6 }] },
        options: Object.assign({}, base, { plugins: { legend: { display: false } }, scales: { y: countAxis() } })
      };
    },
    weekly: function (d) {
      return {
        type: "line",
        data: {
          labels: d.labels,
          datasets: [{ label: "Hours", data: d.hours, borderColor: SUCCESS, backgroundColor: "rgba(22,163,74,.15)", fill: true, tension: 0.3 }]
        },
        options: Object.assign({}, base, { plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } })
      };
    },
    monthly: function (d) {
      return {
        type: "bar",
        data: { labels: d.labels, datasets: [{ label: "Hours", data: d.hours, backgroundColor: WARNING, borderRadius: 6 }] },
        options: Object.assign({}, base, { plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } })
      };
    },
    subjects: function (d) {
      return {
        type: "doughnut",
        data: { labels: d.labels, datasets: [{ data: d.minutes, backgroundColor: PALETTE }] },
        options: Object.assign({}, base, { plugins: { legend: { position: "bottom" } } })
      };
    },
    quiz: function (d) {
      return {
        type: "line",
        data: {
          labels: d.labels,
          datasets: [
            { label: "Score %", data: d.score, borderColor: PRIMARY, backgroundColor: PRIMARY, tension: 0.25 },
            { label: "Accuracy %", data: d.accuracy, borderColor: SUCCESS, backgroundColor: SUCCESS, tension: 0.25, spanGaps: true }
          ]
        },
        options: Object.assign({}, base, { plugins: { legend: { position: "bottom" } }, scales: { y: { min: 0, max: 100 } } })
      };
    },
    flashcards: function (d) {
      return {
        type: "doughnut",
        data: { labels: d.labels, datasets: [{ data: d.values, backgroundColor: ["#94A3B8", "#0EA5E9", SUCCESS] }] },
        options: Object.assign({}, base, { plugins: { legend: { position: "bottom" } } })
      };
    }
  };

  Array.prototype.forEach.call(canvases, function (canvas) {
    var key = canvas.dataset.chart;
    if (builders[key] && data[key]) { new Chart(canvas, builders[key](data[key])); }
  });
})();