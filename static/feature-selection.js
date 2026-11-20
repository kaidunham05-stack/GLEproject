/**
 * Selection remains meaningful when most features have never been downloaded.
 */
export class FeatureSelection {

    constructor() {

        this.ids = new Set();
        this.excluded = new Set();
        this.scope = null;
        this.kind = null;

    }

    includes(record) {

        const inScope = this.matchesScope(record);

        return !this.excluded.has(record.id) && (inScope || this.ids.has(record.id));

    }

    toggle(record, selected = !this.includes(record)) {

        const inScope = this.matchesScope(record);

        if (selected) {

            this.excluded.delete(record.id);

            if (!inScope) this.ids.add(record.id);

        } else {

            this.ids.delete(record.id);

            if (inScope) this.excluded.add(record.id);

        }

    }

    matchesScope(record) {

        const matchingLayer = this.scope === "document" || (this.scope !== null && this.scope === record.groupId);

        const matchingKind = !this.kind || this.kind === record.type || (this.kind === "point" && record.type === "cluster");

        return matchingLayer && matchingKind;

    }

    all(scope, kind = null) {

        this.clear();
        this.scope = scope;
        this.kind = kind;

    }

    clear() {

        this.ids.clear();
        this.excluded.clear();
        this.scope = null;
        this.kind = null;

    }

    payload() {

        return {ids: [...this.ids], scope: this.scope, excludedIds: [...this.excluded], ...(this.kind ? {kind: this.kind} : {})};

    }

    visibleIds(records) {

        return new Set(records.filter((record) => this.includes(record)).map((record) => record.id));

    }

}
