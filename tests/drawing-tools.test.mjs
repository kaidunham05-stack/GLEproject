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

test("tracing a drainage area hands the closed polygon over and paint mode repeats", () => {

    globalThis.document = new EventTarget();
    globalThis.window = new EventTarget();
    const ids = ["measure-distance","measure-area","measure-radius","add-point","add-polyline","measure-menu","add-menu","last-point","map","trace-drainage","drainage-menu"];
    const elements = Object.fromEntries(ids.map((id) => [id,Object.assign(new EventTarget(),{setAttribute(){},hidePopover(){},focus(){}})]));
    const viewer = {polylineDraft:[],redraw(){},resolution:1};
    const drawn = [];
    const tools = new DrawingTools({viewer,elements,mapInfo:() => ({definition:"EPSG:7599",crs:{units:"US survey foot"}}),groupId:() => "layer",features:() => ({}),available:() => true,showPoint(){},units:{},onPolygon:(type,points,crs) => drawn.push({type,points,crs})});
    elements["trace-drainage"].dispatchEvent(new Event("click"));
    assert.equal(tools.mode,"trace");

    for (const point of [[0,0],[1000,0],[1000,1000],[0,1000]]) tools.handlePoint(point);

    assert.match(elements["last-point"].textContent,/22\.96 ac/);
    tools.handlePoint([0.5,0.5]);
    assert.equal(drawn.length,1);
    assert.equal(drawn[0].type,"trace");
    assert.equal(drawn[0].points.length,4);
    assert.equal(tools.mode,"none");
    tools.activate("paint","Roofs");

    for (const point of [[0,0],[10,0],[10,10]]) tools.handlePoint(point);

    const enter = new Event("keydown");
    Object.defineProperty(enter,"key",{value:"Enter"});
    document.dispatchEvent(enter);
    assert.equal(drawn.at(-1).type,"paint");
    assert.equal(tools.mode,"paint");
    assert.equal(viewer.measurement.points.length,0);
    tools.dispose();

});

test("placing a culvert takes the inlet then the outlet and hands both over", () => {

    globalThis.document = new EventTarget();
    globalThis.window = new EventTarget();
    const ids = ["measure-distance","measure-area","measure-radius","add-point","add-polyline","measure-menu","add-menu","last-point","map","trace-drainage","place-culvert","drainage-menu"];
    const elements = Object.fromEntries(ids.map((id) => [id,Object.assign(new EventTarget(),{setAttribute(){},hidePopover(){},focus(){}})]));
    const viewer = {polylineDraft:[],redraw(){},resolution:1};
    const placed = [];
    const tools = new DrawingTools({viewer,elements,mapInfo:() => ({definition:"EPSG:7599",crs:{units:"US survey foot"}}),groupId:() => "layer",features:() => ({}),available:() => true,showPoint(){},units:{},onPolygon:(type,points,crs) => placed.push({type,points,crs})});
    elements["place-culvert"].dispatchEvent(new Event("click"));
    tools.handlePoint([10,20]);
    assert.equal(placed.length,0);
    assert.match(elements["last-point"].textContent,/outlet/);
    tools.handlePoint([60,20]);
    assert.deepEqual(placed,[{type:"culvert",points:[[10,20],[60,20]],crs:"EPSG:7599"}]);
    assert.equal(tools.mode,"none");
    tools.dispose();

});
