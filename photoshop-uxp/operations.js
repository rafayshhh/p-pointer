"use strict";
const allowed = new Set(["create_document", "create_group", "create_text", "rename_layer", "set_opacity", "translate_layer"]);
function validate(plan) {
  if (!plan || plan.mode !== "hybrid_precision" || !Array.isArray(plan.operations) || !plan.operations.length || plan.operations.length > 100) throw Error("Invalid precision plan");
  if (Object.keys(plan).some(k => !["mode", "document_id", "operations"].includes(k))) throw Error("Unknown plan field");
  const creates = plan.operations.filter(op => op.operation === "create_document");
  if (creates.length > 1 || (creates.length && plan.operations[0].operation !== "create_document")) throw Error("Document creation must be first");
  if (!creates.length && (!Number.isInteger(plan.document_id) || plan.document_id <= 0)) throw Error("Explicit target document required");
  for (const op of plan.operations) {
    if (!op || typeof op !== "object") throw Error("Invalid operation");
    if (Object.keys(op).some(k => !["operation", "name", "width", "height", "resolution", "contents", "font_size", "layer_id", "opacity", "dx", "dy"].includes(k))) throw Error("Unknown operation field");
    if (!allowed.has(op.operation)) throw Error("Unsupported operation");
    for (const key of ["width", "height", "resolution", "font_size", "opacity", "dx", "dy"]) if (op[key] !== undefined && op[key] !== null && !Number.isFinite(op[key])) throw Error("Non-finite parameter");
    if (op.operation === "create_document" && (![op.width, op.height].every(v => Number.isInteger(v) && v > 0 && v <= 30000))) throw Error("Invalid dimensions");
    if (["rename_layer", "set_opacity", "translate_layer"].includes(op.operation) && (!Number.isInteger(op.layer_id) || op.layer_id <= 0)) throw Error("Explicit layer required");
    if (op.opacity !== undefined && (op.opacity < 0 || op.opacity > 100)) throw Error("Invalid opacity");
    if (op.resolution !== undefined && (!Number.isInteger(op.resolution) || op.resolution < 1 || op.resolution > 1200)) throw Error("Invalid resolution");
    if (op.font_size !== undefined && (op.font_size <= 0 || op.font_size > 1000)) throw Error("Invalid font size");
    for (const key of ["dx", "dy"]) if (op[key] !== undefined && Math.abs(op[key]) > 30000) throw Error("Invalid translation");
    for (const key of ["name", "contents"]) if (op[key] !== undefined && typeof op[key] !== "string") throw Error("Invalid text");
    if ((op.contents || "").length > 10000 || (op.name || "").length > 200) throw Error("Text too large");
  }
  return plan;
}
function layers(items) { return Array.from(items).flatMap(layer => [layer, ...(layer.layers ? layers(layer.layers) : [])]); }
async function applyPlan(photoshop, plan) {
  validate(plan);
  return photoshop.core.executeAsModal(async () => {
    let doc = photoshop.app.activeDocument;
    if (plan.document_id && (!doc || doc.id !== plan.document_id)) throw Error("Active document does not match plan");
    for (const op of plan.operations) {
      if (op.operation === "create_document") doc = await photoshop.app.createDocument({name: op.name || "P-Pointer", width: op.width, height: op.height, resolution: op.resolution || 72, mode: photoshop.constants.NewDocumentMode.RGB});
      else if (!doc) throw Error("No active document");
      else if (op.operation === "create_group") await doc.createLayerGroup({name: op.name});
      else if (op.operation === "create_text") await doc.createTextLayer({name: op.name, contents: op.contents, fontSize: op.font_size || 32});
      else {
        const layer = layers(doc.layers).find(l => l.id === op.layer_id);
        if (!layer) throw Error("Layer no longer exists");
        if (op.operation === "rename_layer") layer.name = op.name;
        if (op.operation === "set_opacity") layer.opacity = op.opacity;
        if (op.operation === "translate_layer") await layer.translate(op.dx || 0, op.dy || 0);
      }
    }
    return {mode: "hybrid_precision", document_id: doc.id, width: doc.width, height: doc.height,
      layers: layers(doc.layers).map(l => ({id: l.id, name: l.name, kind: l.kind, opacity: l.opacity}))};
  }, {commandName: "P-Pointer reviewed hybrid precision plan"});
}
module.exports = {validate, applyPlan, layers};
