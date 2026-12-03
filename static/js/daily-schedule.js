const scheduleInputClass = "w-full px-4 py-2.5 rounded-xl border border-gray-300 text-sm focus:ring-2 focus:ring-blue-500 bg-white";

function localDate(value) {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day));
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-daily-schedule]").forEach((editor) => {
    const form = editor.closest("form");
    const start = document.getElementById(editor.dataset.start);
    const end = document.getElementById(editor.dataset.end);
    const hidden = form?.querySelector('input[name="daily_times"]');
    const rows = editor.querySelector("[data-daily-rows]") || editor;
    const kind = editor.dataset.dailySchedule;
    if (!form || !start || !end || !hidden) return;

    let schedule = {};
    try { schedule = JSON.parse(hidden.value || "{}"); } catch { schedule = {}; }
    const legacyStart = editor.dataset.legacyStart ? document.getElementById(editor.dataset.legacyStart) : null;
    const legacyEnd = editor.dataset.legacyEnd ? document.getElementById(editor.dataset.legacyEnd) : null;
    const legacyTime = editor.dataset.legacyTime ? document.getElementById(editor.dataset.legacyTime) : null;

    const syncHidden = () => {
      hidden.value = JSON.stringify(schedule);
      const first = schedule[start.value] || {};
      if (kind === "event") {
        if (legacyStart) legacyStart.value = first.start || "";
        if (legacyEnd) legacyEnd.value = first.end || "";
      } else if (legacyTime) legacyTime.value = first.start || first.time || "";
    };

    const render = () => {
      const from = start.value;
      const to = end.value || from;
      rows.replaceChildren();
      if (!from) return;
      if (to < from || (localDate(to) - localDate(from)) / 86400000 > 365) {
        const error = document.createElement("p");
        error.className = "text-sm text-red-600";
        error.textContent = to < from ? "Дата окончания не может быть раньше даты начала." : "Расписание можно создать максимум на 366 дней.";
        rows.append(error);
        schedule = {}; syncHidden(); return;
      }

      const previous = schedule;
      schedule = {};
      let day = localDate(from);
      const last = localDate(to);
      while (day <= last) {
        const iso = day.toISOString().slice(0, 10);
        const old = previous[iso] || (iso === from
          ? {start: legacyStart?.value || "", end: legacyEnd?.value || "", time: legacyTime?.value || ""}
          : {});
        if (kind === "request" && old.time && !old.start) old.start = old.time;
        const row = document.createElement("fieldset");
        row.className = "rounded-xl border border-gray-200 bg-gray-50 p-4";
        const legend = document.createElement("legend");
        legend.className = "px-1 text-sm font-semibold text-gray-800";
        legend.textContent = new Intl.DateTimeFormat("ru-RU", {weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC"}).format(day);
        row.append(legend);
        const grid = document.createElement("div");
        grid.className = "grid grid-cols-1 sm:grid-cols-2 gap-3";
        const fields = [["start", "Время начала"], ["end", "Время окончания"]];
        const values = {};
        for (const [name, labelText] of fields) {
          const field = document.createElement("div");
          const label = document.createElement("label");
          label.className = "mb-1 block text-xs font-semibold text-gray-700";
          label.textContent = labelText;
          const input = document.createElement("input");
          input.type = "time";
          input.className = scheduleInputClass;
          input.dataset.timepicker = "true";
          input.value = old[name] || "";
          input.addEventListener("change", () => { schedule[iso][name] = input.value; syncHidden(); });
          label.append(input); field.append(label); grid.append(field); values[name] = input;
        }
        schedule[iso] = Object.fromEntries(fields.map(([name]) => [name, old[name] || ""]));
        if (values.start && values.end) {
          values.end.min = values.start.value;
          values.start.addEventListener("change", () => { values.end.min = values.start.value; });
        }
        row.append(grid); rows.append(row);
        day.setUTCDate(day.getUTCDate() + 1);
      }
      syncHidden();
    };

    start.addEventListener("change", render);
    end.addEventListener("change", render);
    render();
    form.addEventListener("submit", syncHidden);
  });
});
