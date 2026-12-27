// Runs inside each frame. Tags every fillable field with data-autoapply-id and describes it.
(prefix) => {
  const all = (root, out = []) => {
    for (const el of root.querySelectorAll("*")) {
      out.push(el);
      if (el.shadowRoot) all(el.shadowRoot, out);
    }
    return out;
  };
  const clean = (s) => (s || "").replace(/\s+/g, " ").trim().slice(0, 500);
  const textOf = (el) => {
    if (!el) return "";
    const copy = el.cloneNode(true);
    copy.querySelectorAll("input,select,textarea,button,script,style,[role=listbox]").forEach((n) => n.remove());
    return clean(copy.textContent);
  };
  const byIds = (el, ids) =>
    clean((ids || "").split(/\s+/).map((id) => id && textOf(el.getRootNode().getElementById?.(id))).join(" "));
  // Off-screen, hidden and aria-hidden inputs are usually honeypots: never fill them.
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    return (
      el.checkVisibility({ visibilityProperty: true }) && !el.closest("[aria-hidden=true]") &&
      r.width > 0 && r.right + scrollX > 0 && r.bottom + scrollY > 0
    );
  };
  const labelOf = (el) => {
    const direct = byIds(el, el.getAttribute("aria-labelledby")) || clean([...(el.labels || [])].map(textOf).join(" ")) ||
      clean(el.getAttribute("aria-label"));
    if (direct) return direct;
    // No proper label: use the text of the nearest wrapper that holds only this field.
    for (let p = el.parentElement, i = 0; p && i < 4; p = p.parentElement, i++) {
      if (p.querySelectorAll("input:not([type=hidden]),select,textarea").length > 1) break;
      if (textOf(p)) return textOf(p);
    }
    return clean(el.placeholder || el.name || el.id);
  };
  const groupLabel = (els) => {
    const box = els[0].closest("fieldset,[role=radiogroup],[role=group]");
    if (box && els.every((e) => box.contains(e))) {
      const text = textOf(box.querySelector("legend")) || byIds(box, box.getAttribute("aria-labelledby")) ||
        clean(box.getAttribute("aria-label"));
      if (text) return text;
    }
    let p = els[0].parentElement;
    while (p && !els.every((e) => p.contains(e))) p = p.parentElement;
    const options = els.map(labelOf);
    for (let i = 0; p && i < 3; p = p.parentElement, i++) {
      const line = p.innerText.split("\n").map(clean).find((t) => t && !options.includes(t));
      if (line) return line;
    }
    return clean(els[0].name);
  };
  const required = (els, label) =>
    els.some((e) => e.required || e.getAttribute("aria-required") === "true") || /\*\s*$/.test(label);
  // The label is part of the marker because frameworks reuse one input for different steps.
  const done = (el, label) => el.dataset.autoapplyDone === label;

  const fields = [];
  const groups = new Map();
  const add = (el, extra) => {
    const id = `${prefix}-${fields.length}`;
    el.setAttribute("data-autoapply-id", id);
    fields.push({
      id, name: el.name || el.id || "", placeholder: el.placeholder || "", autocomplete: el.autocomplete || "",
      options: [], current: [], ...extra,
    });
  };

  for (const el of all(document)) {
    if (!["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || el.disabled || el.readOnly) continue;
    const type = el.type;
    if (["hidden", "password", "submit", "button", "image", "reset", "search"].includes(type)) continue;
    const label = labelOf(el);
    if (type === "radio" || type === "checkbox") {
      if (!visible(el) && ![...el.labels].some(visible)) continue;
      const scope = el.name ? el.form || el.getRootNode() : el.closest("fieldset") || el;
      const key = `${type}:${el.name}`;
      if (!groups.has(scope)) groups.set(scope, new Map());
      const byKey = groups.get(scope);
      byKey.set(key, [...(byKey.get(key) || []), el]);
      continue;
    }
    // Upload inputs are normally hidden behind a styled button, so check their form instead.
    if (!visible(type === "file" ? el.form || document.body : el)) continue;
    if (done(el, label)) continue;
    const base = { label, required: required([el], label) };
    if (el.tagName === "SELECT") {
      const real = [...el.options].filter((o) => o.value && !o.disabled && !/^(-|select\b|choose\b|please\b)/i.test(o.text.trim()));
      add(el, {
        ...base, type: "select", multiple: el.multiple,
        options: real.map((o) => ({ label: clean(o.text), value: o.value })),
        current: real.filter((o) => o.selected).map((o) => clean(o.text)),
      });
    } else {
      const combo = el.getAttribute("role") === "combobox" || el.getAttribute("aria-autocomplete") === "list";
      // "+91" alone in a phone box is a prefix, not an answer.
      const empty = type === "tel" && el.value.replace(/\D/g, "").length < 5;
      add(el, {
        ...base, type: type === "file" ? "file" : combo ? "combobox" : type,
        max_length: el.maxLength > 0 ? el.maxLength : null,
        current: type === "file" ? [...el.files].map((f) => f.name) : el.value && !empty ? [el.value] : [],
      });
    }
  }
  for (const byKey of groups.values()) {
    for (const els of byKey.values()) {
      const label = els.length === 1 ? labelOf(els[0]) : groupLabel(els);
      if (els.some((e) => done(e, label))) continue;
      add(els[0], {
        label, type: els[0].type, required: required(els, label),
        options: els.map((e) => ({ label: labelOf(e), value: e.value })),
        current: els.filter((e) => e.checked).map(labelOf),
      });
      const id = fields.at(-1).id;
      els.forEach((e, i) => e.setAttribute("data-autoapply-id", `${id}-${i}`));
    }
  }
  return fields;
}
