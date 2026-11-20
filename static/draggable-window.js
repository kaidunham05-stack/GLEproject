/**
 * Drag a window from noninteractive space, keeping it inside the browser viewport.
 */
export function windowPosition(left, top, width, height, viewportWidth, viewportHeight) {

    return [Math.max(0, Math.min(left, viewportWidth - width)), Math.max(0, Math.min(top, viewportHeight - height))];

}

export function makeDraggable(element, signal) {

    let drag = null;
    let moved = false;
    const position = (left, top) => {

        const bounds = element.getBoundingClientRect();
        const [x, y] = windowPosition(left, top, bounds.width, bounds.height, window.innerWidth, window.innerHeight);
        Object.assign(element.style, {position: "fixed", margin: "0", right: "auto", bottom: "auto", left: `${x}px`, top: `${y}px`});

    };
    const finish = () => {

        const pointer = drag?.pointerId;
        drag = null;
        element.classList.remove("is-window-dragging");

        if (pointer !== undefined && element.hasPointerCapture(pointer)) element.releasePointerCapture(pointer);

    };
    element.addEventListener("pointerdown", (event) => {

        const interactive = event.target.closest('button, input, textarea, select, a, label, table, [contenteditable], [role="button"], [role="scrollbar"]');

        if (event.button !== 0 || interactive) return;

        const bounds = element.getBoundingClientRect();
        const inside = event.clientX >= bounds.left && event.clientX <= bounds.right && event.clientY >= bounds.top && event.clientY <= bounds.bottom;

        if (!inside) return;

        drag = {pointerId: event.pointerId, x: event.clientX, y: event.clientY, left: bounds.left, top: bounds.top};
        element.setPointerCapture(event.pointerId);
        event.preventDefault();
        event.stopPropagation();

    }, {signal});
    element.addEventListener("pointermove", (event) => {

        if (!drag || event.pointerId !== drag.pointerId) return;

        const deltaX = event.clientX - drag.x;
        const deltaY = event.clientY - drag.y;

        if (!moved && Math.hypot(deltaX, deltaY) < 4) return;

        moved = true;
        element.classList.add("is-window-dragging");
        position(drag.left + deltaX, drag.top + deltaY);
        event.preventDefault();
        event.stopPropagation();

    }, {signal});
    element.addEventListener("pointerup", finish, {signal});
    element.addEventListener("pointercancel", finish, {signal});
    element.addEventListener("lostpointercapture", finish, {signal});
    const clamp = () => {

        if (!moved || !element.getClientRects().length) return;

        const bounds = element.getBoundingClientRect();
        position(bounds.left, bounds.top);

    };
    window.addEventListener("resize", clamp, {signal});
    const observer = new ResizeObserver(clamp);
    observer.observe(element);
    signal.addEventListener("abort", () => {

        finish();
        observer.disconnect();

    }, {once: true});

}
