/**
 * Render projected image tiles and manage map navigation and point selection.
 */
import {drawMeasurement} from "./measurements.js";
import {drawDocumentPoints} from "./document-points.js";
import {drawFeatures, featureAt} from "./document-features.js";
import {drawPolylineDraft} from "./polyline-draft.js";

const TILE_MEMORY_BUDGET = 128 * 1024 * 1024;
const MAX_PENDING_TILES = 8;
const CLICK_TOLERANCE = 4;

/**
 * Use three decimals for projected map units and seven for geographic degrees.
 */
export function coordinateText(value, crs) {

    const digits = crs.geographic ? 7 : 3;

    return value.toFixed(digits);

}

/**
 * Own the canvas, tile cache, pending requests, and listeners for one page.
 */
export class ImageMap {

    constructor(canvas, options) {

        this.canvas = canvas;
        this.context = canvas.getContext("2d");
        this.overlayContext = this.context;
        this.rasterCanvas = document.createElement("canvas");
        this.featureCanvas = document.createElement("canvas");
        this.layered = Boolean(canvas.before);

        if (this.layered) {

            this.rasterCanvas.className = "map-raster";
            this.featureCanvas.className = "map-vectors";
            canvas.before(this.rasterCanvas, this.featureCanvas);

        }

        this.rasterDirty = true;
        this.vectorDirty = true;
        this.layerCanvas = document.createElement("canvas");
        this.options = options;
        this.view = null;
        this.layers = [];
        this.center = [0, 0];
        this.resolution = 1;
        this.point = null;
        this.measurement = null;
        this.watershedOutline = null;
        this.landCover = null;
        this.culvertLine = null;
        this.culvertSuggestion = null;
        this.addingPoint = false;
        this.documentPoints = [];
        this.selectedPointIds = new Set();
        this.vectorFeatures = [];
        this.featureSelection = new Set();
        this.polylineDraft = [];
        this.selections = [];
        this.cursor = null;
        this.pointers = new Map();
        this.cache = new Map();
        this.pending = new Map();
        this.frame = null;

        new ResizeObserver(() => this.redraw("view")).observe(canvas);
        canvas.addEventListener("wheel", (event) => this.wheel(event), {passive: false});
        canvas.addEventListener("keydown", (event) => this.keyDown(event));
        canvas.addEventListener("pointerdown", (event) => this.pointerDown(event));
        canvas.addEventListener("contextmenu", (event) => this.contextMenu(event));
        canvas.addEventListener("mousedown", (event) => {

            // Suppress browser autoscroll while the middle button controls map panning.
            if (event.button === 1) event.preventDefault();

        });
        canvas.addEventListener("auxclick", (event) => {

            if (event.button === 1) event.preventDefault();

        });
        canvas.addEventListener("pointermove", (event) => this.pointerMove(event));
        canvas.addEventListener("pointerup", (event) => this.pointerEnd(event));
        canvas.addEventListener("pointercancel", (event) => this.pointerEnd(event));
        canvas.addEventListener("lostpointercapture", (event) => this.pointerEnd(event));
        canvas.addEventListener("pointerleave", () => {

            this.cursor = null;
            this.notifyCursor();

        });

    }

    setLayers(view, layers) {

        const signature = JSON.stringify([view?.id, layers.map((layer) => [layer.id, layer.visible, layer.groupId, layer.groupWash, layer.url])]);
        const changed = this.layerSignature !== signature;
        this.layerSignature = signature;
        this.view = view;
        this.layers = layers.filter((layer) => layer.visible);
        this.documentPoints = this.layers.filter((layer) => layer.type === "point");

        if (!view) this.setPoint(null);

        this.redraw(changed ? "view" : "overlay");

    }

    fit(bounds, viewport = {left: 0, top: 0, width: this.canvas.clientWidth, height: this.canvas.clientHeight}) {

        const cannotFit = !this.view || !bounds;

        if (cannotFit) return;

        const [west, south, east, north] = bounds;
        const fitResolution = Math.max((east - west) / (viewport.width * 0.84), (north - south) / (viewport.height * 0.84));
        this.resolution = this.limitResolution(fitResolution || this.resolution);
        const horizontalOffset = this.canvas.clientWidth / 2 - viewport.left - viewport.width / 2;
        const verticalOffset = viewport.top + viewport.height / 2 - this.canvas.clientHeight / 2;
        this.center = [
            west + (east - west) / 2 + horizontalOffset * this.resolution,
            south + (north - south) / 2 + verticalOffset * this.resolution,
        ];
        this.redraw("view");

    }

    fitAll() {

        if (!this.layers.length) return;

        const bounds = this.layers.reduce((extent, layer) => [
            Math.min(extent[0], layer.bounds[0]),
            Math.min(extent[1], layer.bounds[1]),
            Math.max(extent[2], layer.bounds[2]),
            Math.max(extent[3], layer.bounds[3]),
        ], this.layers[0].bounds);
        this.fit(bounds, this.options.getFitViewport?.());

    }

    limitResolution(resolution) {

        const finest = this.view.baseResolution / 2 ** this.options.maxLevel;
        const coarsest = this.view.baseResolution / 2 ** this.options.minLevel;

        return Math.min(coarsest, Math.max(finest, resolution));

    }

    mapPoint(screen) {

        const xOffset = screen[0] - this.canvas.clientWidth / 2;
        const yOffset = screen[1] - this.canvas.clientHeight / 2;
        const x = this.center[0] + xOffset * this.resolution;
        const y = this.center[1] - yOffset * this.resolution;

        return [x, y];

    }

    setPoint(point) {

        this.point = point;
        this.options.onPoint(point);
        this.redraw();

    }

    zoom(factor, anchor, target = anchor) {

        if (!this.view) return;

        const midpoint = [this.canvas.clientWidth / 2, this.canvas.clientHeight / 2];
        const fixedPoint = this.mapPoint(anchor ?? midpoint);
        const [screenX, screenY] = target ?? midpoint;
        this.resolution = this.limitResolution(this.resolution / factor);
        this.center = [
            fixedPoint[0] - (screenX - midpoint[0]) * this.resolution,
            fixedPoint[1] + (screenY - midpoint[1]) * this.resolution,
        ];
        this.redraw("view");

    }

    pan(deltaX, deltaY) {

        this.center[0] -= deltaX * this.resolution;
        this.center[1] += deltaY * this.resolution;
        this.redraw("view");

    }

    position(event) {

        const rect = this.canvas.getBoundingClientRect();

        return [event.clientX - rect.left, event.clientY - rect.top];

    }

    imageAt(point) {

        const [x, y] = point;
        const feature = featureAt(this.vectorFeatures, point, this.resolution);

        if (feature) return feature;

        for (const item of [...this.documentPoints].reverse()) {

            const distance = Math.hypot(x - item.position[0], y - item.position[1]);

            if (distance <= this.resolution * 8) return item;

        }

        // Later images are painted on top, so test them first.
        for (const image of [...this.layers].reverse()) {

            const [west, south, east, north] = image.bounds;
            const containsPoint = image.visible && x >= west && x <= east && y >= south && y <= north;

            if (containsPoint) return image;

        }

        return null;

    }

    contextMenu(event) {

        if (!this.view) return;

        event.preventDefault();
        const point = this.mapPoint(this.position(event));
        this.options.onImageContextMenu?.(event, this.imageAt(point));

    }

    wheel(event) {

        if (!this.view) return;

        event.preventDefault();
        const unit = [1, 16, this.canvas.clientHeight][event.deltaMode] ?? 1;
        const delta = Math.max(-400, Math.min(400, event.deltaY * unit));
        const factor = Math.exp(-delta * 0.0025);
        this.cursor = this.position(event);
        this.zoom(factor, this.cursor);

    }

    keyDown(event) {

        if (!this.view) return;

        if (this.addingPoint && event.key === "Enter") {

            event.preventDefault();
            this.options.onFinishFeature?.();

            return;

        }

        if (this.measurement && event.key === "Enter") return;

        const actions = {
            "+": () => this.zoom(2),
            "=": () => this.zoom(2),
            "-": () => this.zoom(0.5),
            Home: () => this.options.onFitAll ? this.options.onFitAll() : this.fitAll(),
            ArrowLeft: () => this.pan(70, 0),
            ArrowRight: () => this.pan(-70, 0),
            ArrowUp: () => this.pan(0, 70),
            ArrowDown: () => this.pan(0, -70),
            Enter: () => this.setPoint([...this.center]),
            Escape: () => this.setPoint(null),
        };
        const action = actions[event.key];

        const supportedKey = Object.hasOwn(actions, event.key);

        if (!supportedKey) return;

        event.preventDefault();
        action();

    }

    pointerDown(event) {

        const touchInput = event.pointerType === "touch";
        const supportedButton = event.button === 0 || event.button === 1;
        const cannotStartDrag = !this.view || (!touchInput && !supportedButton);

        if (cannotStartDrag) return;

        if (event.button === 1) event.preventDefault();

        const screen = this.position(event);
        this.canvas.focus({preventScroll: true});
        this.canvas.setPointerCapture(event.pointerId);

        if (!this.pointers.size) {

            this.gestureStart = screen;
            this.gestureMoved = false;
            this.gestureCanPan = touchInput || event.button === 1;
            this.gestureCanSelectImage = !this.measurement && !this.addingPoint && !touchInput && event.button === 0 && (event.ctrlKey || event.metaKey);
            this.gestureCanPick = touchInput || (event.button === 0 && !this.gestureCanSelectImage);

        } else {

            this.gestureMoved = true;

        }

        this.pointers.set(event.pointerId, screen);

    }

    pointerMove(event) {

        if (!this.view) return;

        const screen = this.position(event);
        const previous = this.pointers.get(event.pointerId);
        this.cursor = event.pointerType === "touch" ? null : screen;
        this.notifyCursor();

        if (!previous) return;

        if (!this.gestureCanPan) {

            const distance = Math.hypot(screen[0] - this.gestureStart[0], screen[1] - this.gestureStart[1]);

            if (distance >= CLICK_TOLERANCE) this.gestureMoved = true;

            return;

        }

        const previousPointers = [...this.pointers.values()];
        this.pointers.set(event.pointerId, screen);

        if (this.pointers.size > 1) {

            const [previousFirst, previousSecond] = previousPointers;
            const [currentFirst, currentSecond] = this.pointers.values();
            const previousDistance = Math.hypot(previousFirst[0] - previousSecond[0], previousFirst[1] - previousSecond[1]);
            const currentDistance = Math.hypot(currentFirst[0] - currentSecond[0], currentFirst[1] - currentSecond[1]);
            const previousMidpoint = [(previousFirst[0] + previousSecond[0]) / 2, (previousFirst[1] + previousSecond[1]) / 2];
            const currentMidpoint = [(currentFirst[0] + currentSecond[0]) / 2, (currentFirst[1] + currentSecond[1]) / 2];
            const pinchFactor = Math.max(1, currentDistance) / Math.max(1, previousDistance);
            this.zoom(pinchFactor, previousMidpoint, currentMidpoint);

        } else {

            const origin = this.gestureMoved ? previous : this.gestureStart;
            const deltaX = screen[0] - origin[0];
            const deltaY = screen[1] - origin[1];

            const belowDragThreshold = !this.gestureMoved && Math.hypot(deltaX, deltaY) < CLICK_TOLERANCE;

            if (belowDragThreshold) return;

            this.gestureMoved = true;
            this.canvas.parentElement.classList.add("panning");
            this.pan(deltaX, deltaY);

        }

    }

    pointerEnd(event) {

        const ignorePointerEnd = !this.pointers.delete(event.pointerId) || this.pointers.size;

        if (ignorePointerEnd) return;

        this.canvas.parentElement.classList.remove("panning");

        const completedClick = event.type === "pointerup" && this.view && !this.gestureMoved;
        const selectClickedImage = completedClick && this.gestureCanSelectImage;
        const selectClickedPoint = completedClick && this.gestureCanPick;

        if (selectClickedImage) {

            const point = this.mapPoint(this.position(event));
            const image = this.imageAt(point);

            if (image) this.options.onImageSelect?.(image);

        }

        if (selectClickedPoint) {

            const point = this.mapPoint(this.position(event));
            this.setPoint(point);

        }

    }

    get vectorFeatures() { return this._vectorFeatures ?? []; }
    set vectorFeatures(value) { this._vectorFeatures = value; this.vectorDirty = true; }
    get featureSelection() { return this._featureSelection ?? new Set(); }
    set featureSelection(value) { this._featureSelection = value; this.vectorDirty = true; }

    notifyCursor() {

        const point = this.view && this.cursor ? this.mapPoint(this.cursor) : null;
        this.options.onCursor?.(point);

        if (this.polylineDraft.length) this.redraw();

    }

    redraw(reason = "overlay") {

        if (reason === "view" || reason === "raster") this.rasterDirty = true;

        if (reason === "view") this.vectorDirty = true;

        if (this.frame !== null) return;

        this.frame = requestAnimationFrame(() => this.paint());

    }

    /**
     * Land cover polygons from the land cover window, filled in each type's fixed color.
     * Holes use the even–odd rule so patches inside other patches stay visible.
     */
    drawLandCover(viewWest, viewNorth) {

        const screen = (point) => [(point[0] - viewWest) / this.resolution, (viewNorth - point[1]) / this.resolution];
        const context = this.context;
        context.save();
        context.globalAlpha = 0.5;
        context.lineWidth = 0.75;
        context.strokeStyle = "rgba(255, 255, 255, 0.9)";

        for (const polygon of this.landCover.polygons) {

            context.beginPath();

            for (const ring of polygon.rings) {

                const points = ring.map(screen);
                context.moveTo(...points[0]);

                for (const point of points.slice(1)) {

                    context.lineTo(...point);

                }

                context.closePath();

            }

            context.fillStyle = polygon.color;
            context.fill("evenodd");
            context.stroke();

        }

        context.restore();

    }

    /**
     * The placed culvert: a thick line from inlet to outlet with an arrow showing the flow direction.
     */
    drawCulvertLine(viewWest, viewNorth) {

        const screen = (point) => [(point[0] - viewWest) / this.resolution, (viewNorth - point[1]) / this.resolution];
        const [inlet, outlet] = [this.culvertLine.inlet, this.culvertLine.outlet].map(screen);
        const angle = Math.atan2(outlet[1] - inlet[1], outlet[0] - inlet[0]);
        const arrowLength = 12;
        const context = this.context;
        context.save();
        context.lineCap = "round";

        for (const [width, color] of [[7, "#ffffff"], [4, "#8a3b12"]]) {

            context.lineWidth = width;
            context.strokeStyle = color;
            context.beginPath();
            context.moveTo(...inlet);
            context.lineTo(...outlet);
            context.moveTo(outlet[0] - arrowLength * Math.cos(angle - 0.45), outlet[1] - arrowLength * Math.sin(angle - 0.45));
            context.lineTo(...outlet);
            context.lineTo(outlet[0] - arrowLength * Math.cos(angle + 0.45), outlet[1] - arrowLength * Math.sin(angle + 0.45));
            context.stroke();

        }

        context.restore();

    }

    /**
     * The suggested culvert: a red star at the lowest ground and a dashed line toward the outlet.
     */
    drawCulvertSuggestion(viewWest, viewNorth) {

        const screen = (point) => [(point[0] - viewWest) / this.resolution, (viewNorth - point[1]) / this.resolution];
        const [inlet, outlet] = [this.culvertSuggestion.inlet, this.culvertSuggestion.outlet].map(screen);
        const context = this.context;
        context.save();
        context.lineCap = "round";
        context.setLineDash([7, 5]);

        for (const [width, color] of [[6, "#ffffff"], [3, "#c62828"]]) {

            context.lineWidth = width;
            context.strokeStyle = color;
            context.beginPath();
            context.moveTo(...inlet);
            context.lineTo(...outlet);
            context.stroke();

        }

        context.setLineDash([]);
        context.beginPath();
        const outerRadius = 11;
        const innerRadius = 4.5;

        for (let index = 0; index < 10; index++) {

            const radius = index % 2 ? innerRadius : outerRadius;
            const angle = -Math.PI / 2 + index * Math.PI / 5;
            context.lineTo(inlet[0] + radius * Math.cos(angle), inlet[1] + radius * Math.sin(angle));

        }

        context.closePath();
        context.fillStyle = "#c62828";
        context.strokeStyle = "#ffffff";
        context.lineWidth = 2;
        context.fill();
        context.stroke();
        context.restore();

    }

    /**
     * Dashed outline of the drainage area captured by the culvert workflow.
     * Unlike a measurement it stays visible after Esc, so the report's area is clear.
     */
    drawWatershedOutline(viewWest, viewNorth) {

        const screen = (point) => [(point[0] - viewWest) / this.resolution, (viewNorth - point[1]) / this.resolution];
        const points = this.watershedOutline.points.map(screen);
        const context = this.context;
        context.save();
        context.beginPath();
        context.moveTo(...points[0]);

        for (const point of points.slice(1)) {

            context.lineTo(...point);

        }

        context.closePath();

        // The green tint would hide the land cover colors, so only the outline is drawn over them.
        if (!this.landCover?.visible) {

            context.fillStyle = "rgba(155, 220, 135, 0.35)";
            context.fill();

        }

        context.setLineDash([8, 5]);
        context.lineWidth = 2.5;
        context.strokeStyle = "#ffffff";
        context.stroke();
        context.lineWidth = 1.5;
        context.strokeStyle = "#0b4f6c";
        context.stroke();
        context.restore();

    }

    /**
     * Composite the imagery and saved vectors (without temporary overlays) for a report figure.
     *
     * @returns {{image: string, extent: number[]}|null} PNG data URL and [west, south, east, north].
     */
    capture() {

        const width = this.canvas.clientWidth;
        const height = this.canvas.clientHeight;

        if (!this.view || !width || !height) return null;

        const [west, north] = this.mapPoint([0, 0]);
        const [east, south] = this.mapPoint([width, height]);
        const composite = document.createElement("canvas");
        const sources = this.layered ? [this.rasterCanvas, this.featureCanvas] : [this.canvas];
        composite.width = sources[0].width || Math.round(width);
        composite.height = sources[0].height || Math.round(height);
        const context = composite.getContext("2d");
        context.fillStyle = "#ffffff";
        context.fillRect(0, 0, composite.width, composite.height);

        for (const source of sources) {

            if (source.width && source.height) context.drawImage(source, 0, 0, composite.width, composite.height);

        }

        return {image: composite.toDataURL("image/png"), extent: [west, south, east, north]};

    }

    paint() {

        this.frame = null;
        const width = this.canvas.clientWidth;
        const height = this.canvas.clientHeight;
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        const signature = `${this.view?.id}:${this.center}:${this.resolution}:${width}:${height}:${ratio}`;
        const cameraChanged = signature !== this.cameraSignature;

        if (cameraChanged) {

            this.cameraSignature = signature;
            this.rasterDirty = true;
            this.vectorDirty = true;
            this.options.onViewChange?.();

        }

        if (this.rasterDirty || !this.layered) {

            this.context = this.layered ? this.rasterCanvas.getContext("2d") : this.overlayContext;
            this.paintRaster();
            this.rasterDirty = false;

        }

        this.context = this.overlayContext;

        if (!this.view || !width || !height) {

            if (this.layered) {

                this.canvas.width = this.canvas.width;
                this.featureCanvas.width = this.featureCanvas.width;

            }

            return;

        }

        const [viewWest, viewNorth] = this.mapPoint([0, 0]);
        const showSelection = this.options.showFeatureSelection?.() !== false;

        if (this.selectionVisible !== showSelection) this.vectorDirty = true;

        this.selectionVisible = showSelection;

        if (this.layered) {

            if (this.canvas.width !== Math.round(width * ratio)) this.canvas.width = Math.round(width * ratio);
            if (this.canvas.height !== Math.round(height * ratio)) this.canvas.height = Math.round(height * ratio);

            this.context.setTransform(ratio, 0, 0, ratio, 0, 0);
            this.context.clearRect(0, 0, width, height);

            if (this.vectorDirty) {

                const pixelWidth = Math.round(width * ratio);
                const pixelHeight = Math.round(height * ratio);

                if (this.featureCanvas.width !== pixelWidth) this.featureCanvas.width = pixelWidth;

                if (this.featureCanvas.height !== pixelHeight) this.featureCanvas.height = pixelHeight;

                const featureContext = this.featureCanvas.getContext("2d");
                featureContext.setTransform(ratio, 0, 0, ratio, 0, 0);
                featureContext.clearRect(0, 0, width, height);
                const selected = this.options.showFeatureSelection?.() === false ? new Set() : this.featureSelection;
                drawFeatures(featureContext, this.vectorFeatures, selected, viewWest, viewNorth, this.resolution, width, height);
                this.vectorDirty = false;

            }

        }

        for (const bounds of this.selections) {

            this.drawSelection(viewWest, viewNorth, bounds);

        }

        drawDocumentPoints(this.context, this.documentPoints, this.selectedPointIds, viewWest, viewNorth, this.resolution);
        const featureSelection = this.options.showFeatureSelection?.() === false ? new Set() : this.featureSelection;
        if (!this.layered) drawFeatures(this.context, this.vectorFeatures, featureSelection, viewWest, viewNorth, this.resolution, width, height);

        if (this.polylineDraft.length) {

            const pointer = this.cursor && !this.savingPolyline ? this.mapPoint(this.cursor) : null;
            drawPolylineDraft(this.context, this.polylineDraft, pointer, viewWest, viewNorth, this.resolution);

        }

        if (this.point) this.drawPoint(viewWest, viewNorth);

        const showLandCover = this.landCover?.visible && this.landCover.crs === this.view?.definition;

        if (showLandCover) this.drawLandCover(viewWest, viewNorth);

        if (this.measurement) drawMeasurement(this.context, this.measurement, viewWest, viewNorth, this.resolution);

        const showWatershed = this.watershedOutline && this.watershedOutline.crs === this.view?.definition;

        if (showWatershed) this.drawWatershedOutline(viewWest, viewNorth);

        const showCulvert = this.culvertLine && this.culvertLine.crs === this.view?.definition;

        if (showCulvert) this.drawCulvertLine(viewWest, viewNorth);

        const showSuggestion = this.culvertSuggestion && this.culvertSuggestion.crs === this.view?.definition;

        if (showSuggestion) this.drawCulvertSuggestion(viewWest, viewNorth);

    }

    paintRaster() {

        this.frame = null;
        const canvas = this.layered ? this.rasterCanvas : this.canvas;
        const width = canvas.clientWidth;
        const height = canvas.clientHeight;
        const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
        const pixelWidth = Math.round(width * pixelRatio);
        const pixelHeight = Math.round(height * pixelRatio);

        if (canvas.width !== pixelWidth) canvas.width = pixelWidth;

        if (canvas.height !== pixelHeight) canvas.height = pixelHeight;

        const context = this.context;
        context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
        context.globalAlpha = 1;
        context.globalCompositeOperation = "source-over";
        context.clearRect(0, 0, width, height);
        const layerCanvas = this.layerCanvas;

        if (layerCanvas.width !== pixelWidth) layerCanvas.width = pixelWidth;

        if (layerCanvas.height !== pixelHeight) layerCanvas.height = pixelHeight;

        const layerContext = layerCanvas.getContext("2d");
        layerContext.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
        layerContext.globalAlpha = 1;
        layerContext.globalCompositeOperation = "source-over";

        const wantedTiles = new Map();
        let hasTileError = false;

        const canPaint = this.view && width && height;

        if (canPaint) {

            const level = Math.floor(Math.log2(this.view.baseResolution / this.resolution) + 0.5);
            const tileResolution = this.view.baseResolution / 2 ** level;
            const tileSpan = tileResolution * this.options.tileSize;
            const tileScreenSize = tileSpan / this.resolution;
            const [viewWest, viewNorth] = this.mapPoint([0, 0]);
            const [viewEast, viewSouth] = this.mapPoint([width, height]);
            const [originX, originY] = this.view.origin;
            const roundPixel = (value) => Math.round(value * pixelRatio) / pixelRatio;
            const now = performance.now();
            let currentGroup = null;

            for (const layer of this.layers) {

                if (layer.type === "point") continue;

                const groupId = layer.groupId ?? layer.url;

                if (currentGroup?.id !== groupId) {

                    if (currentGroup?.wash > 0) this.drawWashedGroup(currentGroup, width, height);

                    currentGroup = {id: groupId, wash: layer.groupWash ?? 0};

                    if (currentGroup.wash > 0) layerContext.clearRect(0, 0, width, height);

                }

                const [west, south, east, north] = layer.bounds;
                const firstColumn = Math.floor((Math.max(viewWest, west) - originX) / tileSpan);
                const lastColumn = Math.ceil((Math.min(viewEast, east) - originX) / tileSpan) - 1;
                const firstRow = Math.floor((originY - Math.min(viewNorth, north)) / tileSpan);
                const lastRow = Math.ceil((originY - Math.max(viewSouth, south)) / tileSpan) - 1;
                const overlapsView = viewWest < east && viewEast > west && viewNorth > south && viewSouth < north;

                if (!overlapsView) continue;

                // Unwashed images can go directly to the map without a canvas-to-canvas copy.
                const paintContext = currentGroup.wash > 0 ? layerContext : context;
                paintContext.globalAlpha = 1;

                for (let row = firstRow; row <= lastRow; row++) {

                    for (let column = firstColumn; column <= lastColumn; column++) {

                        const path = `${layer.url}/tiles/${level}/${column}/${row}.png`;
                        const left = (originX - viewWest) / this.resolution + column * tileScreenSize;
                        const top = (viewNorth - originY) / this.resolution + row * tileScreenSize;
                        const right = roundPixel(left + tileScreenSize);
                        const bottom = roundPixel(top + tileScreenSize);
                        const destination = [roundPixel(left), roundPixel(top), right - roundPixel(left), bottom - roundPixel(top)];
                        const tile = this.cache.get(path);
                        const recentFailure = tile?.retryAt > now;

                        if (tile?.image) {

                            paintContext.drawImage(tile.image, ...destination);
                            this.cache.delete(path);
                            this.cache.set(path, tile);

                        } else {

                            this.drawParent(layer, level, column, row, destination, paintContext);

                            if (recentFailure) {

                                hasTileError = true;

                            } else {

                                const distance = Math.hypot(left + tileScreenSize / 2 - width / 2, top + tileScreenSize / 2 - height / 2);
                                wantedTiles.set(path, distance);

                            }

                        }

                    }

                }

            }

            if (currentGroup?.wash > 0) this.drawWashedGroup(currentGroup, width, height);

            context.globalAlpha = 1;


        }

        const cursorPoint = this.view && this.cursor ? this.mapPoint(this.cursor) : null;
        this.tileError = hasTileError;
        this.options.onFrame(cursorPoint, this.resolution, hasTileError);
        this.requestTiles(wantedTiles);

    }

    drawWashedGroup(group, width, height) {

        const context = this.layerCanvas.getContext("2d");
        context.globalCompositeOperation = "source-atop";
        context.globalAlpha = group.wash / 100;
        context.fillStyle = "#ffffff";
        context.fillRect(0, 0, width, height);
        context.globalCompositeOperation = "source-over";
        context.globalAlpha = 1;
        this.context.globalAlpha = 1;
        this.context.drawImage(this.layerCanvas, 0, 0, width, height);

    }

    drawParent(layer, level, column, row, destination, context = this.context) {

        const size = this.options.tileSize;

        for (let shift = 1; shift <= 4 && level - shift >= this.options.minLevel; shift++) {

            const factor = 2 ** shift;
            const parentColumn = Math.floor(column / factor);
            const parentRow = Math.floor(row / factor);
            const path = `${layer.url}/tiles/${level - shift}/${parentColumn}/${parentRow}.png`;
            const image = this.cache.get(path)?.image;

            if (!image) continue;

            const crop = size / factor;
            const sourceX = (column - parentColumn * factor) * crop;
            const sourceY = (row - parentRow * factor) * crop;
            context.drawImage(image, sourceX, sourceY, crop, crop, ...destination);

            return;

        }

    }

    drawSelection(viewWest, viewNorth, bounds) {

        const [west, south, east, north] = bounds;
        const left = (west - viewWest) / this.resolution;
        const top = (viewNorth - north) / this.resolution;
        const width = (east - west) / this.resolution;
        const height = (north - south) / this.resolution;
        this.context.strokeStyle = "#00bcd4";
        this.context.lineWidth = 3;
        this.context.strokeRect(left, top, width, height);

    }

    drawPoint(viewWest, viewNorth) {

        const x = (this.point[0] - viewWest) / this.resolution;
        const y = (viewNorth - this.point[1]) / this.resolution;
        const context = this.context;
        context.beginPath();
        context.moveTo(x - 11, y);
        context.lineTo(x - 4, y);
        context.moveTo(x + 4, y);
        context.lineTo(x + 11, y);
        context.moveTo(x, y - 11);
        context.lineTo(x, y - 4);
        context.moveTo(x, y + 4);
        context.lineTo(x, y + 11);
        context.moveTo(x + 4, y);
        context.arc(x, y, 4, 0, 2 * Math.PI);
        context.strokeStyle = "#151b18";
        context.lineWidth = 4;
        context.stroke();
        context.strokeStyle = "#e4ffb8";
        context.lineWidth = 2;
        context.stroke();

    }

    requestTiles(wantedTiles) {

        for (const [path, request] of this.pending) {

            if (wantedTiles.has(path)) continue;

            request.abort();
            this.pending.delete(path);

        }

        const nearest = [...wantedTiles.entries()].sort((first, second) => first[1] - second[1]);

        for (const [path] of nearest) {

            if (this.pending.size >= MAX_PENDING_TILES) break;

            if (this.pending.has(path)) continue;

            const controller = new AbortController();
            this.pending.set(path, controller);
            fetch(path, {signal: controller.signal}).then(async (response) => {

                if (!response.ok) throw new Error("Tile unavailable");

                this.options?.onTileCacheStatus?.(response.headers?.get("X-Tile-Cache-Status") === "unavailable");

                const blob = await response.blob();
                const image = await createImageBitmap(blob);

                if (controller.signal.aborted || this.pending.get(path) !== controller) {

                    image.close();

                    return;

                }

                this.cache.delete(path);
                this.cache.set(path, {image, bytes: image.width * image.height * 4});
                let bytes = [...this.cache.values()].reduce((total, entry) => total + (entry.bytes ?? 0), 0);

                while (bytes > TILE_MEMORY_BUDGET && this.cache.size > 1) {

                    const oldest = this.cache.keys().next().value;
                    const entry = this.cache.get(oldest);
                    bytes -= entry.bytes ?? 0;
                    entry.image?.close?.();
                    this.cache.delete(oldest);

                }

            }).catch((error) => {

                if (error.name !== "AbortError" && !controller.signal.aborted) this.cache.set(path, {retryAt: performance.now() + 3000});

            }).finally(() => {

                if (this.pending.get(path) === controller) this.pending.delete(path);

                if (!controller.signal.aborted) this.redraw("raster");

            });

        }

    }

}
