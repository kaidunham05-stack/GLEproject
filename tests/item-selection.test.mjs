/**
 * Verify item selection using the order displayed in a layer's list.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {selectAllItems, selectItems} from "../static/item-selection.js";

const IDS = ["d", "c", "b", "a"];

test("ordinary selection replaces the previous selection without mutating it", () => {

    const previous = new Set(["d", "c"]);
    assert.deepEqual([...selectItems(IDS, previous, "b")], ["b"]);
    assert.deepEqual([...previous], ["d", "c"]);

});

test("control selection adds and removes individual items", () => {

    const selected = selectItems(IDS, new Set(["d"]), "b", {toggle: true});
    assert.deepEqual([...selected], ["d", "b"]);
    assert.deepEqual([...selectItems(IDS, selected, "d", {toggle: true})], ["b"]);

});

test("shift selects an inclusive range in either direction in displayed order", () => {

    assert.deepEqual([...selectItems(IDS, new Set(["a"]), "b", {range: true, anchor: "d"})], ["d", "c", "b"]);
    assert.deepEqual([...selectItems(IDS, new Set(), "d", {range: true, anchor: "b"})], ["d", "c", "b"]);

});

test("control shift extends selection and missing anchors fall back to one item", () => {

    const selected = selectItems(IDS, new Set(["a"]), "c", {toggle: true, range: true, anchor: "d"});
    assert.deepEqual([...selected], ["a", "d", "c"]);
    assert.deepEqual([...selectItems(IDS, selected, "b", {range: true, anchor: "missing"})], ["b"]);

});

test("select all scopes include hidden items while preserving the source collection", () => {

    const items = [{id: 1, groupId: "background", visible: true}, {id: 2, groupId: "review", visible: false}, {id: 3, groupId: "background", visible: false}];
    assert.deepEqual([...selectAllItems(items, "background")], [1, 3]);
    assert.deepEqual([...selectAllItems(items)], [1, 2, 3]);
    assert.deepEqual([...selectAllItems(items, "missing")], []);
    assert.deepEqual([...selectAllItems([])], []);
    assert.equal(items[1].visible, false);
    assert.equal(items[2].visible, false);

});
