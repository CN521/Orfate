export function initContent() {
  const clean = () => document.querySelectorAll<HTMLElement>("[data-editorial],.shopify-policy__body").forEach(prose => {
    prose.classList.add("prose");
    prose.querySelectorAll("style").forEach(style => style.remove());
    prose.querySelectorAll("[style],[color],[face],[size],[bgcolor]").forEach(node => {
      for (const key of ["style", "color", "face", "size", "bgcolor"]) node.removeAttribute(key);
    });
    prose.querySelectorAll("font").forEach(node => node.replaceWith(...node.childNodes));
  });
  clean();
  document.addEventListener("shopify:section:load", clean);
}
