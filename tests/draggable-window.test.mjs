/**
 * Window movement leaves input controls alone and clamps dialogs to the viewport.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {makeDraggable, windowPosition} from "../static/draggable-window.js";

test("window bounds keep the entire dialog reachable, including oversized windows", () => {

    assert.deepEqual(windowPosition(-40, 900, 300, 200, 1000, 700), [0, 500]);
    assert.deepEqual(windowPosition(900, -30, 300, 200, 1000, 700), [700, 0]);
    assert.deepEqual(windowPosition(20, 20, 1100, 800, 1000, 700), [0, 0]);

});

test("empty-space dragging captures one pointer, ignores fields and cleans up on abort", () => {

    const listeners = new Map();
    const element = {style: {}, classList: {add() {}, remove() {}}, addEventListener: (name, handler) => listeners.set(name, handler), getBoundingClientRect: () => ({left: 100, top: 100, right: 400, bottom: 300, width: 300, height: 200}), setPointerCapture(id) { this.pointer = id; }, hasPointerCapture(id) { return this.pointer === id; }, releasePointerCapture() { this.pointer = null; }};
    globalThis.window = {innerWidth: 1000, innerHeight: 700, addEventListener() {}};
    let disconnected = false;
    globalThis.ResizeObserver = class { observe() {} disconnect() { disconnected = true; } };
    const controller = new AbortController();
    makeDraggable(element, controller.signal);
    const event = {pointerId: 1, button: 0, clientX: 150, clientY: 120, target: {closest: () => null}, preventDefault() {}, stopPropagation() {}};
    listeners.get("pointerdown")({...event, target: {closest: () => ({})}});
    assert.equal(element.pointer, undefined);
    listeners.get("pointerdown")(event);
    listeners.get("pointermove")({...event, clientX: 350, clientY: 220});
    assert.equal(element.style.left, "300px");
    assert.equal(element.style.top, "200px");
    listeners.get("pointermove")({...event, pointerId: 2, clientX: 900});
    assert.equal(element.style.left, "300px");
    controller.abort();
    assert.equal(element.pointer, null);
    assert.equal(disconnected, true);

});
