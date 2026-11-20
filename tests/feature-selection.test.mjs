/**
 * Whole-scope selection with exclusions must work without downloading members.
 */
import assert from "node:assert/strict";
import test from "node:test";
import {FeatureSelection} from "../static/feature-selection.js";

test("layer and document selections preserve exclusions across unloaded pages", () => {

    const selection = new FeatureSelection();
    const one = {id: "point-one", groupId: "layer"};
    const unseen = {id: "point-unseen", groupId: "layer"};
    const other = {id: "point-other", groupId: "other"};
    selection.all("layer");
    selection.toggle(one, false);
    assert.equal(selection.includes(one), false);
    assert.equal(selection.includes(unseen), true);
    assert.equal(selection.includes(other), false);
    selection.toggle(other, true);
    assert.deepEqual(selection.payload(), {ids: [other.id], scope: "layer", excludedIds: [one.id]});
    selection.all("document");
    selection.toggle(unseen, false);
    assert.equal(selection.includes(other), true);
    assert.equal(selection.includes(unseen), false);
    selection.clear();
    assert.equal(selection.includes(other), false);

});

test("type-scoped document selections include hidden features, exclusions and explicitly added other types", () => {

    const selection = new FeatureSelection();
    const point = {id: "point-a", type: "point", groupId: "one", visible: false};
    const otherPoint = {id: "point-b", type: "point", groupId: "two"};
    const segment = {id: "polyline-a", type: "polyline", groupId: "two"};
    selection.all("document", "point");
    assert.equal(selection.includes(point), true);
    assert.equal(selection.includes(otherPoint), true);
    assert.equal(selection.includes(segment), false);
    assert.equal(selection.includes({id: "cluster:one", type: "cluster", groupId: "one"}), true);
    selection.toggle(point, false);
    selection.toggle(segment, true);
    assert.deepEqual(selection.payload(), {ids: ["polyline-a"], scope: "document", excludedIds: ["point-a"], kind: "point"});
    assert.equal(selection.includes(point), false);
    assert.equal(selection.includes(segment), true);
    selection.all("document", "polyline");
    assert.equal(selection.includes(point), false);
    assert.equal(selection.includes(segment), true);
    selection.clear();
    assert.equal(selection.kind, null);

});
