/**
 * Vertex drafts preserve exact source coordinates, validate and never save independently.
 */
import assert from "node:assert/strict";
import test from "node:test";

globalThis.HTMLElement = class {};
globalThis.customElements = {define() {}};
const {VertexEditor, validateVertices} = await import("../static/vertex-editor.js");

test("vertex validation reports invalid rows across pages and rejects degenerate lines", () => {

    assert.match(validateVertices([[1, 2, 0]]), /2–10000/);
    assert.match(validateVertices([[1, 2, 0], [1, 2, 0]]), /distinct/);
    const vertices = Array.from({length: 30}, (_, index) => [index, index * 2, 0]);
    vertices[28][1] = NaN;
    assert.match(validateVertices(vertices), /Vertex 29/);
    vertices[28][1] = Infinity;
    assert.match(validateVertices(vertices), /finite/);
    vertices[28][1] = 56.123456789;
    assert.equal(validateVertices(vertices), "");

});

test("Apply validates without losing the draft, returns an isolated copy and closes", () => {

    const editor = Object.create(VertexEditor.prototype);
    let applied;
    editor.vertices = [[1.123456789, 2, 3], [4, NaN, 6]];
    editor.status = {};
    editor.dialog = {close() { this.closed = true; }};
    editor.onApply = (coordinates) => { applied = coordinates; };
    editor.apply();
    assert.equal(applied, undefined);
    assert.equal(editor.vertices.length, 2);
    assert.match(editor.status.textContent, /Vertex 2/);
    editor.vertices[1][1] = 5;
    const original = editor.vertices;
    editor.apply();
    assert.deepEqual(applied, [[1.123456789, 2, 3], [4, 5, 6]]);
    original[0][0] = 99;
    assert.equal(applied[0][0], 1.123456789);
    assert.equal(editor.dialog.closed, true);
    assert.equal(editor.onApply, null);

});

test("Cancel/reset discards local geometry and stale apply callbacks", () => {

    const editor = Object.create(VertexEditor.prototype);
    editor.dialog = {close() {}};
    editor.vertices = [[1, 2, 3], [4, 5, 6]];
    editor.onApply = () => { throw new Error("Cancelled edits must not apply"); };
    editor.reset();
    assert.deepEqual(editor.vertices, []);
    assert.equal(editor.onApply, null);

});
