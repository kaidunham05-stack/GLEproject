/**
 * Plain-language messages for culvert workflow request failures.
 */

/**
 * Explain a dropped connection: browsers report only "Failed to fetch" (Chrome),
 * "NetworkError" (Firefox) or "Load failed" (Safari) when the local server stopped
 * or restarted while a request was running.
 *
 * @param {unknown} error The rejected request's error.
 * @returns {string} The message to show the user.
 */
export function explainError(error) {

    const connectionLost = error instanceof TypeError || /failed to fetch|networkerror|load failed/i.test(error?.message ?? "");

    if (connectionLost) return "Lost connection to the app. Check the Terminal running python3 app.py: if it stopped, start it again, reload this page, then try again.";

    return error?.message ?? String(error);

}
