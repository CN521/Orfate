import chinese from "./zh-CN.json" with {type: "json"};

const translations: Record<string, string> = chinese;

export function pageLocale() {
  return typeof document === "undefined" ? "en" : document.documentElement.lang || "en";
}

export function t(english: string, ...values: unknown[]) {
  const template = /^zh(?:-|$)/i.test(pageLocale()) && Object.hasOwn(translations, english)
    ? translations[english]! : english;
  return template.replace(/\{(\d+)\}/g, (match, index) =>
    Number(index) < values.length ? String(values[Number(index)]) : match);
}

export function storePath(path: `/${string}`) {
  const root = document.body.dataset.storeRoot || "/";
  return root.replace(/\/$/, "") + path;
}
