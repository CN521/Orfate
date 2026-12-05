import {pageLocale, t} from "../language";
import {request} from "../api";
import {showToast} from "../toast";
import {batch, label, remember} from "./catalog-context";
import type {Card, Listing} from "./catalog-context";

const elements = ["wood", "fire", "earth", "metal", "water"] as const;
type ElementName = typeof elements[number];
type Vector = Record<ElementName, number>;
type Tier = "yong" | "xi" | "xian" | "ji" | "chou" | "uncertain";

export type ReadingResult = {
  reading_id: string;
  profile_id?: string;
  guest_code?: string;
  guest_expires_at?: string;
  recalc_remaining?: number;
  status?: "recalc_no_change";
  reading: {
    mode: string;
    no_recommendation: boolean;
    chart?: {pillars?: string[]; pillar_alternatives?: string[][]};
    chart_composition: {center: Vector | null; range?: Record<ElementName, [number, number]>};
    judgement: {tiers_display: Record<ElementName, Tier>};
    natal_demand: Vector | null;
    current_demand: {composition: Vector; valid_until: string} | null;
  };
};
const tiers: Record<Tier, string> = {
  yong:t("Main support"), xi:t("Helpful"), xian:t("Neutral"), ji:t("Use sparingly"),
  chou:t("Least supportive"), uncertain:t("Uncertain"),
};
const colors: Record<ElementName, string> = {
  wood:"#4A6741", fire:"#8B3A2A", earth:"#8B7355", metal:"#6B6D6E", water:"#424F5A",
};
const symbols: Record<string, [string, ElementName]> = {
  甲:["Jia","wood"], 乙:["Yi","wood"], 丙:["Bing","fire"], 丁:["Ding","fire"],
  戊:["Wu","earth"], 己:["Ji","earth"], 庚:["Geng","metal"], 辛:["Xin","metal"],
  壬:["Ren","water"], 癸:["Gui","water"], 子:["Zi","water"], 丑:["Chou","earth"],
  寅:["Yin","wood"], 卯:["Mao","wood"], 辰:["Chen","earth"], 巳:["Si","fire"],
  午:["Wu","fire"], 未:["Wei","earth"], 申:["Shen","metal"], 酉:["You","metal"],
  戌:["Xu","earth"], 亥:["Hai","water"],
};

const elementNotes: Record<ElementName, string> = {
  wood: t("Growth and new beginnings. Think of plants coming into leaf in spring, or taking the first step toward something new."),
  fire: t("Warmth and light. Think of summer sunshine, enthusiasm, or time spent together."),
  earth: t("Support and grounding. Think of the soil beneath your feet, or a familiar routine that helps you settle."),
  metal: t("Clarity and refinement. Think of the crisp air of autumn, or making room for what matters."),
  water: t("Stillness and reserves. Think of the quiet of winter, or taking time to rest and gather your strength."),
};

function append<K extends keyof HTMLElementTagNameMap>(parent: HTMLElement, tag: K, text?: string) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  parent.append(node);
  return node;
}

function bars(parent: HTMLElement, values: Vector, ranges?: Record<ElementName, [number, number]>, explain = false) {
  const list = append(parent, "ul");
  list.className = "reading-bars";
  for (const [rank, element] of [...elements].sort((first, second) => values[second] - values[first]).entries()) {
    const item = append(list, "li");
    const detail = explain ? append(item, "details") : null;
    const row = detail ? append(detail, "summary") : append(item, "div");
    row.className = "reading-bar";
    const name = append(row, "span", label(element));
    name.className = "reading-bar-name";
    const order = append(name, "span", `, rank ${rank + 1} of ${elements.length}`);
    order.className = "sr";
    const track = append(row, "span");
    track.className = "reading-bar-track";
    track.setAttribute("aria-hidden", "true");
    track.style.setProperty("--reading-element", colors[element]);
    const range = ranges?.[element];
    if (range && range[0] !== range[1]) {
      const lower = append(track, "span");
      lower.className = "reading-bar-center";
      lower.style.width = `${range[0]}%`;
    }
    const bar = append(track, "span");
    bar.className = range ? "reading-bar-range" : "reading-bar-center";
    bar.style.width = `${range ? range[1] - range[0] || values[element] : values[element]}%`;
    if (detail) {
      const note = append(detail, "p", elementNotes[element]);
      note.className = "reading-element-note";
    }
  }
}

export function renderReading(host: HTMLElement, result: ReadingResult, catalog: string, recalc: (id:string) => void, claim: (code:string) => void, birthSummary?: string) {
  host.replaceChildren();
  const data = result.reading;
  const active = elements.find(element => data.judgement.tiers_display[element] === "yong");
  const section = (title: string, first = false) => {
    const outer = append(host, "section");
    const inner = append(outer, "div");
    inner.className = "container-text";
    const heading = append(inner, first ? "h1" : "h2", title);
    heading.className = first ? "t-h1" : "t-h2";
    if (first) heading.tabIndex = -1;
    return inner;
  };
  const hero = section(active && !data.no_recommendation ? t("Your reading points to {0}", label(active)) : t("Your five-element reading"), true);
  if (active && !data.no_recommendation) hero.style.borderInlineStart = `4px solid ${colors[active]}`;
  if (birthSummary) append(hero, "p", birthSummary);
  if (data.mode === "robust") append(hero, "p", t("Your birth time covers a range. The reading shows what holds across that range."));
  if (result.status === "recalc_no_change") append(hero, "p", t("Your birth details are unchanged. No recalculation was used."));

  if (data.chart?.pillars) {
    const birth = section(t("The moment you were born"));
    const names = [t("Year"), t("Month"), t("Day"), t("Hour")];
    const pillars = append(birth, "ul");
    pillars.className = "pillars";
    data.chart.pillars.forEach((pillar, index) => {
      const alternatives = data.chart?.pillar_alternatives?.[index];
      const item = append(pillars, "li");
      append(item, "strong", names[index]);
      const values = alternatives && alternatives.length > 1 ? alternatives : [pillar];
      if (values.length > 1) append(item, "p", t("Possible values"));
      for (const value of values) {
        const line = append(item, "p");
        for (const glyph of value) {
          const symbol = symbols[glyph];
          const chinese = /^zh(?:-|$)/i.test(pageLocale());
          const mark = append(line, "span", symbol && !chinese ? `${glyph} ${symbol[0]}` : glyph);
          if (symbol) {
            mark.className = "reading-pillar-symbol";
            mark.style.setProperty("--reading-element", colors[symbol[1]]);
            mark.title = label(symbol[1]);
            mark.setAttribute("aria-label", `${chinese ? glyph : symbol[0]}, ${label(symbol[1])}`);
          }
        }
      }
      if (index === 2) append(item, "small", t("First symbol · self element"));
    });
  }
  const balance = section(t("Your element composition"));
  if (data.chart_composition.center) bars(balance, data.chart_composition.center, data.chart_composition.range, true);
  if (data.chart_composition.range) append(balance, "p", t("The bars show approximate ranges."));
  const center = data.chart_composition.center;
  const dominant = center ? elements.reduce((left, right) => center[left] >= center[right] ? left : right) : undefined;
  const bridge = section(t("From composition to support"));
  append(bridge, "p", !data.no_recommendation && active && active === dominant
    ? t("Your strongest element is also the main source of support in this reading.")
    : t("The element you have most of can differ from the element that supports you."));

  const lifetime = section(t("Lifetime support"));
  const current = section(t("Support for the current period"));
  if (data.no_recommendation) {
    const note = t("This birth-time range is too broad for a reliable recommendation.");
    append(lifetime, "p", note);
    append(current, "p", note);
  } else {
    if (data.natal_demand) bars(lifetime, data.natal_demand);
    const tierList = append(lifetime, "ul");
    tierList.className = "reading-tiers";
    for (const element of elements) {
      const tier = data.judgement.tiers_display[element] ?? "uncertain";
      const cell = append(tierList, "li");
      cell.dataset.tier = tier;
      cell.style.setProperty("--reading-element", colors[element]);
      const heading = append(cell, "strong", label(element));
      heading.className = "reading-tier-name";
      append(cell, "span", tiers[tier] ?? t("Uncertain"));
    }
    if (data.current_demand) {
      bars(current, data.current_demand.composition);
      const date = new Date(data.current_demand.valid_until);
      if (Number.isFinite(date.getTime())) append(current, "p", t("Valid through {0}", new Intl.DateTimeFormat(pageLocale(), {dateStyle:"long"}).format(date)));
    } else {
      append(current, "p", t("Add your sex recorded at birth to see how support changes over time."));
      if (result.profile_id) {
        const edit = append(current, "button", t("Update birth details"));
        edit.className = "text-link";
        edit.addEventListener("click", () => recalc(result.profile_id!));
      }
    }
  }
  const interpretation = append(section(t("Your interpretation")), "p", t("Preparing your interpretation…"));
  interpretation.className = "reading-interpretation";
  interpretation.setAttribute("aria-live", "polite");
  const products = section(t("Explore pieces"));
  const browse = append(products, "a", t("Browse all pieces"));
  browse.href = catalog;
  if (data.no_recommendation) append(products, "p", t("You can browse freely while your birth time is uncertain."));
  else if (result.profile_id) {
    const recommended = append(products, "p");
    const link = append(recommended, "a", t("See pieces in this reading"));
    link.href = catalog;
    link.addEventListener("click", () => remember({
      mode:"other", profile:result.profile_id, period:data.current_demand ? "current" : "lifetime",
    }));
  } else if (result.guest_code) {
    const button = append(products, "button", t("See pieces in this reading"));
    button.className = "btn btn-outline";
    const selection = append(products, "div");
    selection.setAttribute("aria-live", "polite");
    const code = result.guest_code;
    button.addEventListener("click", async () => {
      button.disabled = true;
      selection.textContent = t("Finding pieces…");
      try {
        const query = new URLSearchParams({mode:"self", reading_id:result.reading_id,
          period:data.current_demand ? "current" : "lifetime"});
        const listing = await request<Listing>(`/listing?${query}`, {guestCode:code, redirectOnLogin:false});
        const items = (listing.sections.recommended ?? []).slice(0, 6);
        const cards = await batch<{cards: Record<string, Card>}>("/products/cards", items.map(item => item.code));
        const entries = new Map(cards.flatMap(entry => Object.entries(entry.cards)));
        selection.textContent = "";
        if (!entries.size) {
          selection.textContent = t("No pieces are currently listed for this reading.");
          return;
        }
        const list = append(selection, "ul");
        const root = new URL(catalog, location.origin).pathname.split("/collections/")[0];
        for (const item of items) {
          const card = entries.get(item.code);
          if (!card) continue;
          const link = append(append(list, "li"), "a", card.title);
          link.href = `${root}/products/${encodeURIComponent(card.handle)}`;
        }
      } catch {
        selection.textContent = t("Recommendations are temporarily unavailable.");
      } finally {button.disabled = false;}
    });
  }

  const save = section(t("Save your reading"));
  if (result.guest_code) {
    append(save, "p", t("Keep the link and this guest code to reopen or claim your reading within 60 days."));
    const codeRow = append(save, "div");
    codeRow.className = "reading-code-row";
    append(codeRow, "code", result.guest_code).className = "reading-code";
    const copy = append(codeRow, "button", /^zh(?:-|$)/i.test(pageLocale()) ? "复制访客码" : "Copy code");
    copy.type = "button";
    copy.className = "btn btn-outline";
    copy.addEventListener("click", () => {
      void navigator.clipboard?.writeText(result.guest_code!).then(
        () => showToast(/^zh(?:-|$)/i.test(pageLocale()) ? "访客码已复制" : "Guest code copied"),
        () => showToast(result.guest_code!),
      );
    });
    const actions = append(save, "div");
    actions.className = "reading-actions";
    const share = append(actions, "a", t("Link to this reading"));
    share.className = "text-link";
    share.href = location.href;
    const button = append(actions, "button", t("Claim reading"));
    button.className = "btn btn-primary";
    button.addEventListener("click", () => claim(result.guest_code!));
  } else if (result.profile_id) {
    append(save, "p", t("Saved to your account."));
    const button = append(save, "button", t("Recalculate reading"));
    button.className = "text-link";
    button.addEventListener("click", () => recalc(result.profile_id!));
  } else {
    append(save, "p", t("Use your guest code on the reading form to claim this reading."));
  }
  append(section(t("Custom pieces")), "p", data.no_recommendation
    ? t("Custom design needs a reliable reading.")
    : t("Custom design will be available when the atelier opens."));
  host.hidden = false;
  host.querySelector("h1")?.focus();
  return interpretation;
}
