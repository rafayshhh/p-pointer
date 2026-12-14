"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const {validate, applyPlan} = require("../photoshop-uxp/operations");
test("reject unknown code, invalid ranges and missing target", () => {
  for (const operation of [
    {operation:"eval", code:"arbitrary"}, {operation:"create_text", font_size:-1},
    {operation:"translate_layer", layer_id:1, dx:Infinity},
    {operation:"create_text", contents:123}, {operation:"create_group", script:"x"}
  ]) assert.throws(() => validate({mode:"hybrid_precision", document_id:1, operations:[operation]}));
  assert.throws(() => validate({mode:"hybrid_precision", operations:[{operation:"create_group"}]}));
});
test("modal dispatch returns actual layer evidence", async () => {
  const doc = {id:4, width:1080, height:1350, layers:[{id:9,name:"old",kind:"text",opacity:100}]};
  let modal = 0;
  const ps = {app:{activeDocument:doc}, core:{executeAsModal:async fn => {modal++; return fn();}}};
  const result = await applyPlan(ps, {mode:"hybrid_precision", document_id:4, operations:[
    {operation:"rename_layer",layer_id:9,name:"Title"}, {operation:"set_opacity",layer_id:9,opacity:80}
  ]});
  assert.equal(modal,1);
  assert.equal(result.layers[0].name,"Title");
  assert.equal(result.layers[0].opacity,80);
  await assert.rejects(applyPlan(ps,{mode:"hybrid_precision",document_id:5,operations:[{operation:"create_group"}]}));
});
