/**
 * Drawing tool transitions and asynchronous completion cannot destroy a newer draft.
 */
import assert from "node:assert/strict";
import test from "node:test";
import {DrawingTools} from "../static/drawing-tools.js";

function toolsFixture(add = async () => true) {

    globalThis.document = new EventTarget();
    globalThis.window = new EventTarget();
    const elements = Object.fromEntries(["measure-distance","measure-area","measure-radius","add-point","add-polyline","measure-menu","add-menu","last-point","map"].map((id) => [id,Object.assign(new EventTarget(),{setAttribute(){},hidePopover(){},focus(){}})]));
    const viewer = {polylineDraft:[],redraw(){},resolution:1};
    const tools = new DrawingTools({viewer,elements,mapInfo:() => ({definition:"EPSG:3857",crs:{units:"metre"}}),groupId:() => "layer",features:() => ({add}),available:() => true,showPoint(){},units:{metre:"m"}});

    return {tools,viewer,elements};

}

test("tool switching clears temporary geometry and Escape ends repeat placement", () => {

    const {tools,viewer} = toolsFixture();
    tools.activate("distance");
    tools.handlePoint([0,0]);
    tools.handlePoint([3,4]);
    assert.equal(viewer.measurement.value,5);
    tools.activate("polyline");
    assert.equal(viewer.measurement,null);
    tools.handlePoint([1,2]);
    assert.equal(viewer.polylineDraft.length,1);
    const event = new Event("keydown");
    Object.defineProperty(event,"key",{value:"Escape"});
    document.dispatchEvent(event);
    assert.equal(tools.mode,"none");
    assert.equal(viewer.polylineDraft.length,0);
    tools.dispose();

});

test("failed saves retain a polyline and late completions cannot clear a new draft", async () => {

    let finish;
    const {tools,viewer} = toolsFixture(() => new Promise((resolve) => {finish=resolve;}));
    tools.activate("polyline");
    tools.handlePoint([0,0]);
    tools.handlePoint([10,10]);
    const failed = tools.finishPolyline();
    finish(false);
    await failed;
    assert.equal(viewer.polylineDraft.length,2);
    const saving = tools.finishPolyline();
    tools.activate("polyline");
    finish(true);
    await saving;
    tools.handlePoint([20,20]);
    assert.deepEqual(viewer.polylineDraft,[[20,20]]);
    tools.dispose();

});
