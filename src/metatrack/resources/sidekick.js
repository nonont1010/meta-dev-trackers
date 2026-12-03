"use strict";

(function () {
  var script = document.currentScript;
  var tracker = (script && script.getAttribute("data-tracker")) || "";

  function viewport() {
    var w = window.innerWidth || 0;
    var h = window.innerHeight || 0;
    if (w < 10 || h < 10) return "";
    return w + "x" + h;
  }

  function send(text, target) {
    var body = { text: text, target: target || "" };
    var size = viewport();
    if (size) body.viewport = size;
    return fetch(tracker + "/api/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
  }

  function bind(form) {
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var field = form.querySelector("[name=text]");
      var target = form.querySelector("[name=target]");
      if (!field || !field.value) return;
      send(field.value, target ? target.value : "").catch(function () {});
      field.value = "";
    });
  }

  var form = document.getElementById("tell-the-agents");
  if (form) bind(form);
})();
