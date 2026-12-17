(function () {
  "use strict";
  var typeSelect = document.getElementById("id_question_type");
  var optionsGroup = document.getElementById("optionsGroup");
  var tfGroup = document.getElementById("tfGroup");
  var optionsHelp = document.getElementById("optionsHelp");
  if (!typeSelect || !optionsGroup || !tfGroup || !optionsHelp) { return; }

  var HELP = {
    single: "One option per line (2 to 8). Start the ONE correct option with *   Example: *Paris",
    multiple: "One option per line (2 to 8). Start EVERY correct option with *   Example: *2 and *3",
    short: "One accepted answer per line. Matching ignores capital letters and extra spaces."
  };

  function update() {
    var type = typeSelect.value;
    tfGroup.hidden = type !== "true_false";
    optionsGroup.hidden = type === "true_false";
    optionsHelp.textContent = HELP[type] || "";
  }

  typeSelect.addEventListener("change", update);
  update();
})();