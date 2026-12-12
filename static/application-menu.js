/**
 * Autonomous application menu with native popovers and delegated keyboard handling.
 * Commands remain ordinary button events owned by application controllers.
 */
export class ApplicationMenu extends HTMLElement {

    connectedCallback() {

        if (this.listeners) return;

        this.setAttribute("role", "navigation");
        this.listeners = new AbortController();
        const options = {signal: this.listeners.signal};
        document.addEventListener("keydown", (event) => {

            const controlShortcut = event.ctrlKey && !event.altKey && !event.metaKey;
            const altShortcut = event.altKey && event.shiftKey && !event.ctrlKey && !event.metaKey;
            const dialogOpen = document.querySelector("dialog:modal");

            if ((!controlShortcut && !altShortcut) || event.repeat || dialogOpen || event.defaultPrevented) return;

            const key = event.key.toLowerCase();
            const commands = altShortcut ? {a: "select-layer-items", d: "select-none", p: "add-point", l: "add-polyline", w: "trace-drainage", c: "open-land-cover", v: "place-culvert"} : event.shiftKey ? {w: "close-document"} : {n: "new-document", o: "open-document", s: "save-document", a: "select-document-items"};
            const command = commands[key];
            const editingText = event.target?.closest?.('input, textarea, select, [contenteditable]:not([contenteditable="false"])');

            if (!command || (key === "a" && controlShortcut && editingText)) return;

            const button = this.querySelector(`#${command}`);
            const parent = command.startsWith("add-") ? "#add-button" : ["trace-drainage", "open-land-cover", "place-culvert"].includes(command) ? "#drainage-button" : null;
            const parentDisabled = parent && this.querySelector(parent)?.disabled;

            if (!button || button.disabled || parentDisabled) return;

            event.preventDefault();
            button.click();

        }, options);
        this.addEventListener("keydown", (event) => {

            const menu = event.target.closest('[role="menu"]');

            if (!menu) return;

            const buttons = [...menu.children].filter((child) => child.tagName === "BUTTON" && !child.disabled);
            const index = buttons.indexOf(document.activeElement);
            const direction = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;

            if (direction && buttons.length) {

                event.preventDefault();
                event.stopPropagation();
                buttons[(index + direction + buttons.length) % buttons.length].focus();

            }

            const target = event.target.closest("button[popovertarget]");

            if (event.key === "ArrowRight" && target) {

                event.preventDefault();
                const submenu = this.querySelector(`#${target.getAttribute("popovertarget")}`);
                submenu.showPopover();
                submenu.querySelector("button:not(:disabled)")?.focus();

            }

            const trigger = this.querySelector(`button[popovertarget="${menu.id}"]`);
            const nested = trigger?.closest('[role="menu"]');

            if (event.key === "ArrowLeft" && nested) {

                event.preventDefault();
                menu.hidePopover();
                trigger.focus();

            }

        }, options);
        this.addEventListener("click", (event) => {

            const button = event.target.closest("button");
            const command = button?.closest('[role="menu"]');

            if (!command || button.hasAttribute("popovertarget")) return;

            const focusWasInside = command.contains(document.activeElement);

            for (const menu of this.querySelectorAll('[role="menu"]')) {

                if (menu.matches(":popover-open")) menu.hidePopover();

            }

            const trigger = this.querySelector(`button[popovertarget="${command.id}"]`);
            if (focusWasInside) trigger?.focus();

        }, options);

    }

    disconnectedCallback() {

        this.listeners?.abort();
        this.listeners = null;

    }

}

customElements.define("application-menu", ApplicationMenu);
