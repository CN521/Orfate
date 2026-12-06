import {pageLocale, t} from "../language";
import { request } from "../api";

type TextChunk = {
  text: string;
  status: "writing" | "ready" | "fallback";
  next_after: number;
  generation: number;
  reset: boolean;
};

const offlineCopy = t("Draft copy · Take time to notice the patterns in your reading and which elements you want to explore further.");

function delay(ms: number, signal: AbortSignal) {
  return new Promise<void>(resolve => {
    if (signal.aborted) { resolve(); return; }
    const finish = () => {
      window.clearTimeout(timer);
      signal.removeEventListener("abort", finish);
      resolve();
    };
    const timer = window.setTimeout(finish, ms);
    signal.addEventListener("abort", finish, {once:true});
  });
}

export async function pollInterpretation(host: HTMLElement, id: string, guestCode: string | undefined, signal: AbortSignal) {
  let after = 0;
  let generation: number | undefined;
  let retries = 0;
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const chinese = /^zh(?:-|$)/i.test(pageLocale());
  while (!signal.aborted) {
    try {
      const query = new URLSearchParams({after:String(after)});
      if (generation !== undefined) query.set("generation", String(generation));
      if (chinese) query.set("lang", "zh");
      const result = await request<TextChunk>(`/readings/${id}/text?${query}`, {guestCode, signal, redirectOnLogin:false});
      if (signal.aborted) return;
      if (typeof result.text !== "string" || !["writing","ready","fallback"].includes(result.status)) throw new Error("Invalid reading text response");
      retries = 0;
      host.classList.toggle("reading-writing", result.status === "writing");
      if (result.reset || (after === 0 && result.text)) host.textContent = "";
      if (result.status !== "writing" || reduceMotion) {
        host.append(document.createTextNode(result.text));
      } else {
        const characters = Array.from(result.text);
        for (let index = 0; index < characters.length; index += 8) {
          if (signal.aborted) return;
          host.append(document.createTextNode(characters.slice(index, index + 8).join("")));
          await delay(20, signal);
        }
      }
      if (result.status !== "writing") return;
      after = result.next_after;
      generation = result.generation;
    } catch {
      if (signal.aborted) return;
      if (++retries >= 3) {
        host.classList.remove("reading-writing");
        host.textContent = offlineCopy;
        return;
      }
    }
    await delay(1000, signal);
  }
}
