/**
 * Resolve normal, toggle, and range selection in the displayed item order.
 */
export function selectItems(ids, current, clicked, {toggle = false, range = false, anchor = null} = {}) {

    const selected = toggle ? new Set(current) : new Set();
    const anchorIndex = ids.indexOf(anchor);
    const clickedIndex = ids.indexOf(clicked);
    const selectRange = range && anchorIndex >= 0 && clickedIndex >= 0;

    if (selectRange) {

        const first = Math.min(anchorIndex, clickedIndex);
        const last = Math.max(anchorIndex, clickedIndex);

        for (const id of ids.slice(first, last + 1)) {

            selected.add(id);

        }

    } else if (toggle && selected.has(clicked)) {

        selected.delete(clicked);

    } else {

        selected.add(clicked);

    }

    return selected;

}

/**
 * Select the whole document or a specific layer, including hidden items.
 */
export function selectAllItems(items, groupId = undefined) {

    return new Set(items.filter((item) => groupId === undefined || item.groupId === groupId).map((item) => item.id));

}
