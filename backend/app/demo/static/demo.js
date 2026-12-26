// The demo page works without this script. With it, a photo over the size limit is caught
// before it's uploaded, and the page says it's checking while the answer is on its way.
"use strict";

document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("form");
  const status = form.querySelector(".status");
  const photo = form.querySelector("#photo");
  const maxBytes = Number(form.dataset.maxBytes);

  form.addEventListener("submit", (event) => {
    const source = event.submitter ? event.submitter.value : "text";
    if (event.submitter) event.submitter.after(status); // where the visitor is looking
    const file = photo.files[0];
    if (source === "photo" && file && file.size > maxBytes) {
      event.preventDefault();
      status.textContent = "That photo is too large. Try a smaller one or a screenshot.";
      status.hidden = false;
      return;
    }
    status.textContent =
      source === "text" ? "Checking…" : "Reading the photo… this can take up to half a minute.";
    status.hidden = false;
    // Disabled after this event, so the pressed button's value is still sent.
    setTimeout(() => {
      form.querySelectorAll("button").forEach((button) => (button.disabled = true));
    }, 0);
  });

  // Coming back to the page with the browser's back button shows it as it was left.
  window.addEventListener("pageshow", () => {
    form.querySelectorAll("button").forEach((button) => (button.disabled = false));
    status.hidden = true;
  });
});
