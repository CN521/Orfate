import {t} from "../language";
import {request, StorefrontError} from "../api";
import {openPhoto} from "./photo-viewer";
import {formatCard, normalizeCard, normalizedPiece, validCard} from "./verify-code";

const piecePattern = /^[A-Z][A-Z0-9]{0,15}(?:-[0-9]{1,19})?-[0-9]{1,15}$/;
const photoPath = "/apps/orfate/v1/verify/photo";

type Result = {
  title:string; product_image:string | null; piece_photo:string | null;
  status:"already_held" | "claimable";
};

function allowImage(value: string | null, privatePhoto: boolean) {
  if (!value) return null;
  try {
    const url = new URL(value,location.origin);
    if (url.username || url.password || url.hash) return null;
    if (privatePhoto) {
      const keys = [...url.searchParams.keys()];
      return url.origin === location.origin && url.pathname === photoPath
        && keys.length === 1 && keys[0] === "ticket"
        && /^[A-Za-z0-9_-]{80}$/.test(url.searchParams.get("ticket") ?? "") ? url.href : null;
    }
    return (url.protocol === "https:" && url.host === "cdn.shopify.com")
      || (url.origin === location.origin && url.pathname.startsWith("/preview/")) ? url.href : null;
  } catch {return null;}
}

export function initVerification(root: HTMLElement, qrCode: string | undefined) {
  const form = root.querySelector<HTMLFormElement>("[data-verify-form]")!;
  const piece = form.querySelector<HTMLInputElement>("[name=piece_no]")!;
  const segments = [...form.querySelectorAll<HTMLInputElement>("[data-card-segment]")];
  const submit = form.querySelector<HTMLButtonElement>("[type=submit]")!;
  const status = root.querySelector<HTMLElement>("[data-verify-status]")!;
  const result = root.querySelector<HTMLElement>("[data-verify-result]")!;
  const title = result.querySelector<HTMLElement>("[data-verify-title]")!;
  const ownership = result.querySelector<HTMLElement>("[data-verify-ownership]")!;
  const claim = result.querySelector<HTMLButtonElement>("[data-verify-claim]");
  const holdings = result.querySelector<HTMLAnchorElement>("[data-verify-holdings]");
  const images = [result.querySelector<HTMLElement>("[data-verify-product-image]")!,
    result.querySelector<HTMLElement>("[data-verify-piece-photo]")!];
  let active: AbortController | undefined;
  let checking = false;
  let verifiedCodes: {piece_no:string;random_code:string} | undefined;

  function clearResult() {
    result.hidden = true;
    title.textContent = "";
    ownership.textContent = "";
    verifiedCodes = undefined;
    if (claim) claim.hidden = false;
    if (holdings) holdings.hidden = true;
    for (const figure of images) {
      figure.querySelector("button")?.remove();
      figure.hidden = true;
    }
  }

  function showImage(figure: HTMLElement, value: string | null, alt: string, privatePhoto: boolean) {
    const src = allowImage(value,privatePhoto);
    if (!src) return;
    const image = document.createElement("img");
    image.width = 480;
    image.height = 600;
    image.loading = "lazy";
    image.referrerPolicy = "no-referrer";
    image.alt = alt;
    image.onerror = () => {figure.hidden = true;};
    image.src = src;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "product-photo-open";
    button.setAttribute("aria-label", t("Enlarge {0}", alt.toLowerCase()));
    button.onclick = () => openPhoto(image);
    button.append(image);
    figure.prepend(button);
    figure.hidden = false;
  }

  function show(response: Result) {
    title.textContent = response.title;
    ownership.textContent = response.status === "already_held" ? t("This piece has a registered owner.") : t("This piece is eligible to claim.");
    if (claim) claim.textContent = response.status === "already_held" ? t("Request to claim") : t("Claim this piece");
    showImage(images[0]!,response.product_image,t("Product photo of {0}", response.title),false);
    showImage(images[1]!,response.piece_photo,t("Photograph of this individual {0}", response.title),true);
    result.hidden = false;
    title.focus();
  }

  function reset() {
    if (checking) {
      active?.abort();
      checking = false;
      submit.disabled = false;
    }
    status.textContent = "";
    piece.removeAttribute("aria-invalid");
    segments.forEach(segment => segment.removeAttribute("aria-invalid"));
    clearResult();
  }

  piece.addEventListener("input",reset);
  const codeValue = () => formatCard(segments.map(segment => segment.value).join(""));
  function fillSegments(value: string, start = 0) {
    const code = normalizeCard(value);
    segments.slice(start).forEach((segment, position) => {
      segment.value = code.slice(position * 4, position * 4 + 4);
    });
    return Math.min(start + Math.floor(code.length / 4), segments.length - 1);
  }

  segments.forEach((segment, index) => {
    function distribute(code: string) {
      const start = code.length === 12 ? 0 : index;
      if (code.length > (segments.length - start) * 4) {
        segment.value = "";
        status.textContent = t("Check the 12-character code on the card.");
        return;
      }
      segments[fillSegments(code, start)]?.focus();
    }
    segment.addEventListener("input", () => {
      reset();
      const code = normalizeCard(segment.value);
      if (code.length > 4) distribute(code);
      else {
        segment.value = code;
        if (code.length === 4) segments[index + 1]?.focus();
      }
    });
    segment.addEventListener("paste", event => {
      const pasted = normalizeCard(event.clipboardData?.getData("text") ?? "");
      if (pasted.length <= 4) return;
      event.preventDefault();
      reset();
      distribute(pasted);
    });
    segment.addEventListener("keydown", event => {
      if (event.key !== "Backspace" || segment.value || index === 0) return;
      event.preventDefault();
      const previous = segments[index - 1]!;
      previous.value = previous.value.slice(0, -1);
      previous.focus();
      reset();
    });
  });

  if (qrCode) {
    if (validCard(qrCode)) fillSegments(qrCode);
    if (validCard(codeValue())) status.textContent = t("Card code added. Enter the number engraved on the piece.");
    else status.textContent = t("Check the card code or scan the QR code again.");
  }

  form.addEventListener("submit",async event => {
    event.preventDefault();
    if (checking) return;
    reset();
    const number = normalizedPiece(piece.value);
    if (!piecePattern.test(number)) {
      piece.setAttribute("aria-invalid","true");
      status.textContent = t("Check the number engraved on the piece.");
      piece.focus();
      return;
    }
    const code = codeValue();
    if (!validCard(code)) {
      const firstInvalid = segments.find(segment => segment.value.length !== 4) ?? segments[0]!;
      firstInvalid.setAttribute("aria-invalid","true");
      status.textContent = t("Check the 12-character code on the card.");
      firstInvalid.focus();
      return;
    }
    piece.value = number;
    const controller = new AbortController();
    active = controller;
    checking = true;
    submit.disabled = true;
    status.textContent = t("Checking the piece…");
    const submitted = {piece_no:number,random_code:code};
    try {
      const verified = await request<Result>("/verify", {
        method:"POST",body:submitted,
        signal:controller.signal,redirectOnLogin:false,
      });
      if (controller.signal.aborted) return;
      status.textContent = t("Piece verified.");
      if (claim) verifiedCodes = submitted;
      fillSegments("");
      show(verified);
    } catch (error) {
      if (!controller.signal.aborted) {
        status.textContent = error instanceof StorefrontError ? error.message : t("Verification is temporarily unavailable.");
      }
    } finally {
      if (active === controller) {
        checking = false;
        submit.disabled = false;
      }
    }
  });
  if (claim) claim.onclick = async () => {
    const current = verifiedCodes;
    if (!current) return;
    claim.disabled = true;
    try {
      await request("/holdings/claim",{method:"POST",body:current});
      if (verifiedCodes !== current) return;
      verifiedCodes = undefined;
      ownership.textContent = t("This piece is in My pieces.");
      claim.hidden = true;
      if (holdings) holdings.hidden = false;
      status.textContent = t("Piece claimed.");
      holdings?.focus();
    } catch (error) {
      if (verifiedCodes === current) status.textContent = error instanceof StorefrontError ? error.message : t("Claiming is temporarily unavailable.");
    } finally {claim.disabled = false;}
  };
  submit.disabled = false;
}
