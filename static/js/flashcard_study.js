(function () {
  "use strict";
  var block = document.getElementById("answerBlock");
  var reveal = document.getElementById("revealBtn");
  if (!block || !reveal) { return; }

  // JS chal raha hai to answer chhupao; na chale to answer dikhta rahega (kaam phir bhi karega).
  block.classList.add("d-none");
  reveal.classList.remove("d-none");

  function showAnswer() {
    block.classList.remove("d-none");
    reveal.classList.add("d-none");
    var first = block.querySelector("button[name=rating]");
    if (first) { first.focus(); }
  }

  reveal.addEventListener("click", showAnswer);

  document.addEventListener("keydown", function (event) {
    if (event.ctrlKey || event.metaKey || event.altKey) { return; }
    var tag = event.target && event.target.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") { return; }

    if (block.classList.contains("d-none")) {
      if (event.key === " " || event.key === "Enter") {
        event.preventDefault();
        showAnswer();
      }
      return;
    }
    var buttons = block.querySelectorAll("button[name=rating]");
    var index = parseInt(event.key, 10) - 1;
    if (index >= 0 && index < buttons.length) {
      event.preventDefault();
      buttons[index].click();   // 1 = Difficult, 2 = Medium, 3 = Easy
    }
  });
})();