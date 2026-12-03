import {t} from "../language";
let viewer: HTMLDialogElement | undefined;

function createViewer() {
  const dialog = document.createElement("dialog");
  dialog.className = "photo-viewer";
  dialog.setAttribute("aria-label", t("Photo viewer"));

  const controls = document.createElement("div");
  controls.className = "photo-viewer-controls";
  const button = (label: string) => {
    const element = document.createElement("button");
    element.type = "button";
    element.className = "btn btn-on-dark";
    element.textContent = label;
    controls.append(element);
    return element;
  };
  const zoom = button(t("Zoom in"));
  zoom.setAttribute("aria-pressed", "false");
  const close = button(t("Close photo"));
  close.autofocus = true;
  const stage = document.createElement("div");
  stage.className = "photo-viewer-stage";
  stage.tabIndex = 0;
  stage.setAttribute("role", "region");
  stage.setAttribute("aria-label", t("View and scroll photo"));
  const image = document.createElement("img");
  image.referrerPolicy = "no-referrer";
  stage.append(image);
  dialog.append(controls, stage);
  document.body.append(dialog);

  function resize(zoomed: boolean) {
    if (!image.naturalWidth) return;
    zoom.setAttribute("aria-pressed", String(zoomed));
    zoom.textContent = zoomed ? t("Fit photo") : t("Zoom in");
    const fit = Math.min(stage.clientWidth, stage.clientHeight * image.naturalWidth / image.naturalHeight);
    image.style.width = `${Math.floor(fit * (zoomed ? 2 : 1))}px`;
    if (!zoomed) stage.scrollTo(0,0);
  }

  const zoomed = () => zoom.getAttribute("aria-pressed") === "true";
  zoom.onclick = () => resize(!zoomed());
  close.onclick = () => dialog.close();
  stage.ondblclick = () => resize(!zoomed());
  stage.addEventListener("wheel", event => {
    if (zoomed() || event.deltaY >= 0) return;
    event.preventDefault();
    resize(true);
  }, {passive:false});
  image.onload = () => resize(false);
  dialog.addEventListener("close", () => {
    image.removeAttribute("src");
    image.removeAttribute("style");
  });
  return dialog;
}

export function openPhoto(source: HTMLImageElement) {
  const url = source.currentSrc || source.getAttribute("src");
  if (!url) return;
  const dialog = viewer ??= createViewer();
  const image = dialog.querySelector("img")!;
  image.alt = source.alt || t("Enlarged photo");
  image.src = url;
  dialog.showModal();
}
