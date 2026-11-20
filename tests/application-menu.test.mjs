/**
 * Menu listener lifecycle and keyboard navigation without application controllers.
 */
import assert from "node:assert/strict";
import test from "node:test";

globalThis.HTMLElement = class extends EventTarget { setAttribute() {} };
const registry = new Map();
globalThis.customElements = {define: (name, element) => registry.set(name, element)};
const {ApplicationMenu} = await import("../static/application-menu.js");
globalThis.document = Object.assign(new EventTarget(), {querySelector: () => null});

test("application-menu registers and reconnects without duplicate listeners", () => {

    assert.equal(registry.get("application-menu"), ApplicationMenu);
    const menu = new ApplicationMenu();
    menu.connectedCallback();
    const listeners = menu.listeners;
    menu.connectedCallback();
    assert.equal(menu.listeners, listeners);
    menu.disconnectedCallback();
    assert.equal(listeners.signal.aborted, true);
    menu.connectedCallback();
    assert.notEqual(menu.listeners, listeners);
    menu.disconnectedCallback();

});

test("arrow navigation wraps within enabled direct children", () => {

    const element = new ApplicationMenu();
    let focused;
    const buttons = [0, 1, 2].map((index) => ({tagName: "BUTTON", disabled: index === 1, focus() { focused = index; }}));
    const menu = {id: "file-menu", children: buttons};
    element.closest = (selector) => selector === '[role="menu"]' ? menu : null;
    element.querySelector = () => null;
    document.activeElement = buttons[2];
    element.connectedCallback();
    const event = new Event("keydown", {cancelable: true});
    Object.defineProperty(event, "key", {value: "ArrowDown"});
    element.dispatchEvent(event);
    assert.equal(focused, 0);
    assert.equal(event.defaultPrevented, true);
    element.disconnectedCallback();

});

test("file shortcuts activate enabled commands and respect modal dialogs", () => {

    const element = new ApplicationMenu();
    let clicks = 0;
    let modal = false;
    const button = {disabled: false, click() { clicks += 1; }};
    element.querySelector = (selector) => selector === "#save-document" ? button : null;
    document.querySelector = () => modal ? {} : null;
    element.connectedCallback();

    function keydown(properties) {

        const event = new Event("keydown", {cancelable: true});
        Object.assign(event, {key: "s", ctrlKey: true, altKey: false, metaKey: false, shiftKey: false, repeat: false}, properties);
        document.dispatchEvent(event);
        return event;

    }

    assert.equal(keydown().defaultPrevented, true);
    assert.equal(clicks, 1);
    button.disabled = true;
    assert.equal(keydown().defaultPrevented, false);
    button.disabled = false;
    modal = true;
    assert.equal(keydown().defaultPrevented, false);
    modal = false;
    assert.equal(keydown({repeat: true}).defaultPrevented, false);
    assert.equal(keydown({shiftKey: true}).defaultPrevented, false);
    assert.equal(clicks, 1);
    element.disconnectedCallback();
    assert.equal(keydown().defaultPrevented, false);

});

test("selection and drawing shortcuts use enabled menu commands", () => {

    const element = new ApplicationMenu();
    const activated = [];
    const addButton = {disabled: false};
    const buttons = Object.fromEntries(["select-document-items", "select-layer-items", "select-none", "add-point", "add-polyline"].map((id) => [id, {disabled: false, click() { activated.push(id); }}]));
    element.querySelector = (selector) => selector === "#add-button" ? addButton : buttons[selector.slice(1)];
    document.querySelector = () => null;
    element.connectedCallback();

    function keydown(key, modifiers) {

        const event = new Event("keydown", {cancelable: true});
        Object.assign(event, {key, ctrlKey: false, altKey: false, metaKey: false, shiftKey: false, repeat: false}, modifiers);
        document.dispatchEvent(event);
        return event;

    }

    assert.equal(keydown("a", {ctrlKey: true}).defaultPrevented, true);

    for (const key of ["A", "D", "P", "L"]) {

        assert.equal(keydown(key, {altKey: true, shiftKey: true}).defaultPrevented, true);

    }

    assert.deepEqual(activated, ["select-document-items", "select-layer-items", "select-none", "add-point", "add-polyline"]);
    addButton.disabled = true;
    assert.equal(keydown("P", {altKey: true, shiftKey: true}).defaultPrevented, false);
    buttons["select-none"].disabled = true;
    assert.equal(keydown("D", {altKey: true, shiftKey: true}).defaultPrevented, false);
    document.closest = () => ({});
    assert.equal(keydown("a", {ctrlKey: true}).defaultPrevented, false);
    delete document.closest;
    assert.equal(activated.length, 5);
    element.disconnectedCallback();

});
