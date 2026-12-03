document.addEventListener("submit", (event) => {
  const form = event.target instanceof HTMLFormElement ? event.target.closest("[data-async-filter]") : null;
  if (!form) return;
  event.preventDefault();
  updateFilters(new URL(form.action || location.href), new FormData(form));
});
document.addEventListener("click", (event) => {
  const link = event.target instanceof Element ? event.target.closest("[data-async-filter-link]") : null;
  if (!(link instanceof HTMLAnchorElement) || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  updateFilters(new URL(link.href));
});
window.addEventListener("popstate", () => updateFilters(new URL(location.href), null, false));
async function updateFilters(url, data = null, push = true) {
  const root = document.querySelector("#hq-filter-content, #vacancy-filter-content");
  if (!root) return;
  if (data) { for (const [key, value] of data) if (typeof value === "string" && value) url.searchParams.set(key, value); }
  root.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest" } });
    if (!response.ok) throw new Error(`Filter returned ${response.status}`);
    const html = new DOMParser().parseFromString(await response.text(), "text/html");
    const next = html.querySelector(`#${root.id}`);
    if (!next) throw new Error("Filtered results missing");
    root.replaceWith(next);
    if (push) history.pushState({}, "", url);
  } catch (error) { console.error("Could not update filters", error); location.assign(url); }
}
