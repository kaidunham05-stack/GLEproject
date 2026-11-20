/**
 * Browser refresh guards retry safely while saving, drafting or restarting.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {BrowserReload} from "../static/browser-reload.js";

test("changed versions refresh only after save preparation succeeds", async () => {

    let refreshed = 0;
    let allowed = false;
    const watcher = new BrowserReload({version: "old", fetchVersion: async () => ({enabled: true, version: "new"}), prepare: async () => allowed, refresh: () => { refreshed++; }});
    await watcher.check();
    assert.equal(refreshed, 0);
    allowed = true;
    await watcher.check();
    assert.equal(refreshed, 1);

});

test("server downtime and failed saves are retried, unchanged versions do nothing", async () => {

    let calls = 0;
    const watcher = new BrowserReload({version: "same", fetchVersion: async () => { throw new Error("offline"); }, prepare: async () => { calls++; }, refresh: () => { throw new Error("Unexpected refresh"); }});
    await watcher.check();
    watcher.fetchVersion = async () => ({enabled: true, version: "same"});
    await watcher.check();
    assert.equal(calls, 0);
    watcher.fetchVersion = async () => ({enabled: true, version: "changed"});
    watcher.prepare = async () => { throw new Error("save failed"); };
    await watcher.check();
    assert.equal(watcher.running, false);

});
