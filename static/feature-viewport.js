/**
 * Bounded viewport cache: prioritize visible geometry, then preload surrounding features.
 */
import {featureBounds} from "./document-features.js";

export class FeatureViewport {

    constructor({viewer, request, mapInfo, groups, getDocumentId, getScope, getSelection, showStatus}) {

        Object.assign(this, {viewer, request, mapInfo, groups, getDocumentId, getScope, getSelection, showStatus});
        this.generation = 0;
        this.cacheBounds = null;

    }

    get documentId() { return this.getDocumentId?.(); }
    get scope() { return this.getScope?.(); }

    clear({preserveFeatures = false} = {}) {

        clearTimeout(this.timer);
        this.abort?.abort();
        this.generation++;
        this.cacheBounds = null;
        this.pendingKey = null;
        this.retainUntilLoaded = preserveFeatures;

        if (!preserveFeatures) this.viewer.vectorFeatures = [];

    }

    invalidate(options) {

        this.clear(options);
        this.frame();

    }

    publish(features) {

        this.viewer.vectorFeatures = features;
        const selection = this.getSelection?.();

        if (selection) this.viewer.featureSelection = selection.visibleIds(features);

        this.viewer.redraw();

    }

    /**
     * Add acknowledged geometry in the current map CRS without reloading a complete cache.
     * Incomplete caches and cluster overviews refresh atomically after keeping the new marker.
     */
    insert(records) {

        const visibleGroups = this.groups().filter((group) => group.visible).map((group) => group.id);
        const additions = records.filter((record) => record.visible !== false && visibleGroups.includes(record.groupId));

        if (!additions.length) return;

        const features = new Map(this.viewer.vectorFeatures.map((feature) => [feature.id, feature]));

        for (const record of additions) {

            const positions = record.type === "point" ? [record.coordinates.slice(0, 2)] : record.coordinates.map((point) => point.slice(0, 2));
            features.set(record.id, {...record, positions, bounds: featureBounds({positions})});

        }

        const merged = [...features.values()];
        const vertices = merged.reduce((total, feature) => total + feature.positions.length, 0);
        const bytes = new TextEncoder().encode(JSON.stringify(merged)).length;
        const withinBudget = merged.length <= 5000 && vertices <= 50000 && bytes <= 8_000_000;
        const needsOverview = merged.some((feature) => feature.type === "cluster") || merged.filter((feature) => feature.type === "point").length > 1500;
        const needsRefresh = !this.cacheBounds || this.pendingKey || this.truncated || needsOverview || !withinBudget;

        if (withinBudget) this.publish(merged);

        if (needsRefresh) this.invalidate({preserveFeatures: true});

    }

    frame() {

        const map = this.mapInfo();
        const ready = this.documentId && map && this.viewer.canvas.clientWidth;

        if (!ready) return;

        const [west, north] = this.viewer.mapPoint([0, 0]);
        const [east, south] = this.viewer.mapPoint([this.viewer.canvas.clientWidth, this.viewer.canvas.clientHeight]);
        const visible = [west, south, east, north];
        const visibleGroups = this.groups().filter((group) => group.visible).map((group) => group.id);
        const detail = Math.floor(Math.log2(this.viewer.resolution));
        const key = `${this.documentId}:${map.definition}:${visibleGroups.join(",")}:${detail}`;
        const viewKey = `${key}:${visible.join(",")}`;
        const cached = this.cacheBounds;
        const complete = !this.truncated || this.loadedViewKey === viewKey;
        const contained = cached && complete && this.cacheKey === key && west >= cached[0] && south >= cached[1] && east <= cached[2] && north <= cached[3];

        if (contained || this.pendingKey === viewKey) return;

        clearTimeout(this.timer);
        this.abort?.abort();
        this.generation++;
        this.pendingKey = viewKey;
        const paddingX = (east - west) * 0.5;
        const paddingY = (north - south) * 0.5;
        const bounds = [west - paddingX, south - paddingY, east + paddingX, north + paddingY];
        this.timer = setTimeout(() => this.loadViewport(bounds, key, map.definition, visibleGroups, visible, viewKey), 180);

    }

    async loadViewport(bounds, key, crs, visibleGroups, visible = null, viewKey = null) {

        this.abort?.abort();
        const abort = new AbortController();
        this.abort = abort;
        const generation = ++this.generation;
        const features = new Map();
        let vertices = 0;
        let bytes = 0;
        let truncated = false;
        let clustered = false;
        const atomic = this.retainUntilLoaded === true;
        const phases = visible ? [visible, bounds] : [bounds];

        try {

            for (const region of phases) {

                let page = 1;
                let cursor = 0;
                let hasMore;

                do {

                    const result = await this.request({bbox: region.join(","), crs, groups: JSON.stringify(visibleGroups), page, after: cursor, pageSize: 500, lod: 1, resolution: this.viewer.resolution ?? 0}, abort.signal);

                    if (generation !== this.generation) return;

                    clustered = clustered || result.items.some((feature) => feature.type === "cluster");

                    for (const feature of result.items) {

                        if (features.has(feature.id) || !visibleGroups.includes(feature.groupId)) continue;

                        const count = feature.positions.length;
                        const size = new TextEncoder().encode(JSON.stringify(feature)).length;
                        const exceeds = features.size >= 5000 || vertices + count > 50000 || bytes + size > 8_000_000;

                        if (exceeds) {

                            truncated = true;
                            break;

                        }

                        features.set(feature.id, {...feature, bounds: featureBounds(feature)});
                        vertices += count;
                        bytes += size;

                    }

                    if (!atomic) this.publish([...features.values()]);
                    hasMore = result.hasMore ?? page < result.pages;
                    cursor = result.nextCursor ?? 0;
                    page++;

                } while (hasMore && !truncated);

                if (truncated || clustered) break;

            }

            if (atomic) this.publish([...features.values()]);

            this.retainUntilLoaded = false;
            this.cacheBounds = clustered && visible ? visible : bounds;
            this.cacheKey = key;
            this.loadedViewKey = viewKey;
            this.truncated = truncated;
            this.showStatus(truncated ? "Nearby feature/geometry display limit reached; zoom in for more detail." : "");

        } catch (failure) {

            if (generation === this.generation && failure.name !== "AbortError") this.showStatus(`Feature loading failed: ${failure.message}. Pan or zoom to retry.`);

        } finally {

            if (generation === this.generation) this.pendingKey = null;

        }

    }

}
