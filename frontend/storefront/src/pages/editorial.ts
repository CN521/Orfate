const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const mounted = new WeakSet<HTMLElement>();

function mountCarousel(carousel: HTMLElement) {
  const slides = Array.from(carousel.querySelectorAll<HTMLElement>("[data-slide]"));
  const controls = carousel.querySelector<HTMLElement>("[data-carousel-controls]");
  if (slides.length < 2 || !controls) return;
  const pause = controls.querySelector<HTMLButtonElement>("[data-slide-pause]");
  const status = controls.querySelector<HTMLElement>("[data-slide-status]");
  let index = 0, timer: number | undefined, stopped = false, hovering = false, swipe: number | undefined;
  controls.hidden = false;

  function show(next: number, announce = false) {
    index = (next + slides.length) % slides.length;
    slides.forEach((slide, position) => {
      slide.hidden = position !== index;
      slide.toggleAttribute("data-visible", position === index);
    });
    if (announce && status) status.textContent = `Slide ${index + 1} of ${slides.length}`;
  }
  function reconcile() {
    window.clearInterval(timer);
    if (!carousel.isConnected) return;
    if (pause) { pause.hidden = reducedMotion.matches; pause.textContent = stopped ? "Play" : "Pause"; }
    if (stopped || hovering || reducedMotion.matches || document.hidden) return;
    timer = window.setInterval(() => {
      if (carousel.isConnected) show(index + 1);
      else window.clearInterval(timer);
    }, 6000);
  }
  function step(amount: number) { stopped = true; show(index + amount, true); reconcile(); }
  controls.querySelector("[data-slide-prev]")?.addEventListener("click", () => step(-1));
  controls.querySelector("[data-slide-next]")?.addEventListener("click", () => step(1));
  pause?.addEventListener("click", () => { stopped = !stopped; reconcile(); });
  carousel.addEventListener("pointerenter", event => { if (event.pointerType === "mouse") { hovering = true; reconcile(); } });
  carousel.addEventListener("pointerleave", () => { hovering = false; reconcile(); });
  carousel.addEventListener("focusin", event => {
    if (event.target !== pause) { stopped = true; reconcile(); }
  });
  carousel.addEventListener("pointerdown", event => { if (event.pointerType === "touch") swipe = event.clientX; });
  carousel.addEventListener("pointercancel", () => { swipe = undefined; });
  carousel.addEventListener("pointerup", event => {
    if (swipe !== undefined && Math.abs(event.clientX - swipe) > 55) step(event.clientX > swipe ? -1 : 1);
    swipe = undefined;
  });
  reducedMotion.addEventListener("change", reconcile);
  document.addEventListener("visibilitychange", reconcile);
  carousel.addEventListener("shopify:block:select", event => {
    const slide = event.target instanceof HTMLElement ? event.target.closest<HTMLElement>("[data-slide]") : null;
    if (slide) { stopped = true; show(slides.indexOf(slide)); reconcile(); }
  });
  reconcile();
}

export function initEditorial() {
  const observer = new IntersectionObserver(entries => entries.forEach(({target, isIntersecting}) => {
    if (isIntersecting) { target.setAttribute("data-revealed", ""); observer.unobserve(target); }
  }), {threshold: 0.12});
  function setup() {
    document.querySelectorAll<HTMLElement>("[data-carousel],[data-reveal]").forEach(section => {
      if (mounted.has(section)) return;
      mounted.add(section);
      if (section.hasAttribute("data-carousel")) mountCarousel(section);
      if (section.hasAttribute("data-reveal") && !reducedMotion.matches) observer.observe(section);
    });
  }
  setup();
  document.addEventListener("shopify:section:load", setup);
}
