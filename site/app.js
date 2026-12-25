// Kirana Ask page: send the question to /api/ask on the SAME address, show what comes back.
//
// Rule: text from the server (and the model) goes on the page with textContent, never innerHTML.
// textContent shows "<img src=x onerror=...>" as plain characters; innerHTML would run it.
"use strict";

const form = document.getElementById("ask-form");
const input = document.getElementById("question");
const button = document.getElementById("ask-button");
const statusLine = document.getElementById("status");
const result = document.getElementById("result");

function show(id, text) {
  document.getElementById(id).textContent = text;
}

function showFacts(facts) {
  const list = document.getElementById("facts");
  list.replaceChildren(); // empty the list from the last answer
  for (const [name, value] of Object.entries(facts || {})) {
    const item = document.createElement("li");
    item.textContent = name + ": " + String(value);
    list.appendChild(item);
  }
}

function showAnswer(body) {
  show("answer", body.answer);
  const badge = document.getElementById("checked");
  if (body.checked === true) {
    badge.textContent = "Checked by code: every number in the sentence is one of the facts.";
    badge.className = "badge good";
  } else {
    badge.textContent = "The model's sentence failed the check, so code wrote this one from the facts.";
    badge.className = "badge warn";
  }
  showFacts(body.facts);
  show("model", "Written by: " + body.model);
  result.hidden = false;
}

async function ask(question) {
  const reply = await fetch("/api/ask", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ question: question }),
  });
  const body = await reply.json();
  if (!reply.ok) {
    // The API's one error shape: {"error": {"code": "...", "message": "..."}}
    const message = body && body.error ? body.error.message : "HTTP " + reply.status;
    throw new Error(message);
  }
  return body;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault(); // stay on this page; fetch() does the call
  button.disabled = true;
  result.hidden = true;
  statusLine.textContent = "Asking...";
  try {
    showAnswer(await ask(input.value.trim()));
    statusLine.textContent = "";
  } catch (err) {
    statusLine.textContent = "Sorry: " + err.message;
  } finally {
    button.disabled = false;
  }
});
