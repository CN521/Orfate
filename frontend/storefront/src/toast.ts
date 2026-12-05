let hideTimer: number | undefined;

export function showToast(message: string) {
  const text = message.trim();
  if (!text) return;
  let host = document.querySelector<HTMLElement>("[data-toast]");
  if (!host) {
    host = document.createElement("div");
    host.className = "toast";
    host.setAttribute("data-toast", "");
    host.setAttribute("role", "status");
    host.setAttribute("aria-live", "polite");
    document.body.append(host);
  }
  host.textContent = text;
  host.classList.add("show");
  window.clearTimeout(hideTimer);
  hideTimer = window.setTimeout(() => {
    host?.classList.remove("show");
  }, 3200);
}
