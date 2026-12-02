/**
 * Verify culvert input conversions used when toggling US customary and SI units.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {convertValue, measuredArea, roundForInput, unitLabel} from "../static/culvert-units.js";

test("unit toggles convert lengths, areas and intensities both ways", () => {

    assert.equal(roundForInput(convertValue("100", "length", "US", "SI")), 30.48);
    assert.equal(roundForInput(convertValue(10, "area", "US", "SI")), 4.04686);
    assert.equal(roundForInput(convertValue(25.4, "intensity", "SI", "US")), 1);
    assert.equal(roundForInput(convertValue(convertValue(7.5, "depth", "US", "SI"), "depth", "SI", "US")), 7.5);

});

test("blank values and unchanged systems are returned untouched", () => {

    assert.equal(convertValue("", "length", "US", "SI"), "");
    assert.equal(convertValue("12", "length", "SI", "SI"), "12");

});

test("measured map areas convert from CRS units to display area units", () => {

    assert.equal(measuredArea(10000, "metre", "SI"), 1);
    assert.equal(roundForInput(measuredArea(43560, "foot", "US")), 1);
    assert.equal(measuredArea(1, "degrees", "SI"), null);
    assert.equal(unitLabel("area", "US"), "ac");

});
