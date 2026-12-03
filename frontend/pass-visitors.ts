export function initPassVisitors() {
  const passType = document.querySelector<HTMLSelectElement>("#id_pass_type");
  const list = document.querySelector<HTMLElement>("[data-visitor-list]");
  const visitorSection = document.querySelector<HTMLElement>("[data-visitor-section]");
  const total = document.querySelector<HTMLInputElement>("#id_visitors-TOTAL_FORMS");
  const template = document.querySelector<HTMLTemplateElement>("#empty-visitor-template");
  const add = document.querySelector<HTMLButtonElement>("#add-visitor-btn");
  const excel = document.querySelector<HTMLElement>("[data-visitor-excel]");
  const file = document.querySelector<HTMLInputElement>("#id_visitor_list");
  if (!passType || !list || !visitorSection || !total || !template || !add || !excel || !file) return;

  const visibleRows = () => [...list.querySelectorAll<HTMLElement>("[data-visitor-row]")].filter((row) => {
    row.hidden = row.querySelector<HTMLInputElement>('[name$="-DELETE"]')?.checked ?? false;
    return !row.hidden;
  });

  const refresh = () => {
    const type = passType.value;
    const individual = type === "individual";
    const listMode = type === "group";
    const rows = visibleRows();
    visitorSection.hidden = type === "vehicle";
    list.hidden = !individual;
    excel.hidden = !listMode && excel.dataset.hasErrors !== "true";
    file.disabled = !listMode;
    file.required = listMode;
    add.hidden = !individual || rows.length >= 15;
    document.querySelectorAll<HTMLElement>("[data-car-fields]").forEach((field) => {
      field.hidden = type !== "vehicle";
      field.querySelector<HTMLInputElement | HTMLTextAreaElement>("input, textarea")!.required = type === "vehicle";
    });
    document.querySelectorAll<HTMLElement>("[data-objects-field]").forEach((field) => {
      field.hidden = type === "group";
      field.querySelector<HTMLInputElement>("input")!.required = individual || type === "vehicle";
    });
    document.querySelectorAll<HTMLElement>("[data-visit-dates]").forEach((field) => {
      field.hidden = listMode;
      field.querySelector<HTMLInputElement>("input")!.required = !listMode && field.dataset.required === "true";
    });
    rows.forEach((row, index) => {
      const deleted = row.querySelector<HTMLInputElement>('[name$="-DELETE"]')?.checked ?? false;
      for (const field of row.querySelectorAll<HTMLInputElement | HTMLSelectElement>("input, select")) {
        if (!field.name.endsWith("-DELETE")) field.disabled = !individual || deleted;
      }
      row.querySelector("[data-visitor-index]")!.textContent = String(index + 1);
      row.querySelector<HTMLButtonElement>("[data-remove-visitor]")!.hidden = rows.length === 1;
    });
  };

  add.addEventListener("click", () => {
    const index = Number(total.value);
    const fragment = document.createElement("template");
    fragment.innerHTML = template.innerHTML.replaceAll("__prefix__", String(index));
    const name = fragment.content.querySelector<HTMLInputElement>('[name$="-full_name"]');
    list.append(fragment.content);
    total.value = String(index + 1);
    refresh();
    name?.focus();
  });

  list.addEventListener("click", (event) => {
    if (!(event.target instanceof Element) || visibleRows().length <= 1) return;
    const row = event.target.closest("[data-remove-visitor]")?.closest("[data-visitor-row]");
    const deleted = row?.querySelector<HTMLInputElement>('[name$="-DELETE"]');
    if (!row || !deleted) return;
    deleted.checked = true;
    refresh();
    add.focus();
  });

  passType.addEventListener("change", refresh);
  refresh();
}
