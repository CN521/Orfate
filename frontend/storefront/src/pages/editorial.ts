import {t} from "../language";
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const mounted = new WeakSet<HTMLElement>();

function mountCarousel(carousel: HTMLElement) {
  const slides = Array.from(carousel.querySelectorAll<HTMLElement>("[data-slide]"));
  const controls = carousel.querySelector<HTMLElement>("[data-carousel-controls]");
  if (slides.length < 2 || !controls) return;
  const pause = controls.querySelector<HTMLButtonElement>("[data-slide-pause]");
  const status = controls.querySelector<HTMLElement>("[data-slide-status]");
  const dots = [...controls.querySelectorAll<HTMLButtonElement>("[data-slide-go]")];
  const prevBtn = carousel.querySelector<HTMLButtonElement>("[data-slide-prev]");
  const nextBtn = carousel.querySelector<HTMLButtonElement>("[data-slide-next]");
  let index = 0, timer: number | undefined, stopped = false, hovering = false, swipe: number | undefined;
  controls.hidden = false;
  if (prevBtn) prevBtn.hidden = false;
  if (nextBtn) nextBtn.hidden = false;

  function show(next: number, announce = false) {
    index = (next + slides.length) % slides.length;
    slides.forEach((slide, position) => {
      slide.hidden = position !== index;
      slide.toggleAttribute("data-visible", position === index);
    });
    dots.forEach((dot, position) => dot.setAttribute("aria-pressed", String(position === index)));
    if (announce && status) status.textContent = t("Slide {0} of {1}", index + 1, slides.length);
  }
  function reconcile() {
    window.clearInterval(timer);
    if (!carousel.isConnected) return;
    if (pause) { pause.hidden = reducedMotion.matches; pause.textContent = stopped ? t("Play") : t("Pause"); }
    if (stopped || hovering || reducedMotion.matches || document.hidden) return;
    timer = window.setInterval(() => {
      if (carousel.isConnected) show(index + 1);
      else window.clearInterval(timer);
    }, 6000);
  }
  function step(amount: number) { stopped = true; show(index + amount, true); reconcile(); }
  prevBtn?.addEventListener("click", () => step(-1));
  nextBtn?.addEventListener("click", () => step(1));
  dots.forEach((dot, position) => dot.addEventListener("click", () => step(position - index)));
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

function mountShelf(section: HTMLElement) {
  const shelf = section.querySelector<HTMLElement>("[data-shelf-track]");
  if (!shelf) return;
  section.querySelectorAll<HTMLButtonElement>("[data-shelf-scroll]").forEach(button => {
    button.hidden = false;
    button.addEventListener("click", () => {
      const card = shelf.firstElementChild;
      if (!card) return;
      const gap = Number.parseFloat(getComputedStyle(shelf).columnGap) || 0;
      const direction = getComputedStyle(shelf).direction === "rtl" ? -1 : 1;
      const step = card.getBoundingClientRect().width + gap;
      shelf.scrollBy({left: Number(button.dataset.shelfScroll) * step * direction, behavior: reducedMotion.matches ? "instant" : "smooth"});
    });
  });
}

export function initEditorial() {
  const observer = new IntersectionObserver(entries => entries.forEach(({target, isIntersecting}) => {
    if (isIntersecting) { target.setAttribute("data-revealed", ""); observer.unobserve(target); }
  }), {threshold: 0.12});
  function setup() {
    document.querySelectorAll<HTMLElement>("[data-carousel],[data-reveal],[data-piece-shelf]").forEach(section => {
      if (mounted.has(section)) return;
      mounted.add(section);
      if (section.hasAttribute("data-carousel")) mountCarousel(section);
      if (section.hasAttribute("data-piece-shelf")) mountShelf(section);
      if (section.hasAttribute("data-reveal") && !reducedMotion.matches) observer.observe(section);
    });
  }
  setup();
  document.addEventListener("shopify:section:load", setup);
}
