(() => {
  "use strict";

  const DESIGN_WIDTH = 1512;        // width of the wireframes, in px
  const STORAGE_KEY = "chat-thread-v1";
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = window.matchMedia("(pointer: fine)").matches;

  const root = document.documentElement;
  const body = document.body;
  const chat = document.querySelector(".chat");
  const form = document.getElementById("ask-form");
  const input = document.getElementById("question");
  const sendButton = form.querySelector(".send");
  const thread = document.getElementById("thread");
  const examples = document.getElementById("examples");
  const fishLayer = document.querySelector(".fish-layer");
  const template = document.getElementById("turn-template");
  const csrfToken = form.querySelector("[name=csrfmiddlewaretoken]").value;
  const askUrl = form.dataset.askUrl;

  let scale = 1;
  let docHeight = window.innerHeight;
  let busy = false;
  let history = [];

  /* ---------- Layout: scale the artwork and size the water to the page ---------- */

  let waterTop = 495;   // px from the top of the page to the waterline

  function layout() {
    const vw = root.clientWidth;
    const vh = window.innerHeight;
    const narrow = vw < 700;
    // Size the artwork to the window's height so the shoreline sits near the middle of the
    // screen, like the design (491 of 982 px). On screens wider than the design, the sky,
    // ripples, shoreline and water stretch sideways; the island stays anchored on the right.
    // Tall, narrow windows fall back to the width so the island doesn't take over.
    scale = narrow ? 0.6 : Math.max(0.5, Math.min(vh / 982, vw / DESIGN_WIDTH));
    const sceneX = narrow ? 180 : 0;              // slide the island mostly off-screen on phones
    const ui = narrow ? 1 : Math.min(1.15, Math.max(0.85, scale));
    root.style.setProperty("--s", scale.toFixed(4));
    root.style.setProperty("--u", ui.toFixed(4));
    root.style.setProperty("--scene-x", `${sceneX}px`);
    root.style.setProperty("--scene-w", `${Math.ceil((vw + sceneX) / scale)}px`);

    // Keep the title and caption clear of the island (its left edge is 422 design px from the right).
    const islandLeft = vw + sceneX - 422 * scale;
    const textLeft = narrow ? 20 : 48 * scale;
    root.style.setProperty("--clear", `${Math.max(240, Math.round(islandLeft - textLeft - 28))}px`);

    // If the text still runs past the waterline, push the artwork down and fill the sky above it.
    const caption = document.querySelector(".hero__caption");
    const textBottom = caption.getBoundingClientRect().bottom + window.scrollY;
    const sceneY = Math.max(0, Math.ceil(textBottom + 30 - 495 * scale));
    root.style.setProperty("--scene-y", `${sceneY}px`);
    waterTop = sceneY + 495 * scale;

    const chatBottom = chat.getBoundingClientRect().bottom + window.scrollY;
    docHeight = Math.max(window.innerHeight, Math.ceil(chatBottom));
    root.style.setProperty("--doc-h", `${docHeight}px`);

    // The scene (in design units) covers the whole page. Its water layer stretches to the
    // bottom of the page like the design, but stops after ~1400 design px so long chats
    // stay a deep blue.
    root.style.setProperty("--scene-h", `${Math.ceil((docHeight - sceneY) / scale)}px`);
    const end = Math.min(docHeight, Math.max(window.innerHeight, sceneY + 1400 * scale));
    root.style.setProperty("--gd", `${Math.round((end - sceneY) / scale - 490)}px`);
  }

  /* ---------- Floating boxes ---------- */

  // Give each floating element its own phase so they don't bob in sync.
  function randomizeFloat(el, extraDelays = "") {
    const delay = `-${(Math.random() * 7).toFixed(2)}s`;
    el.style.animationDelay = extraDelays ? `${delay}, ${extraDelays}` : delay;
  }

  /* ---------- Background fish ---------- */

  const fishSources = (fishLayer.dataset.fish || "").split(" ").filter(Boolean);
  const swimming = new Set();

  function maxFish() {
    return window.innerWidth < 700 ? 3 : 5;
  }

  function spawnFish(midSwim = false) {
    if (!fishSources.length || swimming.size >= maxFish()) return;

    const vw = root.clientWidth;
    const top = Math.max(waterTop + 60, window.scrollY + 40);
    const bottom = Math.min(docHeight - 50, window.scrollY + window.innerHeight - 50);
    if (bottom - top < 60) return;

    // Pick a depth that isn't right on top of another fish.
    let y = 0;
    for (let tries = 0; tries < 8; tries++) {
      y = top + Math.random() * (bottom - top);
      const crowded = [...swimming].some((f) => Math.abs(f.y - y) < 55);
      if (!crowded) break;
    }

    const goingRight = Math.random() < 0.5;
    const size = 54 + Math.random() * 46;           // px wide
    const speed = 32 + Math.random() * 40;          // px per second
    const startX = goingRight ? -size - 30 : vw + 30;
    const endX = goingRight ? vw + 30 : -size - 30;
    const drift = (Math.random() - 0.5) * 70;       // gentle rise or dive while crossing
    const duration = (Math.abs(endX - startX) / speed) * 1000;

    const fish = document.createElement("div");
    fish.className = `fish${goingRight ? "" : " is-left"}`;
    fish.style.width = `${size}px`;
    const fishBody = document.createElement("div");
    fishBody.className = "fish__body";
    fishBody.style.animationDelay = `-${(Math.random() * 3).toFixed(2)}s`;
    fishBody.style.animationDuration = `${(2.6 + Math.random() * 1.6).toFixed(2)}s`;
    const img = document.createElement("img");
    img.src = fishSources[Math.floor(Math.random() * fishSources.length)];
    img.alt = "";
    fishBody.append(img);
    fish.append(fishBody);
    fishLayer.append(fish);

    const record = { el: fish, y };
    swimming.add(record);

    const swim = fish.animate(
      [
        { transform: `translate(${startX}px, ${y}px)` },
        { transform: `translate(${endX}px, ${y + drift}px)` },
      ],
      { duration, easing: "linear", fill: "both" }
    );
    if (midSwim) swim.currentTime = duration * (0.15 + Math.random() * 0.55);
    swim.onfinish = () => {
      fish.remove();
      swimming.delete(record);
    };
  }

  function scheduleFish() {
    setTimeout(() => {
      if (!document.hidden) spawnFish();
      scheduleFish();
    }, 1800 + Math.random() * 3200);
  }

  /* ---------- Conversation ---------- */

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function addList(container, title, items) {
    const section = el("div", "turn__extra");
    section.append(el("p", "turn__section-title", title));
    const list = el("ul", "turn__list");
    for (const item of items) list.append(item);
    section.append(list);
    container.append(section);
    return section;
  }

  function linkItem(text, url) {
    const li = el("li");
    if (url && /^https?:\/\//i.test(url)) {
      const a = el("a", "", text);
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener";
      li.append(a);
    } else {
      li.append(text, " ", el("span", "turn__note", "(uploaded document)"));
    }
    return li;
  }

  // Builds the answer. Returns the pieces the typing effect needs.
  function renderAnswer(turn, data) {
    const content = turn.querySelector(".turn__content");
    content.replaceChildren();

    if (data.error) {
      turn.classList.add("is-error");
      const p = el("p", "turn__answer");
      const text = el("span", "turn__text");
      p.append(text);
      content.append(p);
      return { text, full: data.error, extras: [] };
    }

    const answer = el("p", "turn__answer");
    const text = el("span", "turn__text");
    answer.append(el("span", "turn__label", "Answer: "), text);
    content.append(answer);

    const extras = [];
    if (data.resources && data.resources.length) {
      extras.push(addList(content, "Emergency resources:",
        data.resources.map((r) => linkItem(r.label, r.url))));
    }
    if (data.sources && data.sources.length) {
      extras.push(addList(content, "Sources:", data.sources.map((s) =>
        linkItem(s.heading ? `${s.title} > ${s.heading}` : s.title, s.url))));
    }
    return { text, full: data.answer || "", extras };
  }

  /* ---------- Typing effect ---------- */

  let followTyping = true;   // stop following the answer if the reader scrolls up while it types
  window.addEventListener("wheel", (e) => { if (e.deltaY < 0) followTyping = false; }, { passive: true });
  window.addEventListener("touchmove", () => { followTyping = false; }, { passive: true });

  // Where the page should scroll so a turn (question + reply) sits in the middle of the space
  // above the pinned composer. If it's too tall to fit, keep its newest text just above the
  // composer instead.
  function centeredScrollFor(turn) {
    const rect = turn.getBoundingClientRect();
    const top = rect.top + window.scrollY;
    const areaTop = 40;
    const areaBottom = window.innerHeight - 110;          // above the composer
    const areaHeight = areaBottom - areaTop;
    const target = rect.height <= areaHeight
      ? top + rect.height / 2 - (areaTop + areaHeight / 2)
      : top + rect.height - areaBottom;
    const maxScroll = document.documentElement.scrollHeight - window.innerHeight;
    return Math.max(0, Math.min(maxScroll, target));
  }

  // Ease toward that position a little each frame (amount 0-1), unless the reader scrolled away.
  function easeCenter(turn, amount) {
    if (!followTyping) return;
    const diff = centeredScrollFor(turn) - window.scrollY;
    if (Math.abs(diff) > 0.5) window.scrollTo(0, window.scrollY + diff * amount);
  }

  // Lay the whole answer out up front (invisible), so lines never re-wrap while it types.
  function splitWords(holder, full) {
    const words = [];
    for (const part of full.split(/(\s+)/)) {
      if (!part) continue;
      if (/^\s+$/.test(part)) holder.append(part);
      else {
        const word = el("span", "w", part);
        holder.append(word);
        words.push(word);
      }
    }
    return words;
  }

  // Words fade in one after another while the box glides open to fit them.
  // Short answers take ~2-3 s; long ones speed up so none takes much more than 4 s.
  function typeOut(holder, full, box, turn) {
    return new Promise((resolve) => {
      const words = splitWords(holder, full);
      const wordsPerSecond = Math.max(10, words.length / 3.8);
      const padBottom = parseFloat(getComputedStyle(box.querySelector(".turn__content")).paddingBottom) || 16;
      let height = box.getBoundingClientRect().height;
      box.style.height = `${height}px`;
      const start = performance.now();
      let last = start;
      let shown = 0;
      let lastLayout = 0;

      function frame(now) {
        const dt = Math.min(0.05, (now - last) / 1000);
        last = now;

        const due = Math.min(words.length, Math.floor(((now - start) / 1000) * wordsPerSecond) + 1);
        while (shown < due) words[shown++].classList.add("on");

        // Grow toward the bottom of the newest visible word, easing so line breaks glide.
        const newest = words[shown - 1];
        const target = newest ? newest.offsetTop + newest.offsetHeight + padBottom : height;
        height += (target - height) * (1 - Math.exp(-dt * 9));
        box.style.height = `${height.toFixed(2)}px`;
        easeCenter(turn, 1 - Math.exp(-dt * 6));

        if (now - lastLayout > 200) { layout(); lastLayout = now; }

        if (shown < words.length || Math.abs(target - height) > 0.5) requestAnimationFrame(frame);
        else resolve();
      }
      requestAnimationFrame(frame);
    });
  }

  // After typing, open the box the rest of the way for the sources, then let it size itself.
  function settleBox(box, turn) {
    return new Promise((resolve) => {
      const from = box.getBoundingClientRect().height;
      box.style.height = "";
      const to = box.getBoundingClientRect().height;
      const anim = box.animate([{ height: `${from}px` }, { height: `${to}px` }],
        { duration: 550, easing: "cubic-bezier(.45,.05,.25,1)" });
      let last = performance.now();
      (function track(now) {
        const dt = Math.min(0.05, (now - last) / 1000); last = now;
        easeCenter(turn, 1 - Math.exp(-dt * 6));
        if (anim.playState === "running") requestAnimationFrame(track);
        else { layout(); resolve(); }
      })(last);
    });
  }

  function revealExtras(extras, animate) {
    extras.forEach((section, i) => {
      section.hidden = false;
      if (animate) {
        section.style.animationDelay = `${i * 0.12}s`;
        section.classList.add("is-revealed");
      }
    });
  }

  function createTurn(question) {
    const turn = template.content.firstElementChild.cloneNode(true);
    turn.querySelector(".turn__question").textContent = question;
    randomizeFloat(turn.querySelector(".turn__question"), "0s");
    randomizeFloat(turn.querySelector(".turn__box"), ".15s");
    randomizeFloat(turn.querySelector(".turn__fish img"));
    thread.append(turn);
    return turn;
  }

  async function finishTurn(turn, data, animate) {
    const box = turn.querySelector(".turn__box");
    const typing = animate && !reducedMotion;
    const { text, full, extras } = renderAnswer(turn, data);

    if (!typing) {
      text.textContent = full;
      revealExtras(extras, false);
      turn.classList.add("is-done");
      return;
    }

    // Hold the box at its "thinking" height; typeOut grows it from there.
    box.style.height = `${box.getBoundingClientRect().height}px`;
    extras.forEach((section) => { section.hidden = true; });
    turn.setAttribute("aria-busy", "true");
    turn.classList.add("is-done");

    followTyping = true;
    await typeOut(text, full, box, turn);
    revealExtras(extras, true);
    await settleBox(box, turn);
    turn.removeAttribute("aria-busy");
  }

  // Glide a new turn to the middle of the screen.
  function centerTurn(turn) {
    followTyping = true;
    window.scrollTo({ top: centeredScrollFor(turn), behavior: reducedMotion ? "auto" : "smooth" });
  }

  function save() {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(history));
    } catch { /* storage unavailable: the chat still works, it just won't be restored */ }
  }

  function restore() {
    let saved = [];
    try {
      saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "[]");
    } catch { saved = []; }
    if (!Array.isArray(saved) || !saved.length) return;
    history = saved;
    body.classList.replace("is-landing", "is-chat");
    for (const { question, data } of saved) finishTurn(createTurn(question), data, false);
    input.placeholder = "Ask another question...";
  }

  /* ---------- Landing -> chat transition ---------- */

  function enterChat() {
    const duration = reducedMotion ? 0 : 750;

    // Lift the examples out of the layout so they can drift away in place.
    const exRect = examples.getBoundingClientRect();
    Object.assign(examples.style, {
      position: "fixed", left: `${exRect.left}px`, top: `${exRect.top}px`,
      width: `${exRect.width}px`, margin: "0", zIndex: "5",
    });
    examples.classList.add("is-leaving");
    const fade = examples.animate(
      [{ opacity: 1, transform: "translateY(0)" }, { opacity: 0, transform: "translateY(18px)" }],
      { duration: reducedMotion ? 0 : 380, easing: "ease-in", fill: "forwards" }
    );
    fade.onfinish = () => {
      examples.classList.remove("is-leaving");
      examples.removeAttribute("style");
      fade.cancel();
    };

    // Glide the composer from the big landing box to the pill at the bottom.
    const first = form.getBoundingClientRect();
    body.classList.replace("is-landing", "is-chat");
    const last = form.getBoundingClientRect();
    form.animate(
      [
        { left: `${first.left}px`, top: `${first.top}px`, bottom: "auto",
          width: `${first.width}px`, height: `${first.height}px`, transform: "none" },
        { left: `${last.left}px`, top: `${last.top}px`, bottom: "auto",
          width: `${last.width}px`, height: `${last.height}px`, transform: "none" },
      ],
      { duration, easing: "cubic-bezier(.45,.05,.25,1)" }
    );
    return new Promise((resolve) => setTimeout(resolve, reducedMotion ? 0 : 260));
  }

  /* ---------- Asking ---------- */

  async function fetchAnswer(question) {
    try {
      const response = await fetch(askUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
        body: JSON.stringify({ question }),
      });
      return await response.json();
    } catch {
      return { error: "Something went wrong. Please try again." };
    }
  }

  function setBusy(isBusy) {
    busy = isBusy;
    input.disabled = isBusy;
    sendButton.disabled = isBusy;
    input.placeholder = isBusy ? "thinking..." : "Ask another question...";
  }

  async function ask(question) {
    question = question.trim();
    if (!question || busy) return;
    setBusy(true);
    input.value = "";

    if (body.classList.contains("is-landing")) await enterChat();

    const turn = createTurn(question);
    layout();
    requestAnimationFrame(() => centerTurn(turn));

    // Let the swimming fish show for at least a moment, even on a fast reply.
    const [data] = await Promise.all([
      fetchAnswer(question),
      new Promise((r) => setTimeout(r, reducedMotion ? 0 : 900)),
    ]);

    if (!data.error) {
      history.push({ question, data });
      save();
    }
    await finishTurn(turn, data, true);
    setBusy(false);
    if (finePointer) input.focus();
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    ask(input.value);
  });

  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  for (const button of document.querySelectorAll(".example-question")) {
    button.addEventListener("click", () => {
      input.value = button.dataset.question;
      form.requestSubmit();
    });
  }

  /* ---------- Start ---------- */

  document.querySelectorAll(".bob").forEach((node) => randomizeFloat(node));
  restore();
  layout();
  let layoutTimer = null;
  new ResizeObserver(() => {
    if (layoutTimer) return;
    layoutTimer = setTimeout(() => { layoutTimer = null; layout(); }, 150);
  }).observe(chat);
  window.addEventListener("resize", layout);

  if (!reducedMotion) {
    for (let i = 0; i < 3; i++) spawnFish(true);
    scheduleFish();
  }
})();
