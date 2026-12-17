// Detail page (diagram dikhana) aur editor page (live preview) dono ke liye ek hi file.
import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@12.2.0/dist/mermaid.esm.min.mjs";

mermaid.initialize({
  startOnLoad: false,        // hum khud render karte hain
  securityLevel: "strict",   // diagram text ke andar HTML encode hota hai, click band
  theme: "default",
  suppressErrorRendering: true
});

var TEMPLATES = {
  flowchart: {
    kind: "flowchart",
    code: [
      "flowchart TD",
      "    A[Start] --> B{Is it working?}",
      "    B -- Yes --> C[Great!]",
      "    B -- No --> D[Debug]",
      "    D --> B"
    ].join("\n")
  },
  mindmap: {
    kind: "mind_map",
    code: [
      "mindmap",
      "  root((Django))",
      "    Models",
      "      Fields",
      "      Relations",
      "    Views",
      "    Templates",
      "    Forms"
    ].join("\n")
  },
  architecture: {
    kind: "architecture",
    code: [
      "flowchart LR",
      "    User([User]) --> Nginx",
      "    subgraph Server",
      "        Nginx --> Gunicorn --> Django",
      "    end",
      "    Django --> DB[(PostgreSQL)]",
      "    Django --> Cache[(Redis)]"
    ].join("\n")
  },
  sequence: {
    kind: "other",
    code: [
      "sequenceDiagram",
      "    participant U as User",
      "    participant S as Server",
      "    U->>S: Request",
      "    S-->>U: Response"
    ].join("\n")
  },
  er: {
    kind: "other",
    code: [
      "erDiagram",
      "    USER ||--o{ NOTE : writes",
      "    NOTE }o--o{ TAG : has"
    ].join("\n")
  }
};

var counter = 0;

// Diagram render karo. Hamesha {svg} ya {error} return karta hai (exception bahar nahi jata).
async function renderDiagram(code) {
  var id = "sv-mermaid-" + (++counter);
  try {
    await mermaid.parse(code);                      // pehle syntax check
    var result = await mermaid.render(id, code);
    return { svg: result.svg };
  } catch (error) {
    // Mermaid kabhi kabhi error ke baad leftover elements chhod deta hai.
    var leftover = document.getElementById(id);
    if (leftover) { leftover.remove(); }
    var leftoverD = document.getElementById("d" + id);
    if (leftoverD) { leftoverD.remove(); }
    var message = error && error.message ? String(error.message) : "This diagram could not be rendered.";
    return { error: message };
  }
}

function showError(container, message) {
  container.textContent = "";
  var box = document.createElement("div");
  box.className = "alert alert-warning text-start mb-0 small";
  box.textContent = "Diagram error: " + message;   // textContent: safe (HTML nahi banta)
  container.appendChild(box);
}

// ---------------------------------------------------------------- Detail page
(function setupDetailPage() {
  var dataElement = document.getElementById("mermaidCode");
  var view = document.getElementById("mermaidView");
  if (!dataElement || !view) { return; }

  var code = JSON.parse(dataElement.textContent);
  var downloadButton = document.getElementById("downloadSvg");
  var copyButton = document.getElementById("copyCode");

  renderDiagram(code).then(function (result) {
    if (!result.svg) { showError(view, result.error); return; }
    view.innerHTML = result.svg;   // Mermaid (strict mode) ka sanitized SVG
    if (downloadButton) {
      downloadButton.classList.remove("d-none");
      downloadButton.addEventListener("click", function () {
        var blob = new Blob([result.svg], { type: "image/svg+xml" });
        var link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = downloadButton.dataset.filename || "diagram.svg";
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(link.href);
      });
    }
  });

  if (copyButton && navigator.clipboard) {
    copyButton.addEventListener("click", function () {
      navigator.clipboard.writeText(code).then(function () {
        copyButton.textContent = "Copied!";
        setTimeout(function () { copyButton.innerHTML = '<i class="bi bi-clipboard"></i> Copy code'; }, 1500);
      });
    });
  }
})();

// ---------------------------------------------------------------- Editor page
(function setupEditorPage() {
  var textarea = document.getElementById("id_mermaid_code");
  var preview = document.getElementById("mermaidPreview");
  if (!textarea || !preview) { return; }

  var timer = null;
  var latest = 0;

  async function update() {
    var code = textarea.value.trim();
    var ticket = ++latest;
    if (!code) {
      preview.textContent = "Your diagram will appear here.";
      return;
    }
    var result = await renderDiagram(code);
    if (ticket !== latest) { return; }   // purani request ka result ignore karo
    if (result.svg) { preview.innerHTML = result.svg; } else { showError(preview, result.error); }
  }

  textarea.addEventListener("input", function () {
    clearTimeout(timer);
    timer = setTimeout(update, 600);
  });

  var select = document.getElementById("mermaidTemplate");
  var insert = document.getElementById("insertTemplate");
  var kindSelect = document.getElementById("id_kind");
  if (select && insert) {
    insert.addEventListener("click", function () {
      var template = TEMPLATES[select.value];
      if (!template) { return; }
      if (textarea.value.trim() && !window.confirm("Replace the current code with this template?")) { return; }
      textarea.value = template.code;
      if (kindSelect) { kindSelect.value = template.kind; }
      update();
    });
  }

  update();   // edit page par pehle se saved code ka preview
})();