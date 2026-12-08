import { revealFeatures } from "@/lib/reveal-features";

/**
 * The script of cad.fun's front pages, which the hosted service's build compiles into one file of its own
 * (apps/hosted/site/render.mjs) and its pages load from the service (`script-src 'self'`). The pages work without it; it
 * adds what markup cannot do: copying a command or a prompt, an app's steps as a popup over the page, Other's menu
 * placed under its tab and closed on a choice, the Features drawing themselves in, and the hero's logo leaning toward
 * the pointer and building itself again when pressed.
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

// The address `#connect` (the header's Get started): the keyboard on the chosen tab.
function arriving(connect: HTMLElement) {
  const arrive = () => {
    if (window.location.hash !== "#connect") return;
    const chosen = connect.querySelector<HTMLInputElement>(`input[name="${AGENT}"]:checked`);
    if (chosen && chosen.offsetParent !== null) chosen.focus();
    else connect.querySelector<HTMLElement>("[data-other]")?.focus();
  };
  arrive();
  window.addEventListener("hashchange", arrive);
}

// How far the logo's depth leans toward the pointer at the edge of the logo and beyond, in the drawing's units, and
// the share of the way there it goes each frame.
const REACH = 0.3;
const EASE = 0.12;

const numbers = (text: string | undefined) => (text ?? "").split(" ").map(Number);

/**
 * The hero's logo (apps/hosted/site/brand/cadfun-word-animated.svg): a letter's upper and right faces are its edges pushed
 * back along one vector, the depth, which the drawing itself leans to one side and the other once it is built. Under
 * the pointer the page takes the depth over: it leans toward the pointer, and eases back to the drawing's own lean
 * when the pointer leaves. Pressed, the drawing is put back as it came and builds itself again.
 */
function logo(holder: HTMLElement) {
  let svg = holder.querySelector<SVGSVGElement>("svg[data-depth]");
  if (!svg || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const fresh = svg.cloneNode(true) as SVGSVGElement;
  const [restX, restY] = numbers(svg.dataset.depth);
  const built = Number(svg.dataset.built);
  const [period, swayX, swayY] = numbers(svg.dataset.sway);
  type Face = { path: SVGPathElement; ax: number; ay: number; bx: number; by: number };
  let faces: Face[] | null = null; // null while the drawing moves itself
  let lean = [0, 0];
  let pointer: [number, number] | null = null;
  // The drawing's own lean, a sine of its clock.
  const sway = () => {
    const turn = Math.sin(((svg?.getCurrentTime() ?? 0) - built) * 2 * Math.PI / period);
    return [swayX * turn, swayY * turn];
  };
  const draw = () => {
    const [dx, dy] = [restX + lean[0], restY + lean[1]];
    const to = (x: number, y: number) => `${Math.round(x * 1000) / 1000},${Math.round(y * 1000) / 1000}`;
    for (const { path, ax, ay, bx, by } of faces ?? []) {
      path.setAttribute("d", `M${to(ax, ay)}L${to(ax + dx, ay + dy)}L${to(bx + dx, by + dy)}L${to(bx, by)}Z`);
    }
  };
  const frame = () => {
    if (!faces) return;
    const toward = pointer ?? sway();
    lean = [lean[0] + (toward[0] - lean[0]) * EASE, lean[1] + (toward[1] - lean[1]) * EASE];
    draw();
    window.requestAnimationFrame(frame);
  };
  // The faces become the page's to move: from where the drawing has them, so nothing jumps.
  const take = () => {
    if (!svg) return;
    lean = sway();
    faces = Array.from(svg.querySelectorAll<SVGPathElement>("path[data-face]"), (path) => {
      const [ax, ay, bx, by] = numbers(path.dataset.face);
      for (const moved of path.querySelectorAll("animate")) moved.remove();
      return { path, ax, ay, bx, by };
    });
    draw();
    window.requestAnimationFrame(frame);
  };
  holder.addEventListener("pointermove", (event) => {
    if (!svg || event.pointerType === "touch" || svg.getCurrentTime() < built) return;
    const box = svg.getBoundingClientRect();
    const toward = [(event.clientX - box.left) / box.width * 2 - 1, (event.clientY - box.top) / box.height * 2 - 1];
    pointer = [REACH * Math.max(-1, Math.min(1, toward[0])), REACH * Math.max(-1, Math.min(1, toward[1]))];
    if (!faces) take();
  });
  holder.addEventListener("pointerleave", () => { pointer = null; });
  holder.addEventListener("click", () => {
    const again = fresh.cloneNode(true) as SVGSVGElement;
    faces = null;
    pointer = null;
    svg?.replaceWith(again);
    svg = again;
    again.setCurrentTime(0);
  });
  holder.dataset.live = "";
}

copying();
popups();
for (const connect of document.querySelectorAll<HTMLElement>("[data-connect]")) {
  others(connect);
  arriving(connect);
}
for (const list of document.querySelectorAll<HTMLElement>("[data-features]")) revealFeatures(list);
for (const holder of document.querySelectorAll<HTMLElement>("[data-logo]")) logo(holder);
