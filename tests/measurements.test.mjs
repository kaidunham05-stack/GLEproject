/**
 * Verify click-driven geometry, invalid-input recovery, and transient drawing.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {Measurement, circleThroughThree, drawMeasurement, polygonArea, simplePolygon} from "../static/measurements.js";

test("distance accumulates clicked segments and allows returning to an earlier point", () => {

    const distance = new Measurement("distance");
    distance.add([0, 0]);
    assert.equal(distance.value, null);
    distance.add([3, 4]);
    assert.equal(distance.value, 5);
    distance.add([6, 8]);
    assert.equal(distance.value, 10);
    distance.add([0, 0]);
    assert.equal(distance.value, 20);
    assert.ok(distance.add([0, 0]));
    assert.equal(distance.value, 20);

});

test("area rejects self-crossing vertices without changing accepted points or result", () => {

    const area = new Measurement("area");
    area.add([0, 0]);
    area.add([4, 0]);
    assert.equal(area.value, null);
    area.add([0, 4]);
    assert.equal(area.value, 8);
    assert.ok(area.add([4, 4]).includes("cannot cross"));
    assert.equal(area.points.length, 3);
    assert.equal(area.value, 8);
    area.add([-2, 2]);
    assert.equal(area.value, 12);
    area.add([0, 0], 0.1);
    assert.equal(area.closed, true);
    area.add([10, 10]);
    assert.equal(area.value, null);
    assert.deepEqual(area.points, [[10, 10]]);

});

test("simple polygons exclude crossing, touching, overlapping and repeated edges", () => {

    assert.equal(simplePolygon([[0, 0], [4, 0], [4, 4], [2, 2], [0, 4]]), true);
    assert.equal(simplePolygon([[0, 0], [4, 4], [0, 4], [4, 0]]), false);
    assert.equal(simplePolygon([[0, 0], [4, 0], [2, 0], [0, 4]]), false);
    assert.equal(simplePolygon([[0, 0], [4, 0], [4, 4], [0, 0]]), false);
    assert.equal(simplePolygon([[0, 0], [4, 0], [4, 4], [2, 0], [0, 4]]), false);

});

test("area and three-point radius remain stable at large projected coordinate offsets", () => {

    const offset = ([x, y]) => [850000 + x, 520000 + y];
    const square = [[0, 0], [10, 0], [10, 10], [0, 10]].map(offset);
    assert.equal(polygonArea(square), 100);
    assert.equal(polygonArea([...square].reverse()), 100);
    const circle = circleThroughThree([[5, 0], [0, 5], [-5, 0]].map(offset));
    assert.deepEqual(circle, {center: [850000, 520000], radius: 5});

});

test("radius needs three distinct noncollinear clicks and recovers from an invalid third click", () => {

    const radius = new Measurement("radius");
    radius.add([0, 0]);
    radius.add([4, 0]);
    assert.equal(radius.value, null);
    assert.ok(radius.add([8, 0]).includes("collinear"));
    assert.equal(radius.points.length, 2);
    radius.add([4, 3]);
    assert.equal(radius.value, 2.5);
    assert.deepEqual(radius.circle.center, [2, 1.5]);
    radius.add([10, 10]);
    assert.equal(radius.points.length, 1);
    assert.equal(radius.circle, null);

});

test("radius draws the circle and points without connecting the defining points", () => {

    const radius = new Measurement("radius");
    const lines = [];
    const arcs = [];
    const context = {save() {}, restore() {}, beginPath() {}, moveTo() {}, lineTo(...point) { lines.push(point); }, arc(...values) { arcs.push(values); }, stroke() {}, fill() {}};
    radius.add([0, 0]);
    radius.add([4, 0]);
    drawMeasurement(context, radius, 0, 10, 1);
    assert.deepEqual(lines, []);
    assert.equal(arcs.length, 2);
    arcs.length = 0;
    radius.add([4, 3]);
    drawMeasurement(context, radius, 0, 10, 1);
    assert.deepEqual(lines, []);
    assert.equal(arcs.length, 4);
    assert.equal(arcs[0][2], 2.5);

});

test("redrawing a measurement changes neither clicked points nor the result and areas have green fill", () => {

    const area = new Measurement("area");
    area.add([0, 0]);
    area.add([10, 0]);
    area.add([10, 10]);
    const before = JSON.stringify(area);
    const fills = [];
    const context = {save() {}, restore() {}, beginPath() {}, closePath() {}, moveTo() {}, lineTo() {}, arc() {}, stroke() {}, fill() { fills.push(this.fillStyle); }};
    drawMeasurement(context, area, -10, 20, 1);
    drawMeasurement(context, area, 0, 40, 2);
    assert.equal(JSON.stringify(area), before);
    assert.ok(fills.includes("rgba(155, 220, 135, 0.35)"));

});
