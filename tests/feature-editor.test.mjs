/**
 * Element registration and editor draft/async boundaries, independent of the map/server.
 */
import assert from "node:assert/strict";
import test from "node:test";

globalThis.HTMLElement = class {};
const registry = new Map();
globalThis.customElements = {define: (name, element) => registry.set(name, element)};
const {FeatureEditor} = await import("../static/feature-editor.js");

test("feature-editor registers as an autonomous custom element", () => {

    assert.equal(registry.get("feature-editor"), FeatureEditor);
    assert.ok(FeatureEditor.prototype instanceof HTMLElement);

});

test("unsaved row drafts guard paging and closing without invoking data ports", async () => {

    const editor = Object.create(FeatureEditor.prototype);
    editor.dirty = new Set(["point-one"]);
    editor.elements = {"features-status": {textContent: ""}};
    editor.request = () => { throw new Error("Should not fetch"); };
    editor.dialog = {open: true, close() { this.open = false; }};
    await editor.page(2);
    assert.match(editor.elements["features-status"].textContent, /Save or discard/);
    editor.close();
    assert.equal(editor.dialog.open, true);
    editor.reset();
    assert.equal(editor.dialog.open, false);
    assert.equal(editor.dirty.size, 0);

});

test("reset invalidates an outstanding editor page and prevents stale rendering", async () => {

    const editor = Object.create(FeatureEditor.prototype);
    editor.dirty = new Set();
    editor.elements = {"features-status": {textContent: ""}, "features-table": {inert: false}};
    editor.dialog = {open: true, close() { this.open = false; }};
    let finish;
    editor.request = () => new Promise((resolve) => { finish = resolve; });
    const pending = editor.page(1);
    editor.reset();
    finish({items: [{id: "stale"}]});
    await pending;
    assert.equal(editor.rows, undefined);
    assert.equal(editor.elements["features-table"].inert, false);

});

test("a stale page completion cannot enable a newer pending page", async () => {

    const editor = Object.create(FeatureEditor.prototype);
    editor.dirty = new Set();
    editor.elements = {"features-status":{textContent:""},"features-table":{inert:false}};
    editor.dialog = {open:true,close(){this.open=false;}};
    const waiting = [];
    const signals = [];
    editor.request = (query,signal) => {

        signals.push(signal);

        return new Promise((resolve) => waiting.push(resolve));

    };
    const first = editor.page(1);
    const second = editor.page(2);
    assert.equal(signals[0].aborted,true);
    waiting[0]({items:[]});
    await first;
    assert.equal(editor.elements["features-table"].inert,true);
    editor.reset();
    waiting[1]({items:[]});
    await second;
    assert.equal(editor.elements["features-table"].inert,false);

});

test("point rows display four decimals while saving exact unchanged and edited coordinates", async () => {

    class Element extends EventTarget {

        constructor(tag) {

            super();
            this.tag = tag;
            this.children = [];
            this.attributes = {};
            this.classList = {add() {}};
            this.value = "";

        }

        append(...children) { for (const child of children) { this.children.push(child); child.parent = this; } }
        setAttribute(name, value) { this.attributes[name] = value; }
        set value(value) { this.inputValue = String(value); }
        get value() { return this.inputValue; }
        get lastElementChild() { return this.children.at(-1); }
        get firstElementChild() { return this.children[0]; }
        remove() { if (this.parent) this.parent.children = this.parent.children.filter((child) => child !== this); }
        replaceWith() {}

    }

    const previousDocument = globalThis.document;
    globalThis.document = {createElement: (tag) => new Element(tag)};

    try {

        const editor = Object.create(FeatureEditor.prototype);
        const writes = [];
        Object.assign(editor, {dirty: new Set(), selectionState: {includes: () => false}, elements: {"features-body": new Element("tbody")}, message() {}, mutate: async (operation) => writes.push(operation), page: async () => {}});
        const record = {id: "point-1", type: "point", name: "Point 1", coordinates: [852812.595506, 519869.3007309, 8.123456], crs: "EPSG:7599", color: "#ffffff", fill: "#ff0000", visible: true};
        const row = editor.renderRow(record);
        const inputs = row.children.flatMap((cell) => cell.children).filter((element) => element.tag === "input");
        const field = (name) => inputs.find((input) => input.attributes["aria-label"] === `Point 1 ${name}`);
        assert.equal(field("X").value, "852812.5955");
        assert.equal(field("Y").value, "519869.3007");
        assert.equal(field("Z").value, "8.123456");
        field("label").value = "Renamed";
        field("label").dispatchEvent(new Event("input"));
        row.lastElementChild.children[0].dispatchEvent(new Event("click"));
        await new Promise((resolve) => setImmediate(resolve));
        assert.deepEqual(writes[0].items[0].coordinates, record.coordinates);

        const editedRow = editor.renderRow(record);
        const editedInputs = editedRow.children.flatMap((cell) => cell.children).filter((element) => element.tag === "input");
        const x = editedInputs.find((input) => input.attributes["aria-label"] === "Point 1 X");
        x.value = "852812.1234567";
        x.dispatchEvent(new Event("input"));
        x.dispatchEvent(new Event("blur"));
        assert.equal(x.value, "852812.1235");
        editedRow.lastElementChild.children[0].dispatchEvent(new Event("click"));
        await new Promise((resolve) => setImmediate(resolve));
        assert.deepEqual(writes[1].items[0].coordinates, [852812.1234567, 519869.3007309, 8.123456]);

    } finally {

        globalThis.document = previousDocument;

    }

});
