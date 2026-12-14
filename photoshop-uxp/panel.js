"use strict";
const photoshop = require("photoshop");
const storage = require("uxp").storage.localFileSystem;
const {validate, applyPlan, layers} = require("./operations.js");
let plan = null;
const status = document.getElementById("status");
document.getElementById("load").addEventListener("click", async () => {
  try {
    const file = await storage.getFileForOpening({types: ["json"]});
    if (!file) return;
    plan = validate(JSON.parse(await file.read()));
    document.getElementById("preview").value = JSON.stringify(plan, null, 2);
    document.getElementById("apply").disabled = false;
    status.textContent = "Review every operation. Apply changes the active Photoshop document.";
  } catch (error) { plan = null; document.getElementById("apply").disabled = true; status.textContent = error.message; }
});
document.getElementById("apply").addEventListener("click", async () => {
  if (!plan) return;
  const reviewed = plan;
  plan = null; document.getElementById("apply").disabled = true;
  try { const result = await applyPlan(photoshop, reviewed); status.textContent = "Hybrid operations applied. Inspect the canvas and layers before saving."; document.getElementById("preview").value = JSON.stringify(result, null, 2); }
  catch (error) { status.textContent = "Stopped: " + error.message + ". Earlier operations may have applied; inspect before retrying."; }
});
document.getElementById("report").addEventListener("click", async () => {
  try {
    const doc = photoshop.app.activeDocument;
    if (!doc) throw Error("No active document");
    const report = {mode: "hybrid_precision", document_id: doc.id, width: doc.width, height: doc.height,
      layers: layers(doc.layers).map(l => ({id: l.id, name: l.name, kind: l.kind, opacity: l.opacity}))};
    const file = await storage.getFileForSaving("p-pointer-evidence.json", {types: ["json"]});
    if (file) await file.write(JSON.stringify(report, null, 2));
  } catch (error) { status.textContent = error.message; }
});
