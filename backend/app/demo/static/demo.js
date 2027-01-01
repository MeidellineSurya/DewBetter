// The demo page works without this script: every pane shows, and every button sends the form.
// With it: the checker's tabs, the chosen photo's name and drag and drop, the one-line summary
// of the skin answers, a photo over the size limit caught before it's uploaded, a dew drop
// while the answer is on its way, and the one-tap Yes for a "Read as X?" guess. Nothing here
// talks to the server: the form does that.
"use strict";

// Runs before the page is drawn, so the CSS can show the tabs from the start.
document.documentElement.classList.add("js");

document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("#check form");
  setUpTabs(form);
  setUpPhoto(form);
  setUpProfile(form);
  setUpSending(form);
  setUpGuesses();
  setUpOpeners();
});

const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// Tell screen readers what just happened, without moving their focus.
function say(words) {
  document.getElementById("live").textContent = words;
}

// --- the tabs: Sample label, Photo, Paste list ---------------------------------------------

function setUpTabs(form) {
  const tabs = [...form.querySelectorAll('[role="tab"]')];

  function select(chosen) {
    for (const tab of tabs) {
      const on = tab === chosen;
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
      document.getElementById(tab.getAttribute("aria-controls")).classList.toggle("on", on);
    }
  }

  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => select(tab));
    // The arrow keys move between tabs, Home and End go to the first and last.
    tab.addEventListener("keydown", (event) => {
      const last = tabs.length - 1;
      const next = {
        ArrowRight: index === last ? 0 : index + 1,
        ArrowLeft: index === 0 ? last : index - 1,
        Home: 0,
        End: last,
      }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      select(tabs[next]);
      tabs[next].focus();
    });
  });
}

// --- the photo: its name once chosen, and dropping one on the zone ----------------------------

function setUpPhoto(form) {
  const zone = form.querySelector(".drop-zone");
  const input = zone.querySelector('input[type="file"]');
  const words = zone.querySelector(".dz-words");
  const ask = words.textContent;

  const showName = () => {
    words.textContent = input.files.length ? input.files[0].name : ask;
  };
  input.addEventListener("change", showName);

  zone.addEventListener("dragover", (event) => {
    event.preventDefault();
    zone.classList.add("over");
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", (event) => {
    event.preventDefault();
    zone.classList.remove("over");
    if (event.dataTransfer.files.length) {
      input.files = event.dataTransfer.files;
      showName();
    }
  });
}

// --- your skin: the answers in one line, as the page writes them ------------------------------

function setUpProfile(form) {
  const profile = form.querySelector("#profile");
  const lens = profile.querySelector(".lens");
  const words = (input) => input.nextElementSibling.textContent.trim();

  profile.addEventListener("change", () => {
    const parts = [];
    const skinType = profile.querySelector('input[name="skin_type"]:checked');
    if (skinType && skinType.value) parts.push(words(skinType));
    if (profile.querySelector('input[name="sensitive"]').checked) parts.push("Sensitive");
    for (const concern of profile.querySelectorAll('input[name="concerns"]:checked')) {
      parts.push(words(concern));
    }
    lens.textContent = parts.length ? parts.join(" · ") : "Not set";
  });
}

// --- sending: the size check, then the dew drop until the answer arrives ----------------------

function setUpSending(form) {
  const status = form.querySelector(".status");
  const photo = form.querySelector("#photo");
  const maxBytes = Number(form.dataset.maxBytes);
  const reading = document.getElementById("reading");
  const buttons = form.querySelectorAll('button[type="submit"]');

  form.addEventListener("submit", (event) => {
    const source = event.submitter ? event.submitter.value : "text";
    status.hidden = true;
    const file = photo.files[0];
    if (source === "photo" && file && file.size > maxBytes) {
      event.preventDefault();
      if (event.submitter) event.submitter.after(status); // where the visitor is looking
      status.textContent = "That photo is too large. Try a smaller one or a screenshot.";
      status.hidden = false;
      return;
    }

    const results = document.getElementById("results");
    if (results) results.hidden = true; // the last answer, no longer the one on its way
    const text = source === "text";
    document.getElementById("reading-title").textContent = text
      ? "Checking your list…"
      : "Reading your label…";
    document.getElementById("reading-hint").textContent = text
      ? ""
      : "This can take up to half a minute.";
    reading.hidden = false;
    say(text ? "Checking…" : "Reading the photo… this can take up to half a minute.");
    reading.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "center" });

    // Disabled after this event, so the pressed button's value is still sent.
    setTimeout(() => buttons.forEach((button) => (button.disabled = true)), 0);
  });

  // Coming back with the browser's back button shows the page as it was left.
  window.addEventListener("pageshow", () => {
    buttons.forEach((button) => (button.disabled = false));
    reading.hidden = true;
    status.hidden = true;
    const results = document.getElementById("results");
    if (results) results.hidden = false;
  });
}

// --- a guess: "Read as GLYCERIN?" and a Yes that only changes this screen ---------------------

function setUpGuesses() {
  const count = document.getElementById("recognised");
  for (const yes of document.querySelectorAll(".ing.guess .yes")) {
    yes.hidden = false;
    yes.addEventListener("click", () => {
      const row = yes.closest(".ing");
      const inci = yes.dataset.inci;
      row.classList.remove("guess");
      if (!reducedMotion()) row.classList.add("settle");
      row.querySelector("use").setAttribute("href", "#i-check");
      const question = row.querySelector(".gq");
      question.textContent = `You confirmed ${inci}`;
      question.classList.add("said-yes");
      yes.remove();
      row.focus(); // the button is gone, so focus stays on its row
      updateCount(count, 1);
      say(`Confirmed: ${inci}.`);
    });
  }
}

// "14 names read · 11 recognised · 2 to confirm · 1 not found", as _count_line in main.py
// writes it: no-break spaces inside each part, so a phone wraps only between parts.
function updateCount(count, confirmed) {
  const total = Number(count.dataset.total);
  const sure = Number(count.dataset.sure) + confirmed;
  const guesses = Number(count.dataset.guesses) - confirmed;
  const notFound = total - sure - guesses;
  count.dataset.sure = String(sure);
  count.dataset.guesses = String(guesses);
  const parts = [`${total} ${total === 1 ? "name" : "names"} read`, `${sure} recognised`];
  if (guesses) parts.push(`${guesses} to confirm`);
  if (notFound) parts.push(`${notFound} not found`);
  count.textContent = parts.map((part) => part.replaceAll(" ", "\u00a0")).join(" · ");
}

// --- links to a closed section open it: "Change" for your skin, a count for its first flag ----

function setUpOpeners() {
  const open = (id) => {
    const target = id && document.getElementById(id);
    if (target && target.tagName === "DETAILS") target.open = true;
  };
  for (const link of document.querySelectorAll('a[href^="#"]')) {
    link.addEventListener("click", () => open(link.getAttribute("href").slice(1)));
  }
  open(location.hash.slice(1));
}
