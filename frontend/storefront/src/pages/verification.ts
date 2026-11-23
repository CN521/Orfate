import {request, StorefrontError} from "../api";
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
  const code = form.querySelector<HTMLInputElement>("[name=random_code]")!;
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
      figure.querySelector("img")?.remove();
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
    figure.prepend(image);
    figure.hidden = false;
  }

  function show(response: Result) {
    title.textContent = response.title;
    ownership.textContent = response.status === "already_held" ? "This piece has a registered owner." : "This piece is eligible to claim.";
    if (claim) claim.textContent = response.status === "already_held" ? "Request to claim" : "Claim this piece";
    showImage(images[0]!,response.product_image,`Product photo of ${response.title}`,false);
    showImage(images[1]!,response.piece_photo,`Photograph of this individual ${response.title}`,true);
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
    code.removeAttribute("aria-invalid");
    clearResult();
  }

  piece.addEventListener("input",reset);
  code.addEventListener("input",() => {
    reset();
    const offset = normalizeCard(code.value.slice(0,code.selectionStart ?? code.value.length)).length;
    code.value = formatCard(code.value);
    let point = 0;
    let consumed = 0;
    while (point < code.value.length && consumed < offset) {
      if (code.value[point] !== "-") consumed++;
      point++;
    }
    code.setSelectionRange(point,point);
  });

  if (qrCode) {
    code.value = formatCard(qrCode.slice(0,80));
    if (validCard(code.value)) status.textContent = "Card code added. Enter the number engraved on the piece.";
    else status.textContent = "Check the card code or scan the QR code again.";
  }

  form.addEventListener("submit",async event => {
    event.preventDefault();
    if (checking) return;
    reset();
    const number = normalizedPiece(piece.value);
    if (!piecePattern.test(number)) {
      piece.setAttribute("aria-invalid","true");
      status.textContent = "Check the number engraved on the piece.";
      piece.focus();
      return;
    }
    if (!validCard(code.value)) {
      code.setAttribute("aria-invalid","true");
      status.textContent = "Check the 12-character code on the card.";
      code.focus();
      return;
    }
    piece.value = number;
    const controller = new AbortController();
    active = controller;
    checking = true;
    submit.disabled = true;
    status.textContent = "Checking the piece…";
    const submitted = {piece_no:number,random_code:formatCard(code.value)};
    try {
      const verified = await request<Result>("/verify", {
        method:"POST",body:submitted,
        signal:controller.signal,redirectOnLogin:false,
      });
      if (controller.signal.aborted) return;
      status.textContent = "Piece verified.";
      if (claim) verifiedCodes = submitted;
      code.value = "";
      show(verified);
    } catch (error) {
      if (!controller.signal.aborted) {
        status.textContent = error instanceof StorefrontError ? error.message : "Verification is temporarily unavailable.";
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
      ownership.textContent = "This piece is in My pieces.";
      claim.hidden = true;
      if (holdings) holdings.hidden = false;
      status.textContent = "Piece claimed.";
      holdings?.focus();
    } catch (error) {
      if (verifiedCodes === current) status.textContent = error instanceof StorefrontError ? error.message : "Claiming is temporarily unavailable.";
    } finally {claim.disabled = false;}
  };
  submit.disabled = false;
}
