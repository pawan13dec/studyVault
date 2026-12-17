(function () {
  "use strict";
  var app = document.getElementById("quizApp");
  var form = document.getElementById("quizForm");
  if (!app || !form) { return; }

  var panels = Array.prototype.slice.call(document.querySelectorAll(".quiz-question"));
  var navButtons = Array.prototype.slice.call(document.querySelectorAll(".quiz-nav-btn"));
  var prevBtn = document.getElementById("prevBtn");
  var nextBtn = document.getElementById("nextBtn");
  var confirmBtn = document.getElementById("confirmSubmit");
  var modalEl = document.getElementById("submitModal");
  var summaryEl = document.getElementById("submitSummary");
  var answeredEl = document.getElementById("answeredCount");
  var statusEl = document.getElementById("saveStatus");
  var timerEl = document.getElementById("timer");

  var current = 0;
  var dirty = false;
  var saving = false;
  var submitting = false;
  var saveTimer = null;

  function isAnswered(panel) {
    if (panel.querySelector('input[type="radio"]:checked, input[type="checkbox"][name^="q_"]:checked')) { return true; }
    var text = panel.querySelector('input[type="text"]');
    return !!(text && text.value.trim());
  }

  function isMarked(panel) {
    var box = panel.querySelector('input[name^="review_"]');
    return !!(box && box.checked);
  }

  function updateNav() {
    var answered = 0;
    panels.forEach(function (panel, index) {
      var done = isAnswered(panel);
      if (done) { answered += 1; }
      var button = navButtons[index];
      button.className = "btn btn-sm quiz-nav-btn " + (
        index === current ? "btn-primary" :
        isMarked(panel) ? "btn-warning" :
        done ? "btn-success" : "btn-outline-secondary"
      );
    });
    answeredEl.textContent = String(answered);
  }

  function show(index) {
    current = Math.max(0, Math.min(panels.length - 1, index));
    panels.forEach(function (panel, i) { panel.hidden = i !== current; });
    prevBtn.disabled = current === 0;
    nextBtn.disabled = current === panels.length - 1;
    updateNav();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function setStatus(text) { statusEl.textContent = text; }

  function save() {
    if (!dirty || saving || submitting) { return Promise.resolve(); }
    saving = true;
    dirty = false;
    setStatus("Saving...");
    return fetch(app.dataset.saveUrl, { method: "POST", body: new FormData(form), credentials: "same-origin" })
      .then(function (response) {
        return response.json().then(function (data) {
          if (response.status === 409 && data.redirect) {
            submitting = true;           // time khatam ya pehle hi submit: result par bhejo
            window.location.href = data.redirect;
            return;
          }
          if (!response.ok) { throw new Error("save failed"); }
          setStatus("Saved");
        });
      })
      .catch(function () {
        dirty = true;
        setStatus("Not saved yet (check your connection)");
      })
      .then(function () { saving = false; });
  }

  function onChange() {
    dirty = true;
    updateNav();
    clearTimeout(saveTimer);
    saveTimer = setTimeout(save, 1500);
  }

  form.addEventListener("change", onChange);
  form.addEventListener("input", onChange);

  // Text box mein Enter dabane se form submit (quiz submit) na ho jaye.
  form.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && event.target && event.target.tagName === "INPUT" && event.target.type === "text") {
      event.preventDefault();
    }
  });

  prevBtn.addEventListener("click", function () { save(); show(current - 1); });
  nextBtn.addEventListener("click", function () { save(); show(current + 1); });
  navButtons.forEach(function (button) {
    button.addEventListener("click", function () { save(); show(parseInt(button.dataset.index, 10)); });
  });

  Array.prototype.forEach.call(document.querySelectorAll(".clear-answer"), function (button) {
    button.addEventListener("click", function () {
      var panel = button.closest(".quiz-question");
      Array.prototype.forEach.call(panel.querySelectorAll('input[name^="q_"]'), function (input) {
        if (input.type === "text") { input.value = ""; } else { input.checked = false; }
      });
      onChange();
    });
  });

  // Submit confirmation modal ka summary.
  if (modalEl) {
    modalEl.addEventListener("show.bs.modal", function () {
      var total = panels.length;
      var answered = panels.filter(isAnswered).length;
      var marked = panels.filter(isMarked).length;
      var text = "You answered " + answered + " of " + total + " questions.";
      if (answered < total) { text += " " + (total - answered) + " unanswered."; }
      if (marked) { text += " " + marked + " marked for review."; }
      summaryEl.textContent = text + " You cannot change your answers after submitting.";
    });
  }
  if (confirmBtn) {
    confirmBtn.addEventListener("click", function () {
      submitting = true;
      form.submit();
    });
  }

  // Countdown (sirf dikhane ke liye; asli deadline server enforce karta hai).
  var remaining = app.dataset.remaining;
  if (timerEl && remaining !== "") {
    var endAt = Date.now() + parseInt(remaining, 10) * 1000;
    var pad = function (n) { return (n < 10 ? "0" : "") + n; };
    var tick = function () {
      var left = Math.max(0, Math.round((endAt - Date.now()) / 1000));
      timerEl.textContent = pad(Math.floor(left / 60)) + ":" + pad(left % 60);
      if (left <= 60) { timerEl.classList.add("text-danger"); }
      if (left === 0 && !submitting) {
        submitting = true;
        form.submit();
      }
    };
    tick();
    setInterval(tick, 1000);
  }

  show(0);
})();