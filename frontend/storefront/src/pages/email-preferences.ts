import {t} from "../language";
import {request} from "../api";
import {message} from "./home-controls";

const topics = ["element_changes", "new_pieces", "promotions"] as const;
type Topic = typeof topics[number];
type Settings = {subscribed: boolean; emails: Record<Topic, boolean>};
const path = "/preferences/email-link";

export async function initEmailPreferences() {
  const form = document.querySelector<HTMLFormElement>("[data-email-preferences]");
  const status = document.querySelector<HTMLElement>("[data-email-preferences-status]");
  if (!form || !status) return;
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  if (location.hash) history.replaceState(null, "", location.pathname + location.search);
  if (!token || !/^[A-Za-z0-9_-]{80,512}$/.test(token)) {
    status.textContent = t("This email preference link is invalid or has expired.");
    return;
  }
  const fields = form.querySelector<HTMLFieldSetElement>("fieldset")!;
  const check = (topic: Topic) => form.elements.namedItem(topic) as HTMLInputElement;
  const stop = form.querySelector<HTMLButtonElement>("[data-disable-email]")!;
  const show = (value: Settings) => {
    for (const topic of topics) check(topic).checked = value.emails[topic];
    fields.disabled = !value.subscribed;
    form.hidden = false;
    if (!value.subscribed) status.textContent = t("Marketing emails are off. Sign in to subscribe again.");
  };
  try {
    const value = await request<Settings>(path, {method:"POST", body:{token}, redirectOnLogin:false});
    status.textContent = "";
    show(value);
  } catch (error) {
    status.textContent = message(error);
    return;
  }
  async function save(disable: boolean) {
    if (fields.disabled) return;
    const emails = Object.fromEntries(topics.map(topic => [topic, !disable && check(topic).checked]));
    fields.disabled = true;
    status!.textContent = t("Saving your preferences…");
    try {
      const value = await request<Settings>(path, {
        method:"PATCH", body:{token, emails}, redirectOnLogin:false,
      });
      status!.textContent = t("Email preferences saved.");
      show(value);
    } catch (error) {
      status!.textContent = message(error);
      fields.disabled = false;
    }
  }
  form.onsubmit = event => {event.preventDefault(); void save(false);};
  stop.onclick = () => {void save(true);};
}
