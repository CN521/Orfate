const byId = (id) => document.getElementById(id);
const locale = {
  color: "取色建色号", component: "配件建档", piece_photo: "单件实拍图",
  duplicate_code: "编号重复", invalid_files: "图像引用无效",
  invalid_fields: "字段格式无效", invalid_component: "配件资料无效",
  invalid_references: "维度引用无效", unknown_swatch: "色号不存在", unknown_tag: "标签不存在或维度不同",
  invalid_measurement: "测量数据无效", login_required: "录入令牌过期或不可用",
  invalid_color_target: "该物料批次无需测色、已关联色号，或在本批次重复。",
};
let batchId, signature, measurement;
let editVersion = 0;
let images = {};

function note(text, error = false) {
  byId("notice").textContent = text;
  byId("notice").classList.toggle("error", error);
}

function explain(detail) {
  if (detail?.details?.rows) {
    return detail.details.rows.map((row) => `第 ${row.row} 条：${locale[row.code] ?? row.code} ${row.fields?.join("、") ?? ""}`).join("\n");
  }
  if (typeof detail === "string") return detail;
  return locale[detail?.code] ?? detail?.message ?? "请核对输入格式并重试。";
}

async function call(path, method = "GET", body) {
  const response = await fetch(path, {
    method, headers: body ? {"Content-Type": "application/json"} : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const content = await response.json();
  if (!response.ok) throw new Error(explain(content.detail));
  return content;
}

function action(id, handler) {
  byId(id).addEventListener("click", async () => {
    byId(id).disabled = true;
    try { await handler(); }
    catch (error) { note(error.message, true); byId("result").textContent = error.message; }
    finally { byId(id).disabled = id === "commit" && !signature; }
  });
}

function choices(id, values, first) {
  const picker = byId(id);
  picker.replaceChildren(new Option(first, ""), ...values.map(([value, label]) => new Option(label, value)));
}

async function refresh() {
  const [input, drafts] = await Promise.all([call("/input"), call("/drafts")]);
  choices("raw", input.raw.map((file) => [file, file]), "选择 RAW");
  choices("photo", input.photo.map((file) => [file, file]), "选择 JPG 或 PNG");
  choices("draft", drafts.map((draft) => [draft.batch_no, `${locale[draft.kind]} · ${draft.batch_no.slice(0, 8)}`]), "选择已保存的草稿");
  byId("draft").value = batchId ?? "";
}

function invalidate() {
  editVersion += 1;
  signature = undefined;
  byId("commit").disabled = true;
}

function setDraft(draft) {
  batchId = draft.batch_no;
  byId("kind").value = draft.kind;
  byId("batch-number").textContent = "批次 " + batchId;
  byId("entries").value = JSON.stringify(draft.entries, null, 2);
  byId("calibration").hidden = draft.kind !== "color";
  byId("piece-controls").hidden = draft.kind !== "piece_photo";
  images = draft.images ?? {};
  byId("attachments").textContent = Object.keys(images).length ? `暂存图像 ${Object.keys(images).length} 张` : "";
  invalidate();
}

function newDraft() {
  const kind = byId("kind").value;
  const templates = {
    color: [],
    component: [{component_no: "", name: "", dimension_refs: {material: [["标签编号", 1]]}, materials: [{specification: {size: ""}, unit: "件"}], files: []}],
    piece_photo: [{piece_no: "", files: []}],
  };
  measurement = undefined;
  byId("measurement").textContent = "";
  byId("local-color").textContent = "";
  setDraft({batch_no: crypto.randomUUID(), kind, entries: templates[kind]});
  byId("draft").value = "";
}

async function save(id = batchId) {
  await call(`/drafts/${id}`, "PUT", {
    kind: byId("kind").value, entries: JSON.parse(byId("entries").value), images,
  });
  note("草稿已保存在本机。");
}

byId("kind").addEventListener("change", newDraft);
byId("entries").addEventListener("input", invalidate);
byId("draft").addEventListener("change", async () => {
  if (!byId("draft").value) return;
  try { setDraft(await call(`/drafts/${byId("draft").value}`)); }
  catch (error) { note(error.message, true); }
});
byId("frame-image").addEventListener("click", (event) => {
  const rectangle = event.target.getBoundingClientRect();
  byId("coordinates").textContent = `选区坐标 x=${((event.clientX-rectangle.left)/rectangle.width).toFixed(4)}，y=${((event.clientY-rectangle.top)/rectangle.height).toFixed(4)}`;
});

action("new", newDraft);
action("refresh", refresh);
action("save", async () => { await save(); await refresh(); });
action("attach", async () => {
  const photo = await call("/photo", "POST", {filename: byId("photo").value});
  images[photo.file_no] = photo.data;
  byId("attachments").textContent = `媒体编号 ${photo.file_no}。将它填入对应明细的 files 列表。`;
  invalidate();
});
action("add-piece", async () => {
  const piece = byId("piece").value.trim();
  if (!piece) throw new Error("请扫描或填写作品编号。");
  const draft = batchId;
  const photo = await call("/photo", "POST", {filename: byId("photo").value});
  if (draft !== batchId) return;
  const entries = JSON.parse(byId("entries").value);
  let entry = entries.find((row) => row.piece_no === piece);
  if (!entry) { entry = {piece_no: piece, files: []}; entries.push(entry); }
  entry.files.push(photo.file_no);
  images[photo.file_no] = photo.data;
  byId("entries").value = JSON.stringify(entries, null, 2);
  invalidate();
  await save(draft);
});
action("frame", () => {
  const image = byId("frame-image");
  image.src = "/frame?filename=" + encodeURIComponent(byId("raw").value);
  image.hidden = false;
});
action("measure", async () => {
  measurement = undefined;
  measurement = await call("/measure", "POST", {
    filename: byId("raw").value, patches: JSON.parse(byId("patches").value), samples: JSON.parse(byId("samples").value),
  });
  byId("measurement").textContent = JSON.stringify({最大色差: measurement.max_delta_e, XYZ: measurement.samples_xyz}, null, 2);
});
action("add-color", async () => {
  if (!measurement || !byId("swatch").value.trim()) throw new Error("请先完成 RAW 测量并填写色号编号。");
  const names = {红:"red", 黄:"yellow", 绿:"green", 蓝:"blue", 白:"white", 黑:"black"};
  const layers = byId("layers").value.split(/[,，、\s]+/).filter(Boolean).map((layer) => names[layer] ?? layer);
  const files = [crypto.randomUUID()];
  const row = {swatch_no: byId("swatch").value.trim(), samples_xyz: measurement.samples_xyz, layers, files};
  if (byId("material-batch").value) row.material_batch_id = Number(byId("material-batch").value);
  const calculated = await call("/color-preview", "POST", row);
  images[files[0]] = measurement.reference;
  const entries = JSON.parse(byId("entries").value);
  entries.push(row);
  byId("entries").value = JSON.stringify(entries, null, 2);
  byId("local-color").textContent = JSON.stringify(calculated, null, 2);
  invalidate();
  await save();
});
action("preview", async () => {
  invalidate();
  const id = batchId;
  const version = editVersion;
  await save(id);
  const preview = await call(`/drafts/${id}/preview`, "POST", {token: byId("token").value});
  if (id !== batchId || version !== editVersion) return;
  byId("result").textContent = JSON.stringify(preview, null, 2);
  if (!preview.already_committed) signature = preview.preview_digest;
  byId("commit").disabled = !signature;
});
action("commit", async () => {
  if (!confirm("确认把服务器预览中的全部条目提交入库？")) return;
  const id = batchId;
  const receipt = await call(`/drafts/${batchId}/commit`, "POST", {token: byId("token").value, preview_digest: signature});
  if (id !== batchId) return;
  byId("result").textContent = JSON.stringify(receipt, null, 2);
  invalidate();
  note("服务器已确认整批入库。");
});
newDraft();
refresh().catch((error) => note(error.message, true));
