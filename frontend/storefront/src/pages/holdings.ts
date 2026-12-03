import {storePath, t} from "../language";
import {request} from "../api";
import {money} from "./catalog-context";
import {add, button, link, localDate, message} from "./home-controls";

export type Held = {
  id:number; title:string; piece_no:string; photo_id:number | null; source:string;
  giver_note:string | null; giver_profile:string | null; claim_notice:boolean;
};
export type Gift = {
  id:number; title:string; recipient:string | null; profile_id:string | null; order_no:string;
  paid_minor:number | null; unit_price_minor:number | null; currency:string; delivered_at:string | null;
};
export type HoldingsHome = {items:Held[]; gifts:Gift[]};
type Shared = {id:string; name:string};

export function holdingPhoto(root:HTMLElement, item:Held) {
  if (item.photo_id === null) return;
  const img = add(root,"img");
  img.className = "holding-photo";
  img.alt = t("Photograph of {0}", item.title);
  img.loading = "lazy";
  img.src = `/apps/orfate/v1/holdings/${item.id}/photos/${item.photo_id}`;
}

function mutation(
  parent:HTMLElement, label:string, caution:string, status:HTMLElement, onConfirm:()=>Promise<void>,
) {
  const controls = add(parent,"details",undefined,"home-card");
  add(controls,"summary",label);
  add(controls,"p",caution);
  const confirm = button(controls,label,async () => {
    confirm.disabled = true;
    status.textContent = "";
    try {await onConfirm();}
    catch (error) {status.textContent = message(error);}
    finally {confirm.disabled = false;}
  });
}

function giver(root:HTMLElement, item:Held, shared:Shared[], status:HTMLElement) {
  const details = add(root,"details");
  add(details,"summary",t("Edit giver note"));
  const form = add(details,"form",undefined,"checkout-form");
  const noteLabel = add(form,"label",t("Giver note"));
  const input = add(noteLabel,"input");
  input.name = "giver_note";
  input.maxLength = 120;
  input.value = item.giver_note ?? "";
  const caption = add(root,"p",item.giver_note ?? "");
  let select:HTMLSelectElement | undefined;
  if (shared.length) {
    const label = add(form,"label",t("Shared profile"));
    select = add(label,"select");
    select.add(new Option(t("None"),""));
    for (const profile of shared) select.add(new Option(profile.name,profile.id));
    select.value = item.giver_profile ?? "";
  }
  const save = add(form,"button",t("Save note"),"btn btn-outline");
  save.type = "submit";
  form.onsubmit = async event => {
    event.preventDefault();
    save.disabled = true;
    try {
      const note = input.value.trim();
      await request(`/holdings/${item.id}`,{
        method:"PATCH",body:{giver_note:note || null,giver_profile:select ? select.value || null : item.giver_profile},
      });
      caption.textContent = note;
      status.textContent = t("Note saved.");
      details.open = false;
      details.querySelector("summary")?.focus();
    } catch (error) {status.textContent = message(error);}
    finally {save.disabled = false;}
  };
}

export async function initHoldings() {
  const root = document.querySelector<HTMLElement>("[data-holdings-page]");
  if (!root) return;
  const status = root.querySelector<HTMLElement>("[data-holdings-status]")!;
  const list = root.querySelector<HTMLElement>("[data-holdings-items]")!;
  const search = new URLSearchParams(location.search);
  const gifts = search.get("view") === "gifts";
  const page = Math.max(1,Number.parseInt(search.get("page") ?? "",10) || 1);
  const api = gifts ? "/holdings/gifts" : "/holdings";
  const target = (number:number) => gifts ? `?view=gifts&page=${number}` : `?page=${number}`;
  root.querySelector<HTMLElement>("[data-holdings-title]")!.textContent = gifts ? t("Bought for others") : t("My pieces");

  async function load() {
    try {
      const result = await request<{items:(Held|Gift)[];next_page:number | null;givers?:Shared[]}>(`${api}?page=${page}`);
      list.replaceChildren();
      if (!result.items.length) add(list,"p",gifts ? t("No delivered gifts to show yet.") : t("You don’t have any registered pieces yet."));
      for (const item of result.items) {
        const card = add(list,"article",undefined,"home-card");
        add(card,"h2",item.title,"t-h3");
        if ("source" in item) {
          holdingPhoto(card,item);
          add(card,"p",item.piece_no);
          add(card,"p",item.source === "gift" ? t("Gift") : item.source === "purchase" ? t("Purchase") : t("Claimed with a card"));
          if (item.claim_notice) add(card,"p",t("Someone else requested to claim this piece. You can release it here."));
          mutation(card,t("Release piece"),t("Anyone with this piece and its card can claim it after release."),status,async () => {
            await request(`/holdings/${item.id}`,{method:"DELETE"});
            await load();
            status.textContent = t("Piece released.");
          });
          if (item.source !== "purchase") giver(card,item,result.givers ?? [],status);
        } else {
          const amount = item.paid_minor ?? item.unit_price_minor;
          if (item.recipient) add(card,"p",t("For {0}", item.recipient));
          if (item.delivered_at) add(card,"p",t("Delivered {0}", localDate(item.delivered_at)));
          if (amount !== null) add(card,"p",money(amount,item.currency));
          link(card,t("View order"),storePath(`/pages/orders?order=${encodeURIComponent(item.order_no)}`));
          mutation(card,t("Hide record"),t("This removes the gift from your list."),status,async () => {
            await request(`/holdings/gifts/${item.id}`,{method:"DELETE"});
            await load();
            status.textContent = t("Gift record hidden.");
          });
        }
      }
      const pages = add(list,"nav",undefined,"home-actions");
      pages.setAttribute("aria-label",t("Piece pages"));
      if (page > 1) link(pages,t("Previous page"),target(page - 1));
      if (result.next_page) link(pages,t("Next page"),target(result.next_page));
      if (!pages.childElementCount) pages.remove();
      status.textContent = "";
    } catch (error) {status.textContent = message(error);}
  }
  await load();
}
