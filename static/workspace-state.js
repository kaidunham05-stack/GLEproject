/**
 * Describe workspace snapshots without DOM nodes, browser storage, or tile caches.
 * Keep the existing saved-view shape compatible while document workflows evolve.
 */
export function snapshotWorkspace({root, mapCrs, mapId, images, groups, activeGroupId, selectedId, center, resolution, excludedPaths = [], items = []}) {

    return {
        root,
        mapCrs,
        mapId,
        layers: images.map((image) => ({id: image.id, path: image.path, visible: image.visible})),
        groups: groups.map((group) => ({id: group.id, name: group.name, visible: group.visible, opacity: group.opacity})),
        memberships: Object.fromEntries(images.map((image) => [image.id, image.groupId])),
        activeGroupId,
        selectedId,
        center: [...center],
        resolution,
        excludedPaths: [...excludedPaths],
        items: structuredClone(items),
    };

}

/**
 * Preserve document content when reopening or changing only the path spelling.
 */
export function reconcileCatalogFolder(previous, root, {switching = false, restoring = false, changed = false} = {}) {

    if (!previous) return {state: null, replaced: false};

    const replaced = switching ? !restoring && changed : previous.root !== root;
    const state = replaced ? {...previous, root, layers: [], memberships: {}, excludedPaths: [], selectedId: null, mapId: null} : {...previous, root};

    return {state, replaced};

}

/**
 * Reconcile saved references with the current catalog, omitting removed images
 * and appending newly discovered images. Catalog metadata remains authoritative.
 */
export function restoreCatalogImages(images, saved, defaultGroupId) {

    const excluded = new Set(saved?.excludedPaths ?? []);
    const available = new Map(images.filter((image) => image.status === "ready" && !excluded.has(image.path)).map((image) => [image.id, image]));
    const savedImages = saved?.layers ?? [];
    const byPath = new Map([...available.values()].map((image) => [image.path, image]));
    const savedIds = new Set(savedImages.filter((image) => !image.path).map((image) => image.id));
    const savedPaths = new Set(savedImages.filter((image) => image.path).map((image) => image.path));
    const discovered = [...available.values()].filter((image) => !savedPaths.has(image.path) && !savedIds.has(image.id));
    const restored = [];

    for (const entry of [...savedImages, ...discovered]) {

        const metadata = entry.path ? byPath.get(entry.path) : available.get(entry.id);

        if (!metadata) continue;

        const groupId = saved?.memberships?.[entry.id] ?? defaultGroupId;
        restored.push({metadata, state: {visible: entry.visible !== false, groupId}});

    }

    return restored;

}

export function canRestoreViewport(saved, mapId) {

    const center = saved?.center;

    return Boolean(mapId && saved?.mapId === mapId && Array.isArray(center)
        && center.length === 2 && center.every(Number.isFinite)
        && Number.isFinite(saved.resolution) && saved.resolution > 0);

}
