import {request} from "./api";

const ELEMENTS = ["wood", "fire", "earth", "metal", "water"] as const;
type ElementName = typeof ELEMENTS[number];
type Mode = "light" | "dark" | "system";
export type DisplayPreferences = {appearance:Mode; palette:"element" | "original"; view:"grid" | "list"};
const KEY = "orfate.display.v1";
const CONTEXT_ELEMENT_KEY = "orfate.context-element.v1";
let mode: Mode = "system";
let original = false;
let view: DisplayPreferences["view"] = "grid";
let context: ElementName | undefined;
let appearanceRevision = 0;

function isMode(value: unknown): value is Mode {
  return value === "system" || value === "light" || value === "dark";
}

function storedPreferences() {
  try {
    const settings = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    if (isMode(settings.mode)) mode = settings.mode;
    original = settings.original === true;
    if (settings.view === "list") view = "list";
  } catch { /* Storage can be unavailable in embedded browsers. */ }
  try {
    if (document.body.dataset.themeScope === "context") {
      const remembered = sessionStorage.getItem(CONTEXT_ELEMENT_KEY);
      const matched = ELEMENTS.find(element => remembered === element);
      if (matched) context = matched;
    }
  } catch { /* Session storage can be unavailable in embedded browsers. */ }
}

function persist() {
  try { localStorage.setItem(KEY, JSON.stringify({mode, original, view})); }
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
  try {
    if (document.body.dataset.themeScope === "context" || document.querySelector("[data-reading-workflow]")) {
      if (context) sessionStorage.setItem(CONTEXT_ELEMENT_KEY, context);
      else sessionStorage.removeItem(CONTEXT_ELEMENT_KEY);
    }
  } catch { /* Ignore storage failures in embedded browsers. */ }
  apply();
}

export const listingView = () => view;

function showControls() {
  for (const select of document.querySelectorAll<HTMLSelectElement>("[data-appearance]")) select.value = mode;
  for (const choice of document.querySelectorAll<HTMLInputElement>("[data-original-colors]")) choice.checked = original;
}

export function setDisplayPreferences(settings: Partial<DisplayPreferences>) {
  appearanceRevision++;
  if (isMode(settings.appearance)) mode = settings.appearance;
  if (settings.palette === "original" || settings.palette === "element") original = settings.palette === "original";
  if (settings.view === "list" || settings.view === "grid") view = settings.view;
  persist();
  showControls();
  apply();
  window.dispatchEvent(new CustomEvent("orfate:listing-view", {detail:view}));
}

function changePreference(settings: Partial<DisplayPreferences>) {
  setDisplayPreferences(settings);
  if (document.body.hasAttribute("data-signed-shopify-customer")) {
    void request("/preferences", {method:"PATCH", body:settings, redirectOnLogin:false}).catch(() => {});
  }
}

export function initAppearance() {
  storedPreferences();
  apply();
  showControls();
  requestAnimationFrame(() => { document.body.dataset.themeReady = ""; });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", apply);
  for (const select of document.querySelectorAll<HTMLSelectElement>("[data-appearance]")) {
    select.addEventListener("change", () => {
      if (isMode(select.value)) changePreference({appearance:select.value});
    });
  }
  for (const choice of document.querySelectorAll<HTMLInputElement>("[data-original-colors]")) {
    choice.addEventListener("change", () => changePreference({palette:choice.checked ? "original" : "element"}));
  }
  if (document.body.hasAttribute("data-signed-shopify-customer") && !document.querySelector("[data-my-home],[data-account-details]")) {
    const revision = appearanceRevision;
    void request<DisplayPreferences>("/preferences", {redirectOnLogin:false}).then(settings => {
      if (revision === appearanceRevision) setDisplayPreferences(settings);
    }).catch(() => {});
  }
}
