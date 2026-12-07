/**
 * Fixy – Your Smart Campus Assistant Client
 * Manages message history, welcome screen, quick suggestions, typing indicator, and safe formatting.
 */
document.addEventListener("DOMContentLoaded", () => {
  const root = document.getElementById("ccChatRoot");
  if (!root) return;

  const toggleBtn = document.getElementById("ccChatToggle");
  const minimizeBtn = document.getElementById("ccMinimizeChatBtn");
  const closeBtn = document.getElementById("ccCloseChatBtn");
  const clearBtn = document.getElementById("ccClearChatBtn");
  const chatWin = document.getElementById("ccChatWindow");
  const chatHeader = chatWin?.querySelector(".cc-chat-header");
  const msgList = document.getElementById("ccChatMessages");
  const form = document.getElementById("ccChatForm");
  const input = document.getElementById("ccChatInput");
  const sendBtn = document.getElementById("ccSendBtn");
  const modeBadge = document.getElementById("ccModeBadge");
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

  let loadedHistory = false;
  let lastUserPrompt = "";

  function formatBotText(raw) {
    const escaped = String(raw)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
    return escaped
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\*(.+?)\*/g, "<em>$1</em>")
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\n/g, "<br>");
  }

  function setModeBadge(mode, label) {
    if (!modeBadge) return;
    modeBadge.textContent = label || (mode === "ai" ? "AI Powered" : "Rule-Based Assistant (Fallback)");
    modeBadge.classList.toggle("is-ai", mode === "ai");
  }

  function appendWelcomeIfEmpty() {
    if (msgList.children.length > 0) return;
    const welcomeCard = document.createElement("div");
    welcomeCard.className = "fixy-welcome-card";
    welcomeCard.innerHTML = `
      <div class="fixy-welcome-title">Hey! I'm Fixy 👋</div>
      <div class="fixy-welcome-sub">Your Smart Campus Assistant.</div>
      <div class="fixy-welcome-lead">How can I help you today?</div>
      <div class="fixy-welcome-prompts">
        <button type="button" class="fixy-welcome-btn" data-prompt="How do I report a campus problem?">How do I report a campus problem?</button>
        <button type="button" class="fixy-welcome-btn" data-prompt="How can I track my complaint?">How can I track my complaint?</button>
        <button type="button" class="fixy-welcome-btn" data-prompt="Which complaint category should I choose?">Which complaint category should I choose?</button>
        <button type="button" class="fixy-welcome-btn" data-prompt="How do I upload a photo?">How do I upload a photo?</button>
        <button type="button" class="fixy-welcome-btn" data-prompt="How do I contact the administrator?">How do I contact the administrator?</button>
      </div>
    `;
    welcomeCard.querySelectorAll(".fixy-welcome-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const prompt = btn.getAttribute("data-prompt") || "";
        if (prompt) sendMessage(prompt);
      });
    });
    msgList.appendChild(welcomeCard);
  }

  function appendMessage(msg) {
    const row = document.createElement("div");
    row.className = `cc-msg-row ${msg.sender === "user" ? "is-user" : "is-bot"}`;

    if (msg.sender !== "user") {
      const miniBot = document.createElement("div");
      miniBot.className = "fixy-msg-avatar";
      miniBot.setAttribute("aria-hidden", "true");
      miniBot.innerHTML = `<svg width="16" height="16" viewBox="0 0 36 36" fill="none"><rect x="6" y="8" width="24" height="20" rx="7" fill="#0B1228" stroke="#22D3EE" stroke-width="2.2"/><circle cx="14" cy="17" r="2.2" fill="#22D3EE"/><circle cx="22" cy="17" r="2.2" fill="#22D3EE"/></svg>`;
      row.appendChild(miniBot);
    }

    const bubble = document.createElement("div");
    bubble.className = "cc-msg-bubble";
    bubble.innerHTML = `<div class="cc-msg-text">${formatBotText(msg.message)}</div>`;

    if (msg.sender === "assistant" && msg.suggested_category) {
      const cat = msg.suggested_category;
      const prio = msg.suggested_priority || "Medium";
      const prefillTitle = lastUserPrompt ? lastUserPrompt.slice(0, 120) : "";
      const prefillUrl = `/complaints/new?category=${encodeURIComponent(cat)}&priority=${encodeURIComponent(prio)}&title=${encodeURIComponent(prefillTitle)}`;

      const meta = document.createElement("div");
      meta.className = "cc-msg-suggestions";
      const onComplaintForm = Boolean(document.getElementById("complaintForm"));
      meta.innerHTML = `
        <span class="cc-pill">Category: ${formatBotText(cat)}</span>
        <span class="cc-pill">Priority: ${formatBotText(prio)}</span>
        <a href="${prefillUrl}" class="cc-prefill-link">${onComplaintForm ? "Apply to This Form →" : "Prefill Report Form →"}</a>
      `;
      if (onComplaintForm) {
        const linkEl = meta.querySelector(".cc-prefill-link");
        linkEl?.addEventListener("click", (e) => {
          e.preventDefault();
          const catEl = document.getElementById("category");
          const prioEl = document.getElementById("priority");
          const titleEl = document.getElementById("title");
          const descEl = document.getElementById("description");
          if (catEl) {
            catEl.value = cat;
            catEl.dispatchEvent(new Event("change"));
          }
          if (prioEl) prioEl.value = prio;
          if (titleEl && !titleEl.value.trim() && prefillTitle) {
            titleEl.value = prefillTitle;
            titleEl.dispatchEvent(new Event("input"));
          }
          if (descEl && !descEl.value.trim() && lastUserPrompt) {
            descEl.value = lastUserPrompt;
            descEl.dispatchEvent(new Event("input"));
          }
          linkEl.textContent = "Applied to Form ✓";
        });
      }
      bubble.appendChild(meta);
    }

    if (msg.sender === "assistant" && Array.isArray(msg.followups) && msg.followups.length > 0) {
      const fuWrap = document.createElement("div");
      fuWrap.className = "cc-followups";
      msg.followups.forEach((q) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "cc-followup-btn";
        btn.textContent = q;
        btn.addEventListener("click", () => sendMessage(q));
        fuWrap.appendChild(btn);
      });
      bubble.appendChild(fuWrap);
    }

    const timeEl = document.createElement("div");
    timeEl.className = "cc-msg-time";
    timeEl.textContent = msg.timestamp || "";
    bubble.appendChild(timeEl);

    row.appendChild(bubble);
    msgList.appendChild(row);
    msgList.scrollTop = msgList.scrollHeight;
  }

  function showTyping() {
    const row = document.createElement("div");
    row.className = "cc-msg-row is-bot";
    row.id = "ccTypingIndicator";
    row.innerHTML = `
      <div class="cc-msg-bubble cc-typing">
        <span></span><span></span><span></span>
      </div>`;
    msgList.appendChild(row);
    msgList.scrollTop = msgList.scrollHeight;
  }

  function hideTyping() {
    document.getElementById("ccTypingIndicator")?.remove();
  }

  async function loadHistory() {
    if (loadedHistory) return;
    try {
      const res = await fetch("/api/assistant/history");
      if (!res.ok) return;
      const data = await res.json();
      setModeBadge(data.mode, data.mode_label);
      msgList.innerHTML = "";
      (data.messages || []).forEach(appendMessage);
      appendWelcomeIfEmpty();
      loadedHistory = true;
    } catch (err) {
      setModeBadge("fallback", "Rule-Based Assistant (Fallback)");
      appendWelcomeIfEmpty();
    }
  }

  function openChat() {
    chatWin.classList.remove("minimized");
    chatWin.classList.add("open");
    chatWin.setAttribute("aria-hidden", "false");
    loadHistory();
    setTimeout(() => input?.focus(), 180);
  }

  function closeChat() {
    chatWin.classList.remove("open", "minimized");
    chatWin.setAttribute("aria-hidden", "true");
  }

  function toggleMinimize() {
    if (!chatWin.classList.contains("open")) {
      openChat();
      return;
    }
    const isMin = chatWin.classList.toggle("minimized");
    if (!isMin) {
      setTimeout(() => input?.focus(), 120);
    }
  }

  toggleBtn?.addEventListener("click", () => {
    if (chatWin.classList.contains("open") && !chatWin.classList.contains("minimized")) {
      closeChat();
    } else {
      openChat();
    }
  });
  minimizeBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    toggleMinimize();
  });
  chatHeader?.addEventListener("click", (e) => {
    if (chatWin.classList.contains("minimized") && !e.target.closest("button")) {
      chatWin.classList.remove("minimized");
    }
  });
  closeBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    closeChat();
  });

  async function sendMessage(text) {
    const trimmed = text.trim();
    if (!trimmed) return;
    lastUserPrompt = trimmed;

    appendMessage({
      sender: "user",
      message: trimmed,
      timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    });

    input.value = "";
    input.style.height = "auto";
    sendBtn.disabled = true;
    showTyping();

    try {
      const res = await fetch("/api/assistant/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
        },
        body: JSON.stringify({ message: trimmed }),
      });
      hideTyping();
      const data = await res.json();
      if (!res.ok) {
        appendMessage({
          sender: "assistant",
          message: data.error || "Sorry, I couldn't process that message.",
          timestamp: "Now",
        });
      } else {
        setModeBadge(data.mode, data.mode_label);
        appendMessage(data.assistant_message);
      }
    } catch (err) {
      hideTyping();
      appendMessage({
        sender: "assistant",
        message: "Connection interrupted. Please try again in a moment.",
        timestamp: "Now",
      });
    } finally {
      sendBtn.disabled = false;
      input.focus();
    }
  }

  form?.addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage(input.value);
  });

  input?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage(input.value);
    }
  });

  input?.addEventListener("input", () => {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 96)}px`;
  });

  document.querySelectorAll("#ccQuickChips .cc-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const prompt = chip.getAttribute("data-prompt") || "";
      if (prompt) sendMessage(prompt);
    });
  });

  clearBtn?.addEventListener("click", async () => {
    try {
      const res = await fetch("/api/assistant/clear", {
        method: "POST",
        headers: { "X-CSRFToken": csrfToken },
      });
      if (res.ok) {
        const data = await res.json();
        setModeBadge(data.mode, data.mode_label);
        msgList.innerHTML = "";
        appendWelcomeIfEmpty();
      }
    } catch (_) {}
  });
});
