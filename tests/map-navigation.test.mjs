/**
 * Verify mouse-button navigation and coordinate picking without browser input.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {ImageMap} from "../static/map.js";

function createNavigationMap() {

    const listeners = new Map();
    const points = [];
    const canvas = {
        clientWidth: 800,
        clientHeight: 600,
        getContext: () => ({}),
        addEventListener: (name, handler) => listeners.set(name, handler),
        getBoundingClientRect: () => ({left: 0, top: 0}),
        focus() {},
        setPointerCapture() {},
        parentElement: {classList: {add() {}, remove() {}}},
    };
    globalThis.document = {createElement: () => ({getContext: () => ({})})};
    globalThis.ResizeObserver = class { observe() {} };
    globalThis.requestAnimationFrame = () => 1;
    const map = new ImageMap(canvas, {onPoint: (point) => points.push(point), minLevel: -32, maxLevel: 24});
    map.view = {baseResolution: 1};
    map.center = [1000, 2000];
    map.resolution = 2;

    return {map, points, listeners};

}

function pointer(type, button, x, y, pointerType = "mouse") {

    return {type, button, clientX: x, clientY: y, pointerType, pointerId: 1, preventDefault() { this.prevented = true; }};

}

test("middle dragging pans and middle clicking never selects a point", () => {

    const {map, points, listeners} = createNavigationMap();
    const down = pointer("pointerdown", 1, 400, 300);
    map.pointerDown(down);
    map.pointerMove(pointer("pointermove", 1, 440, 320));
    map.pointerEnd(pointer("pointerup", 1, 440, 320));
    assert.deepEqual(map.center, [920, 2040]);
    assert.deepEqual(points, []);
    assert.equal(down.prevented, true);
    map.pointerDown(pointer("pointerdown", 1, 400, 300));
    map.pointerEnd(pointer("pointerup", 1, 400, 300));
    assert.deepEqual(points, []);

    for (const type of ["mousedown", "auxclick"]) {

        const event = pointer(type, 1, 400, 300);
        listeners.get(type)(event);
        assert.equal(event.prevented, true);

    }

});

test("left clicking picks coordinates while left dragging does not pan or pick", () => {

    const {map, points} = createNavigationMap();
    map.pointerDown(pointer("pointerdown", 0, 410, 310));
    map.pointerEnd(pointer("pointerup", 0, 410, 310));
    assert.deepEqual(points, [[1020, 1980]]);
    map.pointerDown(pointer("pointerdown", 0, 400, 300));
    map.pointerMove(pointer("pointermove", 0, 440, 320));
    map.pointerEnd(pointer("pointerup", 0, 440, 320));
    assert.deepEqual(map.center, [1000, 2000]);
    assert.equal(points.length, 1);

});

test("touch dragging still pans and cancellation never selects a point", () => {

    const {map, points} = createNavigationMap();
    map.pointerDown(pointer("pointerdown", 0, 400, 300, "touch"));
    map.pointerMove(pointer("pointermove", 0, 430, 310, "touch"));
    map.pointerEnd(pointer("pointerup", 0, 430, 310, "touch"));
    assert.deepEqual(map.center, [940, 2020]);
    assert.deepEqual(points, []);
    map.pointerDown(pointer("pointerdown", 0, 400, 300));
    map.pointerEnd(pointer("pointercancel", 0, 400, 300));
    assert.deepEqual(points, []);

});

test("image hit testing follows paint order and ignores hidden images and empty space", () => {

    const {map} = createNavigationMap();
    const bottom = {id: "bottom", bounds: [800, 1800, 1200, 2200], visible: true};
    const top = {id: "top", bounds: [900, 1900, 1100, 2100], visible: true};
    const hidden = {...top, id: "hidden", visible: false};
    map.layers = [bottom, top, hidden];
    assert.equal(map.imageAt([1000, 2000]), top);
    assert.equal(map.imageAt([850, 2000]), bottom);
    assert.equal(map.imageAt([1201, 2000]), null);

});

test("control clicking selects an image without picking coordinates or panning", () => {

    const {map, points} = createNavigationMap();
    const image = {id: "image", bounds: [800, 1800, 1200, 2200], visible: true};
    const selected = [];
    map.layers = [image];
    map.options.onImageSelect = (entry) => selected.push(entry.id);
    const down = {...pointer("pointerdown", 0, 400, 300), ctrlKey: true};
    map.pointerDown(down);
    map.pointerEnd(pointer("pointerup", 0, 400, 300));
    assert.deepEqual(selected, ["image"]);
    assert.deepEqual(points, []);
    assert.deepEqual(map.center, [1000, 2000]);

    map.pointerDown(down);
    map.pointerMove(pointer("pointermove", 0, 420, 300));
    map.pointerEnd(pointer("pointerup", 0, 420, 300));
    map.pointerDown({...down, clientX: 0});
    map.pointerEnd(pointer("pointerup", 0, 0, 300));
    assert.deepEqual(selected, ["image"]);
    assert.deepEqual(points, []);

});

test("map context menus report the clicked image and never pick coordinates", () => {

    const {map, points, listeners} = createNavigationMap();
    const image = {id: "image", bounds: [800, 1800, 1200, 2200], visible: true};
    const opened = [];
    map.layers = [image];
    map.options.onImageContextMenu = (event, entry) => opened.push(entry);
    const event = pointer("contextmenu", 2, 400, 300);
    listeners.get("contextmenu")(event);
    assert.equal(event.prevented, true);
    assert.deepEqual(opened, [image]);
    assert.deepEqual(points, []);

});

test("Fit frames the union of visible imagery inside the unobstructed map area", () => {

    const {map} = createNavigationMap();
    const viewport = {left: 0, top: 50, width: 500, height: 550};
    map.options.getFitViewport = () => viewport;
    map.setLayers(map.view, [
        {bounds: [100, 100, 200, 200], visible: true},
        {bounds: [300, 250, 500, 400], visible: true},
        {bounds: [-10000, -10000, 10000, 10000], visible: false},
    ]);
    map.fitAll();
    const expectedResolution = 400 / (500 * 0.84);
    assert.equal(map.resolution, expectedResolution);
    assert.deepEqual(map.mapPoint([250, 325]), [300, 250]);
    const [viewWest, viewNorth] = map.mapPoint([0, 50]);
    const [viewEast, viewSouth] = map.mapPoint([500, 600]);
    assert.ok(viewWest < 100 && viewEast > 500);
    assert.ok(viewSouth < 100 && viewNorth > 400);

});

test("Fit with all imagery hidden leaves the viewport unchanged", () => {

    const {map} = createNavigationMap();
    map.setLayers(map.view, [{bounds: [0, 0, 100, 100], visible: false}]);
    map.fitAll();
    assert.deepEqual(map.center, [1000, 2000]);
    assert.equal(map.resolution, 2);

});

test("point placement accepts repeated clicks, ignores Enter and middle pan, and Escape does not remove document points", () => {

    const {map, points} = createNavigationMap();
    map.addingPoint = true;

    for (const [x, y] of [[400, 300], [450, 350]]) {

        map.pointerDown(pointer("pointerdown", 0, x, y));
        map.pointerEnd(pointer("pointerup", 0, x, y));

    }

    assert.equal(points.length, 2);
    map.keyDown({key: "Enter", preventDefault() {}});
    assert.equal(points.length, 2);
    map.pointerDown(pointer("pointerdown", 1, 400, 300));
    map.pointerMove(pointer("pointermove", 1, 450, 350));
    map.pointerEnd(pointer("pointerup", 1, 450, 350));
    assert.equal(points.length, 2);
    const record = {id: "point-test", type: "point", position: [1000, 2000], bounds: [1000, 2000, 1000, 2000], visible: true};
    map.setLayers(map.view, [record]);
    map.keyDown({key: "Escape", preventDefault() {}});
    assert.equal(points.at(-1), null);
    assert.deepEqual(map.documentPoints, [record]);

});

test("visible point hit testing takes priority over imagery and lone point Fit keeps a usable scale", () => {

    const {map} = createNavigationMap();
    const point = {id: "point-test", type: "point", position: [1000, 2000], bounds: [1000, 2000, 1000, 2000], visible: true};
    const image = {id: 1, bounds: [900, 1900, 1100, 2100], visible: true};
    map.setLayers(map.view, [point, image]);
    assert.equal(map.imageAt([1005, 2000]), point);
    assert.equal(map.imageAt([1050, 2000]), image);
    map.setLayers(map.view, [{...point, visible: false}, image]);
    assert.equal(map.imageAt([1000, 2000]), image);
    map.setLayers(map.view, [point]);
    map.fitAll();
    assert.equal(map.resolution, 2);
    assert.deepEqual(map.center, [1000, 2000]);

});
