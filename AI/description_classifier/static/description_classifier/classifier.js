"use strict";

const byId = id => document.getElementById(id);
const initial = JSON.parse(byId("initial-state").textContent);
const digits = new Intl.NumberFormat("fa-IR");
const upload = byId("dataset");
const train = byId("train");
const predict = byId("predict");
const trainButton = train.querySelector("button");
const predictButton = predict.querySelector("button");
const tabs = document.querySelectorAll("nav button");
let previewId = 0;
let ready = false;

for (const tab of tabs) {
  tab.addEventListener("click", () => {
    for (const other of tabs) {
      other.setAttribute("aria-pressed", String(other === tab));
      byId(other.getAttribute("aria-controls")).hidden = other !== tab;
    }
  });
}

function message(id, text = "", style = "info") {
  const box = byId(id + "-status");
  box.className = style;
  box.textContent = text;
  box.hidden = !text;
}

function modelState(available) {
  ready = available;
  byId("model").textContent = available ? "مدل آماده است" : "بدون مدل";
  byId("model").classList.toggle("ready", available);
  predictButton.disabled = !available;
  message("predict", available ? "" : "برای تشخیص آگهی، ابتدا مدل را در بخش آموزش و ارزیابی آموزش دهید.");
}

function counts(data, status) {
  byId("private").textContent = digits.format(data.private);
  byId("agency").textContent = digits.format(data.agency);
  byId("dataset-status").textContent = status;
}

function results(data) {
  counts(data, "داده‌های آخرین آموزش");
  byId("f1").textContent = data.macro_f1.toLocaleString("fa-IR", {
    minimumFractionDigits: 3, maximumFractionDigits: 3
  });
  const matrix = data.matrix.flat();
  document.querySelectorAll("#results td").forEach((cell, index) => {
    cell.textContent = digits.format(matrix[index]);
  });
  byId("results").hidden = false;
}

async function submit(form, action) {
  const body = new FormData(form);
  body.set("action", action);
  if (action === "train" && !upload.files.length && initial.local) {
    body.delete("dataset");
    body.set("local", "1");
  }
  let response, data;
  try {
    response = await fetch(form.action, {method: "POST", body});
    data = await response.json();
  } catch {
    throw new Error("ارتباط با برنامه برقرار نشد. صفحه را تازه‌سازی کنید.");
  }
  if (!response.ok) throw new Error(data.error);
  return data;
}

function resetSelection() {
  counts(initial, initial.local ? "فایل محلی آماده است" : "فایلی انتخاب نشده");
  byId("filename").textContent = initial.local ? "فایل محلی آگهی‌ها" : "فایل CSV آگهی‌ها را انتخاب کنید";
  if (initial.ready) results(initial);
  trainButton.disabled = !initial.local;
  message("train", initial.error, "error");
}

upload.addEventListener("change", async () => {
  const request = ++previewId;
  trainButton.disabled = true;
  byId("results").hidden = true;
  message("train");
  const file = upload.files[0];
  if (!file) return resetSelection();
  byId("filename").textContent = file.name;
  counts({agency: 0, private: 0}, "در حال خواندن فایل…");
  try {
    const data = await submit(train, "preview");
    if (request !== previewId) return;
    counts(data, "فایل آمادهٔ بررسی است");
    trainButton.disabled = false;
  } catch (error) {
    if (request !== previewId) return;
    byId("dataset-status").textContent = "فایل نامعتبر";
    message("train", error.message, "error");
  }
});

train.addEventListener("submit", async event => {
  event.preventDefault();
  if (trainButton.disabled) return;
  const response = submit(train, "train");
  trainButton.disabled = upload.disabled = true;
  byId("results").hidden = true;
  message("train", "در حال بررسی داده‌ها، آموزش و ارزیابی مدل…");
  try {
    const data = await response;
    Object.assign(initial, data, {local: false, error: ""});
    results(data);
    modelState(true);
    message("train", "آموزش و ارزیابی با موفقیت انجام شد.", "success");
  } catch (error) {
    byId("dataset-status").textContent = "آموزش ناموفق";
    message("train", error.message, "error");
  } finally {
    trainButton.disabled = upload.disabled = false;
  }
});

byId("text").addEventListener("input", () => {
  if (ready) message("predict");
});

predict.addEventListener("submit", async event => {
  event.preventDefault();
  if (predictButton.disabled) return;
  predictButton.disabled = true;
  byId("text").readOnly = true;
  message("predict", "در حال بررسی متن…");
  try {
    const data = await submit(predict, "predict");
    message("predict", data.label, "success");
  } catch (error) {
    message("predict", error.message, "error");
  } finally {
    byId("text").readOnly = false;
    predictButton.disabled = false;
  }
});

modelState(initial.ready);
resetSelection();
