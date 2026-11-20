/**
 * Best-effort browser persistence for workspace snapshots. This adapter owns
 * the legacy storage key; the workspace model does not depend on localStorage.
 */
const VIEW_STORAGE_KEY = "aerial-image-viewer.catalog-view.v1";

export class WorkspaceStorage {

    constructor(getStorage) {

        this.getStorage = getStorage;
        this.lastSaved = "";

    }

    read() {

        try {

            const state = JSON.parse(this.getStorage().getItem(VIEW_STORAGE_KEY));

            return state && Array.isArray(state.layers) ? state : null;

        } catch {

            return null;

        }

    }

    write(state) {

        try {

            const text = JSON.stringify(state);

            if (text === this.lastSaved) return true;

            this.getStorage().setItem(VIEW_STORAGE_KEY, text);
            this.lastSaved = text;

            return true;

        } catch {

            // Storage denial or exhaustion must not interrupt map interaction.
            return false;

        }

    }

}
