(() => {
  const SESSION_KEY = "admissions_assistant_session_id";
  let sessionId = sessionStorage.getItem(SESSION_KEY);
  if (!sessionId) {
    sessionId =
      typeof crypto !== "undefined" && crypto.randomUUID
        ? crypto.randomUUID().replace(/-/g, "")
        : "sess_" + Math.random().toString(36).slice(2) + Date.now().toString(36);
    sessionStorage.setItem(SESSION_KEY, sessionId);
  }

  const state = {
    maxQuestionChars: 500,
    maxUploadMb: 5,
    busy: false,
  };

  // DOM references
  const askForm = document.getElementById("ask-form");
  const questionInput = document.getElementById("question-input");
  const askButton = document.getElementById("ask-button");
  const charCount = document.getElementById("char-count");
  const errorBanner = document.getElementById("error-banner");
  const sampleContainer = document.getElementById("sample-questions");
  const loadingState = document.getElementById("loading-state");
  const emptyState = document.getElementById("empty-state");
  const answersList = document.getElementById("answers-list");

  const instituteNameEl = document.getElementById("institute-name");
  const footerContactEl = document.getElementById("footer-contact");
  const docCountEl = document.getElementById("doc-count");
  const sharedDocsList = document.getElementById("shared-docs-list");
  const sessionDocsList = document.getElementById("session-docs-list");
  const maxUploadMbEl = document.getElementById("max-upload-mb");
  const uploadForm = document.getElementById("upload-form");
  const fileInput = document.getElementById("file-input");
  const uploadButton = document.getElementById("upload-button");
  const uploadStatus = document.getElementById("upload-status");

  const panelBackdrop = document.getElementById("panel-backdrop");
  const sourcePanel = document.getElementById("source-panel");
  const panelFile = document.getElementById("panel-file");
  const panelTitle = document.getElementById("panel-title");
  const panelPassage = document.getElementById("panel-passage");
  const closePanelBtn = document.getElementById("close-panel-btn");

  function showError(message) {
    errorBanner.textContent = message;
    errorBanner.hidden = false;
  }

  function clearError() {
    errorBanner.textContent = "";
    errorBanner.hidden = true;
  }

  function updateCharCount() {
    const len = questionInput.value.length;
    charCount.textContent = `${len} / ${state.maxQuestionChars}`;
  }

  function escapeRegExp(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function openSourcePanel(citation) {
    panelFile.textContent =
      citation.page !== null && citation.page !== undefined
        ? `${citation.source_file} · Page ${citation.page}`
        : `${citation.source_file} · FAQ`;
    panelTitle.textContent = citation.label;
    panelPassage.innerHTML = "";

    const passage = citation.passage || "";
    const quote = (citation.quote || "").trim();

    if (quote) {
      // Match quote flexibly across whitespace/newlines
      const pattern = quote.split(/\s+/).map(escapeRegExp).join("\\s+");
      const regex = new RegExp(pattern, "i");
      const match = regex.exec(passage);
      if (match) {
        const before = passage.slice(0, match.index);
        const matched = passage.slice(match.index, match.index + match[0].length);
        const after = passage.slice(match.index + match[0].length);

        panelPassage.appendChild(document.createTextNode(before));
        const mark = document.createElement("mark");
        mark.className = "passage-highlight";
        mark.textContent = matched;
        panelPassage.appendChild(mark);
        panelPassage.appendChild(document.createTextNode(after));
      } else {
        panelPassage.textContent = passage;
      }
    } else {
      panelPassage.textContent = passage;
    }

    panelBackdrop.hidden = false;
    sourcePanel.hidden = false;
    closePanelBtn.focus();
  }

  function closeSourcePanel() {
    panelBackdrop.hidden = true;
    sourcePanel.hidden = true;
  }

  function renderAnswerTextWithMarkers(container, answerText, citations) {
    const byIndex = new Map(citations.map((c) => [c.index, c]));
    const parts = answerText.split(/(\[\d+\])/g);

    for (const part of parts) {
      const m = /^\[(\d+)\]$/.exec(part);
      if (m) {
        const idx = Number(m[1]);
        const cit = byIndex.get(idx);
        if (cit) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "inline-cite";
          btn.textContent = `[${idx}]`;
          btn.title = `Open source: ${cit.label}`;
          btn.addEventListener("click", () => openSourcePanel(cit));
          container.appendChild(btn);
          continue;
        }
      }
      container.appendChild(document.createTextNode(part));
    }
  }

  function prependAnswerEntry(data) {
    emptyState.hidden = true;

    const article = document.createElement("article");
    article.className = "answer-entry";

    const heading = document.createElement("h2");
    heading.className = "answer-question";
    heading.textContent = data.question;
    article.appendChild(heading);

    if (data.answered) {
      const body = document.createElement("p");
      body.className = "answer-body";
      renderAnswerTextWithMarkers(body, data.answer, data.citations || []);
      article.appendChild(body);

      if (data.citations && data.citations.length > 0) {
        const list = document.createElement("ul");
        list.className = "footnotes-list";
        for (const cit of data.citations) {
          const li = document.createElement("li");
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "footnote-button";
          btn.textContent = `[${cit.index}] ${cit.label}`;
          btn.addEventListener("click", () => openSourcePanel(cit));
          li.appendChild(btn);
          list.appendChild(li);
        }
        article.appendChild(list);
      }
    } else {
      const box = document.createElement("div");
      box.className = "refusal-box";

      const msg = document.createElement("p");
      msg.className = "refusal-message";
      msg.textContent = data.answer;
      box.appendChild(msg);

      if (data.contact) {
        const contact = document.createElement("p");
        contact.className = "refusal-contact";
        contact.textContent = `${data.contact.phone} · ${data.contact.hours}`;
        box.appendChild(contact);
      }
      article.appendChild(box);
    }

    answersList.prepend(article);
  }

  async function submitQuestion(rawQuestion) {
    const question = rawQuestion.trim();
    clearError();

    if (!question) {
      showError("Please enter a question about admissions.");
      return;
    }
    if (question.length > state.maxQuestionChars) {
      showError(`Please keep your question under ${state.maxQuestionChars} characters.`);
      return;
    }
    if (state.busy) return;

    state.busy = true;
    askButton.disabled = true;
    loadingState.hidden = false;

    try {
      const res = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, session_id: sessionId }),
      });

      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        showError(body.detail || "Something went wrong while looking up your question.");
        return;
      }

      prependAnswerEntry(body);
      questionInput.value = "";
      updateCharCount();
    } catch (_err) {
      showError("Could not reach the admissions desk server. Please try again.");
    } finally {
      state.busy = false;
      askButton.disabled = false;
      loadingState.hidden = true;
    }
  }

  async function loadDocuments() {
    try {
      const res = await fetch(`/api/documents?session_id=${encodeURIComponent(sessionId)}`);
      if (!res.ok) return;
      const data = await res.json();

      sharedDocsList.innerHTML = "";
      if (data.shared && data.shared.length > 0) {
        for (const name of data.shared) {
          const li = document.createElement("li");
          li.textContent = name;
          sharedDocsList.appendChild(li);
        }
      } else {
        const li = document.createElement("li");
        li.className = "muted-item";
        li.textContent = "No preloaded brochures found.";
        sharedDocsList.appendChild(li);
      }

      sessionDocsList.innerHTML = "";
      if (data.session && data.session.length > 0) {
        for (const name of data.session) {
          const li = document.createElement("li");
          li.textContent = name;
          sessionDocsList.appendChild(li);
        }
      } else {
        const li = document.createElement("li");
        li.className = "muted-item";
        li.textContent = "No session files uploaded yet.";
        sessionDocsList.appendChild(li);
      }

      const total = (data.shared ? data.shared.length : 0) + (data.session ? data.session.length : 0);
      docCountEl.textContent = String(total);
    } catch (_err) {
      // Non-fatal
    }
  }

  async function loadMeta() {
    try {
      const res = await fetch("/api/meta");
      if (!res.ok) return;
      const meta = await res.json();

      if (meta.institute_name) {
        instituteNameEl.textContent = `${meta.institute_name} · Admissions Desk`;
        document.title = `${meta.institute_name} — Admissions Desk`;
      }
      if (meta.contact) {
        footerContactEl.textContent = `Front desk: ${meta.contact.phone} · ${meta.contact.hours}`;
      }
      if (meta.limits) {
        state.maxQuestionChars = meta.limits.max_question_chars || 500;
        state.maxUploadMb = meta.limits.max_upload_mb || 5;
        questionInput.maxLength = state.maxQuestionChars;
        maxUploadMbEl.textContent = String(state.maxUploadMb);
        updateCharCount();
      }
      if (Array.isArray(meta.sample_questions)) {
        sampleContainer.innerHTML = "";
        for (const q of meta.sample_questions) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "sample-button";
          btn.textContent = q;
          btn.addEventListener("click", () => {
            questionInput.value = q;
            updateCharCount();
            submitQuestion(q);
          });
          sampleContainer.appendChild(btn);
        }
      }
    } catch (_err) {
      // Non-fatal
    }
  }

  askForm.addEventListener("submit", (e) => {
    e.preventDefault();
    submitQuestion(questionInput.value);
  });

  questionInput.addEventListener("input", updateCharCount);
  questionInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitQuestion(questionInput.value);
    }
  });

  uploadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    uploadStatus.hidden = true;
    uploadStatus.classList.remove("is-error");

    const file = fileInput.files && fileInput.files[0];
    if (!file) {
      uploadStatus.textContent = "Choose a .pdf or .txt file first.";
      uploadStatus.classList.add("is-error");
      uploadStatus.hidden = false;
      return;
    }

    if (file.size > state.maxUploadMb * 1024 * 1024) {
      uploadStatus.textContent = `File exceeds the ${state.maxUploadMb} MB limit.`;
      uploadStatus.classList.add("is-error");
      uploadStatus.hidden = false;
      return;
    }

    uploadButton.disabled = true;
    uploadStatus.textContent = "Processing document…";
    uploadStatus.hidden = false;

    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("session_id", sessionId);

      const res = await fetch("/api/upload", {
        method: "POST",
        body: formData,
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        uploadStatus.textContent = body.detail || "Upload failed.";
        uploadStatus.classList.add("is-error");
        return;
      }

      const pageNote =
        body.pages_processed !== null && body.pages_processed !== undefined
          ? `${body.pages_processed} page(s), `
          : "";
      uploadStatus.textContent = `Added "${body.source_file}" (${pageNote}${body.chunks_indexed} passages) to your session.`;
      fileInput.value = "";
      await loadDocuments();
    } catch (_err) {
      uploadStatus.textContent = "Could not upload the file. Please try again.";
      uploadStatus.classList.add("is-error");
    } finally {
      uploadButton.disabled = false;
    }
  });

  closePanelBtn.addEventListener("click", closeSourcePanel);
  panelBackdrop.addEventListener("click", closeSourcePanel);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !sourcePanel.hidden) {
      closeSourcePanel();
    }
  });

  updateCharCount();
  loadMeta();
  loadDocuments();
})();
