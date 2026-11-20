/**
 * Fetch only intersecting raster metadata; document membership uses light references.
 */
export class RasterCatalog {

    constructor({viewer, mapInfo, layers, request, updated, status = () => {}}) {

        Object.assign(this,{viewer,mapInfo,layers,request,updated,status});
        this.epoch = 0;
        this.retryDelay = 1000;

    }

    clear() {

        clearTimeout(this.timer);
        this.abort?.abort();
        this.epoch++;
        this.key = null;
        this.retryDelay = 1000;
        this.status("");

    }

    frame() {

        const map = this.mapInfo();

        if (!map || !this.layers().length) return;

        const [west,north] = this.viewer.mapPoint([0,0]);
        const [east,south] = this.viewer.mapPoint([this.viewer.canvas.clientWidth,this.viewer.canvas.clientHeight]);
        const key = `${map.id}:${west},${south},${east},${north}`;

        if (key === this.key) return;

        this.clear();
        this.key = key;
        this.timer = setTimeout(() => this.load([west,south,east,north],map.definition),150);

    }

    async load(bounds,crs) {

        const epoch = ++this.epoch;
        this.abort = new AbortController();

        try {

            let page = 1;
            let pages = 1;
            const found = [];

            do {

                const result = await this.request({bbox:bounds.join(","),crs,page,pageSize:100},this.abort.signal);

                if (epoch !== this.epoch) return;

                found.push(...result.images);
                pages = result.pages;
                page++;

            } while (page <= pages);

            const byId = new Map(found.map((image) => [image.id,image]));

            for (const layer of this.layers()) {

                const metadata = byId.get(layer.id);

                if (metadata) {

                    Object.assign(layer,metadata);

                } else {

                    delete layer.url;
                    delete layer.sourceBounds;
                    delete layer.crs;

                }


                layer.inView = Boolean(metadata);

            }

            this.updated();
            this.retryDelay = 1000;
            this.status("");

        } catch (error) {

            if (error.name === "AbortError" || epoch !== this.epoch) return;

            const delay = this.retryDelay;
            this.retryDelay = Math.min(delay * 2, 30000);
            this.status("Image metadata unavailable; retrying…");
            this.timer = setTimeout(() => this.load(bounds,crs), delay);

        }

    }

}
