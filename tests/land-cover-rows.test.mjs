/**
 * Land cover rows sent to the culvert workflow always add to exactly 100%.
 */
import assert from "node:assert/strict";
import test from "node:test";
import {acres, workflowPercentages} from "../static/land-cover-rows.js";

test("rounded percentages add to 100 with the remainder on the largest row", () => {

    const rows = workflowPercentages([{landCover: "Pavement", percent: 33.34}, {landCover: "Lawn", percent: 33.33}, {landCover: "Woods", percent: 33.33}]);
    const total = rows.reduce((sum, row) => sum + row.percent, 0);
    assert.equal(Math.round(total * 10) / 10, 100);
    assert.deepEqual(rows.map((row) => row.landCover), ["Pavement", "Lawn", "Woods"]);
    assert.equal(rows[0].percent, 33.4);

});

test("slivers that round to zero are dropped", () => {

    const rows = workflowPercentages([{landCover: "Lawn", percent: 99.97}, {landCover: "Roofs", percent: 0.03}]);
    assert.deepEqual(rows, [{landCover: "Lawn", percent: 100}]);

});

test("square metres convert to acres", () => {

    assert.ok(Math.abs(acres(4046.8564224) - 1) < 1e-12);

});
