import "./feature-editor.js";
import "./application-menu.js";
import "./selection-properties.js";
import "./culvert-panel.js";
import "./land-cover-panel.js";

/**
 * Connect the catalog, floating controls, saved view, and coordinate clipboard.
 */
import {ImageMap, coordinateText} from "./map.js";
import {selectAllItems, selectItems} from "./item-selection.js";
import {canRestoreViewport, reconcileCatalogFolder, restoreCatalogImages, snapshotWorkspace} from "./workspace-state.js";
import {WorkspaceStorage} from "./workspace-storage.js";
import {setupDocuments} from "./documents.js";
import {setupTileCacheControls} from "./tile-cache-controls.js";
import {RasterCatalog} from "./raster-catalog.js";
import {DrawingTools} from "./drawing-tools.js";
import {FeatureController} from "./features.js";
import {PointExporter} from "./point-export.js";

const elementNodes = [...document.querySelectorAll("[id]:not(symbol)")];
const elements = Object.fromEntries(elementNodes.map((element) => [element.id, element]));
const SETTINGS = document.body.dataset;
const layers = [];
const groups = [];
const UNITS = {"metre": "m", "meter": "m", "foot": "ft", "US survey foot": "ft US", "degrees": "°"};
const workspaceStorage = new WorkspaceStorage(() => localStorage);
const TOAST_DURATION = 4000;
// DOM bindings and this observer belong to the page for its full lifetime.
const panelLayoutObserver = new ResizeObserver(() => {

    const layerPanel = elements["layer-panel"];
    const imagePanelTop = layerPanel.offsetTop + layerPanel.offsetHeight + 12;
    const imagePanel = elements["image-panel"];
    const properties = elements["selection-properties"];
    imagePanel.style.setProperty("--image-panel-top", `${imagePanelTop}px`);
    const reserved = properties.hidden ? 0 : properties.offsetHeight + 12;
    imagePanel.style.setProperty("--properties-space", `${reserved}px`);
    const propertiesTop = imagePanel.hidden ? (layerPanel.hidden ? 15 : imagePanelTop) : imagePanel.offsetTop + imagePanel.offsetHeight + 12;
    properties.style.top = `${propertiesTop}px`;

});
panelLayoutObserver.observe(elements["layer-panel"]);
panelLayoutObserver.observe(elements["image-panel"]);
panelLayoutObserver.observe(elements["selection-properties"]);
panelLayoutObserver.observe(elements.stage);

let mapInfo = null;
let activeRoot = "";
let selectedPoint = null;
let lastMapPoint = null;
let selectedLayer = null;
let selectedIds = new Set();
let selectionAnchor = null;
let selectionScope = "layer";
let activeGroupId = "background";
let toastTimer;
let copyAttempt = 0;
let busy = false;
let libraryReady = false;
let documentSession = null;
let excludedPaths = new Set();
let otherItems = [];
let featureController = null;
let rasterCatalog = null;
let imagePage = 1;
let pointExporter = null;
let deletingItems = false;
let movingItems = false;
let preparingMove = false;

const savedView = workspaceStorage.read();
elements["map-crs"].value = savedView?.mapCrs ?? "";

const viewer = new ImageMap(elements.map, {
    tileSize: Number(SETTINGS.tileSize),
    minLevel: Number(SETTINGS.minLevel),
    maxLevel: Number(SETTINGS.maxLevel),
    onPoint: handleMapPoint,
    onFrame: updateMapStatus,
    onCursor: updateCursor,
    onTileCacheStatus: (unavailable) => { elements["tile-cache-status"].textContent = unavailable ? "Tile cache unavailable; rendering directly." : ""; },
    onViewChange: () => { saveView(); featureController?.frame(); rasterCatalog?.frame(); },
    onImageSelect: selectMapImage,
    onImageContextMenu: openMapItemMenu,
    getFitViewport: fitViewport,
    onFinishFeature: finishPolyline,
    onFitAll: () => featureController?.fitAll(),
    getRasterExtent: async () => (await apiRequest(`${SETTINGS.catalogUrl}?${new URLSearchParams({crs: mapInfo.definition, extent: "1", ids: JSON.stringify(layers.filter((image) => image.visible && groups.some((group) => group.id === image.groupId && group.visible)).map((image) => image.id))})}`)).bounds,
    showFeatureSelection: () => !elements["image-panel"].hidden && !elements["image-panel-content"].hidden,
});

const tools = new DrawingTools({viewer, elements, mapInfo: () => mapInfo, groupId: () => activeGroupId, features: () => featureController, available: () => !busy && libraryReady && Boolean(mapInfo) && groups.length > 0, showPoint, units: UNITS, onPolygon: handleDrawnPolygon, onModeEnd: (mode) => { if (mode === "culvert") restoreWindows(); }});
let minimizedWindows = null;

function fitViewport() {

    const canvas = elements.map.getBoundingClientRect();
    const reference = elements["open-map-settings"].getBoundingClientRect();
    const top = Math.max(0, reference.bottom - canvas.top + 12);
    let right = canvas.width;

    for (const control of [elements["layer-panel"], elements["image-panel"], elements["selection-properties"], elements["fit-all"].parentElement]) {

        if (control.hidden) continue;

        const bounds = control.getBoundingClientRect();
        const overlaysMap = bounds.width > 0 && bounds.left > canvas.left && bounds.left < canvas.right;

        if (overlaysMap) right = Math.min(right, bounds.left - canvas.left - 12);

    }

    return {left: 0, top, width: Math.max(1, right), height: Math.max(1, canvas.height - top)};

}

function referenceText(crs) {

    return `${crs.label} · ${crs.units}`;

}

function viewState() {

    const state = snapshotWorkspace({
        root: activeRoot,
        mapCrs: mapInfo?.definition ?? elements["map-crs"].value,
        mapId: mapInfo?.id,
        images: layers.filter((item) => item.type !== "point"),
        groups,
        activeGroupId,
        selectedId: selectedLayer?.id,
        center: viewer.center,
        resolution: viewer.resolution,
        excludedPaths,
        items: otherItems,
    });

    return {...state, featureStorage: "server"};

}

function saveView() {

    if (!libraryReady) return;

    documentSession?.save();

}

function showPoint(point) {

    selectedPoint = point ? [...point.map((value) => coordinateText(value, mapInfo.crs)), "0.0"] : null;
    lastMapPoint = point ? [point[0], point[1]] : null;
    const status = elements["last-point"];

    if (!selectedPoint) {

        clearTimeout(toastTimer);
        elements["point-toast"].textContent = "";
        status.textContent = "Last point clicked —";

        return;

    }

    const [x, y, z] = selectedPoint;
    status.textContent = `Last point clicked · X ${x} · Y ${y} · Z ${z} · ${referenceText(mapInfo.crs)}`;
    copyPoint();

}

function stopMeasurement() { tools.deactivate(); }
function handleMapPoint(point) {

    const landCover = elements["land-cover-panel"];
    const pickingLandCover = point && tools.mode === "none" && landCover.wantsPoint();

    if (pickingLandCover) return landCover.pickAt(point);

    tools.handlePoint(point);

}

/**
 * Hide the floating windows so the whole map is free for placing the culvert.
 */
function minimizeWindows() {

    if (minimizedWindows) return;

    const culvert = elements["culvert-panel"];
    const landCover = elements["land-cover-panel"];
    minimizedWindows = {culvert: culvert.isOpen, landCover: landCover.isOpen, layers: !elements["layer-panel"].hidden};
    culvert.minimize();
    landCover.minimize();

    if (minimizedWindows.layers) setLayerPanelOpen(false);

}

function restoreWindows() {

    if (!minimizedWindows) return;

    const saved = minimizedWindows;
    minimizedWindows = null;

    if (saved.layers) setLayerPanelOpen(true);

    if (saved.landCover) elements["land-cover-panel"].open();

    if (saved.culvert) elements["culvert-panel"].open();

}

function startCulvertPlacement() {

    if (tools.mode !== "culvert") tools.activate("culvert");

    if (tools.mode === "culvert") minimizeWindows();

}

/**
 * A traced drainage area goes to the culvert workflow; a painted polygon to the land cover window.
 */
function handleDrawnPolygon(type, polygon, crs) {

    const landCover = elements["land-cover-panel"];

    if (type === "paint") return landCover.paintPolygon(polygon, crs);

    if (type === "culvert") {

        const panel = elements["culvert-panel"];
        panel.open().then(() => panel.setCulvertLine(polygon[0], polygon[1], crs));

        return;

    }

    elements["culvert-panel"].setWatershed(polygon, crs, mapInfo?.crs.units ?? null);
    landCover.open();
    const acres = elements["culvert-panel"].drainage()?.acres;
    elements["last-point"].textContent = `Drainage area traced${acres ? ` · ${acres.toFixed(2)} ac` : ""} · Press Recognize land cover in the Land cover window`;

}
function finishPolyline() { return tools.finishPolyline(); }

async function copyPoint() {

    if (!selectedPoint) return;

    const coordinates = selectedPoint;
    const [x, y, z] = coordinates;
    const label = `X ${x} · Y ${y} · Z ${z}`;
    const toast = elements["point-toast"];
    const attempt = ++copyAttempt;
    clearTimeout(toastTimer);
    toast.textContent = label;
    let status;

    try {

        await navigator.clipboard.writeText(coordinates.join("\t"));
        status = "Copied";

    } catch {

        status = "Clipboard unavailable";

    }

    const copySuperseded = attempt !== copyAttempt || coordinates !== selectedPoint;

    if (copySuperseded) return;

    toast.textContent = `${label} · ${status}`;
    toastTimer = setTimeout(() => {

        toast.textContent = "";

    }, TOAST_DURATION);

}

function updateCursor(cursor) {

    elements.cursor.textContent = cursor && mapInfo ? `X ${coordinateText(cursor[0], mapInfo.crs)}   Y ${coordinateText(cursor[1], mapInfo.crs)}` : "X —   Y —";

}

function updateMapStatus(cursor, resolution, hasTileError) {

    elements["tile-error"].hidden = !hasTileError;
    elements.scale.hidden = !mapInfo || !layers.length;
    updateCursor(cursor);

    if (!mapInfo) return;

    const targetWidth = resolution * 110;
    const power = 10 ** Math.floor(Math.log10(targetWidth));
    const multiples = targetWidth / power;
    const distance = power * (multiples >= 5 ? 5 : multiples >= 2 ? 2 : 1);
    const label = Number(distance.toPrecision(4)).toString();
    const units = UNITS[mapInfo.crs.units] ?? mapInfo.crs.units;
    elements["scale-label"].textContent = `${label} ${units}`;
    elements["scale-line"].style.width = `${distance / resolution}px`;

}

function syncMap() {

    const hasLayers = layers.length > 0 || Boolean(featureController?.summary.some((entry) => entry.count));
    const rendered = groups.flatMap((group) => {

        const groupImages = layers.filter((image) => image.groupId === group.id);
        const groupWash = 100 - group.opacity;

        return groupImages.filter((image) => image.url && image.inView).map((image) => {

            const visible = group.visible && image.visible;

            return {...image, visible, groupWash};

        });

    });
    const visible = rendered.some((image) => image.visible) || Boolean(featureController?.summary.some((entry) => entry.visible && groups.some((group) => group.id === entry.groupId && group.visible)));
    elements["empty-map"].hidden = hasLayers;
    elements["no-layers"].hidden = hasLayers;
    elements["layer-count"].textContent = groups.length;
    elements["rename-layer"].disabled = !groups.length;
    elements["delete-layer"].disabled = groups.length <= 1;
    elements["delete-layer"].title = groups.length <= 1 ? "Keep at least one layer in the document" : "Delete the selected layer";
    elements["group-opacity"].disabled = !groups.length;
    elements["map-reference"].textContent = mapInfo ? referenceText(mapInfo.crs) : "No map CRS";
    elements["zoom-in"].disabled = !hasLayers;
    elements["zoom-out"].disabled = !hasLayers;
    elements["fit-all"].disabled = !visible;
    elements["measure-button"].disabled = !libraryReady || !hasLayers;
    elements["add-button"].disabled = !libraryReady || !mapInfo || !groups.length;
    elements["culvert-button"].disabled = !libraryReady;
    elements["drainage-button"].disabled = !libraryReady || !hasLayers;
    elements.stage.classList.toggle("ready", hasLayers);
    viewer.setLayers(hasLayers ? mapInfo : null, rendered);
    featureController?.syncGroups();
    viewer.vectorFeatures = viewer.vectorFeatures.filter((feature) => groups.some((group) => group.id === feature.groupId && group.visible));
    featureController?.frame();
    updateSelectionOutline();
    saveView();

}

function setBusy(value) {

    busy = value;
    elements["scan-library"].disabled = value;
    elements["apply-map-crs"].disabled = value;
    elements["open-map-settings"].disabled = value;

    for (const control of elements.layers.querySelectorAll("button, input")) {

        control.disabled = value;

    }

    updateSelectionOutline();

}

async function apiRequest(url, options) {

    const response = await fetch(url, options);
    const result = await response.json();

    if (!response.ok) throw new Error(result.error ?? `The viewer returned HTTP ${response.status}.`);

    return result;

}

async function loadLibrary({scan = false, assignment = null, folder = null, restore = null} = {}) {

    if (busy) return;

    let previous = restore ?? (libraryReady ? viewState() : null);
    setBusy(true);
    const errorMessage = elements["library-error"];
    errorMessage.hidden = true;
    elements["library-status"].textContent = scan || folder ? "Scanning and loading images…" : "Loading catalog…";

    try {

        let changedFolder = false;

        if (folder) {

            const body = JSON.stringify({folder});
            const selected = await apiRequest(SETTINGS.catalogUrl + "/folder", {method: "POST", headers: {"Content-Type": "application/json"}, body});
            changedFolder = selected.changed;
            if (restore || changedFolder) elements["map-crs"].value = restore?.mapCrs ?? "";

        }

        if (scan) await apiRequest(SETTINGS.catalogUrl + "/scan", {method: "POST"});

        if (assignment) {

            const body = JSON.stringify({crs: assignment.crs});
            await apiRequest(`${SETTINGS.catalogUrl}/${assignment.id}/crs`, {method: "POST", headers: {"Content-Type": "application/json"}, body});

        }

        const query = new URLSearchParams({crs: elements["map-crs"].value.trim(), manifest: "1"});
        let result = await apiRequest(`${SETTINGS.catalogUrl}?${query}`);

        const reconciled = reconcileCatalogFolder(previous, result.root, {switching: Boolean(folder), restoring: Boolean(restore), changed: changedFolder});
        previous = reconciled.state;

        if (reconciled.replaced) {

            // A different image folder replaces raster references, not document points.
            result = await apiRequest(SETTINGS.catalogUrl + "?manifest=1");

        }

        const savedItems = previous?.items ?? [];
        activeRoot = result.root;
        elements["catalog-folder"].value = activeRoot;
        libraryReady = false;
        stopMeasurement();
        mapInfo = result.map;
        excludedPaths = new Set(previous?.excludedPaths ?? []);
        otherItems = savedItems.filter((item) => !["point", "polyline"].includes(item.type));

        rasterCatalog?.clear();
        layers.length = 0;
        groups.length = 0;
        elements.layers.replaceChildren();
        elements.groups.replaceChildren();
        activeGroupId = previous?.activeGroupId ?? "background";

        const restoredGroups = previous?.groups ?? [{id: "background", name: "Background images", visible: true, opacity: 100}];

        for (const group of restoredGroups) {

            createGroup(group);

        }

        if (!groups.length && previous?.groups?.length !== 0) createGroup({id: "background", name: "Background Images"});

        selectLayer(null);
        viewer.setPoint(null);
        const restoredImages = groups.length ? restoreCatalogImages(result.images, previous, groups[0].id) : [];

        for (const {metadata, state} of restoredImages) {

            addLayer(metadata, state);

        }

        renderCatalogIssues(result.images);
        const selection = layers.find((layer) => layer.id === previous?.selectedId);

        selectLayer(restore ? null : selection ?? null);

        selectGroup(previous?.activeGroupId ?? activeGroupId);

        syncMap();
        const savedCenter = previous?.center;
        const restoreViewport = layers.length > 0 && canRestoreViewport(previous, mapInfo?.id);

        if (restoreViewport) {

            viewer.center = [...savedCenter];
            viewer.resolution = viewer.limitResolution(previous.resolution);

        } else {

            viewer.fit(result.bounds);

        }

        if (mapInfo) elements["map-crs"].value = mapInfo.definition;

        libraryReady = true;
        featureController?.invalidate();
        rasterCatalog?.frame();
        syncMap();
        setLayerPanelOpen(groups.length > 0);
        elements["library-status"].textContent = `${restoredImages.length} of ${result.images.length} images available`;

        if (result.scanError) {

            errorMessage.textContent = `Folder scan failed. ${result.scanError}`;
            errorMessage.hidden = false;

        }

        return true;

    } catch (error) {

        errorMessage.textContent = error.message;
        errorMessage.hidden = false;
        elements["library-status"].textContent = "Catalog could not be refreshed.";

        return false;

    } finally {

        setBusy(false);

    }

}

function renderCatalogIssues(images) {

    const group = groups[0];

    if (!group) return;

    const issues = images.filter((entry) => entry.status !== "ready" && !excludedPaths.has(entry.path));

    for (const image of issues) {

        const item = document.createElement("li");
        item.className = "layer catalog-issue";
        item.dataset.imagePath = image.path;
        const title = document.createElement("strong");
        title.textContent = image.name;
        const message = document.createElement("p");
        message.className = "library-error";
        message.textContent = image.status === "needs_crs" ? "Enter this image’s source EPSG code below, or place a matching PRJ beside the TIFF." : image.error;
        item.append(title, message);

        if (image.status === "needs_crs") {

            const form = document.createElement("form");
            form.className = "crs-assignment";
            const input = document.createElement("input");
            input.type = "text";
            input.required = true;
            input.placeholder = "e.g. EPSG:7599";
            input.setAttribute("aria-label", `Source CRS for ${image.path}`);
            const submit = document.createElement("button");
            submit.type = "submit";
            submit.className = "text-button";
            submit.textContent = "Save CRS";
            form.append(input, submit);
            form.addEventListener("submit", (event) => {

                event.preventDefault();
                loadLibrary({assignment: {id: image.id, crs: input.value.trim()}});

            });
            item.append(form);

        }

        group.issues.append(item);

    }

}

function setIcon(button, name) {

    const svgNamespace = "http://www.w3.org/2000/svg";
    const icon = document.createElementNS(svgNamespace, "svg");
    const use = document.createElementNS(svgNamespace, "use");
    icon.setAttribute("class", "icon");
    icon.setAttribute("aria-hidden", "true");
    use.setAttribute("href", `#icon-${name}`);
    icon.append(use);
    button.replaceChildren(icon);

}

function setLayerPanelOpen(open) {

    elements["layer-panel"].hidden = !open;
    elements["toggle-layers"].setAttribute("aria-expanded", String(open));
    setImagePanelOpen(open && groups.length > 0);

}

function setImagePanelOpen(open) {

    elements["image-panel"].hidden = !open;
    updateSelectionOutline();

}

function updateSelectionOutline() {

    pointExporter?.update();
    featureController?.syncProperties(libraryReady && !busy && !deletingItems);
    const listVisible = !elements["image-panel"].hidden && !elements["image-panel-content"].hidden;
    const selectedImages = layers.filter((image) => image.bounds && selectedIds.has(image.id) && image.visible && groups.some((group) => group.id === image.groupId && group.visible));
    viewer.selections = listVisible ? selectedImages.filter((image) => image.type !== "point").map((image) => image.bounds) : [];
    viewer.selectedPointIds = new Set(listVisible ? selectedImages.filter((image) => image.type === "point").map((image) => image.id) : []);
    const featureSelected = Boolean(featureController?.selection.size || featureController?.scope);
    const canDelete = libraryReady && !busy && !deletingItems && !movingItems && (selectedIds.size > 0 || featureSelected);
    elements["remove-images"].disabled = !canDelete;
    elements["delete-selected-items"].disabled = !canDelete;
    elements["move-selected-items"].disabled = !canDelete || preparingMove || groups.length < 2;
    elements["edit-button"].disabled = !libraryReady || busy || deletingItems || movingItems;
    elements["select-button"].disabled = !libraryReady || movingItems;
    elements["select-none"].disabled = movingItems || (selectedIds.size === 0 && !featureSelected);
    const featureCount = featureController?.summary.reduce((total, entry) => total + entry.count, 0) ?? 0;
    const groupFeatureCount = featureController?.summary.filter((entry) => entry.groupId === activeGroupId).reduce((total, entry) => total + entry.count, 0) ?? 0;
    elements["select-all-points"].disabled = !libraryReady || busy || movingItems || !featureController?.summary.some((entry) => entry.type === "point" && entry.count > 0);
    elements["select-all-segments"].disabled = !libraryReady || busy || movingItems || !featureController?.summary.some((entry) => entry.type === "polyline" && entry.count > 0);
    elements["select-all"].disabled = layers.length === 0 && !featureCount;
    elements["select-document-items"].disabled = layers.length === 0 && !featureCount;
    elements["select-layer-items"].disabled = !layers.some((image) => image.groupId === activeGroupId) && !groupFeatureCount;
    const selectedGroups = new Set(layers.filter((image) => selectedIds.has(image.id)).map((image) => image.groupId));
    const scopeLabel = selectedGroups.size > 1 ? ` across ${selectedGroups.size} layers` : "";
    const itemLabel = selectedIds.size === 1 ? "item" : "items";
    elements["selection-status"].textContent = selectedIds.size ? `${selectedIds.size} ${itemLabel} selected${scopeLabel}` : "";
    viewer.redraw();

}

function updateGroupEye(group) {

    group.toggle.setAttribute("aria-label", `Show layer ${group.name}`);
    group.toggle.setAttribute("aria-pressed", String(group.visible));
    group.toggle.title = `${group.visible ? "Hide" : "Show"} ${group.name}`;
    setIcon(group.toggle, group.visible ? "eye" : "eye-off");

}

function createGroup(state) {

    const group = {
        id: state.id, name: state.name, visible: state.visible !== false,
        opacity: Number.isFinite(state.opacity) ? Math.max(0, Math.min(100, state.opacity)) : 100,
    };
    const item = document.createElement("li");
    item.className = "image-group";
    const name = document.createElement("button");
    name.type = "button";
    name.className = "group-name";
    name.textContent = group.name;
    name.addEventListener("click", (event) => {

        event.preventDefault();
        selectGroup(group.id);
        setImagePanelOpen(true);

    });
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "icon-button";
    item.append(name, toggle);
    const images = document.createElement("ul");
    images.className = "group-images";
    group.item = item;
    group.selectButton = name;
    group.list = images;
    group.issues = document.createElement("ul");
    group.issues.className = "group-images";
    group.toggle = toggle;
    toggle.addEventListener("click", (event) => {

        event.preventDefault();
        group.visible = !group.visible;
        updateGroupEye(group);
        selectGroup(group.id);
        syncMap();

    });
    updateGroupEye(group);
    groups.push(group);
    elements.groups.prepend(item);

    return group;

}

function renderImagePage(group) {

    const images = layers.filter((image) => image.groupId === group.id).reverse();
    const pages = Math.max(1,Math.ceil(images.length/25));
    imagePage = Math.min(pages,Math.max(1,imagePage));
    for (const image of images) {

        image.item = null;
        image.selectButton = null;
        image.visibilityButton = null;
        image.meta = null;

    }

    const children = images.slice((imagePage-1)*25,imagePage*25).map(buildLayerRow);
    group.list.replaceChildren(...children);
    const controls = document.createElement("li");
    controls.className = "image-pagination";
    const pageLabel = document.createElement("span");
    pageLabel.textContent = `${imagePage} / ${pages}`;
    controls.append(pageLabel);

    for (const [label,delta] of [["Previous images",-1],["Next images",1]]) {

        const button = document.createElement("button");
        button.textContent = label;
        button.disabled = delta < 0 ? imagePage===1 : imagePage===pages;
        button.addEventListener("click",() => { imagePage+=delta; renderImagePage(group); });
        controls.append(button);

    }

    if (pages > 1) group.list.append(controls);

}

function selectGroup(id) {

    const group = groups.find((candidate) => candidate.id === id) ?? groups[0];

    if (!group) return;

    const changedGroup = activeGroupId !== group.id && selectedLayer?.groupId !== group.id;
    const clearPreviousSelection = changedGroup && selectionScope !== "document";

    if (clearPreviousSelection) selectLayer(null);

    activeGroupId = group.id;
    if (changedGroup) imagePage = 1;

    renderImagePage(group);
    elements.layers.replaceChildren(...(featureController ? [featureController.groupControls, group.issues, group.list] : [group.issues, group.list]));
    featureController?.syncGroups();
    elements["active-group-name"].textContent = `${group.name} Items`;
    const featureCount = featureController?.summary.filter((entry) => entry.groupId === group.id).reduce((total, entry) => total + entry.count, 0) ?? 0;
    elements["layer-image-count"].textContent = layers.filter((image) => image.groupId === group.id).length + featureCount;
    elements["no-group-images"].hidden = layers.filter((image) => image.groupId === group.id).length + featureCount > 0;

    for (const candidate of groups) {

        const active = candidate === group;
        candidate.item.classList.toggle("is-active", active);
        candidate.selectButton.setAttribute("aria-pressed", String(active));

    }

    elements["group-opacity"].value = 100 - group.opacity;
    elements["group-opacity"].setAttribute("aria-valuetext", `${100 - group.opacity}% wash`);
    updateSelectionOutline();
    saveView();

}

function selectLayer(layer, event = {}) {

    const group = groups.find((candidate) => candidate.id === layer?.groupId);
    const orderedIds = group ? layers.filter((image) => image.groupId === group.id).map((image) => image.id).reverse() : [];
    const toggle = Boolean(event.ctrlKey || event.metaKey);
    const range = Boolean(event.shiftKey);
    const replaceSelection = !layer || (!toggle && !range);

    if (replaceSelection) selectionScope = "layer";

    selectedIds = layer ? selectItems(orderedIds, selectedIds, layer.id, {toggle, range, anchor: selectionAnchor}) : new Set();
    selectedLayer = layer && selectedIds.has(layer.id) ? layer : layers.find((image) => selectedIds.has(image.id)) ?? null;

    if (!range) selectionAnchor = layer?.id ?? null;

    updateSelectionRows();

    if (!layer) return;

    selectGroup(layer.groupId);
    saveView();

}

function updateSelectionRows() {

    for (const image of layers) {

        const selected = selectedIds.has(image.id);
        image.item?.classList.toggle("is-selected", selected);
        image.selectButton?.setAttribute("aria-pressed", String(selected));

    }

    updateSelectionOutline();

}

function selectAllInScope(scope) {

    const cannotSelect = busy || movingItems || !libraryReady;

    if (cannotSelect) return;

    selectionScope = scope;
    featureController?.selectAll(scope === "layer" ? activeGroupId : "document");
    selectedIds = selectAllItems(layers, scope === "layer" ? activeGroupId : undefined);
    selectedLayer = layers.find((image) => selectedIds.has(image.id) && image.groupId === activeGroupId) ?? layers.find((image) => selectedIds.has(image.id)) ?? null;
    selectionAnchor = selectedLayer?.id ?? null;
    setLayerPanelOpen(true);
    elements["image-panel-content"].hidden = false;
    elements["toggle-images"].setAttribute("aria-expanded", "true");
    updateSelectionRows();
    saveView();

}

elements["select-none"].addEventListener("click", () => {

    if (busy || movingItems) return;

    selectLayer(null);
    featureController?.selectNone();
    saveView();

});
elements["select-layer-items"].addEventListener("click", () => selectAllInScope("layer"));
elements["select-document-items"].addEventListener("click", () => selectAllInScope("document"));

function selectAllFeatures(kind) {

    if (busy || movingItems || !libraryReady) return;

    selectLayer(null);
    selectionScope = "document";
    featureController.selectAll("document", kind);
    setLayerPanelOpen(true);
    elements["image-panel-content"].hidden = false;
    elements["toggle-images"].setAttribute("aria-expanded", "true");
    updateSelectionRows();

}

elements["select-all-points"].addEventListener("click", () => selectAllFeatures("point"));
elements["select-all-segments"].addEventListener("click", () => selectAllFeatures("polyline"));

function setLayerVisibility(layer, visible) {

    layer.visible = visible;
    layer.item?.classList.toggle("is-hidden", !visible);
    layer.visibilityButton?.setAttribute("aria-pressed", String(visible));
    if (layer.visibilityButton) layer.visibilityButton.title = `${visible ? "Hide" : "Show"} ${layer.name}`;
    if (layer.visibilityButton) setIcon(layer.visibilityButton, visible ? "eye" : "eye-off");
    syncMap();

}

async function navigateToImage(layer) {

    if (busy) return;

    if (!layer.bounds) {

        try {

            const result = await apiRequest(`${SETTINGS.catalogUrl}?${new URLSearchParams({crs: mapInfo.definition, id: layer.id})}`);
            const metadata = result.images[0];

            if (!layers.includes(layer)) return;

            if (!metadata?.bounds) throw new Error(metadata?.error ?? "This image is no longer available. Scan the folder again.");

            Object.assign(layer, metadata);

        } catch (error) {

            elements["last-point"].textContent = `Could not navigate to image: ${error.message}`;

            return;

        }

    }

    const group = groups.find((candidate) => candidate.id === layer.groupId);
    group.visible = true;

    if (group.opacity === 0) group.opacity = 100;

    updateGroupEye(group);
    setLayerVisibility(layer, true);
    selectLayer(layer);
    if (layer.type === "point") {

        viewer.center = [...layer.position];
        viewer.redraw();

    } else {

        viewer.fit(layer.bounds);

    }
    elements.map.focus();

}

function addLayer(metadata, state = {}) {

    layers.push({...metadata, groupId:state.groupId ?? activeGroupId, visible:state.visible !== false, inView:false});

}

function buildLayerRow(layer) {

    const metadata = layer;

    const item = document.createElement("li");
    item.className = "layer";
    const selectButton = document.createElement("button");
    selectButton.type = "button";
    selectButton.className = "layer-info";
    selectButton.title = `Select and go to ${metadata.path ?? metadata.name}. Ctrl-click to toggle selection; Shift-click to select a range.`;
    const title = document.createElement("span");
    title.className = "layer-name";
    title.textContent = metadata.name;
    const meta = document.createElement("span");
    meta.className = "layer-meta";
    meta.textContent = metadata.type === "point" ? `Point · X ${coordinateText(metadata.position[0], metadata.crs)} · Y ${coordinateText(metadata.position[1], metadata.crs)}` : metadata.width ? `${metadata.width}×${metadata.height} · ${metadata.crs.label}` : "Details load when viewed";
    selectButton.append(title, meta);
    const visibilityButton = document.createElement("button");
    visibilityButton.type = "button";
    visibilityButton.className = "icon-button";
    visibilityButton.setAttribute("aria-label", `Show ${metadata.name}`);
    Object.assign(layer,{item, selectButton, visibilityButton, meta});
    selectButton.addEventListener("click", (event) => {

        if (busy) return;

        const multiple = event.ctrlKey || event.metaKey || event.shiftKey;

        if (multiple) {

            selectLayer(layer, event);

        } else {

            navigateToImage(layer);

        }

    });
    item.addEventListener("contextmenu", (event) => openItemMenu(event, layer));
    selectButton.addEventListener("keydown", (event) => {

        const menuKey = event.key === "ContextMenu" || (event.shiftKey && event.key === "F10");

        if (menuKey) openItemMenu(event, layer);

    });
    visibilityButton.addEventListener("click", () => setLayerVisibility(layer, !layer.visible));
    item.append(selectButton, visibilityButton);
    item.classList.toggle("is-selected",selectedIds.has(layer.id));
    selectButton.setAttribute("aria-pressed",String(selectedIds.has(layer.id)));
    visibilityButton.setAttribute("aria-pressed",String(layer.visible));
    setIcon(visibilityButton,layer.visible ? "eye" : "eye-off");

    return item;

}

function selectMapImage(image) {

    if (image?.type === "cluster") {

        viewer.zoom(2);
        viewer.center = [...image.positions[0]];
        viewer.redraw("view");

        return;

    }


    if (["point", "polyline"].includes(image?.type)) {

        featureController.selectOnMap(image);

        return;

    }

    if (busy) return;

    const layer = layers.find((candidate) => candidate.id === image.id);

    if (!layer) return;

    selectGroup(layer.groupId);
    selectLayer(layer, {ctrlKey: true});
    const ordered = layers.filter((candidate) => candidate.groupId === layer.groupId).reverse();
    imagePage = Math.floor(ordered.indexOf(layer) / 25) + 1;
    renderImagePage(groups.find((group) => group.id === layer.groupId));
    setLayerPanelOpen(true);
    elements["image-panel-content"].hidden = false;
    elements["toggle-images"].setAttribute("aria-expanded", "true");
    updateSelectionOutline();

    if (selectedIds.has(layer.id)) layer.item?.scrollIntoView({block: "nearest"});

}

function openMapItemMenu(event, image) {

    if (["point", "polyline"].includes(image?.type)) {

        event.preventDefault();
        featureController.selectionState.toggle(image, true);
        featureController.updateSelection();
        featureController.open(image.type, image.groupId);

        return;

    }

    const layer = selectedLayer ?? layers.find((candidate) => candidate.id === image?.id);

    if (layer) openItemMenu(event, layer);

}

function openItemMenu(event, layer) {

    event.preventDefault();

    if (busy) return;

    if (!selectedIds.has(layer.id)) selectLayer(layer);

    const menu = elements["item-context-menu"];
    menu.hidden = false;
    const bounds = layer.selectButton?.getBoundingClientRect() ?? elements.map.getBoundingClientRect();
    const left = Math.min(event.clientX || bounds.left, window.innerWidth - menu.offsetWidth - 8);
    const top = Math.min(event.clientY || bounds.bottom, window.innerHeight - menu.offsetHeight - 8);
    menu.style.left = `${Math.max(8, left)}px`;
    menu.style.top = `${Math.max(8, top)}px`;
    elements["move-items"].focus();

}

async function openMoveItems() {

    if (busy || deletingItems || movingItems || preparingMove || !libraryReady) return;

    elements["item-context-menu"].hidden = true;
    const identity = documentSession?.id;
    const selectedImages = layers.filter((image) => selectedIds.has(image.id));
    const selection = featureController.selectionState.payload();
    const selectionKey = JSON.stringify([selection, [...selectedIds]]);
    let selectedFeatures = [];
    preparingMove = true;
    updateSelectionOutline();

    try {

        if (selection.scope || selection.ids.length) {

            const result = await featureController.request({selectionSummary: 1, selection: JSON.stringify(selection)});
            selectedFeatures = result.groups;

        }

    } catch (failure) {

        if (documentSession?.id === identity) elements["last-point"].textContent = `Could not prepare move: ${failure.message}`;
        return;

    } finally {

        preparingMove = false;
        updateSelectionOutline();

    }

    const currentSelectionKey = JSON.stringify([featureController.selectionState.payload(), [...selectedIds]]);

    if (documentSession?.id !== identity || currentSelectionKey !== selectionKey || busy || movingItems || deletingItems) return;

    const destination = elements["destination-layer"];
    destination.replaceChildren();
    const selectedGroupIds = new Set([...selectedImages.map((image) => image.groupId), ...selectedFeatures.map((entry) => entry.groupId)]);
    const selectedCount = selectedImages.length + selectedFeatures.reduce((total, entry) => total + entry.count, 0);

    if (!selectedCount) return;

    for (const group of groups) {

        const option = document.createElement("option");
        option.value = group.id;
        option.disabled = selectedGroupIds.size === 1 && selectedGroupIds.has(group.id);
        option.textContent = option.disabled ? `${group.name} (current layer)` : group.name;
        destination.append(option);

    }

    const itemLabel = selectedCount === 1 ? "item" : "items";
    elements["move-items-count"].textContent = `${selectedCount} selected ${itemLabel}`;
    elements["move-items-error"].textContent = "";
    const sources = groups.filter((group) => selectedGroupIds.has(group.id)).map((group) => group.name);
    elements["move-items-source"].textContent = `Currently in: ${sources.join(", ")}`;
    const firstDestination = [...destination.options].find((option) => !option.disabled);
    destination.value = firstDestination?.value ?? "";
    elements["move-items-empty"].hidden = Boolean(firstDestination);
    elements["confirm-move-items"].disabled = !firstDestination;
    elements["move-items-dialog"].showModal();

}

elements["move-items"].addEventListener("click", openMoveItems);
elements["move-selected-items"].addEventListener("click", openMoveItems);
elements["move-items-form"].addEventListener("submit", async (event) => {

    event.preventDefault();
    const target = groups.find((group) => group.id === elements["destination-layer"].value);

    if (!target || busy) return;

    elements["move-items-form"].inert = true;

    try {

        const moved = await moveSelectedItems(target);

        if (moved) elements["move-items-dialog"].close();
        else elements["move-items-error"].textContent = elements["last-point"].textContent;

    } finally {

        elements["move-items-form"].inert = false;

    }

});

async function moveSelectedItems(target) {

    if (movingItems || busy || deletingItems || !libraryReady) return false;

    const identity = documentSession?.id;
    const moving = layers.filter((image) => selectedIds.has(image.id) && image.groupId !== target.id);
    movingItems = true;
    updateSelectionOutline();

    try {

        const moved = await featureController.moveSelection(target.id);

        if (!moved || documentSession?.id !== identity) return false;

        for (const image of moving) {

            if (!layers.includes(image)) continue;

            image.groupId = target.id;
            image.item?.remove();

        }

        selectionScope = "layer";
        selectGroup(target.id);
        syncMap();
        saveView();

        return true;

    } finally {

        movingItems = false;
        updateSelectionOutline();

    }

}

function removeDocumentImages(images) {

    for (const image of images) {

        if (image.type !== "point") excludedPaths.add(image.path);
        image.item?.remove();
        layers.splice(layers.indexOf(image), 1);

    }

    selectLayer(null);
    selectGroup(activeGroupId);
    syncMap();
    saveView();

}

async function removeSelectedItems() {

    if (busy || deletingItems || movingItems || !libraryReady) return;

    const identity = documentSession?.id;
    const selectedImages = layers.filter((image) => selectedIds.has(image.id));
    deletingItems = true;
    elements["item-context-menu"].hidden = true;
    updateSelectionOutline();

    try {

        const removed = await featureController.removeSelection();

        if (!removed || documentSession?.id !== identity) return;

        removeDocumentImages(selectedImages.filter((image) => layers.includes(image)));

    } finally {

        deletingItems = false;
        updateSelectionOutline();

    }

}

elements["remove-images"].addEventListener("click", removeSelectedItems);
elements["remove-items-menu"].addEventListener("click", removeSelectedItems);
elements["delete-selected-items"].addEventListener("click", removeSelectedItems);
elements["rename-layer"].addEventListener("click", () => {

    if (busy) return;

    const group = groups.find((candidate) => candidate.id === activeGroupId);
    elements["layer-new-name"].value = group.name;
    elements["rename-layer-dialog"].showModal();
    elements["layer-new-name"].focus();

});
elements["rename-layer-form"].addEventListener("submit", (event) => {

    event.preventDefault();
    const name = elements["layer-new-name"].value.trim();

    if (!name) return;

    const group = groups.find((candidate) => candidate.id === activeGroupId);
    group.name = name;
    group.selectButton.textContent = name;
    updateGroupEye(group);
    selectGroup(group.id);
    elements["rename-layer-dialog"].close();

});
elements["cancel-rename-layer"].addEventListener("click", () => elements["rename-layer-dialog"].close());
elements["delete-layer"].addEventListener("click", () => {

    const cannotDelete = busy || groups.length <= 1;

    if (cannotDelete) return;

    const group = groups.find((candidate) => candidate.id === activeGroupId);
    elements["delete-layer-message"].textContent = `Delete “${group.name}” and remove its ${layers.filter((image) => image.groupId === group.id).length} image(s) from this document? Source files remain on disk.`;
    elements["delete-layer-dialog"].showModal();

});
elements["confirm-delete-layer"].addEventListener("click", () => {

    const cannotDelete = busy || groups.length <= 1;

    if (cannotDelete) return;

    const group = groups.find((candidate) => candidate.id === activeGroupId);

    for (const item of group.issues.children) {

        if (item.dataset.imagePath) excludedPaths.add(item.dataset.imagePath);

    }

    removeDocumentImages(layers.filter((image) => image.groupId === group.id));
    group.item.remove();
    groups.splice(groups.indexOf(group), 1);
    selectLayer(null);

    selectGroup(groups[0].id);

    syncMap();
    saveView();
    elements["delete-layer-dialog"].close();

});
elements["cancel-delete-layer"].addEventListener("click", () => elements["delete-layer-dialog"].close());
elements["cancel-move-items"].addEventListener("click", () => elements["move-items-dialog"].close());
elements["move-items-dialog"].addEventListener("cancel", (event) => { if (movingItems) event.preventDefault(); });
document.addEventListener("pointerdown", (event) => {

    if (!elements["item-context-menu"].contains(event.target)) elements["item-context-menu"].hidden = true;

});
document.addEventListener("keydown", (event) => {

    if (event.key === "Escape") elements["item-context-menu"].hidden = true;

});

elements["catalog-settings"].addEventListener("submit", (event) => {

    event.preventDefault();
    const folder = elements["catalog-folder"].value.trim();
    loadLibrary({folder});

});
elements["map-settings"].addEventListener("submit", async (event) => {

    event.preventDefault();

    if (busy) return;

    const error = elements["map-settings-error"];
    error.hidden = true;
    const loaded = await loadLibrary();

    if (loaded) {

        elements["map-settings-dialog"].close();

    } else {

        error.textContent = elements["library-error"].textContent;
        error.hidden = false;

    }

});
elements["open-map-settings"].addEventListener("click", () => {

    elements["map-crs"].value = mapInfo?.definition ?? "";
    elements["map-settings-error"].hidden = true;
    elements["map-settings-dialog"].showModal();
    elements["map-crs"].focus();

});
elements["cancel-map-settings"].addEventListener("click", () => elements["map-settings-dialog"].close());
elements["toggle-images"].addEventListener("click", () => {

    const expanded = elements["toggle-images"].getAttribute("aria-expanded") !== "true";
    elements["toggle-images"].setAttribute("aria-expanded", String(expanded));
    elements["image-panel-content"].hidden = !expanded;
    updateSelectionOutline();

});
elements["close-images"].addEventListener("click", () => {

    setImagePanelOpen(false);
    groups.find((group) => group.id === activeGroupId)?.selectButton.focus();

});
elements["zoom-in"].addEventListener("click", () => viewer.zoom(2));
elements["zoom-out"].addEventListener("click", () => viewer.zoom(0.5));
elements["fit-all"].addEventListener("click", () => featureController.fitAll());
elements["toggle-layers"].addEventListener("click", () => setLayerPanelOpen(elements["layer-panel"].hidden));
elements["close-layers"].addEventListener("click", () => {

    setLayerPanelOpen(false);
    elements["toggle-layers"].focus();

});
elements["new-layer-form"].addEventListener("submit", async (event) => {

    event.preventDefault();
    if (movingItems) return;
    const name = elements["new-layer-name"].value.trim();

    if (!name) return;

    const id = `layer-${Date.now()}-${groups.length}`;
    const group = createGroup({id, name});

    const moveSelectedImage = selectedIds.size > 0 && elements["move-selected-image"].checked;

    if (moveSelectedImage) {

        await moveSelectedItems(group);

    } else if (!selectedIds.size) {

        selectGroup(id);

    }

    elements["new-layer-name"].value = "";
    elements["new-layer-dialog"].close();
    setImagePanelOpen(true);
    syncMap();
    saveView();

});
elements["group-opacity"].addEventListener("input", (event) => {

    const group = groups.find((candidate) => candidate.id === activeGroupId);
    group.opacity = 100 - event.currentTarget.valueAsNumber;
    event.currentTarget.setAttribute("aria-valuetext", `${100 - group.opacity}% wash`);
    syncMap();

});
elements["open-new-layer"].addEventListener("click", () => {

    elements["move-selected-image"].disabled = !selectedLayer;
    elements["move-selected-image"].checked = false;
    elements["new-layer-dialog"].showModal();
    elements["new-layer-name"].focus();

});
elements["cancel-new-layer"].addEventListener("click", () => elements["new-layer-dialog"].close());
function clearDocument() {

    pointExporter?.cancel();
    libraryReady = false;
    rasterCatalog?.clear();
    featureController?.clear();
    stopMeasurement();
    layers.length = 0;
    otherItems = [];
    groups.length = 0;
    elements.layers.replaceChildren();
    elements.groups.replaceChildren();
    selectLayer(null);
    viewer.setPoint(null);
    mapInfo = null;
    syncMap();
    setLayerPanelOpen(false);
    elements["library-status"].textContent = "No document open";
    elements["catalog-folder"].value = "";
    document.querySelector("main").inert = true;
    elements["open-settings"].disabled = true;

}

const refreshTileCache = setupTileCacheControls(elements);
elements["open-settings"].addEventListener("click", () => {

    elements["settings-dialog"].showModal();
    refreshTileCache();

});
elements["close-settings"].addEventListener("click", () => elements["settings-dialog"].close());

rasterCatalog = new RasterCatalog({viewer, mapInfo:() => mapInfo,layers:() => layers,request:(query,signal) => apiRequest(`${SETTINGS.catalogUrl}?${new URLSearchParams(query)}`,{signal}),status:(text) => { elements["raster-load-status"].textContent = text; },updated:() => {

    for (const image of layers) {

        if (image.meta && image.width) image.meta.textContent = `${image.width}×${image.height} · ${image.crs?.label ?? ""}`;

    }

    syncMap();

}});

featureController = new FeatureController({elements, viewer, session: () => documentSession, groups: () => groups, mapInfo: () => mapInfo, activeGroup: () => activeGroupId, rasterCount: () => layers.filter((image) => image.groupId === activeGroupId).length, onSelection: updateSelectionOutline, isAdding: () => ["point", "polyline"].includes(tools.mode), status: (text) => { elements["last-point"].textContent = text; }});

documentSession = setupDocuments({
    elements,
    snapshot: viewState,
    legacy: savedView,
    clear: clearDocument,
    onRecoveredFeature: () => { featureController.viewport.invalidate({preserveFeatures: true}); elements["last-point"].textContent = "Previous feature save confirmed. Check the map before retrying."; },
    onActive: (record) => {

        featureController.setDocument(record);
        syncMap();

    },
    load: async (state) => {

        libraryReady = false;
        const loaded = await loadLibrary({folder: state.root, restore: state});
        document.querySelector("main").inert = !loaded;
        elements["open-settings"].disabled = !loaded;

        return loaded;

    },
});

elements["culvert-panel"].configure({
    request: apiRequest,
    mapState: () => mapInfo ? {measurement: viewer.measurement, lastPoint: lastMapPoint, crs: mapInfo.definition, crsUnits: mapInfo.crs.units} : null,
    showWatershed: (points, crs) => {

        viewer.watershedOutline = points ? {points, crs} : null;
        viewer.redraw();

    },
    showLandCover: showLandCover,
    showCulvert: (line) => {

        viewer.culvertLine = line ?? null;
        viewer.redraw();

    },
    showSuggestion: (suggestion) => {

        viewer.culvertSuggestion = suggestion ? {inlet: suggestion.inlet, outlet: suggestion.outlet, crs: suggestion.crs} : null;

        if (suggestion) {

            // Frame the suggestion in the part of the map that the culvert window does not cover.
            const [inlet, outlet] = [suggestion.inlet, suggestion.outlet];
            const span = Math.hypot(outlet[0] - inlet[0], outlet[1] - inlet[1]) * 3;
            const bounds = [Math.min(inlet[0], outlet[0]) - span, Math.min(inlet[1], outlet[1]) - span, Math.max(inlet[0], outlet[0]) + span, Math.max(inlet[1], outlet[1]) + span];
            const canvas = elements.map.getBoundingClientRect();
            const dialog = elements["culvert-panel"].querySelector("dialog");
            const panelLeft = dialog?.open ? dialog.getBoundingClientRect().left - canvas.left : canvas.width;
            const width = Math.max(240, Math.min(canvas.width, panelLeft - 12));
            viewer.fit(bounds, {left: 0, top: 0, width, height: canvas.height});

        }

        viewer.redraw();

    },
    captureMap: () => {

        const capture = mapInfo ? viewer.capture() : null;

        return capture ? {...capture, units: mapInfo.crs.units, crs: mapInfo.crs.label} : null;

    },
});
function showLandCover(landCover) {

    viewer.landCover = landCover?.polygons?.length ? {visible: true, ...landCover} : null;
    viewer.redraw();

}

elements["land-cover-panel"].configure({
    request: apiRequest,
    folder: () => elements["culvert-panel"].folder(),
    drainage: () => elements["culvert-panel"].drainage(),
    showLandCover,
    startTool: (type, label) => tools.activate(type, label),
    stopTool: () => { if (tools.mode !== "none") tools.deactivate(); },
    traceDrainage: () => tools.activate("trace"),
    useInWorkflow: async (landCover) => {

        await elements["culvert-panel"].open();
        elements["culvert-panel"].applyLandCover(landCover);

    },
});
elements["open-land-cover"].addEventListener("click", () => {

    elements["drainage-menu"].hidePopover();
    elements["land-cover-panel"].open();

});
elements["culvert-panel"].addEventListener("open-land-cover", () => elements["land-cover-panel"].open());
elements["culvert-panel"].addEventListener("place-culvert", startCulvertPlacement);
// DrawingTools starts the tool from the menu item; the windows are hidden as well.
elements["place-culvert"].addEventListener("click", () => { if (tools.mode === "culvert") minimizeWindows(); });
elements["open-culvert-design"].addEventListener("click", () => {

    elements["culvert-menu"].hidePopover();
    elements["culvert-panel"].open();

});

pointExporter = new PointExporter({elements, session: () => documentSession, selection: () => featureController.selectionState.payload(), activeGroup: () => groups.find((group) => group.id === activeGroupId), summary: () => featureController.summary, ready: () => libraryReady && !busy});
