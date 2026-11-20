/**
 * Show disposable server tile storage and clear it independently of documents.
 */
export function setupTileCacheControls(elements) {

    const status = elements["tile-cache-usage"];
    const clear = elements["clear-tile-cache"];

    async function refresh(method = "GET") {

        clear.disabled = true;
        status.textContent = method === "DELETE" ? "Clearing tile cache…" : "Checking tile storage…";

        try {

            const response = await fetch("/api/tile-cache", {method});

            if (!response.ok) throw new Error("Tile cache unavailable; imagery is rendered without it.");

            const usage = await response.json();
            status.textContent = `${(usage.bytes / 1e9).toFixed(3)} GB of 5 GB · ${usage.tiles.toLocaleString()} tiles`;

        } catch (error) {

            status.textContent = error.message;

        } finally {

            clear.disabled = false;

        }

    }

    clear.addEventListener("click", () => refresh("DELETE"));

    return refresh;

}
