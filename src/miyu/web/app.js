"use strict";
const $ = (s) => document.querySelector(s),
  all = (s) => Array.from(document.querySelectorAll(s));
const icons = {
  down: "M6 9l6 6 6-6",
  right: "M9 6l6 6-6 6",
  left: "M15 6l-6 6 6 6",
  lock: "M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 4v3",
  plus: "M5 12h14M12 5v14",
  close: "M6 6l12 12M6 18 18 6",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  compare: "M9 4H3v16h6m6-16h6v16h-6M12 2v20",
  grid: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zm10 0h6v6h-6z",
  side: "M3 4h18v16H3zM10 4v16M6 9h1m-1 3h1",
  tune: "M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zm6 10h4v4h-4z",
  shield: "M12 2 3 6v6q0 7 9 10 9-3 9-10V6ZM8 12l3 3 5-6",
  expand: "M8 4H4v4m12-4h4v4M4 16v4h4m8 0h4v-4",
  drag: "M8 8l-4 4 4 4m8-8 4 4-4 4",
  reflow:
    "M4 10a8 8 0 0 1 14-3l2 3m0-6v6h-6M20 14a8 8 0 0 1-14 3l-2-3m0 6v-6h6",
};
for (const node of all("[data-i]")) {
  node.innerHTML =
    '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    icons[node.dataset.i] +
    '"/></svg>';
}
const styles = {
  technical: [
    "技术蓝",
    "#2444cf",
    "#fff",
    "#f6d764",
    '<path d="M4 45 35 12v33Z"/><path d="M4 12h18L4 30Z"/>',
  ],
  editorial: [
    "杂志红",
    "#f4efe6",
    "#3a211d",
    "#b7301b",
    '<circle cx="21" cy="26" r="15"/><path d="M3 45h36v1H3Z"/>',
  ],
  ledger: [
    "财经绿",
    "#0a392e",
    "#f1f5e9",
    "#c9ed8c",
    '<path d="M4 44V31h8v13zm12 0V22h8v22zm12 0V11h8v33Z"/>',
  ],
  documentary: [
    "暖色纪实",
    "#e9e0cb",
    "#462e1a",
    "#926531",
    '<path d="M2 36q10-34 19-11t17-13v4q-9 35-18 12T2 40Z"/>',
  ],
};
const narrow = matchMedia("(max-width:870px)");
let decks = [],
  deck,
  page = 1,
  view = "original",
  style = "technical",
  single = false,
  serial = 0,
  timer;
function notify(t, hold = false) {
  clearTimeout(timer);
  $("#message").textContent = t;
  $("#message").hidden = false;
  if (!hold) timer = setTimeout(() => ($("#message").hidden = true), 4000);
}
async function api(url, body) {
  const res = await fetch(
    "/api/" + url,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const data = await res.json();
  if (!res.ok) throw Error(data.error || "本机请求失败");
  return data;
}
const id = (x) => x.id;
function option(name, key) {
  return new Option(name, key);
}
function pick(k) {
  style = k;
  for (const b of all("#styles button"))
    b.setAttribute("aria-pressed", String(b.dataset.key === style));
}
for (const [key, [label, bg, fg, ink, drawing]] of Object.entries(styles)) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.dataset.key = key;
  const font = ["editorial", "documentary"].includes(key)
    ? "Georgia,serif"
    : "Arial,sans-serif";
  btn.innerHTML =
    '<span aria-hidden="true" class="mini" style="--base:' +
    bg +
    ";--type:" +
    fg +
    '"><b style="font-family:' +
    font +
    '">Aa</b><svg viewBox="0 0 45 56" fill="' +
    ink +
    '">' +
    drawing +
    "</svg></span>" +
    label;
  btn.onclick = () => pick(key);
  $("#styles").append(btn);
  $("#newstyle").add(option(label, key));
}
function panels() {
  $("aside").hidden = $("article").hidden = narrow.matches;
}
panels();
narrow.addEventListener("change", panels);
$("#list").onclick = () => {
  if (narrow.matches) $("article").hidden = true;
  $("aside").hidden = !$("aside").hidden;
};
$("#tools").onclick = () => {
  if (narrow.matches) $("aside").hidden = true;
  $("article").hidden = !$("article").hidden;
};
$("#closeTools").onclick = () => ($("article").hidden = true);
$("#stage").onclick = () => {
  if (narrow.matches) panels();
};
function mode() {
  return view === "original" ? "original" : "result";
}
function link(resource, kind = mode()) {
  return (
    "/api/" +
    deck.id +
    "/" +
    kind +
    "/" +
    resource +
    "?v=" +
    (kind === "result" ? deck.result.version : 0)
  );
}
function thumbnails(nav) {
  nav.replaceChildren();
  for (let i = 1; i <= deck.pages; i++) {
    const b = document.createElement("button"),
      p = document.createElement("span"),
      im = new Image();
    b.type = "button";
    b.className = "page";
    b.setAttribute("aria-label", "第 " + i + " 页");
    p.textContent = String(i).padStart(2, "0");
    im.alt = "";
    im.loading = "lazy";
    im.src = link(i + ".png") + "&thumb=1";
    b.append(p, im);
    b.onclick = () => {
      page = i;
      $("#overview").close();
      if (narrow.matches) panels();
      paint();
    };
    b.setAttribute("aria-current", String(i === page));
    nav.append(b);
  }
}
async function paint(refresh = false) {
  const ticket = ++serial;
  $("#position").textContent = page + "  /  " + deck.pages;
  $("#prev").disabled = page === 1;
  $("#next").disabled = page === deck.pages;
  $("#version").textContent =
    view === "original"
      ? "原稿"
      : view === "compare"
        ? "滑动对照"
        : "版本 " + deck.result.version;
  $("#power").href = link("deck.pptx");
  $("#pdf").href = link("deck.pdf");
  for (const b of all("#tabs button")) {
    b.disabled = !deck.result && b.dataset.view !== "original";
    b.setAttribute("aria-pressed", String(b.dataset.view === view));
  }
  $("#sheet").src = link(page + ".png");
  $("#wipe").hidden = view !== "compare";
  if (view === "compare") $("#before").src = link(page + ".png", "original");
  $("#loading").hidden = false;
  $("#loading").textContent = "正在渲染演示文稿…";
  if (refresh) thumbnails($("#rail"));
  all("#rail .page").forEach((b, i) =>
    b.setAttribute("aria-current", String(i + 1 === page)),
  );
  $("#rail [aria-current=true]")?.scrollIntoView({ block: "nearest" });
  sessionStorage.setItem(
    "current",
    JSON.stringify({ id: deck.id, page, view }),
  );
  try {
    await Promise.all(
      (view === "compare" ? [$("#sheet"), $("#before")] : [$("#sheet")]).map(
        (im) => im.decode(),
      ),
    );
    if (ticket === serial) $("#loading").hidden = true;
  } catch {
    if (ticket === serial)
      $("#loading").textContent =
        "本页渲染失败。请检查 LibreOffice，仍可导出 PPTX。";
  }
}
function openDeck(d, restore = null) {
  deck = d;
  $("#export").disabled = !d;
  $("#empty").hidden = !!d;
  $("main").hidden = !d;
  if (!deck) return;
  $("#documents").replaceChildren(
    ...decks.map((s) => option(s.name.replace(/\.pptx$/i, ""), s.id)),
  );
  $("#documents").value = d.id;
  document.title = d.name + " · 秘语";
  const r = d.result;
  view = r ? restore?.view || "result" : "original";
  page = Math.max(1, Math.min(d.pages, restore?.page || 1));
  $("#count").textContent = String(d.pages);
  $("#request").value = "";
  pick(r?.style || "technical");
  $("#facts").textContent = r
    ? [
        "原稿已保留 · " + r.changed.length + " 页有调整",
        r.notes + " 页备注 · " + r.charts + " 张图表",
        r.workbooks + " 份工作簿 · " + r.animations + " 个动画节点",
        Object.values(r.layouts || {}).includes("protected")
          ? "已跳过复杂背景或分组页面"
          : "",
      ]
        .filter(Boolean)
        .join("\n")
    : d.notice || "已读取 " + d.pages + " 页。排版后将核验文字与原始文件部件。";
  paint(true);
}
$("#documents").onchange = (e) => {
  setScope(false);
  openDeck(decks.find((d) => d.id === e.target.value));
};
$("#tabs").onclick = (e) => {
  const b = e.target.closest("button");
  if (b && !b.disabled) {
    view = b.dataset.view;
    paint(true);
  }
};
$("#wipe input").oninput = (e) =>
  $("#wipe").style.setProperty("--cut", e.target.value + "%");
function turn(delta) {
  if (deck && page + delta >= 1 && page + delta <= deck.pages) {
    page += delta;
    paint();
  }
}
$("#prev").onclick = () => turn(-1);
$("#next").onclick = () => turn(1);
$("#full").onclick = async () => {
  try {
    await $("#desk").requestFullscreen();
  } catch {
    notify("浏览器未允许全屏放映");
  }
};
$("#grid").onclick = () => {
  thumbnails($("#gallery"));
  $("#overview").showModal();
};
function menu(show) {
  $("#menu").hidden = !show;
  $("#export").setAttribute("aria-expanded", String(show));
}
$("#export").onclick = () => menu($("#menu").hidden);
document.addEventListener("click", (e) => {
  if (!e.target.closest("#export")) menu(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    menu(false);
    if (narrow.matches) panels();
  }
  if (e.target.matches("textarea,input,select") || $("dialog[open]")) return;
  if (e.key === "ArrowRight" || e.key === "PageDown") turn(1);
  if (e.key === "ArrowLeft" || e.key === "PageUp") turn(-1);
});
function setScope(flag) {
  single = flag;
  all("#range button").forEach((b, i) =>
    b.setAttribute("aria-pressed", String(Boolean(i) === flag)),
  );
}
all("#range button").forEach(
  (b, i) => (b.onclick = () => setScope(Boolean(i))),
);
$("#format").onsubmit = async (e) => {
  e.preventDefault();
  const extra = $("#request").value.trim();
  if (single && /页|封面|封底/.test(extra))
    return notify("已选择仅当前页，请移除指令中的其他页码");
  const named =
    /蓝|红|绿|纪实|暖色|商务|杂志|财经|学术|技术|极简|自动|auto|ledger|technical|editorial|documentary/i.test(
      extra,
    );
  const instruction =
    (single ? "第" + page + "页 " : "") +
    (named ? "" : styles[style][0] + " ") +
    extra;
  const target = deck.id;
  const hasScope = single || /页|封面|封底/.test(extra);
  $("#apply").disabled = true;
  $("#documents").disabled = true;
  $("#add").disabled = true;
  try {
    const { deck: d } = await api("restyle", {
      id: target,
      instruction,
      base: deck.result && hasScope ? "result" : "original",
    });
    decks[decks.map(id).indexOf(target)] = d;
    openDeck(d, { page, view: "result" });
    notify(
      d.result.changed.length
        ? "已保存版本 " +
            d.result.version +
            "，调整了 " +
            d.result.changed.length +
            " 页"
        : "当前样式已匹配，无页面变化",
    );
    if (narrow.matches) panels();
  } catch (err) {
    notify(err.message);
  } finally {
    $("#apply").disabled = false;
    $("#documents").disabled = false;
    $("#add").disabled = false;
  }
};
$("#add").onclick = $("#empty button").onclick = () => {
  $("#issue").textContent = "";
  $("#draft").showModal();
};
all("dialog h1 button").forEach(
  (b) => (b.onclick = () => b.closest("dialog").close()),
);
$("#create").onsubmit = async (e) => {
  e.preventDefault();
  const submit = $("#create button");
  submit.disabled = true;
  $("#issue").textContent = "";
  try {
    const pages = $("#notes")
      .value.trim()
      .split(/\n\s*\n/)
      .map((s) => {
        const [title, ...more] = s.trim().split("\n");
        return { title, body: more.join("\n") };
      });
    if (
      pages.length > 40 ||
      pages.some((p) => !p.title || p.title.length > 96 || p.body.length > 360)
    )
      throw Error("最多 40 张内页，每页标题不超过 96 字，正文不超过 360 字");
    const { deck: d } = await api("create", {
      title: $("#topic").value,
      pages,
      instruction: $("#newstyle").value,
    });
    if (!decks.some((x) => x.id === d.id)) decks.push(d);
    $("#draft").close();
    $("#create").reset();
    setScope(false);
    openDeck(d);
  } catch (err) {
    $("#issue").textContent = err.message;
  } finally {
    submit.disabled = false;
  }
};
$("#pick").onclick = async () => {
  $("#pick").disabled = true;
  try {
    const { deck: d } = await api("open", {});
    if (!d) return;
    if (!decks.some((x) => x.id === d.id)) decks.push(d);
    setScope(false);
    openDeck(d);
  } catch (err) {
    notify(err.message);
  } finally {
    $("#pick").disabled = false;
  }
};
async function init() {
  $("#export").disabled = $("#add").disabled = true;
  try {
    if (location.hash) {
      const token = location.hash.slice(1);
      history.replaceState(null, "", location.pathname);
      await api("login", { token });
    }
    const data = await api("decks");
    decks = data.decks;
    $("#pick").hidden = !data.canPick;
    const saved = JSON.parse(sessionStorage.getItem("current") || "null"),
      known = decks.find((d) => d.id === saved?.id);
    openDeck(known || decks[0], known ? saved : null);
    $("#add").disabled = false;
  } catch (err) {
    notify(err.message, true);
  }
}
init();
