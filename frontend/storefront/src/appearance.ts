const ELEMENTS = ["wood", "fire", "earth", "metal", "water"] as const;
type ElementName = typeof ELEMENTS[number];
type Mode = "light" | "dark" | "system";
const KEY = "orfate.display.v1";
let mode: Mode = "system";
let original = false;
let context: ElementName | undefined;

function isMode(value: unknown): value is Mode {
  return value === "system" || value === "light" || value === "dark";
}

function storedPreferences() {
  try {
    const settings = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    if (isMode(settings.mode)) mode = settings.mode;
    original = settings.original === true;
  } catch { /* Storage can be unavailable in embedded browsers. */ }
}

function persist() {
  try { localStorage.setItem(KEY, JSON.stringify({mode, original})); }
  catch { /* The current page still applies the preference. */ }
}

function apply() {
  const dark = mode === "dark" || (mode === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  const body = document.body;
  const element = body.dataset.themeScope === "context" && !original ? context : undefined;
  body.classList.toggle("dm", dark);
  for (const name of ELEMENTS) body.classList.toggle(`th-${name}`, name === element);
  document.documentElement.style.colorScheme = dark ? "dark" : "light";
  document.documentElement.style.backgroundColor = getComputedStyle(body).getPropertyValue("--color-bg-primary");
}

export function setThemeElement(value: unknown) {
  context = ELEMENTS.find(element => value === element);
  apply();
}

export function initAppearance() {
  storedPreferences();
  apply();
  requestAnimationFrame(() => { document.body.dataset.themeReady = ""; });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", apply);
  for (const select of document.querySelectorAll<HTMLSelectElement>("[data-appearance]")) {
    select.value = mode;
    select.addEventListener("change", () => {
      if (isMode(select.value)) { mode = select.value; persist(); apply(); }
    });
  }
  for (const choice of document.querySelectorAll<HTMLInputElement>("[data-original-colors]")) {
    choice.checked = original;
    choice.addEventListener("change", () => { original = choice.checked; persist(); apply(); });
  }
}
