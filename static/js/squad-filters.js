document.addEventListener("click", async (event) => {
  const link = event.target instanceof Element ? event.target.closest("[data-squad-filter]") : null;
  if (!(link instanceof HTMLAnchorElement) || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  const url = new URL(link.href);
  if (link.hasAttribute("data-squad-direction")) {
    const current = new URL(window.location.href);
    current.searchParams.delete("direction");
    if (url.searchParams.has("direction")) current.searchParams.set("direction", url.searchParams.get("direction"));
    await updateSquads(current);
  } else {
    await updateSquads(url);
  }
});

document.addEventListener("change", (event) => {
  if (event.target instanceof HTMLInputElement && event.target.matches("[data-squad-recruiting]")) {
    const url = new URL(window.location.href);
    event.target.checked ? url.searchParams.set("recruiting", "1") : url.searchParams.delete("recruiting");
    updateSquads(url);
  }
});

window.addEventListener("popstate", () => updateSquads(window.location.href, false));

async function updateSquads(url, push = true) {
  const results = document.querySelector("#squad-results");
  if (!results) return;
  results.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(url, { headers: { "HX-Request": "true" } });
    if (!response.ok) throw new Error(`Squad filter returned ${response.status}`);
    const documentFragment = new DOMParser().parseFromString(await response.text(), "text/html");
    const newResults = documentFragment.querySelector("#squad-results");
    if (!newResults) throw new Error("Filtered squad results were missing");
    results.replaceWith(newResults);
    if (push) history.pushState({}, "", url);
    const selected = new URL(url).searchParams.get("direction") || "";
    document.querySelectorAll("[data-squad-direction]").forEach((item) => {
      const target = new URL(item.href);
      const active = (target.searchParams.get("direction") || "") === selected;
      item.classList.toggle("bg-blue-700", active);
      item.classList.toggle("text-white", active);
      item.classList.toggle("shadow-sm", active);
      item.classList.toggle("bg-gray-100", !active);
      item.classList.toggle("text-gray-600", !active);
      item.setAttribute("aria-current", active ? "true" : "false");
    });
    const recruiting = document.querySelector("[data-squad-recruiting]");
    if (recruiting) recruiting.checked = new URL(url).searchParams.get("recruiting") === "1";
    const hiddenDirection = document.querySelector('input[type="hidden"][name="direction"]');
    if (hiddenDirection) hiddenDirection.value = selected;
  } catch (error) {
    console.error("Could not update squad filters", error);
    window.location.assign(url);
  } finally {
    document.querySelector("#squad-results")?.setAttribute("aria-busy", "false");
  }
}
