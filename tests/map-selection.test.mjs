/**
 * Map selection toggles independently of editors; deletion preserves failed selections.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {FeatureController} from "../static/features.js";
import {FeatureSelection} from "../static/feature-selection.js";

function fixture() {

    const points = [{id: "point-a", type: "point", groupId: "layer"}, {id: "point-b", type: "point", groupId: "layer"}];
    const controller = Object.create(FeatureController.prototype);
    const messages = [];
    const operations = [];
    let opened = 0;
    Object.assign(controller, {documentId: "doc", selectionState: new FeatureSelection(), viewer: {vectorFeatures: points, redraw() {}}, editor: {dirty: new Set(), dialog: {open: false}, selectionLabel() {}, message(text) { messages.push(text); }}, open() { opened++; }, status(text) { messages.push(text); }, mutate: async (operation) => { operations.push(operation); }});

    return {controller, points, messages, operations, opened: () => opened};

}

test("map point selection toggles multiple points without opening an editor", () => {

    const {controller, points, opened} = fixture();
    controller.selectOnMap(points[0]);
    controller.selectOnMap(points[1]);
    assert.deepEqual([...controller.viewer.featureSelection], ["point-a", "point-b"]);
    controller.selectOnMap(points[0]);
    assert.deepEqual([...controller.viewer.featureSelection], ["point-b"]);
    assert.equal(opened(), 0);
    assert.equal(controller.editor.dialog.open, false);

});

test("selected-item deletion uses scope/exclusions and only clears selection after success", async () => {

    const {controller, operations} = fixture();
    controller.selectionState.all("layer");
    controller.selectionState.excluded.add("point-a");
    controller.selection.add("polyline-other");
    assert.equal(await controller.removeSelection(), true);
    assert.deepEqual(operations, [{action: "delete", scope: "layer", ids: ["polyline-other"], excludedIds: ["point-a"]}]);
    assert.equal(controller.scope, null);
    assert.equal(controller.selection.size, 0);

});

test("style writes preserve selection and reject unsaved row or vertex drafts", async () => {

    const {controller, points, operations} = fixture();
    controller.selectOnMap(points[0]);
    const selection = controller.selectionState.payload();
    const styles = [{type: "point", patch: {width: 4}}];
    await controller.styleSelection(selection, styles);
    assert.deepEqual(operations, [{action: "style", ...selection, styles}]);
    assert.equal(controller.selection.has("point-a"), true);
    controller.editor.dirty.add("point-a");
    await assert.rejects(controller.styleSelection(selection, styles), /Save or discard/);
    controller.editor.dirty.clear();
    controller.editor.vertexEditor = {dialog: {open: true}};
    await assert.rejects(controller.styleSelection(selection, styles), /close the vertex editor/);
    assert.equal(operations.length, 1);

});

test("dirty drafts, failed writes and stale document completions cannot clear the current selection", async () => {

    const {controller, points, operations, messages} = fixture();
    controller.selectOnMap(points[0]);
    controller.editor.dirty.add("point-a");
    assert.equal(await controller.removeSelection(), false);
    assert.equal(operations.length, 0);
    controller.editor.dirty.clear();
    controller.mutate = async () => { throw new Error("Revision conflict"); };
    assert.equal(await controller.removeSelection(), false);
    assert.equal(controller.selection.has("point-a"), true);
    assert.ok(messages.some((message) => message.includes("Revision conflict")));
    let finish;
    controller.mutate = () => new Promise((resolve) => { finish = resolve; });
    const deletion = controller.removeSelection();
    controller.documentId = "another";
    controller.selectionState.clear();
    controller.selectOnMap(points[1]);
    finish();
    assert.equal(await deletion, false);
    assert.deepEqual([...controller.selection], ["point-b"]);

});

test("moving a type-scoped selection keeps it on failure or stale completion", async () => {

    const {controller, operations} = fixture();
    controller.selectAll("document", "polyline");
    controller.editor.dirty.add("polyline-one");
    assert.equal(await controller.moveSelection("other"), false);
    assert.equal(operations.length, 0);
    controller.editor.dirty.clear();
    controller.mutate = async () => { throw new Error("Write failed"); };
    assert.equal(await controller.moveSelection("other"), false);
    assert.equal(controller.scope, "document");
    assert.equal(controller.selectionState.kind, "polyline");
    let finish;
    controller.mutate = () => new Promise((resolve) => { finish = resolve; });
    const pending = controller.moveSelection("other");
    controller.documentId = "new-document";
    finish();
    assert.equal(await pending, false);
    assert.equal(controller.scope, "document");

});

test("moving a point scope sends exclusions and clears only after success", async () => {

    const {controller, operations} = fixture();
    controller.selectAll("document", "point");
    controller.selectionState.excluded.add("point-b");
    assert.equal(await controller.moveSelection("other"), true);
    assert.deepEqual(operations, [{action: "move", scope: "document", kind: "point", ids: [], excludedIds: ["point-b"], groupId: "other"}]);
    assert.equal(controller.scope, null);
    assert.equal(controller.selectionState.kind, null);
    assert.equal(await controller.moveSelection("other"), true);

});
