import {storePath, t} from "../language";
import {request, StorefrontError} from "../api";
import {setDisplayPreferences, setThemeElement} from "../appearance";
import type {DisplayPreferences} from "../appearance";
import {label, remember} from "./catalog-context";
import {addresses} from "./home-addresses";
import {holdingPhoto,type HoldingsHome} from "./holdings";
import {add, busy, button, confirmation, formValues, link, localDate, message, mutations} from "./home-controls";

type Profile = {
  id:string; self:boolean; name:string; remark:string | null; subject_name:string | null;
  relation_tag:string | null; group_id:string | null; birthday:string | null;
  reading_id:string | null; tiers:Record<string,string>; current_until:string | null;
  recalc_remaining:number; reminder_birthday:boolean; reminder_change:boolean;
  chart?:{pillars?:string[];pillar_alternatives?:string[][]}; lifetime?:Record<string,number> | null; current?:Record<string,number> | null;
};
type Group = {id:string; name:string; sort_order:number};
type Directory = {profiles:Profile[]; groups:Group[]; recycle_bin:{id:string;name:string;restore_until:string}[]; limit:number};
const topics = ["element_changes","new_pieces","promotions"] as const;
const channels = ["email","sms"] as const;
type Preferences = DisplayPreferences & {grouped:boolean; notifications:Record<typeof topics[number], Record<typeof channels[number],boolean>>};
const tierNames: Record<string,string> = {
  yong:t("Main support"), xi:t("Helpful"), xian:t("Neutral"), ji:t("Use sparingly"), chou:t("Least supportive"), uncertain:t("Uncertain"),
};

function profileUrl(profile: Profile) {return `/profiles/${encodeURIComponent(profile.id)}`;}

function questionUrl(path: string, key: string, value: string) {
  const url = new URL(path, location.origin);
  url.searchParams.set(key,value);
  return url.href;
}

const ELEMENT_COLORS: Record<string, string> = {
  wood: "var(--color-wood)",
  fire: "var(--color-fire)",
  earth: "var(--color-earth)",
  metal: "var(--color-metal)",
  water: "var(--color-water)",
};

function elementSummary(parent: HTMLElement, title: string, elements: Record<string,number> | null | undefined) {
  if (!elements) return;
  add(parent,"h4",title);
  const bars = add(parent,"ul","","home-elements");
  for (const [element, amount] of Object.entries(elements)) {
    const row = add(bars,"li");
    row.style.setProperty("--home-el-color", ELEMENT_COLORS[element] ?? "var(--color-text-primary)");
    const caption = `${label(element)} ${amount}%`;
    add(row,"span",caption,"home-el-name");
    const track = add(row,"span","","home-el-track");
    track.setAttribute("role","img");
    track.setAttribute("aria-label",caption);
    const fill = add(track,"span","","home-el-fill");
    fill.style.width = `${Math.max(0, Math.min(100, Number(amount) || 0))}%`;
  }
}

export async function initHome() {
  const section = document.querySelector<HTMLElement>("[data-my-home]");
  if (!section) return;
  const root = section;
  const node = <T extends HTMLElement>(selector: string) => root.querySelector<T>(selector)!;
  const status = node<HTMLElement>("[data-home-status]");
  const retry = node<HTMLButtonElement>("[data-home-retry]");
  const area = node<HTMLElement>("[data-home-profiles]");
  const recycle = node<HTMLDetailsElement>("[data-home-recycle]");
  const trash = node<HTMLElement>("[data-home-trash]");
  const tabs = [...root.querySelectorAll<HTMLButtonElement>("[data-tab]")];
  const panels = [...root.querySelectorAll<HTMLElement>("[data-home-panel]")];
  const groupEditor = node<HTMLDialogElement>("[data-groups-editor]");
  const groupStatus = groupEditor.querySelector<HTMLElement>("[data-dialog-status]")!;
  const editDialog = node<HTMLDialogElement>("[data-profile-editor]");
  const editStatus = editDialog.querySelector<HTMLElement>("[data-dialog-status]")!;
  const editForm = node<HTMLFormElement>("[data-edit-profile]");
  const displayForm = node<HTMLFormElement>("[data-display-form]");
  const notificationForm = node<HTMLFormElement>("[data-notification-form]");
  const groupList = node<HTMLElement>("[data-group-list]");
  const grouped = node<HTMLInputElement>("[data-grouped]");
  const readingPath = root.dataset.reading || storePath("/pages/reading");
  const catalogPath = root.dataset.catalogUrl || storePath("/collections/all");
  const mutate = mutations();
  const confirm = confirmation(node<HTMLDialogElement>("[data-home-confirm]"));
  const openAddresses = addresses(node<HTMLDialogElement>("[data-address-editor]"), mutate, confirm);
  const folded = new Set<string>();
  let directory: Directory;
  let preferences: Preferences;
  let selected: Profile | undefined;
  const holdingsPath = root.dataset.holdingsHref;
  let records:HoldingsHome | undefined;

  function renderRecords(card:HTMLElement, self:boolean, id?:string) {
    const section = add(card,"section","","home-records");
    add(section,"h4",self ? t("Pieces I own") : t("Pieces bought for them"));
    const items = self ? records?.items ?? [] : records?.gifts.filter(item => item.profile_id === id) ?? [];
    if (items.length) {
      const list = add(section,"ul",undefined,"holding-preview");
      for (const item of items) {
        const row = add(list,"li");
        if ("source" in item) holdingPhoto(row,item);
        add(row,"span",item.title);
      }
    } else add(section,"p",holdingsPath && !records ? t("Piece records are temporarily unavailable.") : t("No pieces to show yet."),"home-quiet");
    if (self && records?.items.some(item => item.claim_notice)) {
      add(section,"p",t("Someone requested to claim one of your pieces."));
    }
    if (holdingsPath) link(section,t("View all"),holdingsPath + (self ? "" : "?view=gifts"));
  }

  function switchTab(tab: string) {
    for (const button of tabs) button.setAttribute("aria-pressed",String(button.dataset.tab === tab));
    for (const panel of panels) panel.hidden = panel.dataset.homePanel !== tab;
    status.textContent = "";
  }
  for (const tab of tabs) tab.onclick = () => switchTab(tab.dataset.tab ?? "profiles");
  root.querySelectorAll<HTMLButtonElement>("[data-close-home-dialog]").forEach(close => {
    close.onclick = () => close.closest("dialog")?.close();
  });

  function edit(profile: Profile) {
    selected = profile;
    editStatus.textContent = "";
    const remark = editForm.elements.namedItem("remark") as HTMLInputElement;
    const relation = editForm.elements.namedItem("relation_tag") as HTMLInputElement;
    const group = editForm.elements.namedItem("group_id") as HTMLSelectElement;
    remark.value = profile.remark ?? "";
    relation.value = profile.relation_tag ?? "";
    group.replaceChildren(new Option(t("Ungrouped"),""), ...directory.groups.map(item => new Option(item.name,item.id)));
    group.value = profile.group_id ?? "";
    editDialog.showModal();
  }

  function renderProfile(parent: HTMLElement, profile: Profile) {
    const card = add(parent,"article","","home-card home-profile");
    const name = add(card,"h3",profile.name,"t-h3");
    name.dataset.profileHeading = profile.id;
    name.tabIndex = -1;
    if (!profile.self && profile.subject_name && profile.subject_name !== profile.name) {
      add(card,"p",profile.subject_name,"home-quiet");
    }
    if (profile.relation_tag) add(card,"p",profile.relation_tag,"home-quiet");
    if (profile.birthday) {
      const month = profile.birthday.slice(0,2);
      const day = profile.birthday.slice(2);
      add(card,"p",t("Birth date · ••••–{0}–{1}", month, day),"home-quiet");
    }
    const chart = profile.chart?.pillar_alternatives?.map(values => values.join(" / ")) ?? profile.chart?.pillars;
    if (profile.self && chart?.length) {
      add(card,"h4",t("Four pillars"));
      const pillars = add(card,"ul","","home-pillars");
      for (const pillar of chart) add(pillars,"li",pillar);
    }
    if (profile.self) {
      elementSummary(card,t("Lifetime support"),profile.lifetime);
      elementSummary(card,t("Current support"),profile.current);
    }
    if (Object.keys(profile.tiers).length) {
      const tiers = add(card,"ul","","home-tier-list");
      for (const [element,tier] of Object.entries(profile.tiers)) add(tiers,"li",`${label(element)} · ${tierNames[tier] ?? t("Uncertain")}`);
    }
    if (profile.current_until) add(card,"p",t("Current through {0}", localDate(profile.current_until)),"home-quiet");
    add(card,"p",t("Recalculations left this month: {0}", profile.recalc_remaining),"home-quiet");
    const actions = add(card,"div","","home-actions");
    if (profile.reading_id) {
      link(actions,t("View reading"),questionUrl(readingPath,"reading",profile.reading_id));
      link(actions,profile.self ? t("Pieces for me") : t("Shop for them"),catalogPath).onclick = () => remember({
        mode:profile.self ? "self" : "other", profile:profile.id, period:profile.current_until ? "current" : "lifetime",
      });
      if (profile.recalc_remaining) link(actions,t("Recalculate"),questionUrl(readingPath,"profile",profile.id));
    }
    button(actions,t("Shipping addresses"),() => openAddresses(profile.id));
    if (!profile.self) {
      button(actions,t("Edit profile"),() => edit(profile));
      const remove = button(actions,t("Delete profile"),() => void busy(remove,status,async () => {
        if (!await confirm(t("Move “{0}” to Recently deleted for 30 days?", profile.name))) return;
        await mutate("DELETE",profileUrl(profile));
        await loadDirectory();
        recycle.open = true;
        recycle.querySelector("summary")?.focus();
        status.textContent = t("Profile moved to Recently deleted.");
      }));
      const reminders = add(card,"fieldset","","home-reminders");
      add(reminders,"legend",t("Reminders"));
      for (const [key,text] of [
        ["reminder_birthday",t("Birthday reminder")],["reminder_change",t("Element change reminder")],
      ] as const) {
        const wrapper = add(reminders,"label");
        const checkbox = add(wrapper,"input");
        checkbox.type = "checkbox";
        checkbox.checked = profile[key];
        wrapper.append(document.createTextNode(" " + text));
        checkbox.onchange = () => void busy(checkbox,status,async () => {
          try {
            const updated = await mutate<Profile>("PATCH",profileUrl(profile),{[key]:checkbox.checked});
            profile[key] = updated[key];
            status.textContent = t("Reminder preference saved.");
          } catch (error) {
            checkbox.checked = profile[key];
            throw error;
          }
        });
      }
    }
    renderRecords(card,profile.self,profile.id);
  }

  function renderDirectory() {
    area.replaceChildren();
    trash.replaceChildren();
    const {profiles,groups,recycle_bin:removed,limit} = directory;
    const own = profiles.find(profile => profile.self);
    const peers = profiles.filter(profile => !profile.self);
    node<HTMLElement>("[data-profile-limit]").textContent = `${profiles.length} of ${limit} profiles`;
    node<HTMLElement>("[data-add-profile]").hidden = profiles.length >= limit;
    if (own) renderProfile(area,own);
    else {
      const intro = add(area,"section","","home-card");
      add(intro,"h3",t("My profile"),"t-h3");
      add(intro,"p",t("Create your reading to see your five-element profile here."));
      link(intro,t("Discover my elements"),readingPath,"btn");
      if (holdingsPath) renderRecords(intro,true);
    }
    const dominant = Object.entries(own?.tiers ?? {}).find(([,tier]) => tier === "yong")?.[0];
    setThemeElement(dominant);
    add(area,"h3",t("Family and friends"),"t-h3");
    if (!peers.length && !groups.length) add(area,"p",t("Saved profiles for family and friends will appear here."));
    if (preferences.grouped && groups.length) {
      for (const group of groups) {
        const members = peers.filter(profile => profile.group_id === group.id);
        const section = add(area,"details","","home-group");
        section.open = !folded.has(group.id);
        section.addEventListener("toggle", () => section.open ? folded.delete(group.id) : folded.add(group.id));
        add(section,"summary",`${group.name} (${members.length})`);
        const deck = add(section,"div","","home-profile-grid");
        for (const profile of members) renderProfile(deck,profile);
      }
    }
    const ungrouped = preferences.grouped ? peers.filter(profile => !profile.group_id) : peers;
    if (ungrouped.length) {
      if (preferences.grouped && groups.length) add(area,"h4",t("Ungrouped"));
      const list = add(area,"div","","home-profile-grid");
      for (const profile of ungrouped) renderProfile(list,profile);
    }
    recycle.hidden = !removed.length;
    for (const profile of removed) {
      const row = add(trash,"div","","home-heading");
      const details = add(row,"div");
      add(details,"strong",profile.name);
      add(details,"p",t("Restore by {0}", localDate(profile.restore_until)),"home-quiet");
      const restore = button(row,t("Restore profile"),() => void busy(restore,status,async () => {
        await mutate("POST",`/profiles/${profile.id}/restore`);
        await loadDirectory();
        root.querySelector<HTMLElement>(`[data-profile-heading="${CSS.escape(profile.id)}"]`)?.focus();
        status.textContent = t("Profile restored.");
      }));
      restore.setAttribute("aria-label",t("Restore {0}", profile.name));
    }
  }

  async function loadDirectory() {
    directory = await request<Directory>("/profiles");
    renderDirectory();
    if (groupEditor.open) renderGroups();
  }

  function renderGroups() {
    grouped.checked = preferences.grouped;
    groupList.replaceChildren();
    for (const group of directory.groups) {
      const form = add(groupList,"form","","home-card home-stack");
      const nameLabel = add(form,"label",t("Group name"));
      const name = add(nameLabel,"input");
      name.name = "name";
      name.required = true;
      name.maxLength = 64;
      name.value = group.name;
      const positionLabel = add(form,"label",t("Position in the list"));
      const position = add(positionLabel,"input");
      position.type = "number";
      position.min = "1";
      position.step = "1";
      position.max = "2147483648";
      position.required = true;
      position.value = String(group.sort_order + 1);
      const actions = add(form,"div","","home-actions");
      const save = add(actions,"button",t("Save group"),"btn");
      save.type = "submit";
      const path = `/profiles/groups/${group.id}`;
      form.onsubmit = event => {
        event.preventDefault();
        void busy(save,groupStatus,async () => {
          await mutate("PATCH",path,{name:name.value.trim(),sort_order:Number(position.value) - 1});
          await loadDirectory();
          groupStatus.textContent = t("Group saved.");
        });
      };
      const remove = button(actions,t("Remove group"),() => void busy(remove,groupStatus,async () => {
        if (!await confirm(t("Remove “{0}”? Its profiles will move to Ungrouped.", group.name))) return;
        await mutate("DELETE",path);
        await loadDirectory();
        groupStatus.textContent = t("Group removed.");
      }));
    }
  }

  node<HTMLButtonElement>("[data-open-groups]").onclick = () => {
    groupStatus.textContent = "";
    renderGroups();
    groupEditor.showModal();
  };
  const newGroup = node<HTMLFormElement>("[data-new-group]");
  newGroup.onsubmit = event => {
    event.preventDefault();
    const name = String(formValues(newGroup).name ?? "").trim();
    const submit = newGroup.querySelector<HTMLButtonElement>("[type=submit]")!;
    void busy(submit,groupStatus,async () => {
      await mutate("POST","/profiles/groups",{name});
      newGroup.reset();
      await loadDirectory();
      groupStatus.textContent = t("Group added.");
    });
  };
  grouped.onchange = () => void busy(grouped,groupStatus,async () => {
    try {
      preferences = await mutate<Preferences>("PATCH","/preferences",{grouped:grouped.checked});
      renderDirectory();
      groupStatus.textContent = t("Grouping preference saved.");
    } catch (error) {
      grouped.checked = preferences.grouped;
      throw error;
    }
  });
  editForm.onsubmit = event => {
    event.preventDefault();
    const profile = selected;
    if (!profile) return;
    const fields = formValues(editForm);
    const data = {
      remark:String(fields.remark ?? "").trim() || null,
      relation_tag:String(fields.relation_tag ?? "").trim() || null,
      group_id:String(fields.group_id ?? "") || null,
    };
    const submit = editForm.querySelector<HTMLButtonElement>("[type=submit]")!;
    void busy(submit,editStatus,async () => {
      await mutate("PATCH",profileUrl(profile),data);
      await loadDirectory();
      editDialog.close();
      root.querySelector<HTMLElement>(`[data-profile-heading="${CSS.escape(profile.id)}"]`)?.focus();
      status.textContent = t("Profile saved.");
    });
  };

  function renderPreferences() {
    for (const topic of topics) for (const channel of channels) {
      const input = notificationForm.elements.namedItem(`${topic}.${channel}`) as HTMLInputElement;
      input.checked = preferences.notifications[topic][channel];
    }
    for (const key of ["appearance","palette","view"] as const) {
      (displayForm.elements.namedItem(key) as HTMLSelectElement).value = preferences[key];
    }
    setDisplayPreferences(preferences);
  }

  function connectPreferences(form: HTMLFormElement, patch: () => unknown) {
    form.onsubmit = event => {
      event.preventDefault();
      const submit = form.querySelector<HTMLButtonElement>("[type=submit]")!;
      void busy(submit,status,async () => {
        preferences = await mutate<Preferences>("PATCH","/preferences",patch());
        renderPreferences();
        status.textContent = t("Preferences saved.");
      });
    };
  }
  connectPreferences(displayForm,() => formValues(displayForm));
  connectPreferences(notificationForm,() => {
    const values = new FormData(notificationForm);
    return {notifications:Object.fromEntries(topics.map(topic => [topic,{
      email:values.has(`${topic}.email`), sms:values.has(`${topic}.sms`),
    }]))};
  });

  async function load() {
    const guestGate = root.querySelector<HTMLElement>("[data-home-guest]");
    const shell = root.querySelector<HTMLElement>("[data-home-shell]");
    retry.hidden = true;
    if (guestGate) guestGate.hidden = true;
    if (shell) shell.hidden = false;
    status.textContent = t("Loading your account…");
    try {
      const me = await request<{complete:boolean}>("/me", {redirectOnLogin:false});
      if (!me.complete) {
        const target = new URL(root.dataset.account || storePath("/pages/account-details"),location.origin);
        if (target.origin !== location.origin) throw new Error("Invalid account details page");
        target.searchParams.set("return_to",location.pathname);
        location.assign(target.href);
        return;
      }
      const [loaded,stored,history] = await Promise.all([
        request<Directory>("/profiles"),request<Preferences>("/preferences"),
        holdingsPath ? request<HoldingsHome>("/holdings/home",{redirectOnLogin:false}).catch(() => undefined) : undefined,
      ]);
      preferences = stored;
      directory = loaded;
      records = history;
      renderPreferences();
      renderDirectory();
      node<HTMLElement>("[data-home-nav]").hidden = false;
      switchTab("profiles");
    } catch (error) {
      const signed = document.body.hasAttribute("data-signed-shopify-customer");
      if (guestGate && shell && !signed && error instanceof StorefrontError && [401, 403, 404, 503].includes(error.status)) {
        shell.hidden = true;
        guestGate.hidden = false;
        return;
      }
      status.textContent = message(error);
      retry.hidden = false;
    }
  }
  retry.onclick = () => void load();
  await load();
}
