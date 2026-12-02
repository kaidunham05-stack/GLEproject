/**
 * Verify that dropped connections get a restart hint and server errors pass through.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {explainError} from "../static/culvert-messages.js";

test("a dropped connection explains how to restart the app", () => {

    assert.match(explainError(new TypeError("Failed to fetch")), /python3 app\.py/);
    assert.match(explainError(new Error("Load failed")), /Lost connection/);

});

test("server validation messages are shown unchanged", () => {

    const message = "Confirm the rainfall table units in step 5 before calculating.";

    assert.equal(explainError(new Error(message)), message);

});
