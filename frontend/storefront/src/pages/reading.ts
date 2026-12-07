import {pageLocale, storePath, t} from "../language";
import { loginReturnUrl, newRequestKey, request, StorefrontError } from "../api";
import {
  gregorianDaysInMonth,
  LUNAR_DAY_NAMES,
  LUNAR_MONTH_NAMES,
  lunarLeapDays,
  lunarLeapMonth,
  lunarMonthDays,
  lunarToGregorian,
} from "./lunar";
import { renderReading, type ReadingResult } from "./reading-result";
import { pollInterpretation } from "./reading-text";

type Place = {id:string; label:string; country:string; district_available:boolean};
type Birth = {
  year:number; month:number; day:number; time_precision:string; hour:number | null;
  minute:number | null; place_id:string; gender:string | null;
};
type Submission = {birth:Birth; subject:string; name?:string; relation?:string; authorized?:boolean; duplicate_action?:string; profile_id?:string; lang?:"en" | "zh"};
type Choice = {label:string; action:() => void};
const safeId = /^[a-zA-Z0-9_-]{1,80}$/;
const uuid = /^[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}$/;

function destination(value: string, fallback: string) {
  try {
    const url = new URL(value, location.origin);
    if (url.origin === location.origin && !url.username && !url.password) return url;
  } catch { /* The store home is the fallback for invalid URLs. */ }
  return new URL(fallback, location.origin);
}

function message(error: unknown) {
  return error instanceof StorefrontError ? error.message : t("Something went wrong. Please try again.");
}

function selectOptions(select: HTMLSelectElement, first: string, items: Place[]) {
  select.replaceChildren(new Option(first, ""), ...items.map(item => new Option(item.label, item.id)));
}

function localizedBirthDate(birth: Birth) {
  const iso = [birth.year, birth.month, birth.day]
    .map((part, i) => String(part).padStart(i ? 2 : 4, "0")).join("-");
  return new Intl.DateTimeFormat(pageLocale(), {dateStyle:"long", timeZone:"UTC"}).format(new Date(iso));
}

export function initReading() {
  const root = document.querySelector<HTMLElement>("[data-reading-workflow]");
  if (!root) return;
  const chinese = /^zh(?:-|$)/i.test(pageLocale());
  const node = <T extends HTMLElement>(name: string) => root.querySelector<T>(`[data-reading-${name}]`)!;
  const form = node<HTMLFormElement>("form");
  const lookup = node<HTMLFormElement>("lookup");
  const input = (name: string) => form.elements.namedItem(name) as HTMLInputElement;
  const select = (name: string) => form.elements.namedItem(name) as HTMLSelectElement;
  const intro = node("intro"), subjectStep = node("subject-step"), birthStep = node("birth-step");
  const feedback = node("feedback"), lookupFeedback = node("lookup-feedback");
  const overlay = root.querySelector<HTMLElement>("[data-reading-overlay]");
  const resultHost = node("result");
  const modal = node<HTMLDialogElement>("dialog");
  const submit = node<HTMLButtonElement>("submit");
  const tags = node<HTMLSelectElement>("tags");
  const progress = node("progress");
  const exitLink = node<HTMLAnchorElement>("exit");
  const country = select("country"), district = select("district");
  const query = root.querySelector<HTMLInputElement>("#ReadingQuery")!;
  const cityHidden = root.querySelector<HTMLInputElement>("[data-reading-city-value]")!;
  const cityList = root.querySelector<HTMLElement>("[data-reading-city-list]")!;
  const comboWrap = root.querySelector<HTMLElement>("[data-reading-combo]")!;

  const subjectInput = root.querySelector<HTMLInputElement>("[data-reading-subject-value]")!;
  const subjectButtons = [...root.querySelectorAll<HTMLButtonElement>("[data-subject-option]")];
  const genderInput = root.querySelector<HTMLInputElement>("[data-reading-gender-value]")!;
  const genderButtons = [...root.querySelectorAll<HTMLButtonElement>("[data-gender-option]")];

  const calSelect = root.querySelector<HTMLSelectElement>("[data-reading-calendar]")!;
  const yearSelect = root.querySelector<HTMLSelectElement>("[data-reading-year]")!;
  const monthSelect = root.querySelector<HTMLSelectElement>("[data-reading-month]")!;
  const daySelect = root.querySelector<HTMLSelectElement>("[data-reading-day]")!;
  const dateHidden = root.querySelector<HTMLInputElement>("[data-reading-date-value]")!;
  const hourSelect = root.querySelector<HTMLSelectElement>("[data-reading-hour]")!;
  const minuteSelect = root.querySelector<HTMLSelectElement>("[data-reading-minute-select]")!;
  const privacyNote = root.querySelector<HTMLElement>("[data-reading-privacy-note]");
  if (privacyNote) {
    privacyNote.textContent = chinese
      ? "出生信息只用于计算五行，不会被分享或出售。"
      : "Birth details are used only to calculate your reading and are never shared or sold.";
  }

  // Localize calendar options
  calSelect.replaceChildren(
    new Option(chinese ? "公历" : "Solar", "gregorian"),
    new Option(chinese ? "农历" : "Lunar", "lunar"),
  );

  // Populate year dropdown (1920..currentYear)
  const maxYear = new Date().getFullYear();
  yearSelect.replaceChildren(new Option(chinese ? "选择年份" : "Year", ""));
  for (let y = maxYear; y >= 1920; y--) {
    yearSelect.add(new Option(chinese ? `${y} 年` : String(y), String(y)));
  }

  function populateMonths(preserve = "") {
    const isLunar = calSelect.value === "lunar";
    const yr = Number(yearSelect.value) || 1995;
    const leap = isLunar ? lunarLeapMonth(yr) : 0;
    monthSelect.replaceChildren(new Option(chinese ? "选择月份" : "Month", ""));
    for (let m = 1; m <= 12; m++) {
      const labelText = isLunar
        ? (chinese ? LUNAR_MONTH_NAMES[m - 1] : `Lunar ${m}`)
        : (chinese ? `${m} 月` : new Intl.DateTimeFormat("en", {month:"short", timeZone:"UTC"}).format(new Date(Date.UTC(2024, m - 1, 1))));
      monthSelect.add(new Option(labelText, String(m)));
      if (isLunar && leap === m) {
        const leapLabel = chinese ? `闰${LUNAR_MONTH_NAMES[m - 1]}` : `Leap ${m}`;
        monthSelect.add(new Option(leapLabel, `${m}L`));
      }
    }
    if (preserve && [...monthSelect.options].some(o => o.value === preserve)) monthSelect.value = preserve;
  }

  function populateDays(preserve = "") {
    const isLunar = calSelect.value === "lunar";
    const yr = Number(yearSelect.value) || 1995;
    const rawMonth = monthSelect.value || "1";
    const isLeap = rawMonth.endsWith("L");
    const m = Number(rawMonth.replace("L", "")) || 1;
    const count = isLunar
      ? (isLeap ? lunarLeapDays(yr) : lunarMonthDays(yr, m))
      : gregorianDaysInMonth(yr, m);
    daySelect.replaceChildren(new Option(chinese ? "选择日期" : "Day", ""));
    for (let d = 1; d <= count; d++) {
      const labelText = isLunar
        ? (chinese ? LUNAR_DAY_NAMES[d - 1] : `Day ${d}`)
        : (chinese ? `${String(d).padStart(2, "0")} 日` : String(d).padStart(2, "0"));
      daySelect.add(new Option(labelText, String(d)));
    }
    if (preserve && Number(preserve) <= count) daySelect.value = preserve;
  }

  function syncDateHidden() {
    const yr = Number(yearSelect.value);
    const rawM = monthSelect.value;
    const d = Number(daySelect.value);
    if (!yr || !rawM || !d) {
      dateHidden.value = "";
      return;
    }
    if (calSelect.value === "lunar") {
      const isLeap = rawM.endsWith("L");
      const m = Number(rawM.replace("L", ""));
      dateHidden.value = lunarToGregorian(yr, m, d, isLeap) ?? "";
    } else {
      const m = Number(rawM);
      dateHidden.value = `${String(yr).padStart(4, "0")}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
    }
  }

  function setGregorianDate(iso: string) {
    calSelect.value = "gregorian";
    const [y, m, d] = iso.split("-").map(Number);
    yearSelect.value = y ? String(y) : "";
    populateMonths(m ? String(m) : "");
    populateDays(d ? String(d) : "");
    syncDateHidden();
  }

  populateMonths();
  populateDays();
  calSelect.addEventListener("change", () => {
    populateMonths();
    populateDays();
    syncDateHidden();
  });
  yearSelect.addEventListener("change", () => {
    const prevM = monthSelect.value;
    const prevD = daySelect.value;
    populateMonths(prevM);
    populateDays(prevD);
    syncDateHidden();
  });
  monthSelect.addEventListener("change", () => {
    populateDays(daySelect.value);
    syncDateHidden();
  });
  daySelect.addEventListener("change", syncDateHidden);

  // Populate hour (00..23) and minute (00..59) dropdowns
  hourSelect.replaceChildren(new Option(chinese ? "选择小时" : "Hour", ""));
  for (let h = 0; h < 24; h++) {
    const pad = String(h).padStart(2, "0");
    hourSelect.add(new Option(chinese ? `${pad} 时` : `${pad}:00`, String(h)));
  }
  minuteSelect.replaceChildren(new Option(chinese ? "选择分钟" : "Minute", ""));
  for (let m = 0; m < 60; m++) {
    const pad = String(m).padStart(2, "0");
    minuteSelect.add(new Option(chinese ? `${pad} 分` : `:${pad}`, String(m)));
  }

  function setSubject(value: string) {
    subjectInput.value = value;
    subjectButtons.forEach(btn => {
      const on = btn.dataset.subjectOption === value;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-pressed", String(on));
    });
    syncSubject();
  }
  subjectButtons.forEach(btn => btn.addEventListener("click", () => setSubject(btn.dataset.subjectOption ?? "self")));

  function setGender(value: string) {
    genderInput.value = value;
    genderButtons.forEach(btn => {
      const on = (btn.dataset.genderOption ?? "") === value;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-pressed", String(on));
    });
  }
  genderButtons.forEach(btn => btn.addEventListener("click", () => setGender(btn.dataset.genderOption ?? "")));

  const currentUrl = new URL(location.href);
  const initial = currentUrl.searchParams.get("reading") ?? "";
  const returnTo = currentUrl.searchParams.get("return_to") ?? document.referrer;
  const home = root.dataset.home || "/";
  const exit = destination(returnTo || home, home);
  if (exit.pathname === currentUrl.pathname) exit.href = new URL(home, currentUrl).href;
  exitLink.href = exit.href;
  const login = node<HTMLAnchorElement>("sign-in");
  const claimLogin = loginReturnUrl(document.body.dataset.loginUrl || login.getAttribute("href") || "", currentUrl);
  if (claimLogin) login.href = claimLogin;
  let recalcId: string | undefined;
  let originalBirth: Birth | undefined;
  let recalcLeft = 0;
  let busy = false;
  let lookupKey: {fingerprint:string; key:string} | undefined;
  let latestPlaces: Place[] = [];
  let searchRequest: AbortController | undefined;
  let districtRequest: AbortController | undefined;
  let searchTimer: number | undefined;
  let interpretation: AbortController | undefined;
  let suppressCityOpen = false;

  function showPage(page: "intro" | "form" | "lookup" | "result") {
    interpretation?.abort();
    root!.dataset.readingState = page;
    exitLink.hidden = page === "form" && !birthStep.hidden;
    intro.hidden = page !== "intro";
    form.hidden = page !== "form";
    lookup.hidden = page !== "lookup";
    resultHost.hidden = page !== "result";
    if (page === "form") (subjectStep.hidden ? birthStep : subjectStep).querySelector("h2")?.focus();
  }

  for (const heading of [subjectStep.querySelector("h2"), birthStep.querySelector("h2")]) {
    heading?.setAttribute("tabindex", "-1");
  }

  function closeCityList() {
    cityList.hidden = true;
    query.setAttribute("aria-expanded", "false");
  }

  function renderCityList(items: Place[], open = false) {
    cityList.replaceChildren();
    if (!country.value) {
      closeCityList();
      return;
    }
    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "reading-combo-empty";
      empty.textContent = t("No matching cities");
      cityList.append(empty);
    } else {
      for (const place of items) {
        const option = document.createElement("button");
        option.type = "button";
        option.role = "option";
        option.className = "reading-combo-opt";
        option.textContent = place.label;
        option.dataset.placeId = place.id;
        option.setAttribute("aria-selected", String(cityHidden.value === place.id));
        option.addEventListener("mousedown", event => {
          event.preventDefault();
          pickCity(place);
        });
        option.addEventListener("click", () => pickCity(place));
        cityList.append(option);
      }
    }
    cityList.hidden = !open;
    query.setAttribute("aria-expanded", String(open));
  }

  function pickCity(place: Place) {
    const returnFocus = comboWrap.contains(document.activeElement) && document.activeElement !== query;
    cityHidden.value = place.id;
    query.value = place.label;
    closeCityList();
    if (returnFocus) {
      suppressCityOpen = true;
      query.focus();
      suppressCityOpen = false;
    }
    void districts();
  }

  async function search(open = false) {
    searchRequest?.abort();
    districtRequest?.abort();
    latestPlaces = [];
    cityHidden.value = "";
    selectOptions(district, t("Use the city"), []);
    node("district-row").hidden = true;
    if (!country.value) {
      closeCityList();
      return;
    }
    const controller = new AbortController();
    searchRequest = controller;
    const params = new URLSearchParams({q:query.value, country:country.value});
    try {
      const response = await request<{places:Place[]}>(`/places?${params}`, {signal:controller.signal});
      if (controller.signal.aborted) return;
      latestPlaces = response.places;
      renderCityList(latestPlaces, open);
    } catch (error) {
      if (!controller.signal.aborted) feedback.textContent = message(error);
    }
  }

  async function districts() {
    districtRequest?.abort();
    selectOptions(district, t("Use the city"), []);
    node("district-row").hidden = true;
    if (!latestPlaces.find(item => item.id === cityHidden.value)?.district_available) return;
    const controller = new AbortController();
    districtRequest = controller;
    try {
      const {places} = await request<{places:Place[]}>(`/places?${new URLSearchParams({parent:cityHidden.value})}`, {signal:controller.signal});
      if (controller.signal.aborted) return;
      selectOptions(district, t("Use the city"), places);
      node("district-row").hidden = places.length === 0;
    } catch (error) {
      if (!controller.signal.aborted) feedback.textContent = message(error);
    }
  }

  function syncSubject() {
    const other = subjectInput.value === "other";
    node("other").hidden = !other;
    input("name").required = other;
    input("authorized").required = other;
  }

  const syncTime = () => {
    const precision = select("precision").value;
    const hasHour = Boolean(precision && precision !== "unknown");
    const hasMinute = precision === "exact" || precision === "approx";
    node("time").hidden = !hasHour;
    node("minute").hidden = !hasMinute;
    node("unknown").hidden = precision !== "unknown";
    hourSelect.required = hasHour;
    minuteSelect.required = hasMinute;
    submit.disabled = busy || precision === "unknown";
  };

  select("precision").addEventListener("change", syncTime);
  tags.addEventListener("change", () => { node("tag-entry").hidden = tags.value !== "new"; });
  country.addEventListener("change", () => {
    query.value = "";
    void search(true);
  });
  query.addEventListener("focus", () => {
    if (suppressCityOpen) return;
    if (country.value) {
      if (latestPlaces.length) renderCityList(latestPlaces, true);
      else void search(true);
    }
  });
  query.addEventListener("input", () => {
    window.clearTimeout(searchTimer);
    searchRequest?.abort();
    districtRequest?.abort();
    cityHidden.value = "";
    district.value = "";
    node("district-row").hidden = true;
    searchTimer = window.setTimeout(() => void search(true), 160);
  });
  query.addEventListener("keydown", event => {
    if (event.key === "Escape") closeCityList();
    if (event.key === "ArrowDown" && !cityList.hidden) {
      event.preventDefault();
      cityList.querySelector<HTMLButtonElement>("button")?.focus();
    }
  });
  cityList.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      event.preventDefault();
      closeCityList();
      suppressCityOpen = true;
      query.focus();
      suppressCityOpen = false;
      return;
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const options = [...cityList.querySelectorAll<HTMLButtonElement>("button")];
    const index = options.indexOf(document.activeElement as HTMLButtonElement);
    if (index < 0) return;
    event.preventDefault();
    const next = options[index + (event.key === "ArrowDown" ? 1 : -1)];
    if (next) next.focus();
    else if (event.key === "ArrowUp") {
      suppressCityOpen = true;
      query.focus();
      suppressCityOpen = false;
    }
  });
  comboWrap.addEventListener("focusout", event => {
    if (!(event.relatedTarget instanceof Node) || !comboWrap.contains(event.relatedTarget)) {
      closeCityList();
    }
  });

  function step(birth: boolean) {
    subjectStep.hidden = birth;
    birthStep.hidden = !birth;
    exitLink.hidden = birth;
    yearSelect.required = birth;
    monthSelect.required = birth;
    daySelect.required = birth;
    select("precision").required = birth;
    country.required = birth;
    if (birth) {
      input("name").required = false;
      input("authorized").required = false;
      syncTime();
    } else {
      hourSelect.required = false;
      minuteSelect.required = false;
      syncSubject();
    }
    showPage("form");
  }

  function choose(title: string, description: string, choices: Choice[]) {
    node("dialog-title").textContent = title;
    node("dialog-description").textContent = description;
    const options = node("dialog-options");
    options.replaceChildren();
    for (const choice of choices) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn";
      button.textContent = choice.label;
      button.addEventListener("click", () => { modal.close(); choice.action(); });
      options.append(button);
    }
    modal.showModal();
  }

  function showResult(value: ReadingResult, birth?: Birth) {
    const url = new URL(location.href);
    url.searchParams.delete("profile");
    url.searchParams.set("reading", value.reading_id);
    history.replaceState(null, "", url);
    showPage("result");
    const summary = birth ? localizedBirthDate(birth) : undefined;
    const textHost = renderReading(resultHost, value, root!.dataset.catalog || storePath("/collections/all"),
      id => void enterRecalc(id), code => { showLookup(value.reading_id, code); void claim(code, false); }, summary);
    interpretation = new AbortController();
    void pollInterpretation(textHost, value.reading_id, value.guest_code, interpretation.signal);
  }

  function errorText(error: unknown, target: HTMLElement) {
    target.textContent = message(error);
    if (error instanceof StorefrontError && error.code === "profile_incomplete") {
      const link = document.createElement("a");
      link.href = storePath("/pages/account-details");
      link.textContent = " Complete your profile.";
      target.append(link);
    }
  }

  async function enterRecalc(id: string) {
    if (!safeId.test(id) || busy) return;
    showLookup();
    lookupFeedback.textContent = t("Loading saved birth details…");
    try {
      const {birth, recalc_remaining} = await request<{birth:Birth; recalc_remaining:number}>(`/profiles/${id}/recalc`);
      recalcId = id;
      originalBirth = birth;
      recalcLeft = recalc_remaining;
      setGregorianDate([birth.year, birth.month, birth.day].map((part, i) => String(part).padStart(i ? 2 : 4, "0")).join("-"));
      select("precision").value = birth.time_precision;
      hourSelect.value = birth.hour !== null ? String(birth.hour) : "";
      minuteSelect.value = birth.minute !== null ? String(birth.minute) : "";
      setGender(birth.gender ?? "");
      country.value = (birth.place_id.split("-")[0] ?? "").toUpperCase();
      query.value = "";
      await search(false);
      const matchedPlace = latestPlaces.filter(item => birth.place_id === item.id || birth.place_id.startsWith(item.id + "-"))
        .sort((a,b) => b.id.length - a.id.length)[0];
      if (matchedPlace) {
        cityHidden.value = matchedPlace.id;
        query.value = matchedPlace.label;
      }
      await districts();
      district.value = district.options.namedItem(birth.place_id)?.value ?? (cityHidden.value === birth.place_id ? "" : birth.place_id);
      progress.textContent = t("Recalculate · {0}", recalcRemaining(recalc_remaining));
      step(true);
    } catch (error) {
      errorText(error, lookupFeedback);
    }
  }

  function recalcRemaining(left: number) {
    return `${left} ${left === 1 ? "change" : "changes"} left this month`;
  }

  function showLookup(id = "", code = "") {
    showPage("lookup");
    (lookup.elements.namedItem("reading_id") as HTMLInputElement).value = id;
    (lookup.elements.namedItem("guest_code") as HTMLInputElement).value = code;
    lookupFeedback.textContent = "";
  }

  async function claim(code: string, confirmed: boolean) {
    if (!code) { lookupFeedback.textContent = t("Enter a guest reading code to continue."); return; }
    const body = {guest_code:code, confirm_replace:confirmed};
    const fingerprint = JSON.stringify(body);
    if (lookupKey?.fingerprint !== fingerprint) lookupKey = {fingerprint, key:newRequestKey()};
    try {
      showResult(await request<ReadingResult>("/readings/claim", {method:"POST", body, idempotencyKey:lookupKey.key, redirectOnLogin:false}));
      lookupKey = undefined;
    } catch (error) {
      if (error instanceof StorefrontError && error.code === "profile_replace_confirmation_required") {
        choose(t("Replace your saved reading?"), t("Replacing it uses one of this month’s recalculations."), [
          {label:t("Replace reading"), action:() => void claim(code, true)},
        ]);
      } else if (error instanceof StorefrontError && error.code === "login_required" && claimLogin) {
        lookupFeedback.textContent = t("Keep your guest code, then") + " ";
        const link = document.createElement("a");
        link.href = claimLogin;
        link.textContent = "sign in to claim this reading";
        lookupFeedback.append(link, ".");
      } else {
        errorText(error, lookupFeedback);
      }
    }
  }

  function readingId(value: string) {
    const trimmed = value.trim();
    if (uuid.test(trimmed)) return trimmed;
    const parsed = destination(trimmed, home).searchParams.get("reading") || "";
    return uuid.test(parsed) ? parsed : "";
  }

  async function openReading(id: string, code: string) {
    if (!id) { lookupFeedback.textContent = t("Enter a saved reading link or its ID."); return; }
    try {
      const value = await request<ReadingResult>(`/readings/${id}`, {guestCode:code || undefined, redirectOnLogin:false});
      showResult(code && value.guest_expires_at ? {...value, guest_code:code} : value);
    } catch (error) {
      errorText(error, lookupFeedback);
    }
  }

  let lastSubmission: {fingerprint:string; key:string} | undefined;
  async function save(payload: Submission) {
    if (busy) return;
    const path = recalcId ? `/profiles/${recalcId}/recalc` : "/readings";
    const body = recalcId ? payload.birth : payload;
    const fingerprint = JSON.stringify([path, body]);
    if (lastSubmission?.fingerprint !== fingerprint) lastSubmission = {fingerprint,key:newRequestKey()};
    busy = true;
    overlay?.classList.add("show");
    syncTime();
    form.querySelectorAll<HTMLInputElement | HTMLSelectElement>("input,select").forEach(field => { field.disabled = true; });
    feedback.textContent = t("Calculating your reading…");
    try {
      showResult(await request<ReadingResult>(path, {method:"POST", body, idempotencyKey:lastSubmission.key}),
        payload.duplicate_action === "view" ? undefined : payload.birth);
      lastSubmission = undefined;
      feedback.textContent = "";
    } catch (error) {
      if (error instanceof StorefrontError && error.code === "duplicate_profile") {
        feedback.textContent = "";
        const ids = Array.isArray(error.details.profiles) ? error.details.profiles.filter(id => typeof id === "string" && safeId.test(id)) : [];
        const options: Choice[] = ids.flatMap((id, index) => {
          const suffix = ids.length > 1 ? ` ${index + 1}` : "";
          return [
            {label:t("View existing profile{0}", suffix), action:() => void save({...payload, duplicate_action:"view", profile_id:id})},
            {label:t("Update existing profile{0}", suffix), action:() => void save({...payload, duplicate_action:"update", profile_id:id})},
          ];
        });
        if (error.details.can_create === true) options.push({label:t("Create a separate profile"), action:() => void save({...payload, duplicate_action:"create"})});
        choose(t("A matching profile exists"), t("Choose what to do with this reading."), options);
      } else {
        errorText(error, feedback);
      }
    } finally {
      overlay?.classList.remove("show");
      busy = false;
      form.querySelectorAll<HTMLInputElement | HTMLSelectElement>("input,select").forEach(field => { field.disabled = false; });
      syncTime();
    }
  }

  node<HTMLButtonElement>("start").addEventListener("click", () => step(false));
  node<HTMLButtonElement>("open").addEventListener("click", () => showLookup(initial));
  node<HTMLButtonElement>("next").addEventListener("click", () => {
    if (form.reportValidity()) step(true);
  });
  node<HTMLButtonElement>("back").addEventListener("click", () => {
    if (busy) return;
    if (recalcId) location.assign(exit.href);
    else step(false);
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    syncDateHidden();
    if (busy || select("precision").value === "unknown" || !form.reportValidity()) return;
    if (!dateHidden.value) {
      feedback.textContent = chinese ? "请选择完整的出生日期。" : "Please select your full birth date.";
      return;
    }
    if (!cityHidden.value) {
      feedback.textContent = chinese ? "请从下拉列表中选择出生城市。" : "Please choose a birth city from the list.";
      query.focus();
      return;
    }
    const [year = 0, month = 0, day = 0] = dateHidden.value.split("-").map(Number);
    const subject = subjectInput.value;
    const birth = {
      year, month, day, time_precision:select("precision").value,
      hour:Number(hourSelect.value), minute:select("precision").value === "hour" ? null : Number(minuteSelect.value),
      place_id:district.value || cityHidden.value, gender:genderInput.value || null,
    };
    const payload: Submission = chinese ? {birth, subject, lang:"zh"} : {birth, subject};
    if (subject === "other") {
      payload.name = input("name").value.trim();
      payload.authorized = input("authorized").checked;
      const relation = tags.value === "new" ? input("relation").value.trim() : tags.selectedOptions[0]?.dataset.tag;
      if (relation) payload.relation = relation;
    }
    if (recalcId && originalBirth) {
      const date = localizedBirthDate(originalBirth);
      choose(t("Recalculate this reading?"), t("Saved birth date: {0}. {1}.", date, recalcRemaining(recalcLeft)), [
        {label:t("Confirm recalculation"), action:() => void save(payload)},
      ]);
    } else {
      void save(payload);
    }
  });
  lookup.addEventListener("submit", event => {
    event.preventDefault();
    const values = new FormData(lookup);
    const code = String(values.get("guest_code") || "").trim();
    if ((event as SubmitEvent).submitter?.getAttribute("value") === "claim") void claim(code, false);
    else void openReading(readingId(String(values.get("reading_id") || "")), code);
  });

  syncSubject();
  syncTime();
  void request<{tags:string[]}>("/reading-relationships", {redirectOnLogin:false}).then(({tags:available}) => {
    for (const tag of available.slice(0, 12)) {
      const option = new Option(tag, `tag-${tags.options.length}`);
      option.dataset.tag = tag;
      tags.add(option);
    }
    login.hidden = true;
    node("account").hidden = false;
  }).catch(() => {});
  const profile = currentUrl.searchParams.get("profile");
  if (profile && safeId.test(profile)) {
    void enterRecalc(profile);
  } else if (uuid.test(initial)) {
    showLookup(initial);
    void openReading(initial, "");
  }
}
