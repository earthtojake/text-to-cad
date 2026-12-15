/**
 * What the connect block (`connect.tsx`) and the install guide gain from script, which they work without: copying a
 * command or a prompt, an app's steps as a popup over the page, Other's menu placed under its tab and closed on a
 * choice, and the one command shown as the visitor's own system takes it. `enhanceConnect` adds it to a page once
 * (`ConnectScript` calls it as the page loads).
 */

const AGENT = "cf-agent";

function copying() {
  const said = document.createElement("p");
  said.setAttribute("role", "status");
  said.className = "sr-only";
  document.body.append(said);
  for (const button of document.querySelectorAll<HTMLButtonElement>("[data-copy]")) {
    const text = button.closest("[data-copy-box]")?.querySelector("[data-copy-text]");
    const word = button.querySelector("[data-copy-word]");
    if (!text || !word) continue;
    button.hidden = false;
    let back = 0;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(text.textContent ?? "");
      } catch {
        // No clipboard to write to (a page not served securely): the text is selected, to copy by hand.
        const range = document.createRange();
        range.selectNodeContents(text);
        const selection = window.getSelection();
        selection?.removeAllRanges();
        selection?.addRange(range);
        return;
      }
      word.textContent = "Copied";
      said.textContent = "Copied";
      window.clearTimeout(back);
      back = window.setTimeout(() => {
        word.textContent = "Copy";
        said.textContent = "";
      }, 1600);
    });
  }
}

// A plain press of a link: not one that asks for a new tab or window.
const plain = (event: MouseEvent) => event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;

function popups() {
  if (!("showPopover" in HTMLElement.prototype)) return;
  for (const link of document.querySelectorAll<HTMLAnchorElement>("a[data-popup]")) {
    const popup = document.getElementById(link.dataset.popup ?? "");
    if (!popup) continue;
    link.setAttribute("aria-haspopup", "dialog");
    link.addEventListener("click", (event) => {
      if (!plain(event)) return;
      event.preventDefault();
      // Closed, the keyboard is back where it was: on the link that opened it.
      popup.addEventListener("toggle", (toggled) => {
        if ((toggled as ToggleEvent).newState === "closed") link.focus();
      }, { once: true });
      popup.showPopover();
      popup.querySelector<HTMLElement>("button")?.focus();
    });
  }
}

function others(connect: HTMLElement) {
  const menu = connect.querySelector<HTMLElement>("#cf-other");
  const button = connect.querySelector<HTMLElement>("[data-other]");
  const name = connect.querySelector<HTMLElement>("[data-other-name]");
  if (!menu || !button || !name) return;
  const radios = Array.from(connect.querySelectorAll<HTMLInputElement>(`input[name="${AGENT}"]`));
  const item = (radio: HTMLInputElement) => radio.closest<HTMLElement>("[data-other-item]")
    ?? menu.querySelector<HTMLElement>(`label[for="${radio.id}"]`);
  // Other's tab names the app chosen from its list, and says so.
  const named = () => {
    const chosen = radios.find((radio) => radio.checked);
    const tab = chosen?.closest<HTMLElement>("label:not([data-other-item])");
    const under = chosen && !(tab && tab.offsetParent !== null) ? item(chosen) : null;
    name.textContent = under?.dataset.otherItem ?? "Other";
  };
  named();
  connect.addEventListener("change", named);
  new ResizeObserver(named).observe(connect);
  // Under its tab, inside the window.
  menu.addEventListener("toggle", (event) => {
    if ((event as ToggleEvent).newState !== "open") return;
    const at = button.getBoundingClientRect();
    const width = menu.offsetWidth;
    menu.style.margin = "0";
    menu.style.left = `${Math.round(Math.max(8, Math.min(at.left, window.innerWidth - width - 8)))}px`;
    menu.style.top = `${Math.round(at.bottom + 4)}px`;
    menu.style.maxHeight = `${Math.max(120, Math.round(window.innerHeight - at.bottom - 12))}px`;
    const reached = Array.from(menu.querySelectorAll<HTMLElement>("input, label[tabindex]")).filter((item) => (
      (item.closest("label") ?? item).offsetParent !== null));
    (reached.find((item) => item instanceof HTMLInputElement && item.checked) ?? reached[0])?.focus();
  });
  const close = () => {
    menu.hidePopover();
    button.focus();
  };
  // A row's missing tab, in the list, is a label for a radio button out of sight: the keyboard reaches and presses it.
  for (const label of menu.querySelectorAll<HTMLLabelElement>("label[for]")) {
    label.tabIndex = 0;
    label.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      label.click();
      close();
    });
  }
  // A choice by the pointer closes the list; the arrow keys move through it, and Enter closes it.
  menu.addEventListener("click", (event) => {
    if (event.detail > 0 && (event.target as HTMLElement).closest("label")) close();
  });
  menu.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !(event.target instanceof HTMLInputElement)) return;
    // The key is the list's: it must not go on to press Other's tab, which the keyboard is put back on.
    event.preventDefault();
    if (!event.target.checked) event.target.click();
    close();
  });
}

// The address `#connect` (the header's Get started), or `#install`, its older name: the keyboard on the chosen tab.
function arriving(connect: HTMLElement) {
  const arrive = () => {
    if (window.location.hash !== "#connect" && window.location.hash !== "#install") return;
    const chosen = connect.querySelector<HTMLInputElement>(`input[name="${AGENT}"]:checked`);
    if (chosen && chosen.offsetParent !== null) chosen.focus();
    else connect.querySelector<HTMLElement>("[data-other]")?.focus();
  };
  arrive();
  window.addEventListener("hashchange", arrive);
}

// The one command, as the visitor's system takes it: Windows' where the browser runs on Windows.
function ownSystem() {
  if (!navigator.userAgent.includes("Windows")) return;
  for (const radio of document.querySelectorAll<HTMLInputElement>('input[data-run-system][value^="Windows"]')) radio.checked = true;
}

/** Adds to the page what its connect blocks need a script for. Once a page: a second call does nothing. */
export function enhanceConnect() {
  if (document.documentElement.dataset.connect !== undefined) return;
  document.documentElement.dataset.connect = "";
  copying();
  popups();
  ownSystem();
  for (const connect of document.querySelectorAll<HTMLElement>("[data-connect]")) {
    others(connect);
    arriving(connect);
  }
}
