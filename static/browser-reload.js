/**
 * Poll development versions and refresh only after application save/draft guards agree.
 * Editing inputs stay focused until the user leaves them; failed checks retry later.
 */
export class BrowserReload {

    constructor({version, fetchVersion, prepare, refresh}) {

        Object.assign(this, {version, fetchVersion, prepare, refresh});
        this.running = false;

    }

    async check() {

        if (this.running) return;

        this.running = true;

        try {

            const result = await this.fetchVersion();

            if (!result.enabled || result.version === this.version) return;

            if (!await this.prepare()) return;

            this.refresh();

        } catch {

            // A restarting server or a failed save is retried on the next poll.

        } finally {

            this.running = false;

        }

    }

}

if (typeof document !== "undefined") {

    const script = document.querySelector("script[data-dev-version]");

    if (script) {

        const watcher = new BrowserReload({
            version: script.dataset.devVersion,
            fetchVersion: async () => {

                const response = await fetch("/api/development/version", {cache: "no-store"});

                if (!response.ok) throw new Error("Server is restarting");

                return response.json();

            },
            prepare: async () => {

                if (document.activeElement?.matches("input, textarea, select, [contenteditable=true]")) return false;

                const pending = [];
                const event = new CustomEvent("viewer:before-reload", {cancelable: true, detail: {waitUntil: (promise) => pending.push(promise)}});

                const allowed = window.dispatchEvent(event);
                await Promise.all(pending);

                return allowed;

            },
            refresh: () => location.reload(),
        });
        const timer = setInterval(() => watcher.check(), 2000);
        window.addEventListener("pagehide", () => clearInterval(timer), {once: true});

    }

}
