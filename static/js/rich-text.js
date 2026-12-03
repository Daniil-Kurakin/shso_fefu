function safeEditorHtml(value) {
  const source = new DOMParser().parseFromString(value, "text/html");
  const allowed = new Set(["B", "STRONG", "I", "EM", "U", "P", "BR", "SPAN", "DIV", "UL", "OL", "LI"]);
  const clean = (node) => { for (const child of [...node.childNodes]) { if (child.nodeType === Node.ELEMENT_NODE) { if (!allowed.has(child.tagName)) { child.replaceWith(document.createTextNode(child.textContent || "")); continue; } for (const attr of [...child.attributes]) if (attr.name !== "class" || !/^rich-(font-(serif|mono)|size-(small|normal|large))$/.test(attr.value)) child.removeAttribute(attr.name); clean(child); } } };
  clean(source.body); return source.body.innerHTML;
}
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("textarea[data-rich-text]").forEach((field) => {
    const editor = document.createElement("div"); editor.contentEditable = "true"; editor.className = "rich-editor"; editor.innerHTML = safeEditorHtml(field.value); editor.setAttribute("aria-label", field.getAttribute("aria-label") || field.name); editor.setAttribute("role", "textbox"); editor.setAttribute("aria-multiline", "true");
    const toolbar = document.createElement("div"); toolbar.className = "rich-toolbar";
    const font = document.createElement("select"); font.setAttribute("aria-label", "Шрифт"); [["sans","Без засечек"],["serif","С засечками"],["mono","Моноширинный"]].forEach(([v,t]) => font.add(new Option(t,v)));
    const size = document.createElement("select"); size.setAttribute("aria-label", "Размер текста"); [["small","Маленький"],["normal","Обычный"],["large","Крупный"]].forEach(([v,t]) => size.add(new Option(t,v)));
    toolbar.append(font,size);
    [["bold","Ж","Жирный"],["italic","К","Курсив"],["underline","Ч","Подчеркнутый"]].forEach(([cmd,label,title]) => { const b=document.createElement("button"); b.type="button"; b.textContent=label; b.title=title; b.addEventListener("click",()=>{editor.focus();document.execCommand(cmd)}); toolbar.append(b); });
    const apply = (kind, value) => { editor.focus(); const selection=getSelection(); if (!selection || selection.isCollapsed) return; const span=document.createElement("span"); span.className=`rich-${kind}-${value}`; const range=selection.getRangeAt(0); span.append(range.extractContents()); range.insertNode(span); selection.removeAllRanges(); };
    font.addEventListener("change",()=>apply("font",font.value)); size.addEventListener("change",()=>apply("size",size.value));
    field.insertAdjacentElement("beforebegin",toolbar); field.insertAdjacentElement("beforebegin",editor); field.hidden=true; field.required=false;
    editor.addEventListener("input",()=>{field.value=editor.innerHTML});
    field.form?.addEventListener("submit",()=>{field.value=editor.innerHTML});
  });
});
