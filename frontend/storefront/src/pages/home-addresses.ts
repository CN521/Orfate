import {t} from "../language";
import {request} from "../api";
import {add, busy, button, formValues, message} from "./home-controls";
import type {Confirm, Mutate} from "./home-controls";

type AddressFields = {
  label:string; recipient:string; line1:string; line2:string | null; city:string;
  state:string | null; postal_code:string; country:string; phone:string | null;
};
type Address = AddressFields & {id:string; is_default:boolean};

const fields = ["label","recipient","line1","line2","city","state","postal_code","country","phone"] as const;

export function addresses(dialog: HTMLDialogElement, mutate: Mutate, confirm: Confirm) {
  const form = dialog.querySelector<HTMLFormElement>("[data-address-form]")!;
  const list = dialog.querySelector<HTMLElement>("[data-address-list]")!;
  const count = dialog.querySelector<HTMLElement>("[data-address-limit]")!;
  const status = dialog.querySelector<HTMLElement>("[data-dialog-status]")!;
  const create = dialog.querySelector<HTMLButtonElement>("[data-add-address]")!;
  const submit = form.querySelector<HTMLButtonElement>("[type=submit]")!;
  let base = "";
  let selected: string | null = null;
  let controller: AbortController | undefined;
  let canAdd = false;

  function closeForm() {
    form.hidden = true;
    form.reset();
    selected = null;
    create.hidden = !canAdd;
  }

  function edit(address?: Address) {
    selected = address?.id ?? null;
    status.textContent = "";
    for (const name of fields) (form.elements.namedItem(name) as HTMLInputElement).value = address?.[name] ?? (name === "country" ? "US" : "");
    form.hidden = false;
    create.hidden = true;
    (form.elements.namedItem("label") as HTMLInputElement).focus();
  }

  async function load() {
    controller?.abort();
    const next = new AbortController();
    controller = next;
    const {addresses:items, limit} = await request<{addresses:Address[]; limit:number}>(base, {signal:next.signal});
    if (next.signal.aborted) return;
    list.replaceChildren();
    canAdd = items.length < limit;
    closeForm();
    count.textContent = `${items.length} of ${limit} addresses`;
    for (const address of items) {
      const card = add(list, "article", "", "home-card");
      add(card, "h3", address.is_default ? `${address.label} · Default` : address.label);
      add(card, "p", address.recipient);
      add(card, "p", [address.line1,address.line2,address.city,address.state,address.postal_code,address.country].filter(Boolean).join(", "));
      if (address.phone) add(card, "p", address.phone);
      const actions = add(card, "div", "", "home-actions");
      button(actions, t("Edit address"), () => edit(address));
      if (!address.is_default) {
        const makeDefault = button(actions, t("Make default"), () => void busy(makeDefault,status,async () => {
          await mutate("PUT", `${base}/${address.id}/default`);
          await load();
        }));
      }
      const remove = button(actions, t("Remove address"), () => void busy(remove,status,async () => {
        if (!await confirm(t("Remove the address “{0}”?", address.label))) return;
        await mutate("DELETE", `${base}/${address.id}`);
        await load();
      }));
    }
    if (!items.length) add(list, "p", t("No saved addresses."));
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const values = formValues(form);
    const data = Object.fromEntries(fields.map(name => [name, String(values[name] ?? "").trim() || null]));
    if (data.country) data.country = data.country.toUpperCase();
    void busy(submit,status,async () => {
      await mutate(selected ? "PATCH" : "POST", selected ? `${base}/${selected}` : base, data);
      await load();
      status.textContent = t("Address saved.");
    });
  });
  create.onclick = () => edit();
  form.querySelector<HTMLButtonElement>("[data-cancel-address]")!.onclick = closeForm;
  dialog.addEventListener("close", () => {
    controller?.abort();
    canAdd = false;
    closeForm();
    list.replaceChildren();
    status.textContent = "";
  });
  return (profileId: string) => {
    base = `/profiles/${encodeURIComponent(profileId)}/addresses`;
    count.textContent = "";
    status.textContent = t("Loading addresses…");
    dialog.showModal();
    void load().then(() => {status.textContent = "";}).catch(error => {
      if (dialog.open) status.textContent = message(error);
    });
  };
}
