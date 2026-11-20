/**
 * Shared selection style drafts apply only edited fields and retain failed changes.
 */
import assert from "node:assert/strict";
import test from "node:test";

globalThis.HTMLElement = class {};
globalThis.customElements = {define() {}};
const {SelectionProperties} = await import("../static/selection-properties.js");

function fixture() {

    const panel = Object.create(SelectionProperties.prototype);
    Object.assign(panel, {generation: 1, enabled: true, selection: {scope: "document", ids: [], excludedIds: ["point-excluded"]}, patches: new Map([["polyline", {width: 7}]]), form: {}, status: {}, applyButton: {}, setAttribute() {}, removeAttribute() {}});

    return panel;

}

test("style apply captures scope/exclusions and sends only changed fields", async () => {

    const panel = fixture();
    let operation;
    panel.save = async (selection, styles) => { operation = {selection, styles}; };
    await panel.apply();
    assert.deepEqual(operation, {selection: panel.selection, styles: [{type: "polyline", patch: {width: 7}}]});
    assert.equal(panel.patches.size, 0);
    assert.equal(panel.form.inert, false);
    assert.equal(panel.applyButton.disabled, true);

});

test("invalid values and failed writes retain unapplied styles", async () => {

    const panel = fixture();
    panel.patches.set("point", {width: NaN});
    panel.save = () => { throw new Error("Not called"); };
    await panel.apply();
    assert.match(panel.status.textContent, /width from 1 to 12/);
    panel.patches.delete("point");
    panel.save = async () => { throw new Error("Revision conflict"); };
    await panel.apply();
    assert.equal(panel.patches.size, 1);
    assert.match(panel.status.textContent, /Revision conflict/);

});

test("stale apply completion cannot clear a new selection draft or pending state", async () => {

    const panel = fixture();
    let finish;
    panel.save = () => new Promise((resolve) => { finish = resolve; });
    const saving = panel.apply();
    panel.generation++;
    panel.patches = new Map([["point", {color: "#112233"}]]);
    panel.status.textContent = "Another selection";
    panel.pending = true;
    finish();
    await saving;
    assert.equal(panel.patches.size, 1);
    assert.equal(panel.pending, true);
    assert.equal(panel.status.textContent, "Another selection");

});

test("invalid hex colors keep their draft and do not issue a write", async () => {

    const panel = fixture();
    panel.patches.set("polyline", {color: "red"});
    panel.save = () => { throw new Error("Invalid color must not save"); };
    await panel.apply();
    assert.match(panel.status.textContent, /#rrggbb/);
    assert.equal(panel.patches.size, 1);

});
