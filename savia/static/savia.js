const view = document.querySelector("#view");
const nav = document.querySelector("#navigation");
const status = document.querySelector("#status");
const sidebar = document.querySelector("#sidebar");
const topbar = document.querySelector("#topbar");
const identity = document.querySelector("#identity");
const menuToggle = document.querySelector("#menu-toggle");
let account;
let csrf;
let currentPage = "Inicio";
let pageVersion = 0;
let currentCourseId;
let courseTab = "Contenido";
let fieldId = 0;
const adminRoles = ["ADMINISTRATIVO", "SUPERADMIN"];
const roles = ["ESTUDIANTE", "DOCENTE", ...adminRoles];

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

const icons = {
  Inicio: ["M3 10.5 12 3l9 7.5V21h-6v-7H9v7H3Z"],
  Biblioteca: ["M3 5h5a4 4 0 0 1 4 4v12a4 4 0 0 0-4-4H3ZM21 5h-5a4 4 0 0 0-4 4v12a4 4 0 0 1 4-4h5Z"],
  Tutorías: ["M4 5h16v16H4ZM4 10h16M8 3v4m8-4v4m-7 9 2 2 4-4"],
  Foros: ["M3 3h18v14H9l-6 5ZM7 7h10M7 11h7"],
  Evaluaciones: ["M5 4h14v17H5ZM8 9h8M8 13h8M8 17h4"],
  Asistencia: ["M5 4h14v17H5ZM8 9l2 2 4-4m-6 9 2 2 4-4"],
  Soporte: ["M4 12a8 8 0 0 1 16 0v5h-4v-5h4M4 12v5h4v-5H4m16 5-2 4h-6"],
  Mensajes: ["M3 5h18v14H3Zm0 0 9 8 9-8"],
  Cursos: ["M2 9 12 4l10 5-10 5Z", "M6 11v6c4 4 8 4 12 0v-6M22 9v6"],
  Calificaciones: ["M3 20h18M5 16v-5h3v5M11 16V7h3v9M17 16V3h3v13"],
  Calendario: ["M4 5h16v16H4ZM4 10h16M8 3v4m8-4v4"],
  Avisos: ["M3 10h5l10-5v14L8 14H3ZM8 14l2 6h3l-2-5M21 9v6"],
  Perfil: ["M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4 21v-2a8 8 0 0 1 16 0v2Z"],
  Ayuda: ["M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20ZM9 8a3 3 0 1 1 3 3v3m0 3h.01"],
  Administración: ["M9 3h6l1 3 3 1 2 5-2 5-3 1-1 3H9l-1-3-3-1-2-5 2-5 3-1ZM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z"],
  Seguridad: ["M12 3 3 7v5c0 5 4 8 9 10 5-2 9-5 9-10V7ZM8 12l3 3 5-5"],
  salir: ["M10 4H4v16h6M10 12h11m-4-4 4 4-4 4"],
  menu: ["M4 6h16M4 12h16M4 18h16"],
  flecha: ["M4 12h15m-6-6 6 6-6 6"],
  anterior: ["m15 5-7 7 7 7"],
  siguiente: ["m9 5 7 7-7 7"],
  ojo: ["M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12ZM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z"],
  ojoCerrado: ["m3 3 18 18M10 5c7-2 12 7 12 7a16 16 0 0 1-4 4M6 6a18 18 0 0 0-4 6s4 7 10 7c2 0 3-.4 4-1"],
  lectura: ["M5 3h14v18H5ZM8 8h8M8 12h8M8 16h5"],
  video: ["M4 5h16v14H4Zm6 4 5 3-5 3Z"],
  recurso: ["M10 7l4-4a4 4 0 0 1 6 6l-4 4m-2 4-4 4a4 4 0 0 1-6-6l4-4m1 4 6-6"],
  dispositivo: ["M3 4h18v13H3Zm5 17h8m-4-4v4"],
};

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  for (const path of icons[name] || icons.lectura) {
    const element = document.createElementNS(svg.namespaceURI, "path");
    element.setAttribute("d", path);
    svg.append(element);
  }
  return svg;
}

function heading(title, description) {
  const header = el("header", undefined, "page-heading");
  header.append(el("h1", title));
  if (description) header.append(el("p", description));
  return header;
}

function sectionHeading(title, link) {
  const row = el("div", undefined, "section-heading");
  row.append(el("h2", title));
  if (link) row.append(link);
  return row;
}

function avatar(name) {
  const initials = (name || "").trim().split(/\s+/).slice(0, 2).map(part => part[0] || "").join("");
  return el("span", initials.toUpperCase(), "avatar");
}

const roleNames = {ESTUDIANTE: "Estudiante", DOCENTE: "Docente", ADMINISTRATIVO: "Administración", SUPERADMIN: "Superadministrador"};
const todayDate = () => new Intl.DateTimeFormat("sv-SE", {timeZone: "America/Guayaquil"}).format(new Date());

function closeMenu() {
  sidebar.classList.remove("is-open");
  menuToggle.setAttribute("aria-expanded", "false");
  menuToggle.setAttribute("aria-label", "Abrir menú");
}

menuToggle.append(icon("menu"));
menuToggle.addEventListener("click", () => {
  const opened = sidebar.classList.toggle("is-open");
  menuToggle.setAttribute("aria-expanded", String(opened));
  menuToggle.setAttribute("aria-label", opened ? "Cerrar menú" : "Abrir menú");
  if (opened) nav.querySelector('[aria-current="page"]')?.focus();
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
    closeMenu();
    menuToggle.focus();
  }
});
identity.addEventListener("click", () => openPage("Perfil"));

function message(text = "", error = false) {
  status.setAttribute("role", error ? "alert" : "status");
  status.setAttribute("aria-live", error ? "assertive" : "polite");
  status.textContent = text;
  status.hidden = !text;
  if (error && text) {
    status.tabIndex = -1;
    status.focus();
  }
}

let reauthPending;

async function api(path, method = "GET", data, retry = true) {
  const headers = csrf ? {"X-SAVIA-CSRF": csrf} : {};
  let body = data;
  if (data !== undefined && !(data instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(data);
  }
  const response = await fetch("/api" + path, {method, headers, body});
  if (response.status === 401 && account) showLogin();
  const result = await response.json();
  if (response.status === 428 && account && retry) {
    if (!reauthPending) reauthPending = reauthDialog().finally(() => { reauthPending = undefined; });
    await reauthPending;
    return api(path, method, data, false);
  }
  if (!response.ok) throw new Error(result.error || "La operación falló.");
  if (account && result.csrfToken) csrf = result.csrfToken;
  return result;
}

function reauthDialog() {
  return new Promise((resolve, reject) => {
    const dialog = el("dialog", undefined, "identity-dialog");
    const title = el("h2", "Confirma tu identidad");
    title.id = "reauth-title";
    dialog.setAttribute("aria-labelledby", title.id);
    const error = el("p", "", "dialog-error");
    error.setAttribute("role", "status");
    error.setAttribute("aria-live", "polite");
    const formElement = el("form");
    const password = el("input");
    password.type = "password";
    password.name = "password";
    password.autocomplete = "current-password";
    password.required = true;
    const passwordLabel = el("label", "Contraseña actual");
    passwordLabel.append(password);
    formElement.append(passwordLabel);
    if (account.mfa_enabled) {
      const label = el("label", "Código de autenticación nuevo");
      const input = el("input");
      input.name = "code";
      input.inputMode = "numeric";
      input.autocomplete = "one-time-code";
      input.required = true;
      label.append(input);
      formElement.append(label);
    }
    const confirm = el("button", "Confirmar");
    confirm.type = "submit";
    const cancel = el("button", "Cancelar", "secondary-button");
    cancel.type = "button";
    cancel.addEventListener("click", () => dialog.close("cancelled"));
    const actions = el("div", undefined, "dialog-actions");
    actions.append(cancel, confirm);
    formElement.append(error, actions);
    formElement.addEventListener("submit", async event => {
      event.preventDefault();
      confirm.disabled = true;
      error.textContent = "";
      try {
        await api("/auth/reauth", "POST", Object.fromEntries(new FormData(formElement)), false);
        dialog.close("confirmed");
      } catch (failure) {
        error.textContent = failure.message;
        if (!account) dialog.close("cancelled");
      } finally { confirm.disabled = false; }
    });
    dialog.addEventListener("close", () => {
      const confirmed = dialog.returnValue === "confirmed";
      dialog.remove();
      if (confirmed) resolve();
      else reject(new Error("Operación cancelada."));
    }, {once: true});
    dialog.append(title, el("p", "Para proteger tu cuenta, vuelve a autenticarte antes de esta operación."), formElement);
    document.body.append(dialog);
    dialog.showModal();
  });
}

function once(control, handler) {
  return async event => {
    event.preventDefault();
    if (control.disabled) return;
    control.disabled = true;
    message();
    try { await handler(); }
    catch (error) { message(error.message, true); }
    finally { control.disabled = false; }
  };
}

function button(text, action, className, iconName) {
  const control = el("button", text, className);
  control.type = "button";
  if (iconName) control.prepend(icon(iconName));
  control.addEventListener("click", once(control, action));
  return control;
}

function form(title, fields, handler, multipart = false) {
  const section = el("section", undefined, "card form-card");
  const element = el("form");
  const submit = el("button", title);
  submit.type = "submit";
  for (const [name, label, type = "text", options] of fields) {
    const wrapper = el("label", label);
    const control = el(["select", "textarea"].includes(type) ? type : "input");
    control.name = name;
    if (control.tagName === "INPUT") control.type = type;
    if (type === "file") control.accept = "application/pdf,.pdf";
    if (type === "number") control.step = "any";
    if (type === "password") {
      control.autocomplete = name === "currentPassword" ? "current-password" : "new-password";
      control.maxLength = 128;
    }
    if (type === "select") {
      for (const option of options) {
        const [value, name] = Array.isArray(option) ? option : [option, option];
        const entry = el("option", name);
        entry.value = value;
        control.append(entry);
      }
    }
    if (type === "password") {
      control.id = "password-field-" + ++fieldId;
      wrapper.htmlFor = control.id;
      const field = el("div", undefined, "field");
      field.append(wrapper, passwordField(control));
      element.append(field);
    } else {
      wrapper.append(control);
      element.append(wrapper);
    }
  }
  element.append(submit);
  element.addEventListener("submit", once(submit, async () => {
    const data = new FormData(element);
    if (multipart) return handler(data);
    const values = Object.fromEntries(data);
    for (const [name, , type] of fields) {
      if (type === "number" || name.endsWith("Id")) values[name] = values[name] === "" ? null : Number(values[name]);
    }
    await handler(values);
  }));
  section.append(el("h2", title), element);
  return section;
}

function card(title, ...children) {
  const result = el("section", undefined, "card");
  result.append(el("h2", title), ...children);
  return result;
}

function list(records, create, empty = "Aún no hay registros.") {
  if (!records.length) return el("p", empty, "empty");
  const group = el("ul", undefined, "record-list");
  for (const record of records) {
    const item = el("li");
    item.append(create(record));
    group.append(item);
  }
  return group;
}

function setupPasswordToggle(control, input) {
  control.replaceChildren(icon("ojo"));
  control.addEventListener("click", () => {
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    control.setAttribute("aria-pressed", String(show));
    control.setAttribute("aria-label", show ? "Ocultar contraseña" : "Mostrar contraseña");
    control.replaceChildren(icon(show ? "ojoCerrado" : "ojo"));
  });
}

function passwordField(input) {
  const wrapper = el("span", undefined, "password-field");
  const control = el("button", undefined, "icon-button");
  control.type = "button";
  control.setAttribute("aria-label", "Mostrar contraseña");
  control.setAttribute("aria-pressed", "false");
  setupPasswordToggle(control, input);
  wrapper.append(input, control);
  return wrapper;
}

function dateLabel(value) {
  return value ? new Intl.DateTimeFormat("es-EC", {dateStyle: "medium", timeZone: "America/Guayaquil"})
    .format(new Date(value.length === 10 ? value + "T12:00:00Z" : value)) : "Sin fecha";
}

function localLink(text, href) {
  const link = el("a", text);
  link.href = href;
  return link;
}

function externalLink(text, href) {
  try {
    const parsed = new URL(href);
    if (!/[\s\x00-\x1f\x7f\\]/.test(href) && ["https:", "http:"].includes(parsed.protocol) &&
        !parsed.username && !parsed.password) {
      const link = localLink(text, href);
      link.rel = "noreferrer noopener";
      link.target = "_blank";
      return link;
    }
  } catch { /* Una referencia antigua puede contener texto en vez de un enlace. */ }
  return el("span", href);
}

function showLogin() {
  account = csrf = undefined;
  pageVersion++;
  sidebar.hidden = topbar.hidden = true;
  document.body.classList.add("login-mode");
  closeMenu();
  identity.replaceChildren();
  view.replaceChildren(document.querySelector("#sign-in").content.cloneNode(true));
  const form = view.querySelector("form");
  setupPasswordToggle(form.querySelector(".password-toggle"), form.querySelector('[name="password"]'));
  form.addEventListener("submit", once(form.querySelector('[type="submit"]'), async () => {
    const result = await api("/auth/login", "POST", Object.fromEntries(new FormData(form)));
    if (result.mfaRequired) showMfa(result);
    else await showApp(result.user, result.csrfToken);
  }));
  view.querySelector("#recover-access").addEventListener("click", showRecoveryRequest);
}

function accessPanel(title, description) {
  showLogin();
  const panel = view.querySelector(".login-content");
  const brand = panel.querySelector(".brand");
  panel.replaceChildren(brand, el("h1", title), el("p", description, "muted"));
  return panel;
}

function showMfa(challenge) {
  const panel = accessPanel(challenge.enrollmentRequired ? "Configura tu autenticación" : "Verifica tu identidad",
    challenge.enrollmentRequired ? "Escanea el código QR con tu aplicación de autenticación (TOTP, 6 dígitos, 30 segundos)." :
      "Ingresa el código de tu aplicación de autenticación o uno de tus códigos de respaldo.");
  if (challenge.enrollmentRequired) {
    const setup = el("section", undefined, "card");
    setup.append(el("h2", "Vincula tu autenticador"), el("p", "Cuenta: " + challenge.email));
    if (challenge.setupQr?.length) {
      const canvas = el("canvas", undefined, "mfa-qr");
      const scale = 5;
      canvas.width = canvas.height = challenge.setupQr.length * scale;
      canvas.setAttribute("role", "img");
      canvas.setAttribute("aria-label", "Código QR para configurar SAVIA en tu aplicación de autenticación");
      const context = canvas.getContext("2d");
      context.fillStyle = "#FFFFFF";
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.fillStyle = "#202536";
      challenge.setupQr.forEach((row, y) => row.forEach((dark, x) => {
        if (dark) context.fillRect(x * scale, y * scale, scale, scale);
      }));
      setup.append(canvas);
    }
    const manual = el("details");
    manual.append(el("summary", "Introducir clave manualmente"), el("code", challenge.setupKey, "setup-key"),
      el("p", "Usa el tipo de clave basada en tiempo."));
    setup.append(manual, el("p", "Escribe el código de seis dígitos que genera tu aplicación."));
    panel.append(setup);
  }
  const verification = form("Confirmar acceso", [["code", challenge.enrollmentRequired ? "Código de seis dígitos" : "Código de autenticación o respaldo"]], async values => {
    const result = await api("/auth/mfa/verify", "POST", {...values, challenge: challenge.challenge});
    if (result.recoveryCodes) await recoveryCodesDialog(result.recoveryCodes);
    await showApp(result.user, result.csrfToken);
  });
  const code = verification.querySelector("input");
  code.autocomplete = "one-time-code";
  code.maxLength = 48;
  code.required = true;
  if (challenge.enrollmentRequired) code.inputMode = "numeric";
  panel.append(verification, button("Volver al inicio de sesión", showLogin, "text-button"));
}

function recoveryCodesDialog(codes) {
  return new Promise(resolve => {
    const dialog = el("dialog", undefined, "identity-dialog");
    const group = el("ul", undefined, "recovery-codes");
    for (const code of codes) {
      const item = el("li");
      item.append(el("code", code));
      group.append(item);
    }
    const done = el("button", "Guardé mis códigos");
    done.addEventListener("click", () => dialog.close());
    dialog.addEventListener("cancel", event => event.preventDefault());
    dialog.addEventListener("close", () => { dialog.remove(); resolve(); }, {once: true});
    const title = el("h2", "Códigos de respaldo");
    title.id = "recovery-title";
    dialog.setAttribute("aria-labelledby", title.id);
    dialog.append(title, el("p", "Guárdalos de forma segura. Cada código se puede usar una sola vez y no se volverá a mostrar."), group, done);
    document.body.append(dialog);
    dialog.showModal();
  });
}

function showRecoveryRequest() {
  const panel = accessPanel("Recuperar contraseña", "Utiliza el correo institucional verificado de tu cuenta.");
  panel.append(form("Solicitar enlace", [["email", "Correo institucional", "email"]], async values => {
    await api("/auth/reset/request", "POST", values);
    message("Si la cuenta tiene un correo verificado, recibirás un enlace para recuperar tu contraseña.");
  }), button("Volver al inicio de sesión", showLogin, "text-button"));
}

function showReset(token) {
  const panel = accessPanel("Nueva contraseña", "El enlace es de un solo uso. Si tienes MFA, ingresa también un código de autenticación o respaldo.");
  panel.append(form("Restablecer contraseña", [
    ["password", "Nueva contraseña (mínimo 12 caracteres)", "password"],
    ["code", "Código MFA, si corresponde"]
  ], async values => {
    await api("/auth/reset/confirm", "POST", {...values, token});
    showLogin();
    message("La contraseña fue actualizada. Inicia sesión nuevamente.");
  }), button("Volver al inicio de sesión", showLogin, "text-button"));
}

async function showApp(user, csrfToken) {
  account = user;
  csrf = csrfToken;
  document.body.classList.remove("login-mode");
  identity.replaceChildren(avatar(user.full_name), el("span", user.full_name), icon("siguiente"));
  document.querySelector("#today").replaceChildren(icon("Calendario"), document.createTextNode(
    new Intl.DateTimeFormat("es-EC", {dateStyle: "full", timeZone: "America/Guayaquil"}).format(new Date())));
  sidebar.hidden = topbar.hidden = false;
  const pages = ["Inicio", "Cursos", "Calificaciones", "Evaluaciones", "Calendario", "Avisos", "Biblioteca", "Tutorías", "Foros", "Mensajes", "Asistencia", "Soporte", "Perfil", "Ayuda"];
  if (adminRoles.includes(user.role)) pages.push("Administración");
  if (user.role === "SUPERADMIN") pages.push("Seguridad");
  nav.replaceChildren(...pages.map(name => button(name, () => openPage(name), undefined, name)));
  nav.append(button("Cerrar sesión", async () => { await api("/auth/logout", "POST"); showLogin(); }, "sign-out", "salir"));
  await openPage("Inicio");
}

const pageLoaders = {
  Inicio: home, Cursos: courses, Calificaciones: grades, Calendario: calendar,
  Avisos: notices, Biblioteca: libraryPage, Tutorías: tutoringPage, Foros: forumsPage, Asistencia: attendancePage,
  Soporte: supportPage, Mensajes: messagesPage, Evaluaciones: quizzesPage, Perfil: profile, Ayuda: help, Administración: admin, Seguridad: security
};

async function openPage(name, courseId) {
  const version = ++pageVersion;
  if (name !== currentPage || courseId !== currentCourseId) courseTab = "Contenido";
  currentCourseId = courseId;
  currentPage = name;
  closeMenu();
  for (const control of nav.children) {
    if (control.textContent === name) control.setAttribute("aria-current", "page");
    else control.removeAttribute("aria-current");
  }
  view.replaceChildren(el("p", "Cargando…", "loading"));
  const content = document.createDocumentFragment();
  try {
    if (courseId) await courseDetail(content, courseId);
    else await pageLoaders[name](content);
    if (version === pageVersion) {
      view.replaceChildren(content);
      focusPage();
    }
  } catch (error) {
    if (version === pageVersion) {
      view.replaceChildren(el("h1", name), el("p", error.message));
      focusPage();
    }
  }
}

function focusPage() {
  const title = view.querySelector("h1");
  if (title) {
    title.tabIndex = -1;
    title.focus({preventScroll: true});
  }
  window.scrollTo(0, 0);
}

function action(path, method, courseId) {
  return async data => {
    await api(path, method, data);
    await openPage(currentPage, courseId);
    message("Cambios guardados.");
  };
}

function courseImage(item) {
  const name = (item.title + " " + (item.category || "")).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  let filename = "communication";
  if (/matemat|calculo|algebra|estadistic|fisica|geometr|criptograf/.test(name)) filename = "mathematics";
  else if (/program|informat|software|comput|tecnolog|sistemas|codigo|redes|full[ -]?stack|desarrollo|web/.test(name)) filename = "programming";
  const image = el("img", undefined, "course-image");
  image.src = "/static/" + filename + ".jpg";
  image.alt = "";
  image.loading = "lazy";
  return image;
}

function progressBar(completed, total) {
  const wrapper = el("div");
  const percent = total ? Math.round(completed / total * 100) : 0;
  const label = el("div", undefined, "progress-label");
  label.append(el("span", "Progreso del curso"), el("strong", percent + " %"));
  const bar = el("progress");
  bar.max = 100;
  bar.value = percent;
  bar.setAttribute("aria-label", "Progreso del curso");
  wrapper.append(label, bar);
  return wrapper;
}

function coursesGrid(items, listView = false) {
  const grid = el("div", undefined, listView ? "course-list" : "grid");
  for (const item of items) {
    const course = el("article", undefined, "card course-card");
    const body = el("div", undefined, "course-body");
    const info = el("div");
    info.append(el("h3", item.title), el("p", [item.code, item.period, item.teacher_name].filter(Boolean).join(" · "), "course-meta"));
    if (item.status==="ARCHIVED") info.append(el("span","Archivada","tag"));
    if (listView) info.append(el("p", item.description, "course-description"));
    const footer = el("div", undefined, "course-footer");
    if (account.role === "ESTUDIANTE" && item.total_lessons !== undefined) {
      footer.append(progressBar(item.completed_lessons, item.total_lessons));
    }
    footer.append(button("Abrir asignatura", () => openPage("Cursos", item.id), undefined, "flecha"));
    body.append(info, footer);
    course.append(courseImage(item), body);
    grid.append(course);
  }
  if (!items.length) grid.append(el("p", "Aún no tienes asignaturas disponibles.", "empty"));
  return grid;
}

function dateChip(value) {
  const chip = el("span", undefined, "date-chip");
  if (value) {
    const date = new Date(value + "T12:00:00Z");
    chip.append(el("strong", date.getUTCDate()), el("span", new Intl.DateTimeFormat("es-EC",
      {month: "short", timeZone: "UTC"}).format(date).replace(".", "")));
    chip.setAttribute("aria-label", dateLabel(value));
  }
  return chip;
}

function activityList(items, empty = "No hay actividades próximas.") {
  const group = el("ul", undefined, "activity-list");
  for (const item of items) {
    const row = el("li");
    const body = el("div", undefined, "activity-body");
    body.append(el("strong", item.title), el("p", item.course_title));
    const open = button("", () => item.kind ? openPage(item.kind==="TUTORING"?"Tutorías":"Evaluaciones") : openPage("Cursos", item.course_id), "icon-button", "flecha");
    open.setAttribute("aria-label", "Consultar " + item.title);
    row.append(dateChip(item.due_date), body, open);
    group.append(row);
  }
  return items.length ? group : el("p", empty, "empty");
}

function iconTile(name) {
  const tile = el("span", undefined, "notice-icon");
  tile.append(icon(name));
  return tile;
}

function noticeList(items) {
  const group = el("ul", undefined, "activity-list");
  for (const item of items) {
    const row = el("li");
    const body = el("div", undefined, "activity-body");
    body.append(el("strong", item.title), el("p", item.course_title || "Institucional"));
    const open = button("", () => openPage("Avisos"), "icon-button", "flecha");
    open.setAttribute("aria-label", "Consultar aviso: " + item.title);
    row.append(iconTile("Avisos"), body, open);
    group.append(row);
  }
  return items.length ? group : el("p", "No hay avisos recientes.", "empty");
}

function panel(title, ...children) {
  const section = el("section", undefined, "card panel");
  const body = el("div", undefined, "panel-content");
  body.append(...children);
  section.append(el("h2", title), body);
  return section;
}

async function home(target) {
  const data = await api("/dashboard");
  const firstName = account.full_name.trim().split(/\s+/)[0];
  const columns = el("div", undefined, "two-column dashboard-panels");
  if (data.preferences.activity_reminders) columns.append(panel("Próximas actividades",
    activityList(data.assignments.filter(item => item.due_date >= todayDate()).slice(0, 6)),
    button("Ver calendario", () => openPage("Calendario"), "text-button")));
  if (data.preferences.recent_notices) columns.append(panel("Avisos recientes", noticeList(data.announcements),
    button("Ver todos los avisos", () => openPage("Avisos"), "text-button")));
  if(data.preferences.academic_reminders){
    const upcoming=data.academic_events.filter(item=>new Date(item.scheduled_at).getTime()>=Date.now()).slice(0,6);
    columns.append(panel("Tutorías y evaluaciones",activityList(upcoming,"No hay tutorías confirmadas ni evaluaciones próximas."),
      button("Ver calendario",()=>openPage("Calendario"),"text-button")));
    if(data.unread_messages)columns.append(panel("Mensajes académicos",el("p",data.unread_messages+" mensajes sin leer."),
      button("Abrir mensajes",()=>openPage("Mensajes"),"text-button")));
  }
  target.append(heading("Hola, " + firstName, "Bienvenido a SAVIA, tu espacio de aprendizaje universitario."),
    sectionHeading("Mis asignaturas", button("Ver todos los cursos", () => openPage("Cursos"), "text-button")),
    coursesGrid(data.courses), columns);
}

async function courses(target) {
  target.append(heading("Mis cursos", "Consulta tus asignaturas y continúa con tu aprendizaje."),
    coursesGrid((await api("/courses")).courses, true));
}

async function courseDetail(target, id) {
  const data = await api("/courses/" + id);
  const archived=data.course.status==="ARCHIVED";
  const teacher = account.role === "DOCENTE";
  const student = account.role === "ESTUDIANTE";
  const hero = el("section", undefined, "course-hero");
  const description = el("div");
  description.append(heading(data.course.title, data.course.description));
  if(archived) description.append(el("span","Materia archivada · solo consulta","tag"));
  if (student) {
    const lessons = data.modules.flatMap(module => module.lessons);
    const completed = lessons.filter(lesson => lesson.completed).length;
    description.append(progressBar(completed, lessons.length),
      el("p", completed + " de " + lessons.length + " lecciones completadas", "course-meta"));
  }
  hero.append(description, courseImage(data.course));
  target.append(button("Mis cursos", () => openPage("Cursos"), "text-button", "anterior"), hero);
  const content = el("div");
  const activities = el("div");
  const participants = el("div");
  for (const module of data.modules) {
    const section = el("section", undefined, "card module-card");
    const block = el("div", undefined, "module-content");
    if (module.summary) block.append(el("p", module.summary));
    for (const lesson of module.lessons) {
      const details = el("details");
      const content = lesson.content_type === "LECTURA" ? el("p", lesson.content_body, "lesson-text") :
        externalLink("Abrir " + lesson.content_type.toLowerCase(), lesson.content_body);
      const summary = el("summary");
      summary.append(icon(lesson.content_type.toLowerCase()), el("span", lesson.title + " · " + lesson.duration_minutes + " min", "lesson-title"));
      if (student && lesson.completed) summary.append(el("span", "Completada", "lesson-complete"));
      details.append(summary, content);
      if (student && !archived) details.append(button(lesson.completed ? "Quitar marca de completado" : "Marcar como completada",
        () => action("/lessons/" + lesson.id + "/complete", lesson.completed ? "DELETE" : "POST", id)()));
      block.append(details);
    }
    if (teacher && !archived) block.append(form("Crear lección", [
      ["title", "Título"], ["contentType", "Tipo", "select", ["LECTURA", "VIDEO", "RECURSO"]],
      ["contentBody", "Texto o enlace del recurso", "textarea"], ["durationMinutes", "Minutos", "number"],
      ["position", "Posición", "number"]
    ], data => action("/modules/" + module.id + "/lessons", "POST", id)({...data,
      durationMinutes: data.durationMinutes ?? 15, position: data.position ?? 1})));
    section.append(el("h2", module.title), block);
    content.append(section);
  }
  if (!data.modules.length) content.append(el("p", "No hay módulos disponibles.", "empty"));
  for (const task of data.assignments) {
    const section = card(task.title, el("p", "Entrega: " + dateLabel(task.due_date), "tag"), el("p", task.instructions, "lesson-text"));
    for (const item of task.submissions) {
      const result = el("div", undefined, "card");
      result.append(el("h3", item.student_name), el("p", item.content, "lesson-text"),
        el("p", item.score === null ? "Pendiente de calificar" : item.score + " / " + task.max_score),
        el("p", item.feedback));
      if (item.file_name) {
        const fileStatus = item.file_scan_status === "CLEAN" ? "PDF verificado" :
          item.file_scan_status === "BLOCKED" ? "PDF bloqueado" : "PDF pendiente de revisión";
        result.append(el("p", item.file_name), el("span", fileStatus, "tag"));
        if (item.file_scan_status !== "BLOCKED") {
          const download = el("p");
          download.append(localLink("Descargar PDF", "/api/submissions/" + item.id + "/file"));
          result.append(download);
        }
      }
      if (item.attachment_url) {
        const attachment = el("p");
        attachment.append(externalLink("Abrir enlace adjunto", item.attachment_url));
        result.append(attachment);
      }
      if (teacher && !archived) {
        const grading=form("Guardar calificación", [["score", "Nota", "number"], ["feedback", "Retroalimentación", "textarea"]],
          values => action("/submissions/" + item.id + "/grade", "PATCH", id)({...values, version: item.record_version}));
        const score=grading.querySelector('[name="score"]');
        score.value=item.score ?? "";score.min=0;score.max=task.max_score;score.required=true;
        grading.querySelector('[name="feedback"]').value=item.feedback ?? "";
        result.append(grading);
      }
      section.append(result);
    }
    if (student && !archived && (task.submissions.length === 0 || task.submissions[0].score === null)) {
      section.append(form(task.submissions.length ? "Reemplazar entrega" : "Enviar entrega", [
        ["content", "Contenido", "textarea"], ["attachmentUrl", "Enlace", "url"], ["file", "PDF de hasta 5 MB · cuota de 50 MB y 100 archivos", "file"]
      ], data => {
        if (task.submissions[0]?.record_version) data.set("version", task.submissions[0].record_version);
        return action("/assignments/" + task.id + "/submit", "POST", id)(data);
      }, true));
    }
    activities.append(section);
  }
  if (!data.assignments.length) activities.append(el("p", "No hay actividades disponibles.", "empty"));
  if (teacher && !archived) {
    content.append(form("Crear módulo", [["title", "Título del módulo"], ["summary", "Resumen", "textarea"]],
      action("/courses/" + id + "/modules", "POST", id)));
    activities.append(form("Crear actividad", [["title", "Título"], ["instructions", "Instrucciones", "textarea"],
      ["dueDate", "Fecha de entrega", "date"], ["maxScore", "Nota máxima", "number"]],
    data => action("/courses/" + id + "/assignments", "POST", id)({...data, maxScore: data.maxScore ?? 100})));
  }
  if (!student) {
    participants.append(card("Estudiantes matriculados", list(data.students, item => {
      const row = el("div", item.full_name + " ");
      if (!teacher && !archived) row.append(button("Retirar matrícula", () => {
        if (window.confirm("¿Retirar esta matrícula?")) return action("/courses/" + id + "/enroll/" + item.id, "DELETE", id)();
      }));
      return row;
    })));
    if (!teacher && !archived) {
      const enrolled = new Set(data.students.map(student => student.id));
      const users = (await api("/admin/users")).users.filter(u =>
        u.role === "ESTUDIANTE" && u.status === "ACTIVE" && !enrolled.has(u.id));
      if (users.length) participants.append(form("Matricular", [["studentId", "Estudiante", "select",
        users.map(user => [user.id, user.full_name])]], action("/courses/" + id + "/enroll", "POST", id)));
      else participants.append(card("Matricular", el("p", "No hay estudiantes activos pendientes de matrícula.", "muted")));
    }
  }
  const sections = [["Contenido", content], ["Actividades", activities]];
  if (!student) sections.push(["Estudiantes", participants]);
  const tabs = el("div", undefined, "tab-bar");
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-label", "Secciones del curso");
  const area = el("div");
  function select(name, focus = false) {
    courseTab = name;
    const currentIndex = sections.findIndex(([label]) => label === name);
    Array.from(tabs.children).forEach((control, index) => {
      control.setAttribute("aria-selected", String(index === currentIndex));
      control.tabIndex = index === currentIndex ? 0 : -1;
      sections[index][1].hidden = index !== currentIndex;
      if (focus && index === currentIndex) control.focus();
    });
  }
  sections.forEach(([name, content], index) => {
    const control = el("button", name);
    control.type = "button";
    control.id = "course-tab-" + index;
    control.setAttribute("role", "tab");
    content.id = "course-panel-" + index;
    content.setAttribute("role", "tabpanel");
    content.setAttribute("aria-labelledby", control.id);
    content.tabIndex = 0;
    control.setAttribute("aria-controls", content.id);
    control.addEventListener("click", () => select(name));
    control.addEventListener("keydown", event => {
      const offsets = {ArrowRight: 1, ArrowLeft: -1};
      let next = index;
      if (event.key in offsets) next = (index + offsets[event.key] + sections.length) % sections.length;
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = sections.length - 1;
      else return;
      event.preventDefault();
      select(sections[next][0], true);
    });
    tabs.append(control);
    area.append(content);
  });
  select(sections.some(([name]) => name === courseTab) ? courseTab : "Contenido");
  const information = panel("Información del curso", el("p", "Docente: " + data.course.teacher_name),
    el("p", "Período: " + data.course.period), el("p", "Unidades: " + data.modules.length),
    el("p", "Actividades: " + data.assignments.length));
  const next = data.assignments.find(task => task.due_date >= todayDate());
  const side = el("aside");
  if (next) side.append(panel("Próxima actividad", el("p", next.title), el("p", dateLabel(next.due_date), "muted"),
    button("Ver actividades", () => select("Actividades", true), "text-button", "flecha")));
  side.append(information);
  const columns = el("div", undefined, "detail-columns");
  columns.append(area, side);
  target.append(tabs, columns);
}

function table(headers, records, cells, empty = "Aún no hay registros.") {
  if (!records.length) return el("p", empty, "empty");
  const wrapper = el("div", undefined, "table-wrap");
  wrapper.tabIndex = 0;
  wrapper.setAttribute("role", "region");
  wrapper.setAttribute("aria-label", "Tabla desplazable: " + headers.slice(0, 3).join(", "));
  const grid = el("table");
  const head = grid.createTHead().insertRow();
  for (const label of headers) {
    const cell = el("th", label);
    cell.scope = "col";
    head.append(cell);
  }
  const rows = grid.createTBody();
  for (const item of records) {
    const row = rows.insertRow();
    for (const value of cells(item)) {
      const cell = row.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value ?? "—";
    }
  }
  wrapper.append(grid);
  return wrapper;
}

function filterField(label, options) {
  const wrapper = el("label", label);
  const control = el("select");
  for (const [value, text] of options) {
    const option = el("option", text);
    option.value = value;
    control.append(option);
  }
  wrapper.append(control);
  return [wrapper, control];
}

function searchField(label, placeholder) {
  const wrapper = el("label", label, "search-field");
  const control = el("input");
  control.type = "search";
  control.placeholder = placeholder;
  wrapper.append(control);
  return [wrapper, control];
}

async function grades(target) {
  const {items} = await api("/grades");
  const student = account.role === "ESTUDIANTE";
  target.append(heading("Calificaciones", "Consulta los resultados y la retroalimentación de las actividades."));
  const filters = el("div", undefined, "filters");
  const subjects = [...new Set(items.map(item => item.course_title))];
  const [label, subject] = filterField("Asignatura", [["", "Todas las asignaturas"], ...subjects.map(x => [x, x])]);
  filters.append(label);
  const output = el("div");
  const headers = ["Asignatura", "Actividad", ...(!student ? ["Estudiante"] : []), "Calificación", "Retroalimentación"];
  function draw() {
    const filtered = items.filter(item => !subject.value || item.course_title === subject.value);
    output.replaceChildren(table(headers, filtered, item => [
      item.course_title, item.title, ...(!student ? [item.student_name || "Sin entrega"] : []),
      item.score == null ? "Sin calificación" : el("span", item.score + " / " + item.max_score, "tag"),
      item.feedback || "—"
    ], "No hay resultados para esta asignatura."));
  }
  subject.addEventListener("change", draw);
  draw();
  if(!student){
    const download=localLink("Exportar calificaciones CSV","/api/grades/export");
    download.className="text-button";
    filters.append(download);
  }
  target.append(filters, card("Resultados por actividad", output));
}

async function calendar(target) {
  const {events} = await api("/calendar");
  const today = todayDate();
  let selectedMonth = new Date(today.slice(0, 7) + "-01T12:00:00Z");
  target.append(heading("Calendario", "Consulta las actividades, tutorías y fechas de evaluación."));
  const layout = el("div", undefined, "detail-columns");
  const schedule = el("section", undefined, "card");
  const toolbar = el("div", undefined, "calendar-toolbar");
  const monthHeading = el("h2");
  const controls = el("div");
  function move(amount) {
    selectedMonth.setUTCMonth(selectedMonth.getUTCMonth() + amount);
    draw();
  }
  const previous = button("", () => move(-1), "icon-button", "anterior");
  previous.setAttribute("aria-label", "Mes anterior");
  const following = button("", () => move(1), "icon-button", "siguiente");
  following.setAttribute("aria-label", "Mes siguiente");
  controls.append(previous, monthHeading, following);
  toolbar.append(controls, button("Hoy", () => {
    selectedMonth = new Date(today.slice(0, 7) + "-01T12:00:00Z");
    draw();
  }, "secondary-button"));
  const output = el("div", undefined, "table-wrap");
  const agenda = el("div");
  function draw() {
    const year = selectedMonth.getUTCFullYear();
    const month = selectedMonth.getUTCMonth();
    const prefix = selectedMonth.toISOString().slice(0, 7);
    monthHeading.textContent = new Intl.DateTimeFormat("es-EC", {month: "long", year: "numeric", timeZone: "UTC"}).format(selectedMonth);
    const grid = el("table", undefined, "calendar-table");
    const head = grid.createTHead().insertRow();
    for (const day of ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]) {
      const cell = el("th", day);
      cell.scope = "col";
      head.append(cell);
    }
    const body = grid.createTBody();
    const offset = (selectedMonth.getUTCDay() + 6) % 7;
    const count = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
    for (let index = 0; index < Math.ceil((offset + count) / 7) * 7; index++) {
      const row = index % 7 === 0 ? body.insertRow() : body.rows[body.rows.length - 1];
      const cell = row.insertCell();
      const day = new Date(Date.UTC(year, month, index - offset + 1, 12));
      const key = day.toISOString().slice(0, 10);
      const number = el("span", day.getUTCDate(), "calendar-day");
      if (key === today) number.classList.add("today-date");
      if (day.getUTCMonth() !== month) number.classList.add("other-month");
      cell.append(number);
      for (const event of events.filter(item => item.due_date === key)) {
        const control = button(event.title, () => event.kind ? openPage(event.kind==="TUTORING"?"Tutorías":"Evaluaciones") : openPage("Cursos", event.course_id), "calendar-event");
        control.title = event.course_title + ": " + event.title;
        cell.append(control);
      }
    }
    output.replaceChildren(grid);
    agenda.replaceChildren(panel("Agenda del mes", activityList(
      events.filter(item => item.due_date.startsWith(prefix)), "No hay eventos para este período.")));
  }
  draw();
  schedule.append(toolbar, output);
  layout.append(schedule, agenda);
  target.append(layout);
}

async function notices(target) {
  const {announcements} = await api("/announcements");
  target.append(heading("Avisos", "Mantente al día con las comunicaciones de tu institución y tus cursos."));
  const filters = el("div", undefined, "filters");
  const [searchLabel, search] = searchField("Buscar avisos", "Buscar por título o contenido");
  const subjects = [...new Set(announcements.map(item => item.course_title || "Institucional"))];
  const [courseLabel, courseFilter] = filterField("Curso", [["", "Todos los cursos"], ...subjects.map(x => [x, x])]);
  const [priorityLabel, priority] = filterField("Prioridad", [["", "Todas las prioridades"], ["NORMAL", "Normal"], ["IMPORTANTE", "Importante"]]);
  const feed = el("div");
  function draw() {
    feed.replaceChildren();
    const query = search.value.trim().toLowerCase();
    const visible = announcements.filter(item =>
      (!query || (item.title + " " + item.body).toLowerCase().includes(query)) &&
      (!courseFilter.value || (item.course_title || "Institucional") === courseFilter.value) &&
      (!priority.value || item.priority === priority.value));
    for (const item of visible) {
      const notice = el("article", undefined, "card notice-card");
      const body = el("div");
      body.append(el("h2", item.title), el("p", [item.course_title || "Institucional", item.author_name, dateLabel(item.created_at)].join(" · "), "course-meta"),
        el("p", item.body, "lesson-text"), el("span", item.priority === "IMPORTANTE" ? "Importante" : "Normal", "tag"));
      notice.append(iconTile("Avisos"), body);
      feed.append(notice);
    }
    if (!visible.length) feed.append(el("p", "No hay avisos que coincidan.", "empty"));
  }
  search.addEventListener("input", draw);
  courseFilter.addEventListener("change", draw);
  priority.addEventListener("change", draw);
  filters.append(searchLabel, courseLabel, priorityLabel);
  draw();
  target.append(filters, feed);
  if (account.role !== "ESTUDIANTE") {
    const {courses} = await api("/courses");
    const options = courses.filter(item=>item.status==="ACTIVE").map(item => [item.id, item.title]);
    if (adminRoles.includes(account.role)) options.unshift(["", "Institucional"]);
    if (options.length) target.append(form("Publicar aviso", [["courseId", "Alcance", "select", options],
      ["title", "Título"], ["body", "Mensaje", "textarea"], ["priority", "Prioridad", "select", ["NORMAL", "IMPORTANTE"]]],
    action("/announcements", "POST")));
  }
}

async function profile(target) {
  const [data, securityInfo, prefs] = await Promise.all([api("/auth/sessions"), api("/auth/identity"), api("/auth/preferences")]);
  const summary = el("section", undefined, "card profile-summary");
  const name = el("div");
  name.append(el("p", "Nombre", "muted"), el("h2", account.full_name));
  const email = el("div");
  email.append(el("p", "Correo institucional", "muted"), el("p", account.email));
  const role = el("div");
  role.append(el("p", "Rol", "muted"), el("span", roleNames[account.role] || account.role, "tag"));
  summary.append(avatar(account.full_name), name, email, role);
  const columns = el("div", undefined, "two-column");
  const sessions = el("ul", undefined, "activity-list");
  for (const session of data.sessions) {
    const row = el("li");
    const body = el("div", undefined, "activity-body");
    const device = el("strong", sessionDevice(session.user_agent));
    if (session.user_agent) device.title = session.user_agent;
    body.append(device, el("p", dateLabel(session.last_seen_at)));
    row.append(iconTile("dispositivo"), body,
      session.id === data.currentSessionId ? el("span", "Sesión actual", "tag") :
      button("Revocar", () => action("/auth/sessions/" + session.id, "DELETE")(), "secondary-button"));
    sessions.append(row);
  }
  columns.append(form("Cambiar contraseña", [["currentPassword", "Contraseña actual", "password"],
      ["password", "Nueva contraseña (mínimo 12 caracteres)", "password"]], action("/auth/change-password", "POST")),
    panel("Sesiones activas", data.sessions.length ? sessions : el("p", "No hay sesiones activas.", "empty")));
  const protection = card("Verificación en dos pasos", el("span", securityInfo.mfaEnabled ? "Habilitada" : "No habilitada", "tag"));
  if (securityInfo.mfaEnabled) protection.append(el("p", "Códigos de respaldo disponibles: " + securityInfo.recoveryRemaining),
    button("Generar nuevos códigos", async () => {
      if (!window.confirm("¿Generar nuevos códigos e invalidar los anteriores?")) return;
      const result = await api("/auth/mfa/recovery-codes", "POST");
      await recoveryCodesDialog(result.recoveryCodes);
      await openPage("Perfil");
    }, "secondary-button"), el("details"));
  if (securityInfo.mfaEnabled) {
    const replacement = protection.querySelector("details");
    replacement.append(el("summary", "Reemplazar aplicación de autenticación"),
      el("p", "Confirma tu contraseña y un código de tu aplicación actual o un código de respaldo."));
    replacement.append(form("Configurar un nuevo autenticador", [["currentPassword", "Contraseña actual", "password"],
      ["code", "Código de autenticación o respaldo"]], async values => {
      const result = await api("/auth/mfa/replace", "POST", values);
      showMfa(result);
    }));
  }
  else protection.append(el("p", "La verificación en dos pasos es obligatoria para las cuentas administrativas."));
  const emailVerification = card("Correo institucional", el("span", securityInfo.emailVerified ? "Verificado" : "Pendiente de verificar", "tag"));
  if (!securityInfo.emailVerified) emailVerification.append(el("p", "Verifica tu correo para recuperar el acceso a tu cuenta."),
    button("Solicitar verificación", async () => {
      await api("/auth/email/request", "POST");
      message("Si el correo está disponible, recibirás un enlace de verificación.");
    }, "secondary-button"));
  const identityColumns = el("div", undefined, "two-column");
  identityColumns.append(protection, emailVerification);
  const notifications = panel("Cambios recientes de tu cuenta", list(securityInfo.notifications,
    item => {
      const content = el("div");
      content.append(el("strong", item.message), el("p", dateTimeLabel(item.created_at), "muted"));
      return content;
    }, "No hay cambios recientes."));
  const preferences = card("Preferencias de avisos");
  const prefForm = el("form");
  for (const [key, label] of [["activity_reminders", "Mostrar próximas actividades en Inicio"], ["recent_notices", "Mostrar avisos recientes en Inicio"], ["academic_reminders", "Mostrar tutorías, evaluaciones y mensajes sin leer"]]) {
    const wrapper = el("label", undefined, "checkbox-label");
    const control = el("input");
    control.type = "checkbox";
    control.name = key;
    control.checked = prefs[key];
    wrapper.append(control, document.createTextNode(label));
    prefForm.append(wrapper);
  }
  const save = el("button", "Guardar preferencias");
  prefForm.append(save);
  prefForm.addEventListener("submit", once(save, async () => {
    await api("/auth/preferences", "PATCH", Object.fromEntries(Object.keys(prefs).map(key => [key, prefForm.elements.namedItem(key).checked])));
    message("Preferencias guardadas.");
  }));
  preferences.append(el("p", "Personaliza los recordatorios de Inicio. Los avisos de seguridad de tu cuenta siempre están disponibles.", "muted"), prefForm);
  target.append(heading("Mi perfil", "Gestiona tu información de cuenta y seguridad."), summary, columns, identityColumns, preferences, notifications);
}

function dateTimeLabel(value) {
  return value ? new Intl.DateTimeFormat("es-EC", {dateStyle: "medium", timeStyle: "short", timeZone: "America/Guayaquil"}).format(new Date(value)) : "Sin fecha";
}

function sessionDevice(agent = "") {
  const name = agent || "";
  const browser = [
    [/OPR\//i, "Opera"], [/Edg\//i, "Microsoft Edge"], [/Firefox\//i, "Firefox"],
    [/Chrome\//i, "Chrome"], [/Safari\//i, "Safari"]
  ].find(([pattern]) => pattern.test(name))?.[1] || "Navegador";
  const system = [
    [/Windows/i, "Windows"], [/Android/i, "Android"], [/iPhone|iPad/i, "iOS"],
    [/Macintosh|Mac OS X/i, "macOS"], [/Linux/i, "Linux"]
  ].find(([pattern]) => pattern.test(name))?.[1];
  return system ? browser + " en " + system : browser;
}

function help(target) {
  target.append(heading("Ayuda", "Encuentra respuestas para utilizar SAVIA."));
  const hero = el("section", undefined, "help-hero");
  hero.append(el("h2", "¿En qué podemos ayudarte?"), el("p", "Consulta las guías para usar tu aula virtual."));
  const guides = [
    ["lectura", "Entregar actividades", "Abre tu curso, selecciona Actividades y envía texto, un enlace o un PDF de hasta 5 MB.", "Cursos"],
    ["Calificaciones", "Consultar calificaciones", "En Calificaciones puedes ver tu nota y la retroalimentación de cada actividad.", "Calificaciones"],
    ["Ayuda", "Pedir ayuda", "Crea una solicitud de soporte para problemas técnicos o académicos. Para recuperar acceso sin sesión, contacta a Administración Académica.", "Soporte"]
  ];
  const grid = el("div", undefined, "grid");
  for (const [symbol, title, description, page] of guides) {
    const guide = el("section", undefined, "card help-card");
    guide.append(iconTile(symbol), el("h2", title), el("p", description));
    if (page) guide.append(button("Abrir " + page, () => openPage(page), "text-button", "flecha"));
    grid.append(guide);
  }
  const faq = el("section", undefined, "card");
  faq.append(el("h2", "Preguntas frecuentes"));
  for (const [question, answer] of [
    ["¿Cómo entrego una actividad?", guides[0][2]],
    ["¿Dónde veo mis notas?", guides[1][2]],
    ["¿Qué hago si no puedo acceder a un curso?", guides[2][2]]
  ]) {
    const details = el("details");
    details.append(el("summary", question), el("p", answer));
    faq.append(details);
  }
  target.append(hero, grid, faq);
}

async function admin(target) {
  const [{users}, academic] = await Promise.all([api("/admin/users"), api("/admin/academic")]);
  const roleOptions = account.role === "SUPERADMIN" ? roles : roles.slice(0, -1);
  target.append(heading("Administración", "Gestiona las cuentas, los cursos y los permisos de la plataforma."));
  const filters = el("div", undefined, "filters");
  const [searchLabel, search] = searchField("Buscar usuarios", "Nombre o correo");
  const [roleLabel, roleFilter] = filterField("Rol", [["", "Todos los roles"], ...roles.map(role => [role, roleNames[role] || role])]);
  const [statusLabel, statusFilter] = filterField("Estado", [["", "Todos los estados"], ["ACTIVE", "Activo"], ["SUSPENDED", "Suspendido"]]);
  const results = el("div");
  function draw() {
    const query = search.value.trim().toLowerCase();
    const visible = users.filter(user =>
      (!query || (user.full_name + " " + user.email).toLowerCase().includes(query)) &&
      (!roleFilter.value || user.role === roleFilter.value) &&
      (!statusFilter.value || user.status === statusFilter.value));
    results.replaceChildren(table(["Nombre", "Correo", "Rol", "Estado"], visible,
      user => [user.full_name, user.email, roleNames[user.role] || user.role,
        el("span", user.status === "ACTIVE" ? "Activo" : "Suspendido", "tag")],
      "No hay usuarios que coincidan."));
  }
  filters.append(searchLabel, roleLabel, statusLabel);
  search.addEventListener("input", draw);
  roleFilter.addEventListener("change", draw);
  statusFilter.addEventListener("change", draw);
  draw();
  const createAccount = form("Crear cuenta", [["fullName", "Nombre completo"], ["email", "Correo", "email"],
    ["password", "Contraseña inicial", "password"], ["department", "Departamento"],
    ["role", "Rol", "select", roleOptions]], action("/admin/users", "POST"));
  const forms = el("div", undefined, "two-column");
  forms.append(createAccount);
  const activeTeachers = users.filter(user => user.role === "DOCENTE" && user.status === "ACTIVE");
  if (activeTeachers.length) forms.append(form("Crear curso", [["code", "Código"], ["title", "Nombre del curso"],
    ["description", "Descripción", "textarea"], ["category", "Categoría"], ["period", "Período"],
    ["teacherId", "Docente", "select", activeTeachers.map(user => [user.id, user.full_name])]], action("/courses", "POST")));
  const manageable = users.filter(user => user.id !== account.id && roleOptions.includes(user.role));
  if (manageable.length) {
    const editor=form("Actualizar cuenta", [
      ["userId", "Cuenta", "select", manageable.map(user => [user.id, user.full_name + " · " + user.role + " · " + user.status])],
      ["fullName","Nombre completo"],["department","Departamento"],
      ["role", "Nuevo rol", "select", [["", "Conservar rol"], ...roleOptions]],
      ["status", "Nuevo estado", "select", [["", "Conservar estado"], ["ACTIVE", "Activo"], ["SUSPENDED", "Suspendido"]]]
    ], ({userId, fullName, department, role, status}) => action("/admin/users/" + userId, "PATCH")({
      fullName,department,...(role ? {role} : {}), ...(status ? {status} : {})
    }));
    const fields=editor.querySelector("form").elements;
    function selectUser() {
      const selected=manageable.find(user=>user.id===Number(fields.namedItem("userId").value));
      fields.namedItem("fullName").value=selected.full_name;
      fields.namedItem("department").value=selected.department||"";
      fields.namedItem("role").value="";
      fields.namedItem("status").value="";
    }
    fields.namedItem("userId").addEventListener("change",selectUser);selectUser();forms.append(editor);
  }
  target.append(academicAdminPanel(academic, activeTeachers), card("Usuarios", filters, results), forms, enrollmentImportPanel());
}

function academicAdminPanel(data, teachers) {
  const totals = el("div", undefined, "file-security-summary");
  const total = key => data.courses.reduce((sum, item) => sum + item[key], 0);
  for(const [label,count] of [["Materias",data.courses.length],["Matrículas",total("enrollments")],
    ["Lecciones",total("lessons")],["Actividades",total("assignments")],["Evaluaciones",total("quizzes")],
    ["Entregas pendientes",total("pending_grades")]]) {
    const metric=el("div"); metric.append(el("strong",count),el("span",label)); totals.append(metric);
  }
  const [searchLabel, search] = searchField("Buscar materia", "Código, materia o docente");
  const [statusLabel,statusFilter] = filterField("Estado",[["","Todos"],["ACTIVE","Activa"],["ARCHIVED","Archivada"]]);
  const filters=el("div",undefined,"filters"); filters.append(searchLabel,statusLabel);
  const list=el("div");
  function draw() {
    const term=search.value.trim().toLocaleLowerCase("es");
    const visible=data.courses.filter(item=>
      (!term || (item.code+" "+item.title+" "+item.teacher_name).toLocaleLowerCase("es").includes(term)) &&
      (!statusFilter.value || item.status===statusFilter.value));
    list.replaceChildren(table(["Materia","Docente","Estado","Matrículas","Lecciones","Actividades","Evaluaciones","Gestión"],
      visible,item=> {
        const actions=el("div",undefined,"academic-admin-actions");
        actions.append(button("Abrir",()=>openPage("Cursos",item.id),"secondary-button"),
          button("Editar materia",()=>academicCourseEditor(item,teachers),"secondary-button"));
        return [item.code+" · "+item.title,item.teacher_name,el("span",item.status==="ACTIVE"?"Activa":"Archivada","tag"),
          item.enrollments,item.lessons,item.assignments,item.quizzes,actions];
      },"No hay materias que coincidan."));
  }
  search.addEventListener("input",draw); statusFilter.addEventListener("change",draw); draw();
  const shortcuts=el("div",undefined,"academic-admin-actions");
  for(const [label,page] of [["Soporte pendiente ("+data.pending.support+")","Soporte"],
    ["Reportes de foros ("+data.pending.forum_reports+")","Foros"],
    ["Reportes de mensajes ("+data.pending.message_reports+")","Mensajes"],
    ["Biblioteca","Biblioteca"],["Tutorías","Tutorías"],["Asistencia","Asistencia"],["Calificaciones","Calificaciones"]]) {
    shortcuts.append(button(label,()=>openPage(page),"secondary-button"));
  }
  const panel=card("Gestión académica",totals,filters,list,el("h3","Supervisión de servicios"),shortcuts);
  panel.classList.add("academic-catalog");
  return panel;
}

function academicCourseEditor(item,teachers) {
  const options=teachers.map(user=>[user.id,user.full_name]);
  if(!teachers.some(user=>user.id===item.teacher_id))options.push([item.teacher_id,item.teacher_name+" (asignado)"]);
  const editor=form("Guardar materia",[["title","Nombre de la materia"],["description","Descripción","textarea"],
    ["category","Categoría"],["period","Período"],["teacherId","Docente responsable","select",options],
    ["status","Estado","select",[["ACTIVE","Activa"],["ARCHIVED","Archivada"]]]],async values=>{
      if(values.status==="ARCHIVED" && item.status!=="ARCHIVED" && !window.confirm("¿Archivar esta materia? Se conservará el historial académico y se bloquearán las nuevas operaciones."))return;
      await action("/admin/courses/"+item.id,"PATCH")(values);
    });
  const controls=editor.querySelector("form").elements;
  for(const [field,value] of Object.entries({title:item.title,description:item.description,category:item.category,period:item.period,
    teacherId:item.teacher_id,status:item.status}))controls.namedItem(field).value=value;
  pageDetail(button("Volver a administración",()=>openPage("Administración"),"text-button","anterior"),
    heading("Gestionar "+item.title,item.code),card("Contenido de la materia",
    el("p",item.modules+" unidades · "+item.lessons+" lecciones · "+item.assignments+" actividades · "+item.quizzes+" evaluaciones"),
    el("p",item.enrollments+" matrículas · "+item.submissions+" entregas · "+item.pending_grades+" pendientes de calificar"),
    button("Consultar materia",()=>openPage("Cursos",item.id),"secondary-button")),editor);
}

async function security(target) {
  const {activeSessions, auditLogs, privilegedAccounts, files, metrics, alerts} = await api("/security/overview");
  const filters = el("div", undefined, "filters");
  const [label, search] = searchField("Buscar actividad", "Acción, usuario o recurso");
  filters.append(label);
  const activity = el("div");
  let auditPage = 1;
  let auditTotal = 0;
  const pagination = el("div", undefined, "audit-pagination");
  const previous = el("button", "Anterior", "secondary-button");
  const following = el("button", "Siguiente", "secondary-button");
  previous.type = following.type = "button";
  previous.addEventListener("click", () => {
    if (auditPage > 1) { auditPage--; draw().catch(error => message(error.message)); }
  });
  following.addEventListener("click", () => {
    if (auditPage * 50 < auditTotal) { auditPage++; draw().catch(error => message(error.message)); }
  });
  const pageInfo = el("span", "", "muted");
  pagination.append(previous, pageInfo, following);
  async function draw() {
    const result = await api("/security/audit?" + new URLSearchParams({query: search.value.trim(), page: auditPage}));
    auditTotal = result.total;
    activity.replaceChildren(table(["Fecha y hora", "Acción", "Usuario", "Recurso"], result.items,
      item => [dateTimeLabel(item.created_at), item.action, item.actor_email, item.target_type],
      "No hay eventos que coincidan."));
    previous.disabled = auditPage <= 1;
    following.disabled = auditPage * 50 >= auditTotal;
    pageInfo.textContent = "Página " + auditPage + " · " + auditTotal + " eventos";
  }
  filters.append(button("Buscar", async () => { auditPage = 1; await draw(); }, "secondary-button"));
  search.addEventListener("keydown", event => {
    if (event.key === "Enter") { event.preventDefault(); auditPage = 1; draw().catch(error => message(error.message)); }
  });
  await draw();
  const active = card("Sesiones abiertas", table(["Usuario", "Dispositivo", "Último acceso", "Dirección IP", "Acción"], activeSessions, session => [
      session.full_name, sessionDevice(session.user_agent), dateTimeLabel(session.last_seen_at), session.ip_address,
      button("Revocar sesión", () => {
        if (window.confirm("¿Revocar esta sesión?")) return action("/security/sessions/" + session.id, "DELETE")();
      }, "secondary-button")]));
  const privileged = card("Protección de cuentas privilegiadas", table(["Usuario", "Rol", "MFA", "Correo"], privilegedAccounts || [],
    user => [user.full_name, roleNames[user.role] || user.role, el("span", user.mfa_enabled ? "Habilitada" : "Pendiente", "tag"),
      user.email_verified_at ? "Verificado" : "Pendiente"]));
  target.append(heading("Seguridad", "Supervisa las sesiones abiertas y la actividad de la plataforma."), privileged);
  if (files) {
    const fileStatus = el("div", undefined, "file-security-summary");
    for (const [label, count] of [["Archivos verificados", files.verified], ["Pendientes de revisión", files.pending], ["Bloqueados", files.blocked]]) {
      const status = el("div");
      status.append(el("strong", count), el("span", label));
      fileStatus.append(status);
    }
    target.append(card("Protección de archivos privados", fileStatus));
  }
  if (metrics) {
    const grid = el("div", undefined, "file-security-summary");
    const mb = bytes => (bytes / 1048576).toFixed(1) + " MB";
    for (const [label, value] of [
      ["Solicitudes en 24 h", metrics.requests], ["Respuestas sin error de servidor", metrics.response_success_pct == null ? "—" : metrics.response_success_pct + "%"],
      ["Errores de servidor", metrics.server_errors], ["Latencia media", metrics.avg_ms == null ? "—" : metrics.avg_ms + " ms"],
      ["Tamaño de la base", mb(metrics.database_bytes)], ["Archivos privados", mb(metrics.attachment_bytes)],
      ["Espacio libre del volumen de la app", mb(metrics.app_volume_free_bytes)],
      ["Edad del último respaldo completo", metrics.backup_age_hours == null ? "No disponible" : metrics.backup_age_hours + " h"]
    ]) { const item=el("div");item.append(el("strong",value),el("span",label));grid.append(item); }
    target.append(card("Estado del servicio", grid));
  }
  if (alerts) {
    const alertTable = table(["Alerta","Gravedad","Eventos","Estado","Acción"],alerts,item=>{
      const controls=el("div",undefined,"dialog-actions");
      if (!item.resolved_at && !item.acknowledged_at) controls.append(button("Revisar",()=>action("/security/alerts/"+item.id,"POST")({decision:"ACK"}),"secondary-button"));
      if (!item.resolved_at) controls.append(button("Resolver",()=>action("/security/alerts/"+item.id,"POST")({decision:"RESOLVE"}),"secondary-button"));
      return [item.message,el("span",item.severity,"tag"),item.occurrences,item.resolved_at?"Resuelta":item.acknowledged_at?"Revisada":"Abierta",controls];
    },"No hay alertas registradas.");
    target.append(card("Alertas de seguridad",alertTable));
  }
  target.append(active, card("Actividad reciente", filters, activity, pagination));
}


function courseOptions(items) {
  return items.map(item => [item.id, item.title]);
}

function activeCourses(items) { return items.filter(item=>item.status==="ACTIVE"); }

function pageDetail(...children) {
  view.replaceChildren(...children);
  focusPage();
}

async function supportPage(target) {
  const data = await api("/support");
  const isAdmin = adminRoles.includes(account.role);
  const list = table(["Solicitud", "Categoría", "Estado", "Actualización", "Acción"], data.tickets, item => [
    item.title, item.category, el("span", item.status.replace("_", " "), "tag"),
    dateTimeLabel(item.updated_at), button("Ver solicitud", () => supportDetail(item.id), "secondary-button")
  ]);
  target.append(heading("Soporte", "Crea una solicitud y da seguimiento a las respuestas."),
    card(isAdmin ? "Solicitudes recibidas" : "Mis solicitudes", list),
    form("Crear solicitud", [["category", "Categoría", "select", [["ACCESO","Acceso a la cuenta"],["CURSOS","Cursos y matrícula"],["TECNICO","Problema técnico"],["OTRO","Otro"]]],
      ["title","Asunto"],["body","Describe el problema","textarea"]], action("/support","POST")));
}

async function supportDetail(id) {
  const {ticket, messages} = await api("/support/" + id);
  const isAdmin = adminRoles.includes(account.role);
  const details = card("Conversación", ...messages.map(item => {
    const entry = el("article", undefined, "conversation-entry");
    entry.append(el("strong", item.author_name), el("p", dateTimeLabel(item.created_at), "muted"), el("p", item.body, "lesson-text"));
    return entry;
  }));
  const statusPanel = card("Estado de la solicitud", el("span", ticket.status.replace("_", " "), "tag"),
    el("p", "Categoría: " + ticket.category, "muted"));
  if (isAdmin) {
    const statuses = ["ABIERTA","EN_CURSO","RESUELTA"].filter(value => value !== ticket.status);
    for (const value of statuses) statusPanel.append(button(value === "EN_CURSO" ? "Atender solicitud" : value === "RESUELTA" ? "Resolver" : "Reabrir",
      async () => {await api("/support/"+id,"PATCH",{status:value});await supportDetail(id);message("Estado actualizado.");},"secondary-button"));
  }
  const children = [button("Volver a soporte", () => openPage("Soporte"),"text-button","anterior"),
    heading(ticket.title,"Solicitud #"+ticket.id), statusPanel,details];
  if (ticket.status !== "RESUELTA") children.push(form("Enviar respuesta",[["body","Mensaje","textarea"]],
    async values => {await api("/support/"+id+"/reply","POST",values);await supportDetail(id);message("Respuesta enviada.");}));
  pageDetail(...children);
}

function libraryFields(items, editing = false) {
  const fields = [["title","Título"],["topic","Tema"],["resourceType","Formato","select",["LECTURA","VIDEO","RECURSO"]],["body","Lectura o enlace web","textarea"]];
  return editing ? fields : [["courseId","Curso","select",courseOptions(items)],...fields];
}

function libraryContent(item) {
  return item.resource_type === "LECTURA" ? el("p", item.body, "lesson-text") : externalLink("Abrir recurso",item.body);
}

async function libraryPage(target) {
  const data = await api("/library");
  const teacher = account.role === "DOCENTE";
  const records = [...data.resources.map(item => ({...item, versioned:true})), ...data.lessons];
  const searchLabel = el("label","Buscar por título, tema o curso","search-field");
  const search = el("input"); search.type = "search"; searchLabel.append(search);
  const [courseFilter, courseControl] = filterField("Curso", [["","Todos los cursos"],...courseOptions(data.courses)]);
  const [formatFilter, formatControl] = filterField("Formato",[["","Todos los formatos"],["LECTURA","Lectura"],["VIDEO","Video"],["RECURSO","Recurso"]]);
  const results = el("div",undefined,"grid");
  function render() {
    const term = search.value.trim().toLocaleLowerCase("es");
    const shown = records.filter(item => (!courseControl.value || item.course_id === Number(courseControl.value)) &&
      (!formatControl.value || item.resource_type === formatControl.value) &&
      [item.title,item.topic,item.course_title].some(value => value.toLocaleLowerCase("es").includes(term)));
    results.replaceChildren();
    if (!shown.length) results.append(el("p","No se encontraron recursos.","empty"));
    for(const item of shown) {
      const entry = card(item.title,el("span",item.resource_type,"tag"),el("p",item.course_title+" · "+item.topic,"muted"));
      const details = el("details"); details.append(el("summary","Consultar material"),libraryContent(item));
      entry.append(details);
      if (item.versioned) {
        entry.append(el("p","Versión "+item.revision,"muted"),
          button("Historial",()=>libraryHistory(item),"secondary-button"));
        if (teacher && item.course_status!=="ARCHIVED") entry.append(button("Editar",()=>libraryEdit(item),"secondary-button"));
      }
      results.append(entry);
    }
  }
  search.addEventListener("input",render);
  courseControl.addEventListener("change",render);
  formatControl.addEventListener("change",render);
  render();
  const filterRow=el("div",undefined,"filters library-filters");
  filterRow.append(searchLabel,courseFilter,formatFilter);
  target.append(heading("Biblioteca","Consulta lecturas, videos y recursos de tus cursos."),
    card("Buscar materiales",filterRow),results);
  if(teacher && activeCourses(data.courses).length) target.append(form("Publicar recurso",libraryFields(activeCourses(data.courses)),action("/library","POST")));
}

async function libraryHistory(item) {
  const {versions} = await api("/library/"+item.id+"/versions");
  const cards = versions.map(version => card("Versión "+version.revision+" · "+version.title,
    el("p",version.author_name+" · "+dateTimeLabel(version.created_at),"muted"),
    el("span",version.resource_type,"tag"),libraryContent(version)));
  pageDetail(button("Volver a biblioteca",()=>openPage("Biblioteca"),"text-button","anterior"),
    heading(item.title,"Historial de versiones"),...cards);
}

function libraryEdit(item) {
  const editor = form("Guardar nueva versión",libraryFields([],true),async values => {
    await api("/library/"+item.id,"PATCH",{...values,revision:item.revision});
    await openPage("Biblioteca");message("Nueva versión guardada.");
  });
  const fields = editor.querySelector("form").elements;
  for(const [key,value] of Object.entries({title:item.title,topic:item.topic,resourceType:item.resource_type,body:item.body}))
    fields.namedItem(key).value=value;
  pageDetail(button("Volver a biblioteca",()=>openPage("Biblioteca"),"text-button","anterior"),
    heading("Editar "+item.title,"La versión anterior quedará registrada."),editor);
}

async function tutoringPage(target) {
  const {slots,courses:items} = await api("/tutoring");
  const teacher = account.role === "DOCENTE";
  const administrator = adminRoles.includes(account.role);
  const student = account.role === "ESTUDIANTE";
  const results = el("div",undefined,"grid");
  for(const slot of slots) {
    const archived=slot.course_status==="ARCHIVED";
    const upcoming = new Date(slot.starts_at).getTime() > Date.now() && !slot.cancelled_at && !archived;
    const finished = new Date(slot.starts_at).getTime()+slot.duration_minutes*60000 <= Date.now();
    const entry = card(slot.topic,el("p",slot.course_title+" · "+slot.teacher_name,"muted"),
      el("p",dateTimeLabel(slot.starts_at)+" · "+slot.duration_minutes+" min"),
      el("span",slot.cancelled_at ? "Cancelada" : archived?"Materia archivada":upcoming ? (slot.capacity-slot.accepted)+" cupos disponibles" : "Finalizada","tag"));
    if (student && !slot.requests.length && upcoming) {
      entry.append(form("Solicitar tutoría",[["reason","Motivo","textarea"]],action("/tutoring/"+slot.id+"/request","POST")));
    }
    for(const request of slot.requests) {
      const row = el("div",undefined,"conversation-entry");
      row.append(el("strong",request.student_name),el("p",request.reason),el("span",request.status,"tag"));
      if(request.followup)row.append(el("p","Acuerdos: "+request.followup,"lesson-text"));
      if(teacher && !archived && finished && !slot.cancelled_at && request.status==="ASISTIO") {
        const edit=form("Guardar acuerdos",[["followup","Seguimiento de la tutoría","textarea"]],action("/tutoring/"+slot.id+"/requests/"+request.id+"/followup","PATCH"));
        edit.querySelector('[name="followup"]').value=request.followup||"";
        row.append(edit);
      }
      const change = status => action("/tutoring/"+slot.id+"/requests/"+request.id,"PATCH")({status});
      if(teacher && upcoming && request.status==="PENDIENTE") row.append(button("Aceptar",()=>change("ACEPTADA"),"secondary-button"),
        button("Rechazar",()=>change("RECHAZADA"),"secondary-button"));
      if(student && upcoming && ["ACEPTADA","PENDIENTE"].includes(request.status)) row.append(button("Cancelar solicitud",()=>change("CANCELADA"),"secondary-button"));
      if(teacher && !archived && finished && !slot.cancelled_at && request.status==="ACEPTADA") row.append(button("Asistió",()=>change("ASISTIO"),"secondary-button"),
        button("Ausente",()=>change("AUSENTE"),"secondary-button"));
      entry.append(row);
    }
    if(teacher && upcoming) entry.append(button("Cancelar tutoría",()=>action("/tutoring/"+slot.id,"PATCH")({status:"CANCELADA"}),"secondary-button"));
    if(administrator && upcoming) entry.append(button("Cancelar tutoría",()=>{
      if(window.confirm("¿Cancelar la tutoría y las solicitudes pendientes o aceptadas?"))return action("/admin/tutoring/"+slot.id+"/cancel","PATCH")({});
    },"secondary-button"));
    results.append(entry);
  }
  target.append(heading("Tutorías","Consulta horarios, solicita acompañamiento y revisa el estado de tus solicitudes."),
    results.childElementCount ? results : el("p","Todavía no hay tutorías disponibles.","empty"));
  if(teacher && activeCourses(items).length) {
    const create = form("Crear tutoría",[["courseId","Curso","select",courseOptions(activeCourses(items))],["topic","Tema"],["startsAt","Fecha y hora local","datetime-local"],
      ["duration","Duración en minutos (15–120)","number"],["capacity","Cupos (1–30)","number"]],async values => {
      const start = new Date(values.startsAt);
      if(!Number.isFinite(start.getTime())) throw new Error("Selecciona fecha y hora.");
      await action("/tutoring","POST")({...values,startsAt:start.toISOString().slice(0,19)});
    });
    create.querySelector('[name=duration]').value=30;
    create.querySelector('[name=capacity]').value=5;
    target.append(create);
  }
}

async function forumsPage(target) {
  const data = await api("/forums");
  const active = !adminRoles.includes(account.role);
  target.append(heading("Foros","Participa en las conversaciones académicas de tus cursos."),
    card("Conversaciones",table(["Tema","Curso","Autor","Mensajes","Estado","Acción"],data.threads,item=>[
      item.title,item.course_title,item.author_name,item.posts,item.closed?"Cerrado":"Abierto",
      button("Abrir conversación",()=>forumDetail(item.id),"secondary-button")
    ])));
  if(active && activeCourses(data.courses).length) target.append(form("Crear conversación",[["courseId","Curso","select",courseOptions(activeCourses(data.courses))],
    ["title","Tema"],["body","Mensaje","textarea"]],action("/forums","POST")));
}

async function forumDetail(id) {
  const {thread,posts,reports} = await api("/forums/"+id);
  const moderator = account.role!=="ESTUDIANTE" && thread.course_status!=="ARCHIVED";
  const canParticipate = !adminRoles.includes(account.role) && thread.course_status!=="ARCHIVED";
  const children = [button("Volver a foros",()=>openPage("Foros"),"text-button","anterior"),
    heading(thread.title,thread.course_status==="ARCHIVED"?"Materia archivada · solo consulta":thread.closed?"Conversación cerrada":"Conversación del curso")];
  const respond = async (path,method,values) => {
    await api(path,method,values);await forumDetail(id);message("Cambios guardados.");
  };
  if(moderator) children.push(card("Moderación",button(thread.closed?"Reabrir conversación":"Cerrar conversación",
    ()=>respond("/forums/"+id,"PATCH",{closed:!thread.closed}),"secondary-button")));
  for(const post of posts) {
    const entry=card(post.author_name,el("p",dateTimeLabel(post.created_at),"muted"),el("p",post.body,"lesson-text"));
    if(post.hidden) entry.append(el("span","Mensaje oculto","tag"));
    for(const report of reports.filter(item=>item.post_id===post.id))
      entry.append(el("p","Reporte: "+report.reason,"muted"));
    if(moderator) {
      entry.append(button(post.hidden?"Mostrar mensaje":"Ocultar mensaje",
        ()=>respond("/forums/"+id+"/posts/"+post.id,"PATCH",{decision:post.hidden?"MOSTRAR":"OCULTAR"}),"secondary-button"));
      if(reports.some(item=>item.post_id===post.id)) entry.append(button("Resolver reportes",
        ()=>respond("/forums/"+id+"/posts/"+post.id,"PATCH",{decision:"RESOLVER"}),"secondary-button"));
    }
    if(canParticipate && !post.hidden) {
      const details=el("details");
      details.append(el("summary","Reportar mensaje"),form("Enviar reporte",[["reason","Motivo del reporte","textarea"]],
        values=>respond("/forums/"+id+"/posts/"+post.id+"/report","POST",values)));
      entry.append(details);
    }
    children.push(entry);
  }
  if(canParticipate && !thread.closed) children.push(form("Responder",[["body","Mensaje","textarea"]],
    values=>respond("/forums/"+id+"/reply","POST",values)));
  pageDetail(...children);
}

async function attendancePage(target) {
  const {records,courses:items,followup} = await api("/attendance");
  const teacher=account.role==="DOCENTE";
  const student=account.role==="ESTUDIANTE";
  const [select, selectControl]=filterField("Filtrar por curso",[["","Todos los cursos"],...courseOptions(items)]);
  const result=el("div");
  function render() {
    const shown=records.filter(item=>!selectControl.value || item.course_id===Number(selectControl.value));
    result.replaceChildren(table(student?["Curso","Fecha","Asistencia"]:["Curso","Fecha","Estudiante","Asistencia"],shown,
      item=>[item.course_title,dateLabel(item.class_date),...(student?[]:[item.student_name]),el("span",item.status,"tag")]));
  }
  selectControl.addEventListener("change",render);render();
  target.append(heading("Asistencia","Consulta el registro de asistencia por curso."),card("Registros de asistencia",select,result));
  if(teacher && followup.length)target.append(card("Acompañamiento académico",
    el("p","Estudiantes con dos o más ausencias sin justificar en los últimos 30 días. Revisa el contexto antes de acordar apoyo.","muted"),
    table(["Curso","Estudiante","Ausencias"],followup,item=>[item.course_title,item.student_name,item.absences])));
  if(teacher && activeCourses(items).length) {
    const [picker, pickerControl]=filterField("Selecciona el curso",courseOptions(activeCourses(items)));
    const editor=el("div");
    let version=0;
    async function edit() {
      const current=++version;
      const courseId=Number(pickerControl.value);
      const data=await api("/courses/"+courseId);
      if(current!==version)return;
      if(!data.students.length){editor.replaceChildren(el("p","El curso no tiene estudiantes matriculados.","empty"));return;}
      const control=form("Registrar asistencia",[["studentId","Estudiante","select",data.students.map(item=>[item.id,item.full_name])],
        ["classDate","Fecha de clase","date"],["status","Asistencia","select",["PRESENTE","AUSENTE","JUSTIFICADA"]]],
        values=>action("/attendance","POST")({...values,courseId}));
      control.querySelector('[name=classDate]').value=todayDate();
      editor.replaceChildren(control);
    }
    pickerControl.addEventListener("change",()=>edit().catch(error=>message(error.message,true)));
    await edit();
    target.append(card("Registrar por curso",picker,editor));
  }
}


async function quizzesPage(target) {
  const data=await api("/quizzes");
  target.append(heading("Evaluaciones","Responde cuestionarios y consulta sus resultados."),
    card("Cuestionarios",table(["Evaluación","Curso","Fecha límite","Preguntas","Estado","Acción"],data.quizzes,item=>[
      item.title,item.course_title,dateTimeLabel(item.closes_at),item.question_count,item.course_status==="ARCHIVED"?"Archivada":item.is_open?"Disponible":"Cerrada",
      button("Abrir evaluación",()=>quizDetail(item.id),"secondary-button")
    ])));
  if(account.role!=="DOCENTE" || !activeCourses(data.courses).length)return;
  const section=card("Publicar evaluación",el("p","Cuestionario de una respuesta correcta por pregunta y un intento por estudiante. Revisa las preguntas antes de publicar.","muted"));
  const base=form("Publicar cuestionario",[["courseId","Curso","select",courseOptions(activeCourses(data.courses))],["title","Título"],
    ["instructions","Instrucciones","textarea"],["closesAt","Cierre: fecha y hora local","datetime-local"]],async values=>{
    const date=new Date(values.closesAt);
    if(!Number.isFinite(date.getTime()))throw Error("Selecciona la fecha de cierre.");
    const questions=[...questionList.children].map(group=>({
      prompt:group.querySelector("[data-prompt]").value,
      options:[...group.querySelectorAll("[data-option]")].map(input=>input.value),
      correctIndex:Number(group.querySelector("select").value)
    }));
    await action("/quizzes","POST")({...values,closesAt:date.toISOString().slice(0,19),questions});
  });
  const editor=base.querySelector("form");
  const submit=editor.querySelector('button[type="submit"]');
  const questionList=el("div",undefined,"quiz-questions");
  function addQuestion(saved){
    if(questionList.children.length>=20){message("Máximo 20 preguntas.",true);return;}
    const group=el("fieldset");
    group.append(el("legend","Pregunta "+(questionList.children.length+1)));
    const promptLabel=el("label","Enunciado");const prompt=el("textarea");prompt.dataset.prompt="";prompt.required=true;
    prompt.value=saved?.prompt||"";
    promptLabel.append(prompt);group.append(promptLabel);
    const count=saved?.options.length||4;
    for(let index=0;index<count;index++){
      const label=el("label","Opción "+(index+1));const input=el("input");input.dataset.option="";input.required=true;input.value=saved?.options[index]||"";
      label.append(input);group.append(label);
    }
    const [correctLabel,correct]=filterField("Respuesta correcta",Array.from({length:count},(_,index)=>[index,"Opción "+(index+1)]));
    correct.value=String(saved?.correct_index||0);
    group.append(correctLabel,button("Quitar pregunta",()=>{if(questionList.children.length>1){group.remove();
      [...questionList.children].forEach((item,index)=>{item.querySelector("legend").textContent="Pregunta "+(index+1);});}},"secondary-button"));
    questionList.append(group);
    return prompt;
  }
  addQuestion();
  editor.insertBefore(questionList,submit);
  editor.insertBefore(button("Añadir pregunta",()=>addQuestion()?.focus(),"secondary-button"),submit);
  const bank=el("div");
  editor.insertBefore(button("Consultar banco de preguntas",async()=>{
    const selected=Number(editor.elements.namedItem("courseId").value);
    const {questions}=await api("/quizzes/bank/"+selected);
    bank.replaceChildren();
    if(!questions.length){bank.append(el("p","Todavía no hay preguntas de evaluaciones anteriores.","empty"));return;}
    for(const question of questions)bank.append(card(question.prompt,el("p",question.quiz_title,"muted"),
      button("Reutilizar pregunta",()=>addQuestion(question)?.focus(),"secondary-button")));
  },"secondary-button"),submit);
  editor.insertBefore(bank,submit);
  editor.elements.namedItem("courseId").addEventListener("change",()=>bank.replaceChildren());
  section.append(base);target.append(section);
}

async function quizDetail(id) {
  const {quiz,questions,attempts}=await api("/quizzes/"+id);
  const student=account.role==="ESTUDIANTE";
  const children=[button("Volver a evaluaciones",()=>openPage("Evaluaciones"),"text-button","anterior"),
    heading(quiz.title,dateTimeLabel(quiz.closes_at)),card("Instrucciones",el("p",quiz.instructions||"Selecciona una respuesta por pregunta."))];
  if(attempts.length) children.push(card("Resultados",table(student?["Resultado","Fecha"]:["Estudiante","Resultado","Fecha"],attempts,item=>[
    ...(student?[]:[item.student_name]),item.correct_count+" / "+item.question_count,dateTimeLabel(item.submitted_at)])));
  if(quiz.course_status==="ARCHIVED")children.push(el("p","Materia archivada · solo consulta","tag"));
  if(student && quiz.is_open && quiz.course_status!=="ARCHIVED" && !attempts.length){
    const answerCard=card("Responder cuestionario");const form=el("form");
    for(const question of questions){
      const group=el("fieldset");group.append(el("legend",question.position+". "+question.prompt));
      question.options.forEach((option,index)=>{
        const label=el("label",undefined,"checkbox-label");const input=el("input");
        input.type="radio";input.name=String(question.id);input.value=String(index);input.required=true;
        label.append(input,document.createTextNode(option));group.append(label);
      });
      form.append(group);
    }
    const submit=el("button","Enviar intento");form.append(submit);
    form.addEventListener("submit",once(submit,async()=>{
      if(!window.confirm("¿Enviar tus respuestas? Solo puedes realizar un intento."))return;
      const answers=Object.fromEntries([...new FormData(form)].map(([key,value])=>[key,Number(value)]));
      await api("/quizzes/"+id+"/submit","POST",{answers});
      await quizDetail(id);message("Evaluación enviada.");
    }));
    answerCard.append(form);children.push(answerCard);
  }else if(!student || (!quiz.is_open && attempts.length)){
    const summary=card("Preguntas y respuestas correctas");
    for(const question of questions)summary.append(el("h3",question.prompt),el("p",question.options[question.correct_index]));
    children.push(summary);
  }
  pageDetail(...children);
}

function enrollmentImportPanel(){
  const section=card("Importar matrículas",el("p","Pega o selecciona un CSV con el encabezado course_code,student_email. Puedes revisar hasta 100 filas antes de confirmar.","muted"));
  const fileLabel=el("label","Archivo CSV");const input=el("input");input.type="file";input.accept=".csv,text/csv";fileLabel.append(input);
  const label=el("label","Contenido CSV");const csv=el("textarea");csv.placeholder="course_code,student_email";label.append(csv);
  const results=el("div");
  input.addEventListener("change",async()=>{
    if(!input.files.length)return;
    const file=input.files[0];
    if(file.size>40000){message("El archivo supera el tamaño permitido.",true);return;}
    csv.value=(await file.text()).replace(/^\uFEFF/,"");results.replaceChildren();
  });
  csv.addEventListener("input",()=>results.replaceChildren());
  section.append(fileLabel,label,button("Revisar archivo",async()=>{
    let raw=csv.value;
    const preview=await api("/admin/enrollments/preview","POST",{csv:raw});
    if(csv.value!==raw)return;
    results.replaceChildren(table(["Curso","Estudiante","Acción"],preview.rows,row=>[row.course,row.student,row.existing?"Ya matriculado":"Crear matrícula"]),
      button("Confirmar importación",async()=>{
        if(csv.value!==raw)throw Error("El archivo cambió. Revísalo de nuevo.");
        const result=await api("/admin/enrollments/import","POST",{csv:raw,digest:preview.digest});
        results.replaceChildren(el("p","Matrículas creadas: "+result.added+". Existentes: "+result.existing+"."));
        message("Importación registrada.");
      }));
  },"secondary-button"),results);
  return section;
}


async function messagesPage(target) {
  const isAdmin=adminRoles.includes(account.role);
  if(isAdmin){
    const {reports}=await api("/messages/reports");
    target.append(heading("Mensajes","Revisa reportes de mensajes académicos."));
    if(!reports.length)target.append(el("p","No hay reportes de mensajes.","empty"));
    for(const item of reports){
      const entry=card("Reporte de "+item.course_title,el("p",item.sender_name+" → "+item.recipient_name,"muted"),
        el("p",item.body,"lesson-text"),el("p","Motivo: "+item.reason),el("span",item.resolved_at?"Resuelto":"Pendiente","tag"));
      if(!item.resolved_at)entry.append(button("Resolver reporte",()=>action("/messages/reports/"+item.id,"PATCH")(),"secondary-button"));
      target.append(entry);
    }
    return;
  }
  const data=await api("/messages");
  target.append(heading("Mensajes","Comunícate en privado con el docente o los estudiantes matriculados en cada curso."));
  const received=data.messages.filter(item=>item.recipient_id===account.id);
  const sent=data.messages.filter(item=>item.sender_id===account.id);
  function entries(items,incoming){
    const output=el("div");
    if(!items.length)output.append(el("p","Todavía no hay mensajes.","empty"));
    for(const item of items){
      const entry=card(incoming?"De "+item.sender_name:"Para "+item.recipient_name,
        el("p",item.course_title+" · "+dateTimeLabel(item.created_at),"muted"),el("p",item.body,"lesson-text"),
        el("span",item.read_at?"Leído":"Sin leer","tag"));
      if(incoming){
        if(!item.read_at)entry.append(button("Marcar como leído",()=>action("/messages/"+item.id+"/read","PATCH")(),"secondary-button"));
        const details=el("details");
        details.append(el("summary","Reportar mensaje"),form("Enviar reporte",[["reason","Motivo","textarea"]],
          action("/messages/"+item.id+"/report","POST")));
        entry.append(details);
      }
      output.append(entry);
    }
    return output;
  }
  const columns=el("div",undefined,"two-column");
  columns.append(card("Recibidos",entries(received,true)),card("Enviados",entries(sent,false)));
  if(data.contacts.length){
    const send=form("Enviar mensaje",[["contact","Curso y destinatario","select",data.contacts.map((item,index)=>[index,item.course_title+" · "+item.recipient_name])],
      ["body","Mensaje","textarea"]],values=>{
      const contact=data.contacts[Number(values.contact)];
      return action("/messages","POST")({courseId:contact.course_id,recipientId:contact.recipient_id,body:values.body});
    });
    target.append(send);
  }
  target.append(columns);
}

async function restoreSession() {
  try {
    const {user, csrfToken} = await api("/auth/me");
    await showApp(user, csrfToken);
  } catch (error) {
    showLogin();
    if (error.message !== "Inicia sesión para continuar.") message(error.message);
  }
}

const identityLink = new URLSearchParams(location.hash.slice(1));
if (identityLink.has("reset") || identityLink.has("verify")) {
  history.replaceState(null, "", location.pathname + location.search);
  if (identityLink.has("reset")) showReset(identityLink.get("reset"));
  else {
    try {
      await api("/auth/email/confirm", "POST", {token: identityLink.get("verify")});
      await restoreSession();
      message("Tu correo institucional fue verificado.");
    } catch (error) {
      await restoreSession();
      message(error.message);
    }
  }
} else {
  await restoreSession();
}
