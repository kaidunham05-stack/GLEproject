/**
 * Check compositing with numerical samples independent of browser rendering.
 */
import assert from "node:assert/strict";
import test from "node:test";
import {ImageMap} from "../static/map.js";

const SAMPLE_X = [128, 384, 640];

class SampleCanvas {

    constructor() {

        this.clientWidth = 768;
        this.clientHeight = 256;
        this.context = new SampleContext();

    }

    getContext() {

        return this.context;

    }

    addEventListener() {}

}

class SampleContext {

    constructor() {

        this.globalAlpha = 1;
        this.globalCompositeOperation = "source-over";
        this.canvasCopies = 0;
        this.clearRect();

    }

    setTransform() {}

    clearRect() {

        this.pixels = SAMPLE_X.map(() => [0, 0, 0, 0]);

    }

    blend(index, source) {

        const destination = this.pixels[index];
        const alpha = source[3] * this.globalAlpha;

        if (this.globalCompositeOperation === "source-atop") {

            if (!destination[3]) return;

            const color = source.slice(0, 3).map((value, channel) => value * alpha + destination[channel] * (1 - alpha));
            this.pixels[index] = [...color, destination[3]];

            return;

        }

        const resultingAlpha = alpha + destination[3] * (1 - alpha);

        if (!resultingAlpha) return;

        const color = source.slice(0, 3).map((value, channel) => (value * alpha + destination[channel] * destination[3] * (1 - alpha)) / resultingAlpha);
        this.pixels[index] = [...color, resultingAlpha];

    }

    drawImage(image, ...destination) {

        if (image instanceof SampleCanvas) this.canvasCopies++;

        const [left, top, width, height] = destination.slice(-4);

        for (const [index, x] of SAMPLE_X.entries()) {

            const outsideRectangle = x < left || x >= left + width || 128 < top || 128 >= top + height;

            if (outsideRectangle) continue;

            const source = image instanceof SampleCanvas ? image.context.pixels[index] : image.color;
            this.blend(index, source);

        }

    }

    fillRect() {

        const channels = this.fillStyle.slice(1).match(/../g).map((value) => parseInt(value, 16));

        for (const index of SAMPLE_X.keys()) {

            this.blend(index, [...channels, 1]);

        }

    }

}

function createSampleMap() {

    globalThis.document = {createElement: () => new SampleCanvas()};
    globalThis.ResizeObserver = class { observe() {} };
    globalThis.window = {devicePixelRatio: 1};
    globalThis.requestAnimationFrame = () => 1;
    const canvas = new SampleCanvas();
    const map = new ImageMap(canvas, {tileSize: 256, minLevel: -32, maxLevel: 24, onFrame() {}});

    return {canvas, map};

}

test("one wash covers overlapping tiles uniformly and preserves empty space", () => {

    const {canvas, map} = createSampleMap();
    // Old saved color choices must not change the fixed white wash.
    const style = {visible: true, groupId: "background", groupWash: 50, washColor: "#ff0000"};
    const layers = [
        {...style, url: "/a", bounds: [0, -256, 512, 0]},
        {...style, url: "/b", bounds: [256, -256, 512, 0]},
    ];
    const image = {color: [100, 100, 100, 1]};

    for (const path of ["/a/tiles/0/0/0.png", "/a/tiles/0/1/0.png", "/b/tiles/0/1/0.png"]) {

        map.cache.set(path, {image});

    }

    map.center = [384, -128];
    map.setLayers({origin: [0, 0], baseResolution: 1}, layers);
    map.paint();
    assert.deepEqual(canvas.context.pixels, [[177.5, 177.5, 177.5, 1], [177.5, 177.5, 177.5, 1], [0, 0, 0, 0]]);
    map.setLayers({origin: [0, 0], baseResolution: 1}, layers.map((layer) => ({...layer, groupWash: 0})));
    map.paint();
    assert.deepEqual(canvas.context.pixels, [[100, 100, 100, 1], [100, 100, 100, 1], [0, 0, 0, 0]]);

});

test("zero wash draws opaque imagery directly and resets stale compositing state", () => {

    const {canvas, map} = createSampleMap();
    const layer = {visible: true, opacity: 0, groupId: "background", groupWash: 0, url: "/opaque", bounds: [0, -256, 512, 0]};
    const image = {color: [60, 100, 140, 1]};
    map.cache.set("/opaque/tiles/0/0/0.png", {image});
    map.cache.set("/opaque/tiles/0/1/0.png", {image});
    map.center = [384, -128];
    map.setLayers({origin: [0, 0], baseResolution: 1}, [layer]);
    canvas.context.globalAlpha = 0.01;
    canvas.context.globalCompositeOperation = "source-atop";
    map.paint();
    assert.deepEqual(canvas.context.pixels, [[60, 100, 140, 1], [60, 100, 140, 1], [0, 0, 0, 0]]);
    assert.equal(canvas.context.canvasCopies, 0);

});

test("washed and unwashed groups retain their stacking order and empty footprints", () => {

    const {canvas, map} = createSampleMap();
    const base = {visible: true, groupWash: 0};
    const layers = [
        {...base, groupId: "base", url: "/base", bounds: [0, -256, 768, 0]},
        {...base, groupId: "wash-a", groupWash: 50, url: "/wash-a", bounds: [0, -256, 256, 0]},
        {...base, groupId: "top", url: "/top", bounds: [256, -256, 512, 0]},
        {...base, groupId: "wash-b", groupWash: 25, url: "/wash-b", bounds: [512, -256, 768, 0]},
    ];

    for (let column = 0; column < 3; column++) {

        map.cache.set(`/base/tiles/0/${column}/0.png`, {image: {color: [60, 100, 140, 1]}});

    }

    map.cache.set("/wash-a/tiles/0/0/0.png", {image: {color: [20, 40, 60, 1]}});
    map.cache.set("/top/tiles/0/1/0.png", {image: {color: [10, 20, 30, 1]}});
    map.cache.set("/wash-b/tiles/0/2/0.png", {image: {color: [40, 80, 120, 1]}});
    map.center = [384, -128];
    map.setLayers({origin: [0, 0], baseResolution: 1}, layers);
    map.paint();
    assert.deepEqual(canvas.context.pixels, [[137.5, 147.5, 157.5, 1], [10, 20, 30, 1], [93.75, 123.75, 153.75, 1]]);
    assert.equal(canvas.context.canvasCopies, 2);

});
