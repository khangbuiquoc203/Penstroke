"use strict";

// Every text from the server is put on the page as text, or as HTML that the server has escaped.

const STEPS = {
  queued: "Waiting",
  understanding: "Reading your question",
  searching: "Searching the handbook",
  writing: "Writing an answer",
  checking: "Checking the sources",
};

function post(path, body) {
  return fetch(path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Request-Token": document.querySelector('meta[name="request-token"]').content,
    },
    body: JSON.stringify(body),
  });
}

function setUpAsking(form) {
  const problem = document.getElementById("problem");
  const button = form.querySelector("button");
  let messageId = null; // kept until the question is saved, so that sending again is harmless

  form.body.addEventListener("input", () => { messageId = null; });
  form.body.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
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
      const result = await reply.json();
      if (reply.status === 202) {
        form.reset();
        location.assign(`/conversations/${result.conversation_id}`);
        return;
      }
      problem.textContent = describe(result, reply.headers.get("Retry-After"));
    } catch {
      problem.textContent = "Your question was not sent. Please try again.";
    }
    button.disabled = false;
  });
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

function follow(section) {
  const events = new EventSource(`/turns/${section.dataset.turn}/events`);
  events.addEventListener("step", (event) => {
    section.querySelector(".step").textContent = STEPS[event.data] ?? "Working";
  });
  events.addEventListener("finished", async () => {
    events.close();
    const reply = await fetch(`/turns/${section.dataset.turn}`);
    const page = new DOMParser().parseFromString(await reply.text(), "text/html");
    section.replaceChildren(...page.querySelector(".result").childNodes);
    section.dataset.kind = page.querySelector(".result").dataset.kind;
  });
}

async function show(card, reply) {
  if (!reply.ok) return;
  const page = new DOMParser().parseFromString(await reply.text(), "text/html");
  const fresh = page.querySelector(".card");
  card.replaceWith(fresh);
  watch(fresh);
}

// After confirming, look until the action service has recorded or refused it.
function watch(card, wait = 300) {
  if (card.dataset.status !== "approved") return;
  setTimeout(async () => {
    const reply = await fetch(`/proposals/${card.dataset.proposal}`).catch(() => null);
    const text = reply?.ok ? await reply.clone().text() : "";
    if (text && !text.includes('data-status="approved"')) await show(card, reply);
    else watch(card, Math.min(wait * 2, 30000));
  }, wait);
}

async function decide(button) {
  const card = button.closest(".card");
  const problem = card.querySelector(".problem");
  const buttons = card.querySelectorAll("button");
  buttons.forEach((each) => { each.disabled = true; });
  problem.textContent = "";
  try {
    const reply = await post(`/proposals/${card.dataset.proposal}/decision`, {
      verdict: button.dataset.verdict,
      content_hash: card.dataset.hash,
    });
    if (reply.status === 202 || reply.status === 409) {
      await show(card, await fetch(`/proposals/${card.dataset.proposal}`));
      return;
    }
    problem.textContent = describe(await reply.json(), null);
  } catch {
    problem.textContent = "Your decision may not have been saved. Please reload the page to see.";
  }
  buttons.forEach((each) => { each.disabled = false; });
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
