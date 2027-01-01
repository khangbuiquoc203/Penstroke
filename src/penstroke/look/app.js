"use strict";

// Every text from the server is put on the page as text, or as HTML that the server has escaped.

const STEPS = {
  queued: "Waiting",
  understanding: "Reading your question",
  searching: "Searching the handbook",
  writing: "Writing an answer",
  checking: "Checking the sources",
};
const PATIENCE = 1000; // ms without a connection before the page says so
const PAUSE = 3000; // ms before trying again

let signedOut = false; // then the token of this page is old, even after signing in again

// Nothing here follows the way to the sign-in page: another address could not be read anyway.
function get(path) {
  return fetch(path, { redirect: "manual" });
}

async function parse(reply) {
  return new DOMParser().parseFromString(await reply.text(), "text/html");
}

async function post(path, body) {
  const token = document.querySelector('meta[name="request-token"]');
  if (signedOut) {
    const home = await get("/");
    if (home.ok) {
      token.content = (await parse(home)).querySelector('meta[name="request-token"]').content;
      signedOut = false;
    }
  }
  const reply = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Request-Token": token.content },
    body: JSON.stringify(body),
  });
  if (reply.status === 401) signedOut = true;
  return reply;
}

function describe(result, retryAfter) {
  const parts = [result.message];
  if (retryAfter) {
    const hours = Math.ceil(Number(retryAfter) / 3600);
    parts.push(`Please try again in about ${hours} ${hours === 1 ? "hour" : "hours"}.`);
  }
  if (result.reference) parts.push(`Number: ${result.reference}`);
  return parts.join(" ");
}

// The link opens another window, so what was typed here stays.
function offerSignIn(place) {
  const link = document.createElement("a");
  link.href = "/sign-in";
  link.target = "_blank";
  link.textContent = "Sign in in a new window";
  place.append(" ", link, ", then come back here and try again.");
}

async function explain(place, reply) {
  place.textContent = describe(await reply.json(), reply.headers.get("Retry-After"));
  if (reply.status === 401) offerSignIn(place);
}

function setUpAsking(form) {
  const problem = document.getElementById("problem");
  const button = form.querySelector('button[type="submit"]');
  let messageId = null; // kept until the question is saved, so that sending again is harmless

  function changed() {
    messageId = null;
    if (CSS.supports("field-sizing", "content")) return; // then the styles do it
    form.body.style.height = "auto";
    form.body.style.height = `${form.body.scrollHeight + 2}px`;
  }

  form.body.addEventListener("input", changed);
  form.body.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!button.disabled) form.requestSubmit();
    }
  });
  document.querySelectorAll("button[data-example]").forEach((example) => {
    example.addEventListener("click", () => {
      form.body.value = example.textContent.trim();
      changed();
      form.body.focus();
    });
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    messageId ??= crypto.randomUUID();
    button.disabled = true;
    problem.textContent = "";
    try {
      const reply = await post("/messages", {
        message_id: messageId,
        conversation_id: form.dataset.conversation || null,
        body: form.body.value,
      });
      if (reply.status === 202) {
        const result = await reply.json();
        form.reset();
        location.assign(`/conversations/${result.conversation_id}`);
        return;
      }
      await explain(problem, reply);
    } catch {
      problem.textContent = "Your question was not sent. Please try again.";
    }
    button.disabled = false;
  });
}

function follow(section) {
  const events = new EventSource(`/turns/${section.dataset.turn}/events`);
  const lost = section.querySelector(".lost");
  let waiting = null;

  function again() {
    events.close();
    setTimeout(follow, PAUSE, section);
  }

  events.addEventListener("open", () => {
    clearTimeout(waiting);
    waiting = null;
    lost.hidden = true;
  });
  events.addEventListener("step", (event) => {
    section.querySelector(".step").textContent = STEPS[event.data] ?? "Working";
  });
  events.addEventListener("finished", async () => {
    events.close();
    try {
      const reply = await get(`/turns/${section.dataset.turn}`);
      const fresh = (await parse(reply)).querySelector(".result");
      section.replaceChildren(...fresh.childNodes);
      section.dataset.kind = fresh.dataset.kind;
    } catch {
      lost.hidden = false;
      again();
    }
  });
  events.addEventListener("error", async () => {
    waiting ??= setTimeout(() => { lost.hidden = false; }, PATIENCE);
    if (events.readyState !== EventSource.CLOSED) return; // the browser tries again itself
    const reply = await get(`/turns/${section.dataset.turn}`).catch(() => null);
    if (reply?.type === "opaqueredirect") { // sent to the sign-in page
      clearTimeout(waiting);
      signedOut = true;
      lost.textContent = "Please sign in again.";
      offerSignIn(lost);
      lost.hidden = false;
    } else {
      again();
    }
  });
}

async function show(card, reply) {
  if (!reply.ok) return false;
  const fresh = (await parse(reply)).querySelector(".card");
  const hadFocus = card.contains(document.activeElement) || card.dataset.focus === "yes";
  card.replaceWith(fresh);
  if (hadFocus) fresh.querySelector(".status")?.focus(); // the buttons are gone
  watch(fresh);
  return true;
}

// After confirming, look until the action service has recorded or refused it.
function watch(card, wait = 300) {
  if (card.dataset.status !== "approved") return;
  setTimeout(async () => {
    const reply = await get(`/proposals/${card.dataset.proposal}`).catch(() => null);
    const text = reply?.ok ? await reply.clone().text().catch(() => "") : "";
    if (text && !text.includes('data-status="approved"')) await show(card, reply);
    else watch(card, Math.min(wait * 2, 30000));
  }, wait);
}

async function decide(button) {
  const card = button.closest(".card");
  const problem = card.querySelector(".problem");
  const saving = card.querySelector(".saving");
  const buttons = card.querySelectorAll("button");

  function rest(busy) {
    card.setAttribute("aria-busy", String(busy));
    saving.hidden = !busy;
    buttons.forEach((each) => { each.disabled = busy; });
  }

  card.dataset.focus = document.activeElement === button ? "yes" : "no";
  rest(true);
  problem.textContent = "";
  try {
    const reply = await post(`/proposals/${card.dataset.proposal}/decision`, {
      verdict: button.dataset.verdict,
      content_hash: card.dataset.hash,
    });
    if (reply.status === 202 || reply.status === 409) { // 409: decided in another window
      if (await show(card, await get(`/proposals/${card.dataset.proposal}`))) return;
      throw new Error("The card could not be read");
    }
    await explain(problem, reply);
  } catch {
    problem.textContent = "Your decision may not have been saved. Please reload the page to see.";
  }
  rest(false);
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-verdict]");
  if (button) decide(button);
});
document.querySelectorAll(".card").forEach((card) => watch(card));
document.getElementById("sign-out")?.addEventListener("click", async () => {
  await post("/sign-out", {});
  location.assign("/");
});
const form = document.getElementById("ask");
if (form) setUpAsking(form);
document.querySelectorAll('.result[data-kind="working"]').forEach(follow);

// Start at the latest message, but never move somebody who came for another one, or came back.
// Only once everything is loaded: Safari runs this script before the styles are in place.
if (!location.hash && performance.getEntriesByType("navigation")[0]?.type === "navigate") {
  addEventListener("load", () => {
    document.querySelector("article:last-of-type:not(:first-of-type)")?.scrollIntoView();
  });
}
