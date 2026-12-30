"use strict";

const panel = document.querySelector("#project-panel");
const list = document.querySelector("#issues");
const hero = document.querySelector(".art");
const byId = (name) => document.getElementById(name);

if (new URLSearchParams(location.search).get("broken") === "1") {
  document.body.classList.add("broken");
  byId("top-cover").hidden = byId("bottom-cover").hidden = false;
}

// Fictional back issues. Each miniature is a two-colour print with one spot ink.
const issues = [
  ["夏", "退潮以后的散步", "A Walk Along the Vanishing Shore",
    "从堤坝下到滩涂只要十二级台阶。退潮后再走半小时，脚下的泥沙里慢慢长出一座小城，蟹洞、贝壳和鸟爪的印子都是路标。",
    '<rect width="120" height="80" fill="#ffad85"/><circle cx="77" cy="36" r="24" fill="#fff8e8"/><path fill="#174bc2" d="M0 39Q15 21 50 44T120 37V80H0Z"/><path fill="none" stroke="#fff8e8" stroke-width="2" d="M0 49Q15 31 50 54T120 47M0 59Q15 41 50 64T120 57"/>'],
  ["春", "风向标", "Notes on the Wind",
    "在屋顶、渔船和废弃的粮仓上，风有不同的指针。我们用同一张纸连续三十天，拓印一只铁皮公鸡早晚的朝向。",
    '<rect width="120" height="80" fill="#174bc2"/><path fill="#ffd268" d="m35 0 26 40H15Zm50 80L61 40h45Z"/><path fill="#a7d8ec" d="M61 0v40l40-18Zm0 80V40L21 58Z"/>'],
  ["冬", "渔市的凌晨四点", "Four in the Morning at the Fish Market",
    "冰块落地，铁皮门升起来。卖鱼的人在灯泡下铺开蓝色的网布。我们按市场开门的顺序，为每一家小摊画了一张肖像。",
    '<rect width="120" height="80" fill="#102d56"/><path fill="#ff673e" d="M0 32Q40-5 79 32L120 8v48L79 32Q40 70 0 32Z"/><circle cx="21" cy="30" r="4" fill="white"/><path stroke="#a7d8ec" stroke-width="3" d="M0 61h97M18 69h102"/>'],
  ["秋", "把秋天晒干", "Days of Sun and Salt",
    "竹匾在日光里缓缓转身，海米要晒到什么程度，才能装进玻璃罐？三位做虾干的阿姨给出了三种截然不同的答案。",
    '<rect width="120" height="80" fill="#ffd268"/><circle cx="60" cy="40" r="32" fill="#ff5a37"/><path stroke="#102d56" stroke-width="5" stroke-dasharray="2 5" d="M0 40h120M0 57h120M0 23h120"/>'],
  ["夏", "夜航", "Ferries After Dark",
    "从舷窗向外望，先看见岸上的路灯一排排熄灭，再看见星星。夜班渡轮在海面画出的白线，正好和银河平行。",
    '<rect width="120" height="80" fill="#102d56"/><circle cx="73" cy="31" r="24" fill="#fff8e8"/><path fill="#174bc2" d="M0 37h120v43H0Z"/><path fill="#a7d8ec" d="M42 41h63L60 45l36 6-47 5 39 6-30 9L0 80l74-18-42-7 36-4Z"/>'],
  ["春", "岛屿植物志", "A Pocket Guide to the Plants of Coastal Islands",
    "从岸边的盐地碱蓬到石缝里的野百合，我们把散步时遇到的植物依照它们离潮线的距离，编进一本可以放进口袋的图鉴。",
    '<rect width="120" height="80" fill="#a7d8ec"/><path fill="#296756" d="M54 80Q2 70 7 17q54 5 47 63Zm6 0Q45 26 101 6q1 40-41 74ZM60 80q15-39 57-34-9 35-57 34Z"/><circle cx="42" cy="16" r="10" fill="#ff5a37"/>']
];

function showIssue(date, title, summary, image) {
  byId("project-date").textContent = date;
  byId("project-title").textContent = title;
  byId("project-summary").textContent = summary;
  byId("project-image").replaceChildren(image);
  panel.showModal();
  panel.scrollTop = 0;
}

function coastalPrint() {
  // Reuse the original block without duplicating the SVG definition IDs.
  const print = hero.cloneNode(false);
  print.append(hero.querySelector(":scope > use").cloneNode(true));
  return print;
}

byId("open-project").onclick = () => showIssue(
  "第 07 期  /  2026 冬", byId("title").textContent,
  "最初的线索是一枚模糊的蓝色邮戳。循着它，我们登上末班渡轮，找到了在岛上投递了三十年的老陈。他把防潮的油布袋摊开，教我们沿折痕读一条已经消失的邮路。",
  coastalPrint()
);
byId("close-project").onclick = () => panel.close();
byId("about").onclick = () => showIssue(
  "TIDELINE PRESS", "关于候潮",
  "候潮是一个虚构的海岸出版工作室。这套独立设计练习用七本小刊记录宁波的海岛、渡轮与潮间带。你可以点开每一期，读一段海边的故事。",
  coastalPrint()
);

issues.forEach(([season, title, subtitle, summary, block], index) => {
  const no = String(issues.length - index).padStart(2, "0");
  const date = (index < 2 ? "2026 " : "2025 ") + season;
  const row = document.createElement("li");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "issue";
  button.id = index === issues.length - 1 ? "last-project" : "issue-" + no;
  button.setAttribute("aria-haspopup", "dialog");
  button.innerHTML = `
    <span class="issue-no">${no}</span>
    <svg class="mini" viewBox="0 0 120 80" aria-hidden="true">${block}</svg>
    <span class="issue-name"><strong>${title}</strong><em lang="en">${subtitle}</em></span>
    <span class="date">${date}</span>
    <span class="arrow" aria-hidden="true">↗</span>`;
  button.onclick = () => showIssue(`第 ${no} 期  /  ${date}`, title, summary, button.querySelector("svg").cloneNode(true));
  row.append(button);
  list.append(row);
});
