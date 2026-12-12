(function () {
  "use strict";

  var wrapper = document.getElementById("noteEditor");
  var textarea = document.getElementById("id_content");
  if (!wrapper || !textarea) { return; }

  function showFallbackNotice() {
    wrapper.insertAdjacentHTML(
      "afterbegin",
      '<div class="alert alert-warning">The rich-text editor could not load (are you offline?). ' +
      "You can still type plain text below and save.</div>"
    );
  }

  // ckeditor5.js (CDN) window.CKEDITOR set karta hai. Load na hua ho to plain textarea chalta rahega.
  if (!window.CKEDITOR) { showFallbackNotice(); return; }

  var C = window.CKEDITOR;

  C.ClassicEditor.create({
    attachTo: textarea,
    licenseKey: "GPL",
    plugins: [
      C.Essentials, C.Paragraph, C.Heading, C.Autoformat, C.PasteFromOffice,
      C.Bold, C.Italic, C.Underline, C.Strikethrough, C.Code, C.Highlight,
      C.Link, C.AutoLink, C.List, C.BlockQuote, C.HorizontalLine,
      C.Table, C.TableToolbar, C.CodeBlock,
      C.Image, C.ImageCaption, C.ImageToolbar, C.ImageUpload, C.SimpleUploadAdapter
    ],
    toolbar: {
      items: [
        "heading", "|",
        "bold", "italic", "underline", "strikethrough", "highlight", "|",
        "link", "bulletedList", "numberedList", "blockQuote", "|",
        "code", "codeBlock", "insertTable", "horizontalLine", "uploadImage", "|",
        "undo", "redo"
      ],
      shouldNotGroupWhenFull: true
    },
    heading: {
      options: [
        { model: "paragraph", title: "Paragraph", class: "ck-heading_paragraph" },
        { model: "heading2", view: "h2", title: "Heading 1", class: "ck-heading_heading2" },
        { model: "heading3", view: "h3", title: "Heading 2", class: "ck-heading_heading3" },
        { model: "heading4", view: "h4", title: "Heading 3", class: "ck-heading_heading4" }
      ]
    },
    codeBlock: {
      languages: [
        { language: "plaintext", label: "Plain text" },
        { language: "python", label: "Python" },
        { language: "sql", label: "SQL" },
        { language: "javascript", label: "JavaScript" },
        { language: "html", label: "HTML" },
        { language: "css", label: "CSS" },
        { language: "java", label: "Java" },
        { language: "bash", label: "Bash" },
        { language: "json", label: "JSON" }
      ]
    },
    table: { contentToolbar: ["tableColumn", "tableRow", "mergeTableCells"] },
    image: { toolbar: ["toggleImageCaption", "imageTextAlternative"] },
    simpleUpload: {
      uploadUrl: wrapper.dataset.uploadUrl,
      headers: { "X-CSRFToken": wrapper.dataset.csrfToken }
    }
  }).then(function (editor) {
    var form = textarea.closest("form");
    if (form) {
      // Submit se pehle editor ka data textarea mein pakka copy karo.
      form.addEventListener("submit", function () {
        if (typeof editor.updateSourceElement === "function") { editor.updateSourceElement(); }
      });
    }
  }).catch(function (error) {
    console.error("CKEditor failed to start:", error);
    showFallbackNotice();
  });
})();